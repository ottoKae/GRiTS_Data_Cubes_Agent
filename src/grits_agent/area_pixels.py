"""Read only selected COG blocks through the same hard transfer limit as point builds."""

from itertools import groupby

import numpy as np
import rasterio
from pyproj import CRS

from . import pixels
from .area_grid import MAX_CELLS, clip, projected
from .area_store import Frames
from .native import OutsideGrid


def _scl(ds, w):
    """Map 10 m cell centres onto the coincident 20 m categorical SCL grid."""
    tf = ds.transform
    if (
        CRS(ds.crs).to_string() != w.crs
        or tf.a != 20
        or tf.e != -20
        or tf.b
        or tf.d
        or (w.x[0] - 5 - tf.c) % 10
        or (w.y[0] + 5 - tf.f) % 10
    ):
        raise ValueError("Incompatible S2 classification grid")
    x = np.floor((w.x - tf.c) / 20).astype(int)
    y = np.floor((tf.f - w.y) / 20).astype(int)
    if x[0] < 0 or y[0] < 0 or x[-1] >= ds.width or y[-1] >= ds.height:
        raise ValueError("SCL does not cover the spectral cells")
    a = ds.read(1, window=((y[0], y[-1] + 1), (x[0], x[-1] + 1)))
    return a[np.ix_(y - y[0], x - x[0])]


def _read(row, source, geometry, transfer):
    if source == "s2":
        pixels._check_s2(row)
    w = None
    bands = {}
    for k in sorted(row["assets"], key=lambda k: k == "scl"):
        asset = row["assets"][k]
        band = transfer.open(asset)
        try:
            with rasterio.open("pixel.tif", opener=band.opener, driver="GTiff") as ds:
                if ds.count != 1:
                    raise ValueError("Expected one raster layer")
                if k == "scl":
                    values = _scl(ds, w)
                else:
                    try:
                        window = projected(ds, geometry)
                    except OutsideGrid:
                        if w is None:
                            return None
                        raise ValueError("Incomplete band coverage") from None
                    if w is not None and window.grid_id != w.grid_id:
                        raise ValueError("Bands do not share a native window")
                    w = window
                    values = ds.read(1, window=w.slices)
                pixels._validate_band(row, source, k, asset, values, ds.transform.a)
                if values.shape != w.inside.shape:
                    raise ValueError("Incomplete native window")
                bands[k] = values
        finally:
            if band.error:
                raise band.error
    return w, bands


def _aligned(samples, geometry, source):
    """Pad neighbouring radar bursts with NaN only on a common native lattice."""
    windows, bands = zip(*samples, strict=True)
    w = windows[0]
    if all(v.grid_id == w.grid_id for v in windows):
        return w, bands, w.inside
    if source != "s1" or any(v.crs != w.crs or v.step != w.step for v in windows):
        raise ValueError("Split incompatible grids before monthly compositing")
    west = min(v.x[0] for v in windows)
    north = max(v.y[0] for v in windows)
    cols = 1 + round((max(v.x[-1] for v in windows) - west) / w.step)
    rows = 1 + round((north - min(v.y[-1] for v in windows)) / w.step)
    if rows * cols * len(windows) > MAX_CELLS:
        raise ValueError("Split the region to limit monthly burst processing")
    out = clip(geometry, west + w.step * np.arange(cols), north - w.step * np.arange(rows), w.step, w.crs)
    covered = np.zeros_like(out.inside)
    merged = []
    for v, values in samples:
        x, y = round((v.x[0] - out.x[0]) / w.step), round((out.y[0] - v.y[0]) / w.step)
        if x < 0 or y < 0 or out.x[x] != v.x[0] or out.y[y] != v.y[0]:
            raise ValueError("RTC burst grids are not aligned")
        index = slice(y, y + len(v.y)), slice(x, x + len(v.x))
        covered[index] |= v.inside
        a = {}
        for k, layer in values.items():
            a[k] = np.full(out.inside.shape, np.nan, dtype="float32")
            a[k][index] = layer
        merged.append(a)
    return out, merged, covered


def build(path, job, rows, transfer):
    source = job["source"]
    frames = Frames(job["geometry"], job["start"], job["end_exclusive"], path=path, origin="cog")
    if frames.info["region_id"] != job["region_id"]:
        raise ValueError("Boundary changed")
    if source == "s1":
        from s1grits.mgrs_burst_data import get_mgrs_tile_table_by_ids

        if not get_mgrs_tile_table_by_ids([job["tile"]]).geometry.covers(frames.geometry).any():
            raise ValueError("The region must lie within one selected S1 tile")
    monthly = source in ("s1", "hls")

    def label(row):
        return row["date"][:7] if monthly else row["id"]

    ordered = sorted(rows, key=lambda r: (pixels._seconds(r["utc"]), r["id"]))
    scenes = []
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_PAM_ENABLED="NO"):
        for name, items in groupby(ordered, label):
            selected = []
            size = 0
            for row in items:
                sample = _read(row, source, frames.geometry, transfer)
                if sample is None:
                    continue
                w, bands = sample
                size += w.inside.size
                if size > MAX_CELLS:
                    raise ValueError("Split the region or monthly stack")
                selected.append(sample)
                scenes.append(
                    {
                        "id": row["id"],
                        "utc": row["utc"],
                        "grid": w.grid,
                        "calibration": {
                            k: {a: v for a, v in asset.items() if a in ("scale", "offset", "nodata")}
                            for k, asset in row["assets"].items()
                        },
                    }
                )
            if not selected:
                continue
            if monthly:
                w, samples, covered = _aligned(selected, frames.geometry, source)
                compute = pixels._radar if source == "s1" else pixels._hls
                layers, counts = compute(samples)
                meta = {
                    "observations": len(samples),
                    "track": job.get("track"),
                    "contributing_min": int(counts[w.inside].min()),
                    "contributing_max": int(counts[w.inside].max()),
                }
                day = name + "-01"
            else:
                layers = (pixels._landsat if source == "landsat" else pixels._optical)(row, bands)
                meta = {k: row[k] for k in ("id", "utc", "collection", "platform") if k in row}
                day = row["date"]
                covered = w.inside
            for key in job["variables"]:
                frames.emit(
                    key,
                    w,
                    day,
                    layers[key],
                    np.isfinite(layers[key]),
                    covered=covered,
                    tile=job.get("tile"),
                    **meta,
                )
    frames.z.attrs.update(job_id=job["job_id"], quality=pixels.QUALITY[source], scenes=scenes)
    frames.finish()
