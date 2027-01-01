"""Immutable spatial subsets and a verified, per-grid regional time series."""

import hashlib
import json
import re

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import shapely
import zarr

from .acquisition import PRODUCTS
from .areas import describe
from .catalogues import _utc
from .manager import plan
from .point_cube import _digest, _local

SCHEMA = "grits.region.v1"
RULE = "Per grid and UTC label, median of valid cells when at least 80% of selected centres are valid"
ORIGINS = {"s1", "s2", "hls", "landsat", "ntl", "s3", "era5"}


def _hash(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _sha(path):
    with _local(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def registrations(folder, region_id=None):
    index = _local(folder / "areas")
    if not index.exists():
        return
    for path in sorted(index.iterdir()):
        if path.name.startswith("."):
            continue
        if not re.fullmatch("[a-f0-9]{24}", path.name):
            raise ValueError("Invalid regional batch path")
        entry = json.loads(_local(path / "registration.json").read_bytes())
        if (
            entry["schema"] != SCHEMA
            or entry["job_id"] != path.name
            or entry["status"] != "registered"
            or entry.get("registration_sha256")
            != _hash({k: v for k, v in entry.items() if k != "registration_sha256"})
            or not entry["variables"]
            or any(k not in PRODUCTS for k in entry["variables"])
        ):
            raise ValueError("Invalid regional registration")
        expected = {
            k: v
            for k, v in entry.items()
            if k not in ("job_id", "status", "batch", "transfer", "registration_sha256")
        }
        if (
            entry.get("transfer", {}).get("job_id", _hash(expected)[:24]) != path.name
            or entry["batch"] != path.relative_to(folder.parent).as_posix()
        ):
            raise ValueError("Regional registration does not match its batch")
        if region_id and entry["region_id"] != region_id:
            continue
        if _sha(path / "catalog.parquet") != entry["catalog_sha256"]:
            raise ValueError("Registered regional catalogue changed")
        if _sha(path / "cube.zarr" / "zarr.json") != entry["metadata_sha256"]:
            raise ValueError("Registered regional metadata changed")
        yield path, entry


def catalogues(roots, keys):
    """Fingerprints for the three readers that accept additional native batches."""
    result = {}
    for source in {k.split(".")[0] for k in keys} & roots.keys() & {"ntl", "s3", "era5"}:
        paths = [p / "catalog.parquet" for p in roots[source]]
        if all(p.is_file() for p in paths):
            result[source] = _hash(sorted(_sha(p) for p in paths))
    return dict(sorted(result.items()))


def rows(folder, region_id, keys, start, end, tile, track, *, intervals=None, current=None, with_batch=False):
    for path, entry in registrations(folder, region_id):
        if (
            entry["start"] >= end
            or entry["end_exclusive"] <= start
            or not set(keys).intersection(entry["variables"])
        ):
            continue
        if _digest(path / "cube.zarr") != entry["cube_sha256"]:
            raise ValueError("Registered regional cube changed")
        with pq.ParquetFile(path / "catalog.parquet") as catalog:
            for r in catalog.read().to_pylist():
                if r["variable"] not in keys or not start <= r["date"] < end:
                    continue
                if (tile and r["tile"] and tile != r["tile"]) or (
                    track and r["track"] and track != r["track"]
                ):
                    continue
                source = r["variable"].split(".")[0]
                if (
                    intervals is not None
                    and entry["origin"] == "archive"
                    and (
                        not current
                        or source not in current
                        or current[source] == entry["catalogues"].get(source)
                    )
                ):
                    intervals.setdefault(r["variable"], set()).add((entry["start"], entry["end_exclusive"]))
                if with_batch:
                    r["batch"] = path.name
                yield r


def _frame_hash(values, valid, covered):
    digest = hashlib.sha256()
    for layer in (values, valid, covered):
        digest.update(np.ascontiguousarray(layer).data)
    return digest.hexdigest()


def consistent(old, row):
    if old is None:
        return False
    if any(old[k] != row[k] for k in ("frame_sha256", "metadata", "grid", "unit", "value")):
        raise ValueError("Native observation conflicts with the registered region")
    return True


class Frames:
    """Collect one bounded native window at a time. Read-only queries never open a writer."""

    def __init__(self, area, start, end, *, path=None, origin="archive", existing=None):
        self.geometry = shapely.geometry.shape(area)
        self.info = describe(area)
        self.start, self.end, self.path = start, end, path
        self.origin = origin
        self.rows = []
        self.status = {}
        self.parts = {}
        self.pending = {}
        self.seen = set()
        self.existing = existing or {}
        self.reused = 0
        if path is not None:
            path.mkdir()
            attrs = {
                "schema": SCHEMA,
                "region": self.info,
                "geometry": area,
                "start": start,
                "end_exclusive": end,
                "time_range": "UTC [start,end)",
                "selection": "WGS84 polygon covers the cell centre or native node",
                "statistic": RULE,
                "origin": origin,
                "resampling": "none",
            }
            self.z = zarr.open_group(str(path / "cube.zarr"), mode="w-", zarr_format=3, attributes=attrs)

    def emit(self, key, w, date, data, valid, *, covered=None, **labels):
        """Never use an outside, uncovered, or rejected value in the spatial reduction."""
        if not self.start <= date < self.end:
            raise ValueError("Unexpected regional label")
        valid = np.asarray(valid, dtype=bool)
        if valid.shape != w.inside.shape or np.shape(data) != valid.shape:
            raise ValueError("Regional layer and native window differ")
        if covered is None:
            covered = w.inside
        else:
            if np.shape(covered) != valid.shape:
                raise ValueError("Invalid coverage layer")
            covered = w.inside & np.asarray(covered, dtype=bool)
        valid = valid & covered & np.isfinite(data)
        values = np.where(valid, data, np.nan).astype("<f8")
        n, total = int(valid.sum()), int(w.inside.sum())
        value = float(np.median(values[valid])) if n * 5 >= total * 4 else None
        stamp = labels.get("start_utc") or labels.get("utc") or date
        instant = _utc(stamp)
        if instant.date().isoformat() != date:
            raise ValueError("Inconsistent observation date")
        tile, track = labels.pop("tile", None), labels.pop("track", None)
        part = (key, w.grid_id, tile, track, labels.get("phase"))
        identity = _hash([part, instant.isoformat(), labels.get("id"), labels.get("platform")])
        if identity in self.seen:
            raise ValueError("Duplicate regional observation")
        self.seen.add(identity)
        row = {
            "variable": key,
            "unit": PRODUCTS[key][2],
            "date": date,
            "stamp": instant.isoformat(),
            "grid_id": w.grid_id,
            "grid": json.dumps(w.grid, sort_keys=True),
            "tile": tile,
            "track": track,
            "value": value,
            "valid": n,
            "covered": int(covered.sum()),
            "total": total,
            "metadata": json.dumps(labels, sort_keys=True, allow_nan=False),
            "identity": identity,
            "frame_sha256": _frame_hash(values, valid, covered),
        }
        if consistent(self.existing.get(identity), row):
            self.reused += 1
            return
        if self.path is not None:
            self._write(part, w, row, instant.timestamp(), values, valid, covered)
        self.rows.append(row)

    def _write(self, part, w, row, stamp, values, valid, covered):
        key, grid_id, tile, track, phase = part
        unit = row["unit"]
        # Separate out-of-order archives so time is monotonic in every Zarr group.
        if part not in self.parts or stamp < self.parts[part][1]:
            name = f"g{len(self.pending)}"
            self.pending[name] = []
            source = key.split(".")[0]
            group = self.z.create_group(
                name,
                attributes={
                    "variable": key,
                    "source": source,
                    "product": PRODUCTS[key][0],
                    "reader_revision": plan([source])[0]["revision"],
                    "grid_id": grid_id,
                    "tile": tile,
                    "track": track,
                    "phase": phase,
                    "grid": w.grid,
                    "time_support": PRODUCTS[key][1],
                },
            )
            geographic = w.crs == "EPSG:4326"
            for k, values1d, units in (
                ("x", w.x, "degrees_east" if geographic else "m"),
                ("y", w.y, "degrees_north" if geographic else "m"),
            ):
                group.create_array(k, data=values1d, dimension_names=(k,), attributes={"units": units})
            group.create_array("inside", data=w.inside, dimension_names=("y", "x"))
            if not all(
                np.array_equal(group[k][:], a) for k, a in (("x", w.x), ("y", w.y), ("inside", w.inside))
            ):
                raise ValueError("Regional coordinates or mask failed readback")
            group.create_array(
                "time",
                shape=(0,),
                chunks=(256,),
                dtype="float64",
                dimension_names=("time",),
                attributes={"units": "seconds since 1970-01-01 00:00:00 UTC"},
            )
            depth = max(1, min(128, 65536 // values.size))
            for k, dtype, units in (
                ("value", "float64", unit),
                ("valid", "bool", "1"),
                ("covered", "bool", "1"),
            ):
                group.create_array(
                    k,
                    shape=(0, *values.shape),
                    chunks=(depth, *(min(d, 512) for d in values.shape)),
                    dtype=dtype,
                    dimension_names=("time", "y", "x"),
                    attributes={"units": units},
                )
            i = 0
        else:
            name, _, i, depth = self.parts[part]
        self.parts[part] = (name, stamp, i + 1, depth)
        row.update(group=name, index=i)
        self.pending[name].append((stamp, values, valid, covered))
        if len(self.pending[name]) == depth:
            self._flush(name)

    def _flush(self, name):
        buf = self.pending[name]
        if buf:
            group = self.z[name]
            for k, layer in zip(("time", "value", "valid", "covered"), zip(*buf, strict=True), strict=True):
                group[k].append(np.asarray(layer))
            buf.clear()

    def finish(self):
        if not self.rows:
            raise ValueError("No regional observations to register")
        for name in self.pending:
            self._flush(name)
        catalog = self.path / "catalog.parquet"
        pq.write_table(pa.Table.from_pylist(self.rows), catalog)
        if pq.ParquetFile(catalog).read().to_pylist() != self.rows:
            raise ValueError("Regional catalogue verification failed")
        z = zarr.open_group(str(self.path / "cube.zarr"), mode="r")
        if dict(z.attrs)["region"] != self.info:
            raise ValueError("Unexpected region metadata")
        blocks = {}
        for row in self.rows:
            name, i = row["group"], row["index"]
            if i == 0:
                g = z[name]
                blocks[name] = (g, g["value"].chunks[0], None)
            g, depth, layers = blocks[name]
            if i == 0 and (
                g.attrs["variable"] != row["variable"]
                or g["value"].attrs["units"] != row["unit"]
                or g["value"].metadata.dimension_names != ("time", "y", "x")
                or g["inside"][:].sum() != row["total"]
            ):
                raise ValueError("Invalid stored region dimensions or coverage")
            if i % depth == 0:
                layers = tuple(g[k][i : i + depth] for k in ("time", "value", "valid", "covered"))
                if depth > 1:
                    blocks[name] = (g, depth, layers)
            instant, *data = (a[i % depth] for a in layers)
            if instant != _utc(row["stamp"]).timestamp() or _frame_hash(*data) != row["frame_sha256"]:
                raise ValueError("Regional frame failed readback")


def publish(folder, stage, *, job=None):
    """The private staging directory becomes visible in one rename after conflict checks."""
    meta = json.loads(_local(stage / "cube.zarr/zarr.json").read_bytes())["attributes"]
    region = describe(meta["geometry"])
    if meta["schema"] != SCHEMA or meta["region"] != region:
        raise ValueError("Unexpected regional output")
    rows_new = pq.ParquetFile(_local(stage / "catalog.parquet")).read().to_pylist()
    keys = sorted({r["variable"] for r in rows_new})
    if not keys or any(k not in PRODUCTS for k in keys):
        raise ValueError("Empty or unexpected regional variables")
    if job is not None and (region["region_id"] != job["region_id"] or keys != sorted(job["variables"])):
        raise ValueError("Region or variables differ from confirmation")
    start, end = meta["start"], meta["end_exclusive"]
    entry = dict(
        **region,
        schema=SCHEMA,
        variables=keys,
        records=len(rows_new),
        catalogues=meta.get("catalogues", {}),
        origin=meta["origin"],
        start=start,
        end_exclusive=end,
        catalog_sha256=_sha(stage / "catalog.parquet"),
        metadata_sha256=_sha(stage / "cube.zarr/zarr.json"),
        cube_sha256=_digest(stage / "cube.zarr"),
    )
    job_id = _hash(entry)[:24] if job is None else job["job_id"]
    dest = _local(folder / "areas" / job_id)
    entry.update(job_id=job_id, status="registered", batch=dest.relative_to(folder.parent).as_posix())
    if job is not None:
        entry["transfer"] = job
    entry["registration_sha256"] = _hash(entry)
    lock = folder / ".register-region"
    with lock.open("x"):
        pass
    try:
        old = {r["identity"]: r for r in rows(folder, region["region_id"], keys, start, end, None, None)}
        if dest.exists():
            if (
                json.loads(_local(dest / "registration.json").read_bytes()) != entry
                or _digest(dest / "cube.zarr") != entry["cube_sha256"]
            ):
                raise ValueError("Existing regional batch differs")
            return entry
        if any(r["identity"] in old for r in rows_new):
            raise ValueError("Overlapping regional observations. Select only new dates or variables.")
        with (stage / "registration.json").open("x", encoding="utf-8") as f:
            json.dump(entry, f, indent=2, allow_nan=False)
        stage.rename(dest)
    finally:
        lock.unlink()
    return entry
