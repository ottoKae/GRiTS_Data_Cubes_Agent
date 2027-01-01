"""Publish validated point jobs without changing any user-managed registration."""

import hashlib
import json
import os
import re
import subprocess
import time
from collections import defaultdict
from pathlib import Path

from . import manager
from .acquisition import PRODUCTS
from .catalogues import _instant
from .point_assets import HOSTS


def _local(path):
    if path.resolve() != path:
        raise ValueError("External cube or registration path")
    return path


def _digest(root):
    h = hashlib.sha256()

    def visit(path):
        # Keep the same order for mixed-case band names on Windows and POSIX.
        for child in sorted(path.iterdir(), key=lambda p: (p.name.casefold(), p.name)):
            _local(child)
            if child.is_dir():
                visit(child)
            elif child.is_file():
                h.update(child.relative_to(root).as_posix().encode() + b"\0")
                with child.open("rb") as stream:
                    h.update(hashlib.file_digest(stream, "sha256").digest())
            else:
                raise ValueError("Invalid cube member")

    visit(_local(root))
    return h.hexdigest()


def _records(folder, entry):
    cube = folder / "requests" / entry["job_id"] / "cube.zarr"
    if _digest(cube) != entry["cube_sha256"]:
        raise ValueError("Registered point cube has changed")
    meta = json.loads(_local(cube / "zarr.json").read_bytes())
    attrs = meta["attributes"]
    if (
        meta["zarr_format"] != 3
        or attrs["schema"] != "grits.point.v1"
        or any(
            attrs.get(k) != entry.get(k)
            for k in (
                "job_id",
                "point",
                "source",
                "revision",
                "start",
                "end_exclusive",
                "tile",
                "track",
                "product",
                "support",
            )
        )
        or set(attrs["series"]) != set(entry["variables"])
    ):
        raise ValueError("Inconsistent point cube metadata")
    # One requested coordinate can fall in different native cells on different dates.
    monthly = entry["source"] in ("s1", "hls")
    cells = defaultdict(list)
    for scene in attrs["scenes"]:
        label = _instant(scene["utc"]).date().isoformat()[:7] if monthly else scene["id"]
        grid = next(g for k, g in scene["grids"].items() if k != "scl")
        if grid not in cells[label]:
            cells[label].append(grid)
    for series in attrs["series"].values():
        for record in series:
            label = record["date"][:7] if monthly else record["id"]
            if label not in cells:
                raise ValueError("Missing native cell for a point label")
            record["cells"] = cells[label]
    return attrs["series"]


def registrations(folder):
    directory = _local(folder / "points")
    if directory.exists():
        for path in sorted(directory.iterdir()):
            if path.suffix != ".json":
                continue
            if not re.fullmatch("[a-f0-9]{24}", path.stem):
                raise ValueError("Invalid point registration")
            entry = json.loads(_local(path).read_bytes())
            if (
                entry["job_id"] != path.stem
                or entry["source"] not in HOSTS
                or entry["status"] != "registered"
                or not entry["variables"]
                or not all(k in PRODUCTS and k.split(".")[0] == entry["source"] for k in entry["variables"])
            ):
                raise ValueError("Invalid point cube receipt")
            receipt = _local(folder / "requests" / entry["job_id"] / "receipt.json")
            if not receipt.is_file() or json.loads(receipt.read_bytes()) != entry:
                raise ValueError("Missing or inconsistent point receipt")
            yield entry


def join(folder, groups, table, aoi, start, end, variables, tile, track):
    """Point cells are read only at their exact request coordinates. Never widen a point."""
    if aoi["window_m"]:
        return
    entries = [
        e
        for e in registrations(folder)
        if e["point"] == aoi
        and (not tile or not e.get("tile") or tile == e["tile"])
        and (not track or not e.get("track") or track == e["track"])
    ]
    cache = {}
    for key in variables:
        matches = [e for e in entries if key in e["variables"]]
        if not matches:
            continue
        group = groups.get(key, {})
        if key in table or group.get("synthetic"):
            raise ValueError(
                "Keep point cubes and overlapping table or synthetic series in separate workspaces"
            )
        if group.get("status") in ("unavailable", "needs_selection", "needs_companion"):
            continue
        for field in ("tile", "track"):
            choices = sorted({e[field] for e in [*matches, group] if e.get(field)})
            if len(choices) > 1:
                groups[key] = {"status": "needs_selection", "field": field, "choices": choices}
                break
        else:
            if "records" not in group:
                group = groups[key] = {
                    "unit": PRODUCTS[key][2],
                    "records": [],
                    "origin": "point_cube",
                    "support": matches[0]["support"],
                }
                for field in ("tile", "track"):
                    if matches[0].get(field):
                        group[field] = matches[0][field]
            else:
                group["origin"] = "native_and_point"
                group["point_support"] = matches[0]["support"]
                if "grid" in group:
                    group["native_grid"] = group.pop("grid")
                for record in group["records"]:
                    record["origin"] = "native"
            if group["unit"] != PRODUCTS[key][2]:
                raise ValueError("Incompatible point cube units")
            group["point_cubes"] = len(matches)
            seen = {(r["date"], r.get("id")) for r in group["records"]}
            for entry in matches:
                if entry["start"] >= end or entry["end_exclusive"] <= start:
                    continue
                jid = entry["job_id"]
                if jid not in cache:
                    cache[jid] = _records(folder, entry)
                for row in cache[jid][key]:
                    if start <= row["date"] < end:
                        identity = row["date"], row.get("id")
                        if identity in seen:
                            raise ValueError(
                                "Overlapping point and native observations. Use separate workspaces."
                            )
                        seen.add(identity)
                        group["records"].append(row)


