"""A session catalogue of trusted local projects, named regions and native inputs."""

import json
import secrets
import tempfile
from collections import defaultdict
from datetime import UTC, datetime
from importlib.util import find_spec
from itertools import islice
from pathlib import Path
from time import monotonic

from pyproj import Transformer

from . import archive_info, area_store, areas, explorer, manager, point_cube, project_chunks, project_plan
from .acquisition import PRODUCTS
from .area_store import _hash
from .budget import MIB
from .client import GRiTS, _check, _local
from .project import DEFAULTS, Project, _settings, _write

VARIABLES = {k: v for k, v in PRODUCTS.items() if k.split(".")[0] in DEFAULTS}
JOB_FIELDS = (
    "job_id",
    "source",
    "product",
    "start",
    "end_exclusive",
    "variables",
    "status",
    "next",
    "tile",
    "track",
    "orbits",
    "candidates",
    "estimated_bytes",
    "minimum_mib",
    "requires",
    "bounds",
    "source_grid",
    "subset_bounds",
    "first_date",
    "last_date",
    "distinct_dates",
    "catalogue",
)


class Problem(ValueError):
    """A short code with a localized message in the UI."""


def geometry(data):
    if isinstance(data, list) and len(data) == 4:
        return areas.bbox(*data)
    if isinstance(data, dict):
        return areas.geojson(data)
    raise Problem("geometry")


def root(path):
    folder = _local(path)
    if not folder.is_dir():
        raise Problem("folder")
    return folder


def _paths(folder):
    yield point_cube._local(folder)
    if any((folder / marker).is_file() for marker in ("catalog.parquet", "zarr.json", ".zattrs")):
        return
    for child in sorted(folder.iterdir()):
        if child.name.startswith(".") or child.is_symlink() or child.is_junction():
            continue
        if child.is_dir() and child.resolve() == child:
            yield child


class Region:
    """A named area registered before project.yaml, kept on its original partition."""

    def __init__(self, path, name, batches):
        db = GRiTS(path)
        self.index = db._index()
        self.area = db.region(name)
        self.config = {
            "name": name,
            "region": name,
            "region_id": batches[0]["region_id"],
            "start": min(b["start"] for b in batches),
            "end": max(b["end_exclusive"] for b in batches),
            "variables": sorted({v for b in batches for v in b["variables"]}),
        }

    def _current(self):
        if areas.describe(self.area)["region_id"] != self.config["region_id"]:
            raise Problem("changed")


def _item(path, kind, name="", **fields):
    return dict(id=_hash([str(path), kind, name])[:24], kind=kind, name=name or path.name, **fields)


def _describe(path, project, writable):
    c = project.config
    return _item(
        path,
        "region" if isinstance(project, Region) else "project",
        c["name"],
        directory=path.name,
        variables=c["variables"],
        start=c["start"],
        end=c["end"],
        writable=writable,
        synthetic=c.get("synthetic", False),
        bounds=areas.describe(project.area)["bounds"],
        tile=c.get("tile"),
        track=c.get("track"),
    )


def _entries(path, writable):
    if (path / "project.yaml").is_file():
        yield _describe(path, Project(path), writable)
        return
    index = GRiTS(path)._index()
    if index.is_dir():
        regions = defaultdict(list)
        for _, entry in area_store.registrations(index):
            regions[entry["region_id"]].append(entry)
        for item in areas.names(index):
            if batches := regions.get(item["region_id"]):
                yield _describe(path, Region(path, item["name"], batches), False)
        for point in point_cube.registrations(index):
            yield _item(
                path,
                "point",
                point["job_id"],
                variables=point["variables"],
                point=point["point"],
                start=point["start"],
                end=point["end_exclusive"],
                source=point["source"],
            )
    for match in GRiTS.discover(path):
        if match.get("kind") in (*DEFAULTS, "scl"):
            source = match["kind"]
            keys = sorted(_check(source, path) & VARIABLES.keys())
            yield _item(
                path, "archive", source=source, variables=keys, name=path.name + " · " + source.upper()
            )


def _point(path, item):
    folder = GRiTS(path)._index()
    for entry in point_cube.registrations(folder):
        if entry["job_id"] == item["name"]:
            return {
                "point": entry["point"],
                "observations": {
                    k: {
                        "unit": PRODUCTS[k][2],
                        "support": PRODUCTS[k][1],
                        "rows": [[r.get("utc", r["date"]), r["value"], r["valid"], r["total"]] for r in rows],
                    }
                    for k, rows in point_cube._records(folder, entry).items()
                },
            }
    raise Problem("changed")


