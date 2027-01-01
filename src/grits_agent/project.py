"""An explicit, local project for repeated regional builds. No model or service required."""

import json
import os
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import areas, budget, project_chunks
from .client import GRiTS, _day
from .point_cube import _local

DEFAULTS = {
    "s1": ["s1.vv", "s1.vh"],
    "s2": ["s2.ndvi"],
    "hls": ["hls.ndvi"],
    "landsat": ["landsat.ndvi"],
    "ntl": ["ntl.a2"],
    "s3": ["s3.lst"],
    "era5": ["era5.t2m"],
}
SCHEMA = "grits.project.v1"


def _write(path, data, *, new=False):
    """Complete a file privately before replacing a generated checkpoint."""
    _local(path)
    tmp = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(data)
        if new:
            os.link(tmp, path)
        else:
            os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def _yaml(config):
    import yaml

    return yaml.safe_dump(config, allow_unicode=True, sort_keys=False)


def _read(path):
    import yaml

    if not _local(path).is_file() or path.stat().st_size > 65536:
        raise ValueError("Expected a local project.yaml up to 64 KiB. Use grits project init first.")
    try:
        with path.open(encoding="utf-8-sig") as f:
            doc = yaml.compose(f, Loader=yaml.SafeLoader)
        if (
            not isinstance(doc, yaml.MappingNode)
            or any(not isinstance(k, yaml.ScalarNode) for k, _ in doc.value)
            or len({k.value for k, _ in doc.value}) != len(doc.value)
        ):
            raise ValueError("Use a single project mapping with distinct keys")
        cfg = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except (yaml.YAMLError, RecursionError) as exc:
        raise ValueError("Invalid project.yaml") from exc
    if not isinstance(cfg, dict) or cfg.get("schema") != SCHEMA:
        raise ValueError("Expected a GRiTS project configuration")
    _validate(cfg)
    return cfg


def _validate(cfg):
    from .acquisition import PRODUCTS
    from .online import validate

    required = {"schema", "name", "region", "region_id", "variables", "start", "end", "budget_mib"}
    if not required <= cfg.keys() <= required | {"tile", "track", "synthetic"}:
        raise ValueError("Check project.yaml keys, dates, variables and budget_mib")
    if type(cfg.get("synthetic", False)) is not bool or (cfg.get("synthetic") and cfg["budget_mib"] != 0):
        raise ValueError("Keep synthetic demos offline with a zero budget")
    name = cfg["name"]
    if not isinstance(name, str) or not name.strip() or len(name) > 128 or not name.isprintable():
        raise ValueError("Choose a short project name")
    for key in ("start", "end"):
        if type(cfg[key]) is date:
            cfg[key] = cfg[key].isoformat()
        if not isinstance(cfg[key], str):
            raise TypeError("Use YYYY-MM-DD dates")
        _day(cfg[key])
    if cfg["start"] >= cfg["end"]:
        raise ValueError("Start must precede the exclusive project end")
    if type(cfg["budget_mib"]) is not int or not 0 <= cfg["budget_mib"] < 2**42:
        raise ValueError("budget_mib must be a nonnegative integer")
    keys = cfg["variables"]
    if (
        not isinstance(keys, list)
        or not keys
        or any(not isinstance(k, str) or k not in PRODUCTS or k.split(".")[0] not in DEFAULTS for k in keys)
        or len(set(keys)) != len(keys)
    ):
        raise ValueError("Choose distinct regional variables from S1, S2, HLS, Landsat, NTL, S3 or ERA5")
    if any(k in cfg and not isinstance(cfg[k], str) for k in ("tile", "track")):
        raise ValueError("Use strings for tile and track")
    validate({"type": "region"}, keys, cfg.get("tile"), cfg.get("track"), None, None)


def _settings(geometry, start, end, variables, *, name, alias=None, budget_mib=0, tile=None, track=None):
    """Use the same normalized identity for a preview and its eventual project."""
    info = areas.describe(geometry)
    alias = alias if alias is not None else "area-" + info["region_id"][:12]
    config = {
        "schema": SCHEMA,
        "name": name,
        "region": alias,
        "region_id": info["region_id"],
        "start": start,
        "end": end,
        "variables": variables,
        "budget_mib": budget_mib,
    }
    if tile is not None:
        config["tile"] = tile
    if track is not None:
        config["track"] = track
    if isinstance(variables, tuple):
        config["variables"] = list(variables)
    _validate(config)
    return config


