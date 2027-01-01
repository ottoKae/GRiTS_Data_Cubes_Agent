"""Local GRiTS workspace and queries shared by Python, the CLI and MCP."""

import csv
import json
import math
import re
from datetime import date
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from . import areas, series
from .discovery import discover
from .manager import plan, updates

KINDS = ("case", "table", "s1", "s2", "scl", "hls", "s5p", "landsat", "ntl", "s3", "era5")
BATCHES = {"ntl", "s3", "era5"}
FIXED = {
    "s1": {"s1.vv", "s1.vh"},
    "s2": {"s2.ndvi"},
    "hls": {"hls.ndvi"},
    "s5p": {"s5p.no2"},
    "s3": {"s3.lst"},
}


def _local(path):
    if str(path).startswith(("//", "\\\\")):
        raise ValueError("Choose a local path")
    return Path(path).expanduser().resolve()


def _check(kind, path):
    """Return supported query keys for this particular registration."""
    if isinstance(path, tuple):
        return set().union(*(_check(kind, item) for item in path))
    if kind == "s5p" and path.is_file() and path.suffix == ".parquet":
        return FIXED[kind]
    if kind not in KINDS or not path.is_dir():
        raise ValueError("Unknown catalog kind or missing local directory")
    if kind == "landsat":
        from .landsat import stores

        return set().union(*(keys for _, _, keys in stores(path)))
    if kind == "case":
        choices = list(series.FILES.values())
    elif kind == "hls":
        choices = ["zarr.json", ".zgroup"]
    else:
        choices = ["series.csv" if kind == "table" else "catalog.parquet"]
    if not any((path / f).is_file() and (path / f).resolve() == path / f for f in choices):
        raise ValueError(f"Missing {kind} input. Expected one of {', '.join(choices)}")
    if kind == "s3":
        store = path / "cube.zarr"
        if not store.is_dir() or store.resolve() != store:
            raise ValueError("Expected the S3 batch containing cube.zarr")
    if kind in ("ntl", "era5"):
        from .geographic import catalog_keys

        try:
            return catalog_keys(kind, path)
        except ImportError:
            from .batches import worker

            return set(worker(kind, "keys", [str(path)]))
    return FIXED.get(kind, set())


def _s2_issue(roots):
    """Check only the versions bound by the SCL contract. The reader still verifies all artifacts."""
    if "s2" not in roots:
        return None
    if "scl" not in roots:
        return {"status": "needs_companion", "required": "scl"}
    marker = roots["scl"] / "companion.json"
    mismatch = {}
    try:
        if marker.resolve() != marker:
            raise ValueError("External SCL marker")
        metadata = json.loads(marker.read_bytes())
        if metadata["state"] != "published" or metadata["contract_version"] != 1:
            raise ValueError("Check SCL publication")
        for name in ("zarr", "xarray", "numcodecs"):
            required = metadata["environment"][name]
            try:
                installed = version(name)
            except PackageNotFoundError:
                installed = None
            if installed != required:
                # Only disclose package versions, never arbitrary marker strings or paths.
                numeric = r"[0-9]{1,6}(?:\.[0-9]{1,6}){1,3}(?:(?:a|b|rc|\.dev|\.post)[0-9]{1,6})?"
                mismatch[name] = {
                    "required": required if re.fullmatch(numeric, required) else None,
                    "installed": installed if installed and re.fullmatch(numeric, installed) else None,
                }
    except (ValueError, OSError, TypeError, KeyError):
        return {"status": "unavailable", "reason": "check_companion"}
    if mismatch:
        return {"status": "unavailable", "reason": "reader_version_mismatch", "dependencies": mismatch}
    return None


def _day(text):
    parsed = date.fromisoformat(text)
    if parsed.isoformat() != text:
        raise ValueError("Use YYYY-MM-DD")
    return text


