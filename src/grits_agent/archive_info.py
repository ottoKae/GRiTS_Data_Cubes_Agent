"""Read grid and calendar hints on demand. Never infer coverage from a folder name."""

import json
from calendar import monthrange
from datetime import date, datetime, timedelta

import pyarrow.parquet as pq
import zarr
from affine import Affine
from pyproj import Transformer

from .landsat import stores
from .point_cube import _local


def _bounds(grid):
    a = Affine(*grid["transform"][:6])
    crs = grid["crs"]
    if not str(crs).startswith("EPSG:"):
        return None
    project = Transformer.from_crs(crs, 4326, always_xy=True)
    corners = [(x, y) for x in (0, grid["width"]) for y in (0, grid["height"])]
    a.itransform(corners)
    x, y = zip(*corners, strict=True)
    return list(project.transform_bounds(min(x), min(y), max(x), max(y)))


def _era_bounds(root, relative):
    path = root / relative
    if ".." in path.parts or not path.is_relative_to(root):
        raise ValueError("Invalid ERA5 input")
    group = zarr.open_group(_local(path), mode="r")
    x, y = (group[n] for n in ("longitude", "latitude"))
    west, east = sorted((float(x[0]), float(x[-1])))
    south, north = sorted((float(y[0]), float(y[-1])))
    return [max(-180, west - 0.125), max(-90, south - 0.125), min(180, east + 0.125), min(90, north + 0.125)]


def _hls(root):
    import numpy as np

    _local(root / "time")
    group = zarr.open_group(root, mode="r")
    time = group["time"]
    if time.attrs.get("units") != "nanoseconds since 1970-01-01":
        raise ValueError("Unexpected HLS time units")
    dates = time[:].astype(np.dtype("datetime64[ns]"))
    grid = group.attrs
    return grid, [str(v)[:10] for v in dates]


def _day(stamp):
    return date.fromisoformat(str(stamp)[:10]).isoformat()


def summary(root, kind):
    """One row per catalogue grid, reporting the label range and metadata row count only."""
    partitions = {}

    def add(label, first, last, tile=None, track=None, grid=None, bounds=None, count=1):
        start, end = _day(first), _day(last)
        if kind in ("hls", "s1"):
            stamp = date.fromisoformat(end)
            start = start[:8] + "01"
            end = stamp.replace(day=monthrange(stamp.year, stamp.month)[1]).isoformat()
        if label not in partitions:
            partitions[label] = {
                "label": label,
                "tile": tile,
                "track": track,
                "start": start,
                "last": end,
                "count": 0,
                "bounds": _bounds(grid) if grid is not None else bounds,
            }
        row = partitions[label]
        row["count"] += count
        row["start"] = min(start, row["start"])
        row["last"] = max(end, row["last"])

    if kind == "hls":
        grid, dates = _hls(root)
        if dates:
            add(grid["tile_id"], min(dates), max(dates), grid["tile_id"], grid=grid, count=len(dates))
    elif kind == "landsat":
        for path, metadata, _ in stores(root):
            contract = metadata["contract"]
            grid = contract["grid"]
            ledger = _local(path.with_name(path.name + ".commits.json"))
            for item in json.loads(ledger.read_bytes()):
                add(
                    grid["tile_id"] + " · " + contract["product"],
                    item["datetime"],
                    item["datetime"],
                    grid["tile_id"],
                    grid=grid,
                )
    else:
        fields = (
            "collection_id",
            "tile_id",
            "start_datetime",
            "datetime",
            "end_datetime",
            "crs",
            "width",
            "height",
            "transform",
            "track",
            "flight_direction",
            "start",
            "end",
            "range_start",
            "range_end",
            "grid",
            "grid_id",
            "product",
            "variable",
            "path",
            "end_exclusive",
        )
        with pq.ParquetFile(_local(root / "catalog.parquet")) as catalog:
            cols = sorted(set(fields) & set(catalog.schema_arrow.names))
            for batch in catalog.iter_batches(columns=cols):
                for row in batch.to_pylist():
                    bounds = None
                    if kind in ("s1", "s2", "scl"):
                        collection = "s1grits-smonthly" if kind == "s1" else "s2grits-scenes-native"
                        if row["collection_id"] != collection:
                            continue
                        tile = row["tile_id"]
                        track = None
                        if kind == "s1" and row.get("track") is not None:
                            track = f"{tile}_{row['flight_direction']}_TK{row['track']}"
                        add(
                            track or tile,
                            row.get("start_datetime") or row["datetime"],
                            row.get("end_datetime") or row["datetime"],
                            tile,
                            track,
                            grid=row,
                        )
                    elif kind == "ntl":
                        add(
                            row["tile_id"] + " · " + row["product"],
                            row["range_start"],
                            row["range_end"],
                            grid=row,
                        )
                    elif kind == "s3":
                        label = row["grid"]
                        if label not in partitions:
                            z = zarr.open_group(_local(root / "cube.zarr"), mode="r")
                            bounds = z.attrs.get("bounds")
                        add(label, row["start"], row["end"], bounds=bounds)
                    elif kind == "era5":
                        label = row["grid_id"] + " · " + row["variable"]
                        if label not in partitions:
                            bounds = _era_bounds(root, row["path"])
                        last = datetime.fromisoformat(str(row["end_exclusive"])) - timedelta(microseconds=1)
                        add(label, row["start"], last, bounds=bounds)
    return [partitions[k] for k in sorted(partitions)]
