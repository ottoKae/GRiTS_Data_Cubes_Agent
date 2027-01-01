"""Point samples from geographic GRiTS grids. Each keeps its own UTC labels and QC."""

import math
from datetime import UTC, datetime
from pathlib import Path

from .native import OutsideGrid
from .series import utc_day

RADIANCE = "nW cm-2 sr-1"
COMPOSITE = "AllAngle_Composite_Snow_Free"
NIGHT = {
    "VNP46A1": ("DNB_At_Sensor_Radiance", "daily at-sensor radiance"),
    "VNP46A2": ("DNB_BRDF-Corrected_NTL", "daily direct BRDF-corrected radiance"),
    "VNP46A3": (COMPOSITE, "monthly snow-free all-angle composite"),
    "VNP46A4": (COMPOSITE, "annual snow-free all-angle composite"),
}
# Native NCAR analysis names and units in ERA5-GRiTS surface stores.
SURFACE = {
    "t2m": ("VAR_2T", "K"),
    "d2m": ("VAR_2D", "K"),
    "u10": ("VAR_10U", "m s**-1"),
    "v10": ("VAR_10V", "m s**-1"),
    "sp": ("SP", "Pa"),
    "msl": ("MSL", "Pa"),
}


def _catalog(root, columns):
    import pyarrow.parquet as pq

    with pq.ParquetFile(root / "catalog.parquet") as catalog:
        if not set(columns).issubset(catalog.schema_arrow.names):
            raise ValueError("Missing required columns in the product catalog")
        return catalog.read(columns=columns).to_pylist()


def catalog_keys(kind, root):
    if kind == "ntl":
        rows = _catalog(root, ["product", "collection", "schema_version"])
        if any(r["collection"] != "002" or r["schema_version"] != "nltgrits-native-v3" for r in rows):
            raise ValueError("Expected an NTL-GRiTS native v3 Collection 002 batch")
        products = {r["product"] for r in rows}
        if len(products) != 1 or not products.issubset(NIGHT):
            raise ValueError("Choose a single Black Marble batch, VNP46A1–A4")
        return {"ntl." + products.pop()[-2:].lower()}
    names = {r["variable"] for r in _catalog(root, ["product", "variable"]) if r["product"] == "surface"}
    keys = {"era5." + name for name in SURFACE.keys() & names}
    if not keys:
        raise ValueError("No supported ERA5 surface analyses")
    return keys


def read_batches(kind, roots, aoi, start, end, requested):
    """Combine explicit batches only when the selected point and product agree."""
    if kind == "era5":
        return read_era5(roots, aoi, start, end, requested)
    results, identities, seen = {}, {}, {}
    for root in roots:
        key = next(iter(catalog_keys(kind, root))) if kind == "ntl" else "s3.lst"
        if key not in requested:
            continue
        try:
            if kind == "ntl":
                batch = read_ntl(root, aoi, start, end, key)
                length = {"ntl.a3": 7, "ntl.a4": 4}.get(key, 10)
                labels = [r["date"][:length] for r in batch["records"]]
            else:
                batch = read_s3(root, aoi, start, end)
                labels = batch.pop("_passes")
        except OutsideGrid:
            continue
        identity = (batch["grid"], batch.pop("_identity"))
        if identities.setdefault(key, identity) != identity:
            raise ValueError(f"Incompatible grids, encodings or synthetic status for {key}")
        known = seen.setdefault(key, set())
        if len(set(labels)) != len(labels) or known.intersection(labels):
            raise ValueError(f"Duplicate period or overpass for {key}")
        known.update(labels)
        if key not in results:
            results[key] = batch
        else:
            results[key]["records"].extend(batch["records"])
            if kind == "s3":
                results[key]["uncovered"] += batch["uncovered"]
    for key in requested:
        if key.startswith(kind + "."):
            results.setdefault(key, {"status": "outside_grid"})
    if kind == "s3" and "records" in results["s3.lst"]:
        results["s3.lst"]["records"].sort(key=lambda r: datetime.fromisoformat(r["start_utc"]))
    return results