def _table(root, aoi, start, end, variables):
    """Read pre-reduced samples at their declared centre and physical footprint."""
    path = root / "series.csv"
    if path.resolve() != path or path.stat().st_size > 32 * 1024**2:
        raise ValueError("Expected a compact local series.csv")
    found = {}
    seen = set()
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            key = row["variable"]
            if key not in variables:
                continue
            if GRiTS.point(float(row["lon"]), float(row["lat"]), int(row["window_m"])) != aoi:
                continue
            group = found.setdefault(key, {"unit": row["unit"], "support": row["support"], "records": []})
            if (
                not group["unit"]
                or not group["support"]
                or (group["unit"], group["support"]) != (row["unit"], row["support"])
            ):
                raise ValueError("Inconsistent measurement units or support")
            stamp = _day(row["date"])
            if not start <= stamp < end:
                continue
            identity = (key, stamp, row["id"])
            if not row["id"] or identity in seen:
                raise ValueError("Missing or duplicate local record ID")
            seen.add(identity)
            count, total = int(row["valid"]), int(row["total"])
            value = float(row["value"]) if row["value"] else None
            if (
                not 0 <= count <= total
                or total <= 0
                or (value is not None and (count == 0 or not math.isfinite(value)))
            ):
                raise ValueError("Inconsistent observation or coverage")
            group["records"].append(
                {"date": stamp, "id": row["id"], "valid": count, "total": total, "value": value}
            )
    return found