def _run(python, target, review, rows):
    # Expose only this package. Native libraries must resolve inside the selected provider.
    command = [
        python,
        "-I",
        "-B",
        "-c",
        (
            "import sys;sys.path.insert(0,sys.argv[1]);import grits_agent;sys.path.pop(0);"
            "from grits_agent.pixels import main;main()"
        ),
        str(Path(__file__).resolve().parents[1]),
    ]
    return subprocess.run(
        command,
        cwd=target,
        input=json.dumps([review, rows], allow_nan=False).encode(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    ).returncode


def _overlap(folder, job, series):
    # A later catalogue may fill a missing month inside an earlier request.
    for old in registrations(folder):
        common = set(old["variables"]) & set(job["variables"])
        if (
            common
            and all(old.get(k) == job.get(k) for k in ("point", "tile", "track"))
            and old["start"] < job["end_exclusive"]
            and job["start"] < old["end_exclusive"]
        ):
            previous = _records(folder, old)
            for key in common:
                seen = {(row["date"], row.get("id")) for row in previous[key]}
                if any((r["date"], r.get("id")) in seen for r in series[key]):
                    raise ValueError("Overlapping point job. Refresh the local plan.")


def transfer(folder, job, rows, max_mib, *, region=None):
    """Run only our installed worker in the pinned producer's Python, never a saved command."""
    kind = "Point" if region is None else "Region"
    if type(max_mib) is not int or max_mib < 1:
        raise ValueError(f"{kind} cubes require a positive --max-mib")
    python = manager.interpreter(job["source"])
    target = _local(folder / "requests" / job["job_id"])
    index = _local(folder / ("points" if region is None else "areas"))
    index.mkdir(mode=0o700, exist_ok=True)
    if target.exists():
        raise ValueError("Already used job directory. Inspect the private receipt before retrying.")
    from . import budget

    limit = max_mib * 2**20
    debit = budget.reserve(folder, job["job_id"], max_mib)
    target.mkdir(parents=True, mode=0o700, exist_ok=False)
    review = dict(job, max_mib=max_mib)
    (target / "review.json").write_text(json.dumps(review, indent=2), encoding="utf-8")
    payload = review if region is None else dict(review, geometry=region)
    code = _run(python, target, payload, rows)
    state = _local(target / "transfer.json")
    transfer = json.loads(state.read_bytes()) if state.is_file() else {"stage": "worker"}
    if code or not transfer.get("complete") or not 0 < transfer["bytes"] <= limit:
        # Retain failed evidence. A new explicit confirmation may then use a different limit.
        failed = _local(target.with_name(f"{target.name}-failed-{time.time_ns()}"))
        _local(target).rename(failed)
        raise RuntimeError(f"{kind} cube not registered ({transfer['stage']}). Inspect {failed}")
    result = dict(
        review,
        mode="handoff",
        status="registered",
        transferred_bytes=transfer["bytes"],
        directory=target.relative_to(folder.parent).as_posix(),
    )
    budget.settle(folder, debit, result)
    return target, result


def build(folder, job, rows, max_mib):
    target, entry = transfer(folder, job, rows, max_mib)
    index = _local(folder / "points")
    entry["cube_sha256"] = _digest(target / "cube.zarr")
    series = _records(folder, entry)
    if any(not values for values in series.values()):
        raise ValueError("No complete point labels")
    # The receipt becomes visible in one filesystem operation after validation.
    lock = folder / ".register-point"
    with lock.open("x"):
        pass
    try:
        _overlap(folder, job, series)
        receipt = target / "receipt.json"
        receipt.write_text(json.dumps(entry, indent=2), encoding="utf-8")
        os.link(receipt, index / (job["job_id"] + ".json"))
    finally:
        lock.unlink()
    return entry