def _night_mask(pixel, product, values):
    import numpy as np
    from nltgrits.blackmarble import QA, high_quality
    from nltgrits.multiyear import valid_composite

    if product in ("VNP46A3", "VNP46A4"):
        quality = pixel[COMPOSITE + "_Quality"].values
        count = pixel[COMPOSITE + "_Num"].values
        return np.isfinite(valid_composite(values, quality, count)) & np.isfinite(count)
    cloud = pixel["QF_Cloud_Mask"].values
    clear = ((cloud & 1) == 0) & (((cloud >> 4) & 3) >= 2) & ((cloud & 0x7C0) == 0)
    if product == "VNP46A1":
        return clear & np.isfinite(values) & (values >= 0) & (pixel["QF_DNB"].values == 0)
    return clear & high_quality(values, pixel[QA].values) & (pixel["Snow_Flag"].values == 0)


def _check_ntl(ds, product, name):
    if (
        ds.attrs["product"] != product
        or ds.attrs["collection"] != "002"
        or ds[name].attrs["units"] != RADIANCE
    ):
        raise ValueError("Unexpected Black Marble product or units")


def read_ntl(root, aoi, start, end, key):
    import numpy as np
    from nltgrits.blackmarble import STEP, locate
    from nltgrits.metadata import open_decoded_tile

    if aoi["lon"] == 180 or aoi["lat"] == -90:
        raise OutsideGrid
    tile, row, col = locate(aoi["lon"], aoi["lat"])
    if tile not in {r["tile_id"] for r in _catalog(root, ["tile_id"])}:
        raise OutsideGrid
    product = "VNP46" + key[-2:].upper()
    name, support = NIGHT[product]
    records = []
    with open_decoded_tile(root, tile) as ds:
        _check_ntl(ds, product, name)
        labels = ds.time.values.astype("datetime64[D]")
        selected = (labels >= np.datetime64(start)) & (labels < np.datetime64(end))
        grid = {
            "crs": "EPSG:4326",
            "spacing_deg": STEP,
            "row": row,
            "col": col,
            "lon": ds.x[col].item(),
            "lat": ds.y[row].item(),
        }
        if selected.any():
            pixel = ds.isel(y=row, x=col, time=selected)
            values = pixel[name].values
            valid = _night_mask(pixel, product, values)
            bounds = pixel.time_bounds.values.astype("datetime64[D]")
            for label, value, accepted, (left, right) in zip(
                labels[selected], values, valid, bounds, strict=True
            ):
                records.append(
                    {
                        "date": str(label),
                        "value": float(value) if accepted else None,
                        "valid": int(accepted),
                        "total": 1,
                        "period_start": str(left),
                        "period_end_exclusive": str(right),
                    }
                )
        identity = (ds.attrs["grid_id"], ds.attrs["processing_signature"])
    return {
        "product": product,
        "tile": tile,
        "grid": grid,
        "band": name,
        "unit": RADIANCE,
        "support": support,
        "records": records,
        "_identity": identity,
    }


def _s3_grid(root):
    import numpy as np
    import zarr
    from s3_grits.grid import Grid
    from s3_grits.store import GRID_UNITS, SCHEMA, _coordinates

    z = zarr.open_group(root / "cube.zarr", mode="r")
    if (
        z.attrs.get("schema") != SCHEMA
        or z.attrs.get("crs") != "EPSG:4326"
        or z.attrs.get("product") != "SL_2_LST___"
        or z.attrs.get("step_degrees") != 0.01
        or not isinstance(z.attrs.get("synthetic"), bool)
    ):
        raise ValueError("Expected S3-GRiTS LST v2")
    grid = Grid(*z.attrs["bounds"][:2])
    if not np.array_equal(z["lon"][:], grid.lon) or not np.array_equal(z["lat"][:], grid.lat):
        raise ValueError("S3 spatial axes disagree with the target grid")
    catalog = _catalog(root, ["observation", "platform", "start", "end"])
    if [r["observation"] for r in catalog] != list(range(len(catalog))):
        raise ValueError("S3 observation order differs from catalog")
    for name, values, _ in _coordinates(catalog):
        if not np.array_equal(z[name][:], values):
            raise ValueError("S3 overpass coordinates disagree with the catalog")
    for name in ("lst_k", "uncertainty_k", "covered", "valid", "day", "time_us"):
        layer = z[name]
        if layer.shape != (len(catalog), 100, 100) or layer.attrs["units"] != GRID_UNITS[name]:
            raise ValueError(f"Unexpected S3 dimensions or units for {name}")
    return z, grid, catalog