class GRiTS:
    """Open a workspace explicitly. With no workspace, only public and synthetic data are available."""

    def __init__(self, workspace=None):
        self.workspace = _local(workspace) if workspace is not None else None

    tools = staticmethod(series.tools)
    shenzhen = staticmethod(series.shenzhen)
    plan = staticmethod(plan)
    updates = staticmethod(updates)
    discover = staticmethod(discover)
    bbox = staticmethod(areas.bbox)
    geojson = staticmethod(areas.geojson)

    def add_region(self, name, geometry):
        """Save a local WGS84 boundary, omitting all feature properties."""
        return areas.save(self._index(), name, geometry)

    def region(self, name):
        return areas.load(self._index(), name)

    def regions(self):
        return areas.names(self._index())

    def build_region(self, aoi, start, end, variables=None, *, tile=None, track=None):
        """Create and register a verified spatial subset of existing native archives offline."""
        from .regional import query

        return query(self, aoi, start, end, variables, tile, track, build=True)

    @staticmethod
    def point(lon, lat, window_m=0):
        if (
            not all(type(v) in (int, float) for v in (lon, lat))
            or not (-180 <= lon <= 180 and -90 <= lat <= 90)
            or type(window_m) is not int
            or not 0 <= window_m <= 100_000
        ):
            raise ValueError("Expected WGS84 longitude, latitude and a nonnegative integer width in metres")
        return {"lon": lon, "lat": lat, "window_m": window_m}

    def _index(self):
        if self.workspace is None:
            raise ValueError("Choose a workspace explicitly")
        folder = self.workspace / ".grits"
        if folder.resolve() != folder:
            raise ValueError("The index must be inside the workspace")
        return folder

    def init(self):
        self._index().mkdir(parents=True, exist_ok=True)
        return {"initialized": True}

    def add(self, kind, root, *, old_roots=None, also=()):
        path = _local(root)
        _check(kind, path)
        folder = self._index()
        if not folder.is_dir():
            raise ValueError("Initialize this workspace first")
        info = {"root": str(path)}
        if also:
            if kind not in BATCHES or not isinstance(also, (list, tuple)):
                raise ValueError("Only ntl, s3 and era5 accept a list of additional batches")
            extra = [_local(p) for p in also]
            if len({path, *extra}) != len(extra) + 1:
                raise ValueError("Choose distinct batch roots")
            for other in extra:
                _check(kind, other)
            info["also"] = list(map(str, extra))
        if old_roots is not None:
            if kind != "scl" or "s2" not in self._roots():
                raise ValueError("Register s2 first, then specify former roots with scl")
            binding = json.loads((path / "companion.json").read_text(encoding="utf-8"))["binding"]
            if list(old_roots) != [binding["spectral_root"], binding["quality_root"]]:
                raise ValueError("Former roots must exactly match the published S2/SCL binding")
            info["old_roots"] = list(old_roots)
        target = folder / (kind + ".json")
        if target.exists() or target.is_symlink():
            raise ValueError("This kind already has a registration. Select another workspace.")
        with target.open("x", encoding="utf-8") as f:
            json.dump(info, f, ensure_ascii=False)
        return {"registered": kind}

    def _roots(self):
        if self.workspace is None:
            return {}
        folder = self._index()
        if not folder.is_dir():
            raise ValueError("Missing workspace index")
        roots = {}
        for kind in KINDS:
            entry = folder / (kind + ".json")
            if entry.resolve() != entry:
                raise ValueError("External index entry")
            if entry.is_file():
                info = json.loads(entry.read_text(encoding="utf-8"))
                paths = tuple(Path(p) for p in [info["root"], *info.get("also", [])])
                if any(not p.is_absolute() or _local(p) != p for p in paths):
                    raise ValueError("Expected an absolute local registration")
                if len(set(paths)) != len(paths) or (len(paths) > 1 and kind not in BATCHES):
                    raise ValueError("Invalid batch registration")
                roots[kind] = paths if kind in BATCHES else paths[0]
        from .batches import registrations

        for entry, batch in registrations(folder):
            kind = entry["source"]
            paths = roots.get(kind, ())
            if batch in paths:
                raise ValueError("The same batch is registered twice")
            roots[kind] = (*paths, batch)
        return roots

    def _inventory(self):
        from .point_cube import registrations

        result = {}
        if self.workspace is not None:
            keys = {key for entry in registrations(self._index()) for key in entry["variables"]}
            if keys:
                result["point_cube"] = keys
        for kind, folder in self._roots().items():
            try:
                result[kind] = _check(kind, folder)
            except (ValueError, OSError, ImportError, KeyError):
                result[kind] = None
        return result

    def catalog(self):
        return self._status(self._inventory())

    @staticmethod
    def _status(state):
        return {k: "registered" if keys is not None else "unavailable" for k, keys in state.items()}

    def inventory(self):
        """Separate the local registrations from variables the client can plan."""
        from .acquisition import PRODUCTS

        state = self._inventory()
        issue = _s2_issue(self._roots())
        result = {
            "inputs": self._status(state),
            "reader_issues": {"s2.ndvi": issue} if issue else {},
            "variables": self._variables(state),
            "plannable": sorted(PRODUCTS),
        }
        if self.workspace is not None:
            folder = self._index()
            if (folder / "boundaries").exists():
                result["regions"] = self.regions()
            if (folder / "areas").exists():
                from .area_store import registrations

                result["regional_batches"] = [
                    {
                        key: e[key]
                        for key in (
                            "job_id",
                            "region_id",
                            "origin",
                            "variables",
                            "start",
                            "end_exclusive",
                            "records",
                        )
                    }
                    for _, e in registrations(folder)
                ]
        return result

    def available_variables(self):
        """List only variable names. A registration does not promise coverage."""
        return self._variables(self._inventory())

    def _variables(self, state):
        result = set().union(*(keys for keys in state.values() if keys))
        if state.get("scl") is None and "s2.ndvi" not in state.get("point_cube", ()):
            result.discard("s2.ndvi")
        if state.get("table") is not None:
            path = self._roots()["table"] / "series.csv"
            if path.stat().st_size > 32 * 1024**2:
                raise ValueError("Expected a compact local series.csv")
            valid = {p["id"] for p in self.tools()}
            with path.open(encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    key = row["variable"]
                    if re.fullmatch(r"[a-z0-9-]+\.[a-zA-Z0-9_-]{1,64}", key) and key.split(".")[0] in valid:
                        result.add(key)
        return sorted(result)

    def case(self, *, mode="synthetic", month=None, source=None, details=False, overlap=None):
        if mode == "synthetic":
            inputs = series.synthetic()
        elif mode == "local":
            root = self._roots().get("case")
            if root is None:
                raise ValueError("No case exports registered")
            inputs = series.local_inputs(root)
        else:
            raise ValueError("Choose synthetic or local")
        if overlap is not None:
            if month or source or details:
                raise ValueError("Use overlap separately")
            return series.overlap(inputs, overlap, mode=mode)
        if source and source not in series.SERIES:
            raise ValueError("Select a time series or omit source for all coverage checks")
        return series.report(inputs, mode=mode, month=month, source=source, details=details)

    def timeseries(self, aoi, start, end, variables=None, *, tile=None, track=None):
        """Keep each measurement separate and select UTC labels in [start, end)."""
        return self._read(aoi, start, end, variables, tile, track, planning=False)

    def acquisition_plan(self, aoi, start, end, variables=None, *, tile=None, track=None):
        """Propose catalogue checks from local evidence. No remote calls or downloads."""
        if self.workspace is None:
            raise ValueError("Choose a workspace explicitly before planning")
        return self._read(aoi, start, end, variables, tile, track, planning=True)

    def online_plan(
        self, aoi, start, end, variables, *, tile=None, track=None, point_cube=False, build=False
    ):
        """Read local coverage, then query public metadata for empty time bins only."""
        return self._online(aoi, start, end, variables, tile, track, None, None, point_cube, build)

    def handoff(
        self,
        aoi,
        start,
        end,
        variables,
        *,
        job_id,
        max_mib=None,
        tile=None,
        track=None,
        point_cube=False,
        build=False,
    ):
        """Rebuild one reviewed job and delegate only the matching action to its pinned tool."""
        if not job_id:
            raise ValueError("Use the job_id from a reviewed online plan")
        return self._online(aoi, start, end, variables, tile, track, job_id, max_mib, point_cube, build)

    def build(self, job_id):
        """Verify and register an existing native download in this workspace, without network access."""
        from .batches import register

        return register(self._index(), job_id)

    def _online(self, aoi, start, end, variables, tile, track, job_id, max_mib, point_cube, build):
        from .online import lookup, validate

        folder = self._index()
        region = None
        if "type" in aoi:
            if point_cube or (job_id and not build):
                raise ValueError("Review and confirm a region with --build, without --point-cube")
            aoi = region = self.geojson(aoi)
        else:
            aoi = self.point(**aoi)
            aoi.update(lon=float(aoi["lon"]), lat=float(aoi["lat"]))
        validate(aoi, variables, tile, track, job_id, max_mib)
        if build and job_id and max_mib is None:
            raise ValueError("Build confirmation requires --max-mib")
        if point_cube and job_id and max_mib is None:
            raise ValueError("Point cube confirmation requires --max-mib")
        result = self._read(aoi, start, end, variables, tile, track, planning=True, online=True)
        return lookup(result, folder, job_id, max_mib, point_cube=point_cube, build=build, region=region)

    def _read(self, aoi, start, end, variables, tile, track, *, planning, online=False):
        if "type" in aoi:
            from .regional import query

            return query(self, aoi, start, end, variables, tile, track, planning=planning, online=online)
        aoi = self.point(**aoi)
        if _day(start) >= _day(end):
            raise ValueError("Start must precede the exclusive end")
        if variables is None:
            variables = self.available_variables()
            if planning and not variables:
                raise ValueError(
                    "No local variables available. Choose --variables from catalog list (plannable)."
                )
        ids = {p["id"] for p in self.tools()}
        if (
            not isinstance(variables, (tuple, list))
            or not 1 <= len(variables) <= 32
            or len(set(variables)) != len(variables)
            or any(
                not re.fullmatch(r"[a-z0-9-]+\.[a-zA-Z0-9_-]{1,64}", v) or v.split(".")[0] not in ids
                for v in variables
            )
        ):
            raise ValueError("Choose distinct source.variable names from registered products")
        roots = self._roots()
        groups = {}
        if "table" in roots:
            groups = _table(roots["table"], aoi, start, end, variables)
        table = set(groups)
        for kind in sorted({v.split(".")[0] for v in variables} & roots.keys()):
            keys = {v for v in variables if v.startswith(kind + ".")}
            try:
                requested = _check(kind, roots[kind]) & keys
                if not requested:
                    continue
                if requested & table:
                    raise ValueError("Both table and native archive match. Use separate workspaces.")
                if planning and kind == "s2" and (issue := _s2_issue(roots)):
                    groups["s2.ndvi"] = issue
                    continue
                groups.update(self._native(roots, aoi, start, end, requested, tile, track))
            except (ImportError, OSError, KeyError, ValueError, RuntimeError) as exc:
                if not planning or keys & table:
                    raise
                # Broken inputs or missing readers are never evidence for a download.
                reason = "check_reader" if isinstance(exc, ImportError) else "check_input"
                for key in keys:
                    groups[key] = {"status": "unavailable", "reason": reason}
        from .point_cube import join

        if self.workspace is not None:
            join(self._index(), groups, table, aoi, start, end, variables, tile, track)
        for key in variables:
            group = groups.get(key)
            if group is None:
                groups[key] = {"status": "missing_input"}
                continue
            if "records" not in group:
                continue
            records = group["records"]
            records.sort(key=lambda r: r["date"])
            accepted = sum(r["value"] is not None for r in records)
            state = (
                "no_record"
                if not records
                else "rejected"
                if not accepted
                else ("pass" if accepted == len(records) and not group.get("missing_hours") else "partial")
            )
            group.update(
                status=state, returned=len(records), accepted=accepted, rejected=len(records) - accepted
            )
        result = {
            "mode": "local",
            "aoi": aoi,
            "start": start,
            "end_exclusive": end,
            "series": {key: groups[key] for key in variables},
        }
        if planning:
            from .acquisition import build

            return build(result, roots, table, tile, track, online=online)
        return result

    def _native(self, roots, aoi, start, end, requested, tile, track):
        from .native import query

        return query(
            roots,
            aoi,
            start,
            end,
            requested,
            tile=tile,
            track=track,
            root_map=self._root_map(roots, requested),
        )

    def _root_map(self, roots, requested):
        root_map = {}
        if "s2.ndvi" in requested and "scl" in roots:
            _check("scl", roots["scl"])
            entry = json.loads((self._index() / "scl.json").read_text(encoding="utf-8"))
            if "old_roots" in entry:
                root_map = {
                    _local(old): roots[k] for old, k in zip(entry["old_roots"], ("s2", "scl"), strict=True)
                }
        return root_map

    def coverage(self, aoi, start, end, variables=None, **kwargs):
        result = self.timeseries(aoi, start, end, variables, **kwargs)
        for item in result["series"].values():
            item.pop("records", None)
        return result

    def compare(self, aoi, start, end, variables=None, **kwargs):
        """Compare UTC months of accepted labels without combining values or changing grids."""
        result = self.timeseries(aoi, start, end, variables, **kwargs)
        if len(result["series"]) < 2:
            raise ValueError("Choose at least two series")
        groups = result["series"]
        missing = [name for name, item in groups.items() if item["status"] == "missing_input"]
        passed = []
        for item in groups.values():
            if "records" in item:
                months = {r["date"][:7] for r in item.pop("records") if r["value"] is not None}
                item["pass_months"] = sorted(months)
                passed.append(months)
        if any(item["status"] == "needs_selection" for item in groups.values()):
            return dict(result, status="needs_selection")
        if missing:
            return dict(result, status="missing_input", missing=missing)
        if any(item["status"] == "outside_grid" for item in groups.values()):
            return dict(result, status="outside_grid")
        if any("pass_months" not in g for g in groups.values()):
            return dict(result, status="incomplete")
        return dict(
            result,
            rule="At least one accepted label per UTC month in the requested range",
            shared=sorted(set.intersection(*passed)),
            union=sorted(set.union(*passed)),
        )
