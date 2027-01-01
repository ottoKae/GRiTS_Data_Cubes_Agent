"""Run inside the selected producer environment. No user code or network URLs from disk."""

import json
import sys
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import rasterio
import zarr

from .acquisition import PRODUCTS
from .native import _window
from .ranges import Transfer, TransferError

QUALITY = {
    "s1": "Paired finite positive VV/VH in one direction and orbit. Median of linear burst samples, then dB.",
    "s2": "SCL 4, 5 or 6. Non-fill, nonnegative scaled B04 and B08, positive denominator.",
    "hls": "Reject fill and Fmask bits 1, 2, 3. At least three valid pairs. NDVI of monthly median reflectances.",
    "landsat": "Unsaturated. MSS excludes fill and preserves DN. L2 rejects QA_PIXEL bits 0-5 and reflectance outside [0,1].",
}


def _pixel(transfer, asset, point):
    band = transfer.open(asset)
    try:
        with rasterio.open("pixel.tif", opener=band.opener, driver="GTiff") as ds:
            if ds.count != 1:
                raise ValueError("Expected one band")
            grid = _window(ds, point)
            y, x = grid["row"], grid["col"]
            data = ds.read(1, window=((y, y + 1), (x, x + 1)))
            if data.shape != (1, 1):
                raise ValueError("Truncated window")
            value = data[0, 0]
    finally:
        if band.error:
            raise band.error
    return value, grid


def _validate_band(row, source, key, asset, value, step):
    resolution = 10 if source == "s2" else 60 if row["id"].startswith("LM") else 30
    if step != (20 if key == "scl" else resolution):
        raise ValueError("Unexpected product resolution")
    if source != "landsat":
        expected = (
            "uint8" if key in ("scl", "Fmask") else {"s1": "float32", "s2": "uint16", "hls": "int16"}[source]
        )
        if value.dtype != np.dtype(expected):
            raise ValueError("Unexpected product data type")
    if source == "hls" and key != "Fmask":
        from hlsgrits.hls_io import HLS_NODATA_INT, HLS_SCALE_FACTOR

        asset.update(scale=HLS_SCALE_FACTOR, offset=0, nodata=HLS_NODATA_INT)


def _check_s2(row):
    from s2grits.bands import BAND_LABELS

    if any(not v["url"].endswith("/" + BAND_LABELS[k] + ".tif") for k, v in row["assets"].items()):
        raise ValueError("Unexpected spectral band")


def _read(row, job, transfer):
    bands, grids = {}, {}
    source = job["source"]
    for key, asset in row["assets"].items():
        value, grid = _pixel(transfer, asset, job["point"])
        _validate_band(row, source, key, asset, value, grid["pixel_m"])
        bands[key] = value
        grids[key] = grid
    main = next(iter(grids.values()))
    if any(g != main for k, g in grids.items() if k != "scl"):
        raise ValueError("Bands do not share a native cell")
    if source == "s2":
        _check_s2(row)
        scl = grids["scl"]
        x, y, e, n = main["bounds"]
        a, b, c, d = scl["bounds"]
        if main["crs"] != scl["crs"] or not (a <= x < e <= c and b <= y < n <= d):
            raise ValueError("SCL does not cover the sampled cell")
    return bands, grids


def _landsat(row, bands):
    from landsat_grits.bands import QA_BANDS, product_for_item, source_band_for_item

    item = {"collection": row["collection"], "properties": {"platform": row["platform"]}}
    product = product_for_item(item)
    specs = {b.asset_key: b for b in product.bands}
    specs.update(QA_BANDS)
    for key, value in bands.items():
        spec = specs[key]
        suffix = source_band_for_item(spec, item)
        if not row["assets"][key]["url"].endswith("_" + suffix + ".TIF") or value.dtype != np.dtype(
            spec.dtype
        ):
            raise ValueError("Landsat asset disagrees with the pinned product")
        row["assets"][key].update(scale=spec.scale, offset=spec.offset, nodata=spec.nodata)
    mss = product.key == "mss-l1"
    valid = (bands["qa_radsat"] == 0) & ((bands["qa_pixel"] & (1 if mss else 63)) == 0)

    def calibrated(key):
        spec = specs[key]
        x = np.asarray(bands[key], dtype=float) * spec.scale + spec.offset
        ok = valid & (bands[key] != spec.nodata)
        if not mss:
            ok = ok & (x >= 0) & (x <= 1)
        return np.where(ok, x, np.nan)

    red = calibrated("red")
    if mss:
        return {"landsat.mss_red_dn": red}
    values = {"landsat.red": red}
    if "nir08" in bands:
        values["landsat.ndvi"] = _ndvi(red, calibrated("nir08"))
    return values