def read_s3(root, aoi, start, end):
    from s3_grits.query import _window, query

    z, grid, _ = _s3_grid(root)
    point = (aoi["lon"], aoi["lat"])
    try:
        ys, xs, bounds = _window(grid.lon, grid.lat, point, None)
    except ValueError as exc:
        raise OutsideGrid from exc
    records = []
    uncovered = 0
    passes = []
    for r in query(root, point=point, start=start, end=end):
        passes.append((r["platform"], datetime.fromisoformat(r["start"])))
        if r["status"] == "no_coverage":
            uncovered += 1
            continue
        if r["valid_count"] and not all(math.isfinite(r[k]) for k in ("lst_k", "uncertainty_k")):
            raise ValueError("Non-finite S3 value marked valid")
        records.append(
            {
                "date": utc_day(r["start"]),
                "utc": r["time_utc"],
                "start_utc": r["start"],
                "end_utc": r["end"],
                "value": r["lst_k"],
                "uncertainty_k": r["uncertainty_k"],
                "valid": r["valid_count"],
                "total": 1,
                "phase": r["phase"],
                "platform": r["platform"],
            }
        )
    return {
        "unit": "K",
        "support": "SLSTR LST by overpass start",
        "synthetic": z.attrs["synthetic"],
        "grid": {
            "crs": "EPSG:4326",
            "spacing_deg": 0.01,
            "lon": float(grid.lon[xs.start]),
            "lat": float(grid.lat[ys.start]),
            "bounds": list(bounds.values()),
        },
        "records": records,
        "uncovered": uncovered,
        "_passes": passes,
        "_identity": (z.attrs["synthetic"], z.attrs["timeliness"]),
    }


def _analysis_time(stamp):
    t = datetime.fromisoformat(stamp)
    if t.tzinfo is None:
        raise ValueError("Expected a timezone in the ERA5 catalog")
    t = t.astimezone(UTC)
    if t.minute or t.second or t.microsecond:
        raise ValueError("Expected an ERA5 catalog boundary on a UTC hour")
    return t.replace(tzinfo=None)


def _global_node(aoi):
    """Select the nearest global node before checking the subset. Break ties by global index."""
    import numpy as np

    lon, lat = aoi["lon"], aoi["lat"]
    delta = np.abs((np.arange(1440) / 4 - lon + 180) % 360 - 180)
    col = int(delta.argmin())
    phi = np.radians(90 - np.arange(721) / 4)
    target = math.radians(lat)
    d = (
        np.sin((phi - target) / 2) ** 2
        + math.cos(target) * np.cos(phi) * math.sin(math.radians(delta[col]) / 2) ** 2
    )
    row = int(np.flatnonzero(np.isclose(d, d.min(), rtol=1e-12, atol=1e-18))[0])
    if row in (0, 720):
        col = 0
    return {
        "crs": "EPSG:4326",
        "spacing_deg": 0.25,
        "global_row": row,
        "global_col": col,
        "lon": (col / 4 + 180) % 360 - 180,
        "lat": 90 - row / 4,
    }


def _node_in_store(ds, grid):
    import numpy as np

    indices = {}
    for axis, coord in (("latitude", "global_row"), ("longitude", "global_col")):
        values = ds[axis].values
        ids = ds[coord].values
        expected = (90 - values) * 4 if axis == "latitude" else (values % 360) * 4
        if (
            ds[coord].dims != (axis,)
            or not np.array_equal(ids, expected)
            or len(np.unique(ids)) != len(ids)
            or not np.isfinite(values).all()
        ):
            raise ValueError("ERA5 node indices disagree with the 0.25 degree grid")
        if grid is None:
            continue
        hits = np.flatnonzero(ids == grid[coord])
        if hits.size:
            indices[axis] = int(hits[0])
    return indices if len(indices) == 2 else None