def _limit(p):
    # A browser click is for a bounded interactive request. Larger batches use Project directly.
    w, s, e, n = areas.describe(p.area)["bounds"]
    for source, _, _, _ in project_chunks.groups(p.config):
        span = project_chunks.SPAN.get(source)
        if span and (e - w) * (n - s) > 128 * span**2:
            raise Problem("large")
    if next(islice(project_chunks.chunks(p.config, p.area), 128, None), None):
        raise Problem("large")


class Draft:
    """Preview a new project without publishing an empty cube or a persistent ledger."""

    def __init__(self, folder, params, *, online):
        if not isinstance(params, dict) or params.keys() - {
            "name",
            "area",
            "start",
            "end",
            "variables",
            "tile",
            "track",
            "budget_mib",
        }:
            raise Problem("form")
        self.db = GRiTS(folder / ("cube-" + secrets.token_hex(5)))
        self.index = self.db._index()
        self.fields = dict(params)
        self.area = geometry(self.fields.pop("area", None))
        if not isinstance(self.fields.get("variables"), list) or not isinstance(self.fields.get("name"), str):
            raise Problem("form")
        if not online:
            self.fields["budget_mib"] = 0
        try:
            self.config = _settings(self.area, **self.fields)
        except (TypeError, ValueError):
            raise Problem("form") from None
        limit = self.config["budget_mib"]
        self.budget = {
            "limit_mib": limit,
            "remaining_bytes": limit * MIB,
            "held_bytes": 0,
            "charged_bytes": 0,
            "attempts": 0,
        }
        _limit(self)

    def preview(self):
        # Job IDs bind the final workspace path. Only the two empty directories are temporary.
        point_cube._local(self.db.workspace).mkdir(mode=0o700)
        self.db.init()
        try:
            return project_plan.preview(self, True, persist=False)
        finally:
            point_cube._local(self.index).rmdir()
            point_cube._local(self.db.workspace).rmdir()

    def create(self):
        point_cube._local(self.db.workspace).mkdir(mode=0o700)
        return Project.create(self.db.workspace, self.area, **self.fields)


