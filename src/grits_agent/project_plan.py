"""Local inventory, optional public metadata, and freshly confirmed project downloads."""

import json
from datetime import UTC, date, datetime

from . import areas, manager, project_chunks
from .area_store import _hash
from .budget import MIB
from .point_cube import _local
from .project import _write


def _plan(db, task, online):
    """Split fragmented time gaps before contacting a provider."""
    source = task["variables"][0].split(".")[0]
    needs_month = source in ("s1", "hls") and any(not task[k].endswith("-01") for k in ("start", "end"))
    if online and not needs_month:
        try:
            plan = db.online_plan(**task, build=True)
        except ValueError as exc:
            if "at most 64 catalogue windows" not in str(exc):
                raise
            first, stop = (date.fromisoformat(task[k]) for k in ("start", "end"))
            if (stop - first).days <= 1:
                raise
            middle = (first + (stop - first) // 2).isoformat()
            yield from _plan(db, dict(task, end=middle), online)
            yield from _plan(db, dict(task, start=middle), online)
            return
    else:
        plan = db.acquisition_plan(**task)
    choices = project_chunks.choices(task, plan["series"])
    if not choices and not task["tile"] and source in ("hls", "s2"):
        tiles = {tile for job in plan.get("jobs", []) for tile in job.get("tile_options", {})}
        if len(tiles) > 1:
            choices = [dict(task, tile=tile) for tile in sorted(tiles)]
    if choices:
        for choice in choices:
            yield from _plan(db, choice, online)
    else:
        yield task, plan, needs_month


def _scope(task):
    return dict(
        region_id=areas.describe(task["aoi"])["region_id"], **{k: v for k, v in task.items() if k != "aoi"}
    )


def preview(project, online, *, persist=True):
    if type(online) is not bool:
        raise TypeError("Set online=True only for public catalogue lookups")
    tasks, jobs = [], []
    possible = set()
    for part in project_chunks.chunks(project.config, project.area):
        for task, plan, needs_month in _plan(project.db, part, online):
            scope = _scope(task)
            item = dict(
                **scope,
                bounds=plan["aoi"]["bounds"],
                series=plan["series"],
                searches=plan["searches"],
                remote_checked=plan["remote_checked"],
            )
            if needs_month:
                item["next"] = "whole_months_required_for_download"
            tasks.append(item)
            for job in plan.get("jobs", []):
                # Keep source IDs, transient URLs and the actual commands out of saved previews.
                record = {
                    k: v
                    for k, v in job.items()
                    if k not in ("provider_args", "after_review", "verification_point")
                }
                record["scope"] = scope
                if job.get("job_id"):
                    possible.add(job["source"])
                jobs.append(record)
    actionable = [j for j in jobs if j.get("job_id")]
    answer = {
        "name": project.config["name"],
        "mode": "online" if online else "offline",
        "project_id": _hash(project.config),
        "tasks": tasks,
        "jobs": jobs,
        "budget": project.budget,
        "remote_checked": any(t["remote_checked"] for t in tasks),
        "download_started": False,
        "incomplete_jobs": sum(j["status"] == "incomplete" for j in jobs),
        "jobs_for_review": len(actionable),
        "estimated_bytes": (
            sum(j["estimated_bytes"] for j in actionable)
            if actionable
            and all(
                j["status"] == "no_matches" or (j.get("job_id") and j["estimated_bytes"] is not None)
                for j in jobs
            )
            else None
        ),
        "providers": manager.updates(sorted(possible)) if possible else [],
    }
    if online:
        answer["checked_utc"] = datetime.now(UTC).isoformat(timespec="seconds")
        if persist:
            _write(project.index / "project-preview.json", json.dumps(answer, allow_nan=False))
    return answer


def reviewed(project):
    path = _local(project.index / "project-preview.json")
    if not path.is_file():
        return None
    data = json.loads(path.read_bytes())
    if data.get("project_id") != _hash(project.config):
        return None
    return data


def download(project, job_ids, max_mib, *, before_job=None):
    if isinstance(job_ids, str):
        job_ids = [job_ids]
    if (
        not isinstance(job_ids, (list, tuple))
        or not job_ids
        or any(not isinstance(j, str) for j in job_ids)
        or len(set(job_ids)) != len(job_ids)
    ):
        raise ValueError("Confirm one or more distinct reviewed job IDs")
    if type(max_mib) is not int or not 1 <= max_mib <= project.budget["remaining_bytes"] // MIB:
        raise ValueError("Use a positive whole MiB cap within the remaining project budget")
    data = reviewed(project)
    jobs = {j["job_id"]: j for j in data["jobs"] if j.get("job_id")} if data else {}
    if not set(job_ids) <= jobs.keys():
        raise ValueError("Use job IDs from a current project plan --online")
    if sum(max(1, jobs[j].get("minimum_mib", 1)) for j in job_ids) > max_mib:
        raise ValueError("The requested cap cannot cover the selected minimum transfer limits")
    # Resolve reviewed scopes back to this project's own geometry, never a saved path or command.
    work = []
    pending = set(job_ids)
    for chunk in project_chunks.chunks(project.config, project.area):
        region_id = areas.describe(chunk["aoi"])["region_id"]
        for key in list(pending):
            scope = jobs[key]["scope"]
            if (
                scope["region_id"] != region_id
                or scope["variables"] != chunk["variables"]
                or not chunk["start"] <= scope["start"] < scope["end"] <= chunk["end"]
            ):
                continue
            if any(chunk[k] and scope[k] != chunk[k] for k in ("tile", "track")):
                continue
            request = {k: scope[k] for k in ("start", "end", "variables", "tile", "track")}
            work.append((key, dict(aoi=chunk["aoi"], **request)))
            pending.remove(key)
        if not pending:
            break
    if pending:
        raise ValueError("Reviewed scope no longer matches the project")
    tasks = dict(work)
    receipts, charged = [], 0
    for key in job_ids:
        if before_job is not None:
            progress = {
                "source": jobs[key]["source"],
                "done": len(receipts),
                "total": len(job_ids),
                "charged_bytes": charged,
            }
            if before_job(progress) is False:
                return {"jobs": receipts, "charged_bytes": charged, "budget": project.budget, "stopped": True}
        cap = min(max_mib * MIB - charged, project.budget["remaining_bytes"]) // MIB
        if cap < 1:
            raise ValueError("Transfer cap reached. Review the remaining project jobs.")
        result = project.db.handoff(**tasks[key], build=True, job_id=key, max_mib=cap)
        count = result.get("reserved_bytes", result.get("transferred_bytes"))
        charged += count
        receipts.append(
            {
                "job_id": key,
                "source": result["source"],
                "charged_bytes": count,
                "status": result["regional"]["status"],
                "records": result["regional"]["records"],
            }
        )
    return {"jobs": receipts, "charged_bytes": charged, "budget": project.budget}