def _ndvi(red, nir):
    total = red + nir
    return np.divide(nir - red, total, out=np.full_like(total, np.nan), where=total > 0)


def _optical(row, bands):
    valid = np.isin(bands["scl"], [4, 5, 6])

    def scaled(key):
        asset = row["assets"][key]
        x = np.asarray(bands[key], dtype=float) * asset["scale"] + asset["offset"]
        ok = valid & (bands[key] != asset["nodata"]) & np.isfinite(x) & (x >= 0)
        return np.where(ok, x, np.nan)

    return {"s2.ndvi": _ndvi(scaled("red"), scaled("nir"))}


def _hls(samples):
    from hlsgrits.cloud_mask import make_valid_mask_bitfield
    from hlsgrits.compositing import median_composite
    from hlsgrits.hls_io import HLS_NODATA_INT, HLS_SCALE_FACTOR
    from hlsgrits.indices import compute_index

    red = np.stack([np.atleast_2d(a["B04"]) for a in samples])
    nir = np.stack([np.atleast_2d(a.get("B8A", a.get("B05"))) for a in samples])
    mask = make_valid_mask_bitfield(np.stack([np.atleast_2d(a["Fmask"]) for a in samples]))
    mask &= (red != HLS_NODATA_INT) & (nir != HLS_NODATA_INT)
    counts = mask.sum(axis=0)
    bands = {}
    for name, band in (("B04", red), ("B05", nir)):
        values = np.where(mask, band.astype("float32") * HLS_SCALE_FACTOR, np.nan)
        bands[name] = median_composite(values, min_valid_pixels=3)
    x = compute_index("NDVI", bands)
    ok = (counts >= 3) & (bands["B04"] + bands["B05"] > 0) & (np.abs(x) <= 1)
    return {"hls.ndvi": np.where(ok, x, np.nan)}, counts


def _radar(samples):
    from s1grits.scenes.smonthly_writer import _linear_to_db, _monthly_composite_block

    pairs = [np.stack([np.atleast_2d(a[k]) for k in ("VV", "VH")], axis=-1) for a in samples]
    counts = np.zeros(pairs[0].shape[:-1], dtype=np.int32)
    for pair in pairs:
        ok = (np.isfinite(pair) & (pair > 0)).all(axis=-1)
        pair[~ok] = np.nan
        counts += ok
    db = _linear_to_db(_monthly_composite_block(pairs, "median", 0.0))
    return {"s1.vv": db[..., 0], "s1.vh": db[..., 1]}, counts


def _series(job, rows, pixels):
    source = job["source"]
    groups = defaultdict(list)
    for i, row in enumerate(rows):
        label = row["date"][:7] if source in ("s1", "hls") else i
        groups[label].append(i)
    output = {key: [] for key in job["variables"]}
    for label, idx in groups.items():
        first = idx[0]
        row = rows[first]
        if source in ("s1", "hls"):
            compose = _radar if source == "s1" else _hls
            values, count = compose([pixels[i] for i in idx])
            meta = {"date": label + "-01", "observations": len(idx), "contributing": int(count.item())}
        else:
            values = (_optical if source == "s2" else _landsat)(row, pixels[first])
            meta = {"date": row["date"], "utc": row["utc"], "id": row["id"]}
        for key, records in output.items():
            value = float(values[key].item()) if np.isfinite(values[key]).item() else None
            records.append(
                dict(meta, origin="point_cube", value=value, valid=int(value is not None), total=1)
            )
    return output


def _seconds(text):
    stamp = datetime.fromisoformat(text)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    return stamp.timestamp()