class Library:
    def __init__(self, directory, catalog_roots=()):
        self.folder = _local(directory)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.roots = {root(p) for p in catalog_roots}
        self.entries = {}
        self.review = None

    def catalog(self):
        entries, skipped, seen = {}, 0, set()
        for directory in [self.folder, *sorted(self.roots)]:
            try:
                paths = list(_paths(directory))
            except (OSError, ValueError):
                skipped += 1
                continue
            for path in paths:
                if path in seen:
                    continue
                seen.add(path)
                try:
                    writable = directory == self.folder and path not in self.roots
                    for item in _entries(path, writable):
                        entries[item["id"]] = (path, item)
                except (ValueError, TypeError, KeyError, OSError, ImportError, RuntimeError):
                    skipped += 1
        self.entries = entries
        return {
            "items": [v for _, v in entries.values()],
            "skipped": skipped,
            "destination": self.folder.name,
            "variables": VARIABLES,
            "defaults": DEFAULTS,
            "providers": manager.updates(list(DEFAULTS)),
            "missing_readers": [
                extra
                for extra, name in (
                    ("ntl", "nltgrits"),
                    ("s3", "s3_grits"),
                    ("native", "grits_resolver"),
                    ("landsat", "landsat_grits"),
                )
                if find_spec(name) is None
            ],
        }

    def _lookup(self, key):
        if not isinstance(key, str) or key not in self.entries:
            raise Problem("changed")
        path, item = self.entries[key]
        return point_cube._local(path), item

    def view(self, key):
        path, item = self._lookup(key)
        if item["kind"] == "archive":
            return {"grids": archive_info.summary(path, item["source"])}
        if item["kind"] == "point":
            return _point(path, item)
        if item["kind"] == "region":
            name = item["name"]
            index = GRiTS(path)._index()
            region_id = areas.describe(areas.load(index, name))["region_id"]
            batches = [b for _, b in area_store.registrations(index, region_id)]
            if not batches:
                raise Problem("changed")
            result = explorer.snapshot(Region(path, name, batches), details=True, saved_region=True)
        elif item["kind"] == "project":
            result = explorer.snapshot(Project(path), details=True)
        else:
            raise Problem("archive")
        for view in result["views"]:
            grid = view["grid"]
            transform = Transformer.from_crs(grid["crs"], "EPSG:4326", always_xy=True)
            x0, y0, x1, y1 = grid["bounds"]
            view["corners"] = [transform.transform(x, y) for x, y in ((x0, y1), (x1, y1), (x0, y0))]
        result["created_utc"] = datetime.now(UTC).isoformat(timespec="seconds")
        return result

    def boundary(self, key):
        path, item = self._lookup(key)
        if item["kind"] == "project":
            return Project(path).area
        if item["kind"] == "region":
            return GRiTS(path).region(item["name"])
        raise Problem("geometry")

    def _add(self, project):
        item = _describe(project.db.workspace, project, True)
        self.entries[item["id"]] = (project.db.workspace, item)
        return item

    def demo(self):
        return self._add(Project.demo(self._folder()))

    def _folder(self):
        return Path(tempfile.mkdtemp(prefix="cube-", dir=point_cube._local(self.folder)))

    def build(self, params, archives):
        if not isinstance(archives, list) or not archives:
            raise Problem("archive")
        inputs = defaultdict(list)
        available = set()
        for key in archives:
            path, item = self._lookup(key)
            if item["kind"] != "archive" or path in inputs[item["source"]]:
                raise Problem("archive")
            inputs[item["source"]].append(path)
            available.update(item["variables"])
        if ("s2" in inputs) != ("scl" in inputs) or any(
            len(paths) > 1 and k not in ("era5", "ntl", "s3") for k, paths in inputs.items()
        ):
            raise Problem("companion")
        draft = Draft(point_cube._local(self.folder), params, online=False)
        if not available.issuperset(draft.config["variables"]):
            raise Problem("variables")
        p = draft.create()
        for kind, (first, *also) in inputs.items():
            p.db.add(kind, first, also=also)
        item = self._add(p)
        result = p.build()
        return {"item": item, "records": result["new_records"]}

    def plan(self, *, params=None, key=None):
        self.review = None
        if key is not None:
            path, item = self._lookup(key)
            if params is not None or not item.get("writable") or item["kind"] != "project":
                raise Problem("readonly")
            p = Project(path)
            if p.config.get("synthetic"):
                raise Problem("readonly")
            _limit(p)
            result = p.plan(online=True)
        else:
            p = Draft(point_cube._local(self.folder), params, online=True)
            item = _describe(p.db.workspace, p, True)
            result = p.preview()
        ticket = secrets.token_urlsafe()
        self.review = (ticket, monotonic(), p, result)
        jobs = [{k: j[k] for k in JOB_FIELDS if k in j} for j in result["jobs"]]
        notes = {t["next"] for t in result["tasks"] if t.get("next")}
        for task in result["tasks"]:
            notes.update(v["next"] for v in task["series"].values() if v.get("next"))
        return {
            "item": item,
            "area": p.area,
            "ticket": ticket,
            "jobs": jobs,
            "notes": sorted(notes),
            "checked": result["checked_utc"],
            "budget": p.budget,
            "providers": result["providers"],
        }

    def download(self, ticket, jobs, cap, *, before_job=None):
        if (
            not self.review
            or not isinstance(ticket, str)
            or not secrets.compare_digest(ticket, self.review[0])
        ):
            raise Problem("expired")
        _, then, p, reviewed = self.review
        self.review = None
        if monotonic() - then > 1800 or (
            isinstance(p, Project) and _hash(project_plan.reviewed(p)) != _hash(reviewed)
        ):
            raise Problem("expired")
        if type(cap) is not int or not 1 <= cap <= p.budget["remaining_bytes"] // MIB:
            raise Problem("limit")
        candidates = {j["job_id"]: j for j in reviewed["jobs"] if j.get("job_id")}
        if (
            not isinstance(jobs, list)
            or not jobs
            or any(not isinstance(k, str) or k not in candidates for k in jobs)
            or len(set(jobs)) != len(jobs)
        ):
            raise Problem("selection")
        if sum(max(1, candidates[k].get("minimum_mib", 1)) for k in jobs) > cap:
            raise Problem("limit")
        if isinstance(p, Draft):
            p = p.create()
            _write(p.index / "project-preview.json", json.dumps(reviewed, allow_nan=False), new=True)
        item = self._add(p)
        try:
            return dict(item=item, **p.download(jobs, max_mib=cap, before_job=before_job))
        except (OSError, ValueError, RuntimeError, ImportError):
            # The ledger retains uncertain reservations even if a later source fails.
            return {"item": item, "stopped": True, "budget": p.budget}