class Project:
    """Open a saved project. Use create() once on a new or initialized workspace."""

    def __init__(self, folder):
        self.db = GRiTS(folder)
        self.index = self.db._index()
        self.path = self.db.workspace / "project.yaml"
        self.config = _read(self.path)
        self.area = self.db.region(self.config["region"])
        if areas.describe(self.area)["region_id"] != self.config["region_id"]:
            raise ValueError("The saved project boundary changed. Choose a separate project.")

    @classmethod
    def create(
        cls,
        folder,
        area,
        start,
        end,
        variables=None,
        *,
        sources=None,
        name=None,
        budget_mib=0,
        tile=None,
        track=None,
    ):
        """Create from a GeoJSON dictionary or an existing region name. Never copy source archives."""
        db = GRiTS(folder)
        path = db.workspace / "project.yaml"
        index = db._index()
        if _local(path).exists() or (index / "transfers.sqlite").exists():
            raise ValueError("A project already exists. Use grits project status or another folder.")
        if sources is not None:
            if (
                variables is not None
                or not isinstance(sources, (list, tuple))
                or any(s not in DEFAULTS for s in sources)
            ):
                raise ValueError("Choose supported --sources or --variables")
            variables = [key for source in sources for key in DEFAULTS[source]]
        geometry = db.region(area) if isinstance(area, str) else db.geojson(area)
        config = _settings(
            geometry,
            start,
            end,
            variables,
            name=name if name is not None else db.workspace.name,
            alias=area if isinstance(area, str) else None,
            budget_mib=budget_mib,
            tile=tile,
            track=track,
        )
        alias = config["region"]
        text = _yaml(config)
        db.init()
        if not isinstance(area, str):
            if any(a["name"] == alias for a in db.regions()):
                if geometry != db.region(alias):
                    raise ValueError("Existing project boundary differs")
            else:
                db.add_region(alias, geometry)
        budget.initialize(index)
        _write(path, text, new=True)
        return cls(folder)

    @classmethod
    def demo(cls, folder):
        """Create a deterministic synthetic project entirely offline."""
        from .project_demo import create

        return create(cls, folder)

    @property
    def budget(self):
        return budget.summary(self.index, self.config["budget_mib"])

    def _current(self):
        if self.config != _read(self.path) or self.area != self.db.region(self.config["region"]):
            raise ValueError("Project changed. Reopen it and review the current plan.")

    def plan(self, *, online=False):
        """Review local gaps. Only explicit online previews contact a metadata service."""
        from .project_plan import preview

        self._current()
        if online and self.config.get("synthetic"):
            raise ValueError("Demo projects are offline only")
        return preview(self, online)

    def download(self, job_ids, *, max_mib, before_job=None):
        """Apply one cap, calling before_job(progress) before each job. Return False there to stop."""
        from .project_plan import download

        self._current()
        return download(self, job_ids, max_mib, before_job=before_job)

    def _build_task(self, task, refresh):
        from . import area_store, regional
        from .point_cube import _digest

        mark = _local(self.index / "progress" / (area_store._hash(task) + ".json"))
        info = areas.describe(task["aoi"])
        brief = dict(region_id=info["region_id"], **{k: v for k, v in task.items() if k != "aoi"})
        if not refresh and mark.is_file():
            proof = json.loads(mark.read_bytes())
            current = {
                e["job_id"]: (p, e) for p, e in area_store.registrations(self.index, info["region_id"])
            }
            if proof and all(i in current for i in proof):
                for i, sig in proof.items():
                    p, e = current[i]
                    if e["registration_sha256"] != sig or _digest(p / "cube.zarr") != e["cube_sha256"]:
                        raise ValueError("Regional checkpoint changed")
                yield dict(brief, status="reused", batches=list(proof))
                return
        result = regional.query(
            self.db,
            task["aoi"],
            task["start"],
            task["end"],
            task["variables"],
            task["tile"],
            task["track"],
            build=True,
            incremental=True,
        )
        choices = project_chunks.choices(task, result["series"])
        if choices:
            for choice in choices:
                yield from self._build_task(choice, refresh)
            return
        if result["status"] in ("registered", "unchanged"):
            proof = {
                e["job_id"]: e["registration_sha256"]
                for _, e in area_store.registrations(self.index, info["region_id"])
                if e["start"] < task["end"]
                and e["end_exclusive"] > task["start"]
                and set(e["variables"]) & set(task["variables"])
            }
            mark.parent.mkdir(exist_ok=True)
            _write(mark, json.dumps(proof))
        yield dict(
            brief,
            **{k: v for k, v in result.items() if k in ("status", "records", "job_id", "reused", "series")},
        )

    def build(self):
        """Build offline and resume only at verified checkpoints."""
        self._current()
        if self.config.get("synthetic"):
            raise ValueError("The demo is already built. Create a new project for your archives.")
        return self._build(False)

    def _build(self, refresh):
        tasks = [
            result
            for task in project_chunks.chunks(self.config, self.area)
            for result in self._build_task(task, refresh)
        ]
        return {
            "name": self.config["name"],
            "tasks": tasks,
            "new_records": sum(t.get("records", 0) for t in tasks),
            "download_started": False,
        }

    def update(self, *, end=None):
        """Refresh existing inputs, appending only new native records. Optionally extend the UTC range."""
        self._current()
        if self.config.get("synthetic"):
            raise ValueError("Demo projects cannot be updated with real data")
        if end is not None:
            new = dict(self.config, end=end)
            _validate(new)
            if new["end"] < self.config["end"]:
                raise ValueError("Project update cannot shorten the time range")
            _write(self.path, _yaml(new))
            self.config = new
        return self._build(True)

    def series(self, variable=None, *, csv_path=None):
        """Return native registered observations or write a new CSV. Keep QC failures as nulls."""
        from .explorer import series

        return series(self, variable, csv_path)

    def status(self):
        """List registered project coverage and budget without opening source archives."""
        from .explorer import snapshot

        return snapshot(self, details=False)

    def report(self, output=None, *, language="en"):
        """Write a self-contained interactive Explorer snapshot to a new HTML file."""
        from .explorer import report

        return report(self, output, language)