def _write(path, job, rows, samples, grids):
    series = _series(job, rows, samples)
    attrs = {
        k: job[k]
        for k in (
            "job_id",
            "point",
            "source",
            "revision",
            "product",
            "start",
            "end_exclusive",
            "support",
            "tile",
            "track",
        )
        if k in job
    }
    scenes = []
    for row, grid in zip(rows, grids, strict=True):
        calibration = {
            key: {k: v for k, v in a.items() if k in ("scale", "offset", "nodata")}
            for key, a in row["assets"].items()
        }
        scenes.append({"id": row["id"], "utc": row["utc"], "grids": grid, "calibration": calibration})
    attrs.update(
        schema="grits.point.v1",
        series=series,
        scenes=scenes,
        coordinates="WGS84 request point, original source cells in scenes",
        quality=QUALITY[job["source"]],
        time_range="UTC [start, end_exclusive)",
    )
    json.dumps(attrs, allow_nan=False)
    z = zarr.open_group(str(path), mode="w-", zarr_format=3, attributes=attrs)
    time_unit = "seconds since 1970-01-01 00:00:00 UTC"
    expected = {}

    def array(group, key, data, dims, units):
        created = group.create_array(key, data=data, dimension_names=dims, attributes={"units": units})
        expected[created.path] = (data, dims, units)

    for key in ("lat", "lon"):
        array(
            z, key, np.array([job["point"][key]]), (key,), "degrees_north" if key == "lat" else "degrees_east"
        )
    stamps = np.array([_seconds(r.get("utc", r["date"])) for r in next(iter(series.values()))])
    array(z, "time", stamps, ("time",), time_unit)
    dims = ("time", "lat", "lon")
    for key, records in series.items():
        values = np.array([r["value"] for r in records], dtype="float64")[:, None, None]
        array(z, key, values, dims, PRODUCTS[key][2])
        array(z, key + "_valid", np.isfinite(values), dims, "1")
    labels = next(iter(series.values()))
    if "contributing" in labels[0]:
        for field in ("observations", "contributing"):
            data = np.asarray([r[field] for r in labels], dtype="int32")[:, None, None]
            array(z, field + "_count", data, dims, "1")
    raw = z.create_group("observations")
    array(raw, "time", np.array([_seconds(r["utc"]) for r in rows]), ("observation",), time_unit)
    for key in sorted(set().union(*samples)):
        values = np.array([b.get(key, np.nan) for b in samples])
        array(raw, key, values, ("observation",), "linear power" if job["source"] == "s1" else "source value")
    check = zarr.open_group(str(path), mode="r")
    if dict(check.attrs) != attrs:
        raise ValueError("Failed to verify point metadata")
    for name, (data, dims, unit) in expected.items():
        stored = check[name]
        if stored.metadata.dimension_names != dims or stored.attrs["units"] != unit:
            raise ValueError("Failed to verify point dimensions or units")
        np.testing.assert_array_equal(stored[:], data, strict=True)


def build(path, job, rows, transfer):
    if job["source"] == "s1":
        from s1grits.mgrs_burst_data import get_mgrs_tile_table_by_ids
        from shapely.geometry import Point

        tile = get_mgrs_tile_table_by_ids([job["tile"]])
        if not tile.geometry.covers(Point(job["point"]["lon"], job["point"]["lat"])).any():
            raise ValueError("The point is outside the selected S1 tile")
    rows = sorted(rows, key=lambda r: (_seconds(r["utc"]), r["id"]))
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_PAM_ENABLED="NO"):
        sampled = [_read(row, job, transfer) for row in rows]
    samples, grids = zip(*sampled, strict=True)
    _write(path, job, rows, samples, grids)


def main():
    job, rows = json.load(sys.stdin)
    transfer = Transfer(job["source"], job["max_mib"] * 2**20)
    state = {"complete": False, "stage": "read_or_validate"}
    try:
        if job.get("area_cube"):
            from .area_pixels import build as build_area

            build_area(Path("region"), job, rows, transfer)
        else:
            build(Path("cube.zarr"), job, rows, transfer)
        state.update(complete=True, stage="validated")
    except TransferError as exc:
        state.update(stage="budget" if "budget exhausted" in str(exc) else "transfer", reason=str(exc))
        raise SystemExit(1) from None
    except (OSError, ValueError, ImportError, AssertionError, RuntimeError, KeyError, TypeError) as exc:
        # Remote exceptions can include signed URLs. Persist only the error category.
        state["error"] = type(exc).__name__
        raise SystemExit(1) from None
    finally:
        Path("transfer.json").write_text(json.dumps(dict(state, bytes=transfer.used)), encoding="utf-8")
