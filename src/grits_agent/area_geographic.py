"""Read native geographic windows. Product checks are shared with the point readers."""

from datetime import datetime

import numpy as np

from . import geographic as geo
from .area_grid import MAX_CELLS, NoCentres, clip
from .native import OutsideGrid
from .series import utc_day


def _window(out, key, x, y, step):
    try:
        w = clip(out.geometry, x, y, step)
    except NoCentres:
        out.status[key] = "no_centres"
    except OutsideGrid:
        out.status.setdefault(key, "outside_grid")
    else:
        out.status[key] = "no_record"
        return w


def night(out, root, keys):
    from nltgrits.blackmarble import STEP, N
    from nltgrits.metadata import open_decoded_tile

    (key,) = geo.catalog_keys("ntl", root)
    if key not in keys:
        return
    product = "VNP46" + key[-2:].upper()
    name, _ = geo.NIGHT[product]
    for tile in sorted({r["tile_id"] for r in geo._catalog(root, ["tile_id"])}):
        with open_decoded_tile(root, tile) as ds:
            geo._check_ntl(ds, product, name)
            offset = (np.arange(N) + 0.5) * STEP
            x, y = ds.x.values, ds.y.values
            if not np.allclose(x, int(tile[1:3]) * 10 - 180 + offset, rtol=0, atol=1e-8) or not np.allclose(
                y, 90 - int(tile[4:]) * 10 - offset, rtol=0, atol=1e-8
            ):
                raise ValueError("Unexpected Black Marble coordinates")
            w = _window(out, key, x, y, STEP)
            if w is None:
                continue
            ys, xs = w.slices
            dates = ds.time.values.astype("datetime64[D]")
            indices = np.flatnonzero((dates >= np.datetime64(out.start)) & (dates < np.datetime64(out.end)))
            for i in indices:
                part = ds.isel(y=ys, x=xs, time=int(i))
                values = part[name].values
                valid = geo._night_mask(part, product, values)
                a, b = part.time_bounds.values.astype("datetime64[D]")
                out.emit(
                    key,
                    w,
                    str(dates[i]),
                    values,
                    valid,
                    period_start=str(a),
                    period_end_exclusive=str(b),
                    source_tile=tile,
                    band=name,
                    processing=ds.attrs["processing_signature"],
                )


def thermal(out, root, keys):
    key = "s3.lst"
    z, grid, catalog = geo._s3_grid(root)
    w = _window(out, key, grid.lon, grid.lat, 0.01)
    if w is None:
        return
    ys, xs = w.slices
    for row in sorted(catalog, key=lambda r: r["start"]):
        stamp = utc_day(row["start"])
        if not out.start <= stamp < out.end:
            continue
        i = row["observation"]
        layers = {
            k: z[k][i, ys, xs] for k in ("lst_k", "valid", "covered", "day", "qa_reason", "uncertainty_k")
        }
        for key_mask in ("valid", "covered", "day"):
            if not np.isin(layers[key_mask], [0, 1]).all():
                raise ValueError("Invalid SLSTR binary mask")
            layers[key_mask] = layers[key_mask].astype(bool)
        valid, covered = layers["valid"], layers["covered"]
        if not np.array_equal(valid, covered & (layers["qa_reason"] == 0)) or not (
            np.isfinite(layers["lst_k"][valid]).all() and np.isfinite(layers["uncertainty_k"][valid]).all()
        ):
            raise ValueError("Inconsistent SLSTR coverage, quality or units")
        phases = [("day", layers["day"]), ("night", ~layers["day"])]
        if not (covered & w.inside).any():
            phases = [("uncovered", covered)]
        for phase, mask in phases:
            if phase != "uncovered" and not (mask & covered & w.inside).any():
                continue
            out.emit(
                key,
                w,
                stamp,
                layers["lst_k"],
                valid,
                covered=covered & mask,
                phase=phase,
                source_grid=[grid.west, grid.south],
                platform=row["platform"],
                start_utc=row["start"],
                end_utc=row["end"],
                synthetic=z.attrs["synthetic"],
                timeliness=z.attrs["timeliness"],
            )


def weather(out, root, keys):
    import xarray as xr

    geo.catalog_keys("era5", root)
    since, until = map(datetime.fromisoformat, (out.start, out.end))
    catalog = geo._catalog(root, ["variable", "product", "path", "start", "end_exclusive"])
    for r in sorted(catalog, key=lambda r: r["start"]):
        key = "era5." + r["variable"]
        if r["product"] != "surface" or key not in keys:
            continue
        left, right = geo._analysis_time(r["start"]), geo._analysis_time(r["end_exclusive"])
        if left >= right:
            raise ValueError("Invalid ERA5 product interval")
        if left >= until or right <= since:
            continue
        path = root / r["path"]
        if not path.is_relative_to(root) or path.resolve() != path:
            raise ValueError("External ERA5 product")
        with xr.open_zarr(path, consolidated=False, chunks=None) as ds:
            field, t = geo._analysis_field(ds, r["variable"], (left, right))
            geo._node_in_store(ds, None)
            lon = (ds.longitude.values + 180) % 360 - 180
            lat = ds.latitude.values
            # The global longitude axis can wrap through zero. Retain the original node values.
            order = np.argsort(lon)
            iy = np.argsort(-lat)
            west, _, east, _ = out.geometry.bounds
            order = order[(lon[order] >= west - 0.25) & (lon[order] <= east + 0.25)]
            if not order.size:
                out.status.setdefault(key, "outside_grid")
                continue
            w = _window(out, key, lon[order], lat[iy], 0.25)
            if w is None:
                continue
            ys, xs = w.slices
            first, last = t.searchsorted([np.datetime64(since), np.datetime64(until)])
            block = max(1, MAX_CELLS // w.inside.size)
            for a in range(first, last, block):
                b = min(last, a + block)
                values = field.isel(time=slice(a, b), latitude=iy[ys], longitude=order[xs]).values
                for instant, data in zip(t[a:b], values, strict=True):
                    utc = str(np.datetime_as_string(instant, unit="s", timezone="UTC"))
                    out.emit(key, w, utc[:10], data, np.isfinite(data), utc=utc, hour_utc=int(utc[11:13]))