def _analysis_field(ds, variable, interval):
    import numpy as np

    field = ds[variable]
    if (
        field.dims != ("time", "latitude", "longitude")
        or field.attrs.get("units") != SURFACE[variable][1]
        or ds.attrs.get("source_variable") != SURFACE[variable][0]
        or ds.attrs.get("spatial_alignment_mode") != "native_grid_subset"
        or ds.attrs.get("temporal_semantics") != "instantaneous_analysis"
        or ds.attrs.get("resampling") != "none"
        or ds.attrs.get("resolution_degrees") != 0.25
    ):
        raise ValueError(f"Unexpected ERA5 grid, units or time support for {variable}")
    t = field.time.values
    if (
        t.dtype.kind != "M"
        or np.isnat(t).any()
        or not np.array_equal(t, t.astype("datetime64[h]"))
        or not (t[1:] > t[:-1]).all()
        or (t < np.datetime64(interval[0])).any()
        or (t >= np.datetime64(interval[1])).any()
    ):
        raise ValueError("Invalid ERA5 hourly axis or catalog interval")
    return field, t


def _analysis_records(path, variable, grid, interval, start, end):
    import numpy as np
    import xarray as xr

    with xr.open_zarr(path, consolidated=False, chunks=None) as ds:
        field, t = _analysis_field(ds, variable, interval)
        indices = _node_in_store(ds, grid)
        if indices is None:
            return None
        first, last = t.searchsorted([np.datetime64(start), np.datetime64(end)])
        values = field.isel(**indices, time=slice(first, last)).values
        rows = []
        for instant, raw in zip(t[first:last], values, strict=True):
            utc = np.datetime_as_string(instant, unit="s", timezone="UTC")
            valid = bool(np.isfinite(raw))
            rows.append(
                {
                    "date": str(utc[:10]),
                    "utc": str(utc),
                    "hour_utc": int(utc[11:13]),
                    "value": float(raw) if valid else None,
                    "valid": int(valid),
                    "total": 1,
                }
            )
        return rows


def read_era5(roots, aoi, start, end, requested):
    """Slice a node before loading hourly values. Never materialize or interpolate missing hours."""
    columns = ["variable", "product", "path", "start", "end_exclusive"]
    data = [(root, row) for root in roots for row in _catalog(root, columns)]
    grid = _global_node(aoi)
    since, until = (datetime.fromisoformat(s).replace(tzinfo=None) for s in (start, end))
    expected = int((until - since).total_seconds() // 3600)
    result = {}
    for key in sorted(requested):
        if not key.startswith("era5."):
            continue
        variable = key.split(".")[1]
        records = []
        intersects = covered = False
        for root, row in data:
            if row["product"] != "surface" or row["variable"] != variable:
                continue
            left, right = _analysis_time(row["start"]), _analysis_time(row["end_exclusive"])
            if left >= right:
                raise ValueError("Invalid ERA5 product interval")
            if left >= until or right <= since:
                continue
            intersects = True
            path = root / Path(row["path"])
            if ".." in path.parts or not path.is_relative_to(root) or path.resolve() != path:
                raise ValueError("ERA5 product must stay inside its registered root")
            rows = _analysis_records(path, variable, grid, (left, right), since, until)
            if rows is not None:
                covered = True
                records.extend(rows)
        if intersects and not covered:
            result[key] = {"status": "outside_grid"}
            continue
        if len({r["utc"] for r in records}) != len(records):
            raise ValueError("Duplicate ERA5 analysis hour. Register one product version per node.")
        records.sort(key=lambda r: r["utc"])
        result[key] = {
            "unit": SURFACE[variable][1],
            "support": "hourly surface analysis",
            "grid": grid,
            "expected_hours": expected,
            "missing_hours": expected - len(records),
            "records": records,
        }
    return result
