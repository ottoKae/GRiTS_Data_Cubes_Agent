"""Small read-only windows on published grids. Install the matching optional readers."""

import json
from types import SimpleNamespace

from .series import utc_day


class SelectionRequired(ValueError):
    """More than one grid or track can supply the requested point."""

    def __init__(self, field, choices):
        self.field = field
        self.choices = sorted(choices)
        super().__init__(f"Choose {field} from {self.choices}")


class OutsideGrid(ValueError):
    """No full window is present on this grid."""


def _window(grid, aoi, *, region=None):
    if region is not None:
        from .area_grid import projected

        w = projected(grid, region.geometry)
        return {"region": w, "row": w.row, "col": w.col, "pixel_m": w.step}

    from affine import Affine
    from rasterio.crs import CRS
    from rasterio.transform import rowcol
    from rasterio.warp import transform
    from rasterio.windows import Window
    from rasterio.windows import bounds as window_bounds

    crs = CRS.from_user_input(grid.crs)
    tf = Affine(*grid.transform)
    if (
        not crs.is_projected
        or crs.linear_units_factor[1] != 1
        or tf.a <= 0
        or tf.b != 0
        or tf.d != 0
        or tf.a != -tf.e
    ):
        raise ValueError("Expected a north-up grid with square metre-based pixels")
    n = aoi["window_m"] / tf.a if aoi["window_m"] else 1.0
    if not n.is_integer() or n > 101 or int(n) % 2 != 1:
        raise ValueError("Width must cover an odd number of cells, at most 101 per side")
    n = int(n)
    x, y = transform("EPSG:4326", crs, [aoi["lon"]], [aoi["lat"]])
    r, c = rowcol(tf, x[0], y[0])
    r, c = int(r) - n // 2, int(c) - n // 2
    if r < 0 or c < 0 or c + n > grid.width or r + n > grid.height:
        raise OutsideGrid("Window is outside this tile or crosses its edge")
    bounds = window_bounds(Window(c, r, n, n), tf)
    return {"crs": crs.to_string(), "bounds": list(bounds), "row": r, "col": c, "size": n, "pixel_m": tf.a}


def _tile(entries, aoi, tile, region=None):
    """Select by declared geometry once per grid, never by the order of a catalog."""
    choices = set()
    empty = None
    seen = set()
    for row in entries:
        if tile and tile != row.tile_id:
            continue
        key = (row.tile_id, row.grid_id)
        if key in seen:
            continue
        seen.add(key)
        try:
            _window(row, aoi, region=region)
        except OutsideGrid as exc:
            if region is not None:
                from .area_grid import NoCentres

                if isinstance(exc, NoCentres):
                    empty = exc
            continue
        choices.add(row.tile_id)
    if not choices:
        if empty is not None:
            raise empty
        raise OutsideGrid("No matching tile covers the entire window")
    if len(choices) > 1:
        raise SelectionRequired("tile", choices)
    return choices.pop()


def _summary(stamp, data, valid, **metadata):
    import numpy as np

    if data.shape != valid.shape or not data.size:
        raise ValueError("Invalid native window")
    mask = valid & np.isfinite(data)
    n = int(mask.sum())
    value = float(np.median(data[mask])) if 5 * n >= 4 * data.size else None
    return dict(date=stamp, value=value, valid=n, total=int(data.size), **metadata)


def _radar(root, aoi, start, end, requested, tile, track, *, region=None):
    from grits_resolver import S1GRiTSResolver

    reader = S1GRiTSResolver(root)
    entries = [e for e in reader.monthly if track is None or track == e.track_key]
    tile = _tile(entries, aoi, tile, region)
    matches = [
        pair
        for pair in reader.tracks(tile, product_type="smonthly")
        if track is None or pair.track_key == track
    ]
    if len(matches) > 1:
        raise SelectionRequired("track", {p.track_key for p in matches})
    if not matches:
        raise ValueError("Choose one S1 monthly track and tile explicitly")
    (pair,) = matches
    if region is not None:
        from .area_projected import radar

        radar(region, pair, requested, tile)
        return
    grid = _window(pair.dynamic, aoi)
    n = grid["size"]
    data, valid, months = reader.read_monthly(
        pair,
        grid["row"] + n // 2,
        grid["col"] + n // 2,
        patch_size=n,
        bands=("VV_dB", "VH_dB"),
    )
    if len(months) != len(set(months)):
        raise ValueError("Duplicate S1 months on this track")
    for b, name in enumerate(("s1.vv", "s1.vh")):
        if name in requested:
            rows = [
                _summary(str(m) + "-01", data[b, i], valid[i])
                for i, m in enumerate(months)
                if start <= str(m) + "-01" < end
            ]
            yield (
                name,
                {
                    "unit": "dB",
                    "support": "calendar month",
                    "track": pair.track_key,
                    "tile": tile,
                    "grid": grid,
                    "records": rows,
                },
            )


def _optical(roots, aoi, start, end, tile, root_map, *, region=None):
    import numpy as np
    from grits_resolver import load_catalog
    from grits_resolver.s2_quality import QualityCompanion
    from grits_resolver.spatial import TargetWindow, read_aligned_variables, read_aligned_window
    from rasterio.enums import Resampling

    if "scl" not in roots:
        raise ValueError("S2 NDVI requires a matching SCL registration")
    entries = load_catalog(roots["s2"], "sentinel-2", root_map=root_map)
    tile = _tile((e for e in entries if e.zarr_group == "10m"), aoi, tile, region)
    companion = QualityCompanion(roots["s2"], roots["scl"], entries, root_map=root_map)
    result = {"unit": "1", "support": "scene", "tile": tile, "records": []}
    seen = set()
    for entry in entries:
        if entry.tile_id != tile or entry.zarr_group != "10m":
            continue
        item = entry.row
        stamp = str(item["datetime"])
        day = utc_day(stamp)
        if not start <= day < end:
            continue
        identity = (item["source_collection"], item["item_id"])
        if identity in seen:
            raise ValueError("Duplicate S2 item")
        seen.add(identity)
        pair = companion.scene(tile, item["item_id"], collection=item["source_collection"])
        grid = pair.spectral_10m
        w = _window(grid, aoi, region=region)
        signature = w["region"].grid if region is not None else w
        if signature != result.setdefault("grid", signature):
            raise ValueError("S2 window changed during the series")
        height, width = w["region"].inside.shape if region is not None else (w["size"], w["size"])
        win = TargetWindow(w["row"], w["col"], height, width)
        names = ["red", "nir_broad"]
        raw = read_aligned_variables(
            grid,
            grid,
            names,
            time_index=pair.spectral_10m_index,
            window=win,
            resampling=dict.fromkeys(names, Resampling.nearest),
        )
        scl = read_aligned_window(
            pair.quality_20m,
            grid,
            "scl",
            time_index=pair.quality_20m_index,
            window=win,
            resampling=Resampling.nearest,
        )
        valid = np.isin(scl, [4, 5, 6])
        assets = json.loads(item["source_assets_json"])
        bands = []
        for key, asset in zip(names, ("red", "nir"), strict=True):
            meta = assets[asset]["raster:bands"][0]
            dn = raw[key].astype(float)
            x = dn * meta["scale"] + meta["offset"]
            valid &= (dn != meta["nodata"]) & np.isfinite(x) & (x >= 0)
            bands.append(x)
        red, nir = bands
        valid &= red + nir > 0
        values = np.divide(nir - red, nir + red, out=np.full_like(red, np.nan), where=valid)
        companion.ensure_current(pair)
        meta = {"utc": stamp, "collection": identity[0], "id": identity[1]}
        if region is not None:
            region.emit("s2.ndvi", w["region"], day, values, valid, tile=tile, **meta)
        else:
            result["records"].append(_summary(day, values, valid, **meta))
    return result


def _hls(root, aoi, start, end, tile, *, region=None):
    import numpy as np
    import zarr

    z = zarr.open_group(str(root), mode="r", use_consolidated=False)
    meta = z.attrs
    if meta["product_type"] != "monthly" or (tile and tile != meta["tile_id"]):
        raise ValueError("Expected an HLS monthly tile")
    grid = SimpleNamespace(**{k: meta[k] for k in ("transform", "crs", "width", "height")})
    w = _window(grid, aoi, region=region)
    if z["time"].attrs.get("units") != "nanoseconds since 1970-01-01":
        raise ValueError("Unexpected HLS time units")
    stamps = z["time"][:].astype("datetime64[ns]")
    times = stamps.astype("datetime64[M]")
    if (
        w["pixel_m"] != 30
        or np.isnat(times).any()
        or len(set(times)) != len(times)
        or not np.array_equal(times.astype("datetime64[ns]"), stamps)
        or any(
            z[key].shape != (len(times), grid.height, grid.width)
            for key in ("NDVI", "valid_obs", "data_source")
        )
    ):
        raise ValueError("Invalid HLS geometry or time axis")
    r, c = w["row"], w["col"]
    h, width = w["region"].inside.shape if region is not None else (w["size"], w["size"])
    rows = []
    for i, month in enumerate(times):
        date = str(month) + "-01"
        if start <= date < end:
            x = z["NDVI"][i, r : r + h, c : c + width]
            count = z["valid_obs"][i, r : r + h, c : c + width]
            source = z["data_source"][i, r : r + h, c : c + width]
            mask = (count >= max(1, int(meta["min_valid_pixels"]))) & np.isin(source, [1, 2, 3])
            mask &= np.abs(x) <= 1
            if region is not None:
                region.emit("hls.ndvi", w["region"], date, x, mask, tile=meta["tile_id"])
            else:
                rows.append(_summary(date, x, mask))
    return {"unit": "1", "support": "monthly NDVI grid", "tile": meta["tile_id"], "grid": w, "records": rows}


def _s5p(root, aoi, start, end):
    import numpy as np
    from s5p_grits.query import read_window

    band = "tropospheric_NO2_column_number_density"
    result = {"unit": "mol m-2", "support": "OFFL observation, centre cell only", "band": band, "records": []}
    try:
        catalog = root if root.is_file() else root / "catalog.parquet"
        data_root = catalog.parent.parent if catalog.parent.name == "catalog" else catalog.parent
        ds = read_window(
            catalog,
            "no2",
            data_root=data_root,
            band=band,
            start=start,
            end=end,
            point=(aoi["lon"], aoi["lat"]),
            size=1,
        )
    except ValueError as exc:
        if str(exc).startswith("No catalog observations intersect"):
            return result
        raise
    if ds.data.attrs["units"] != result["unit"]:
        raise ValueError("Unexpected NO2 units")
    result["synthetic"] = bool(ds.attrs.get("synthetic", False))
    result["grid"] = {
        "crs": "EPSG:4326",
        "lon": ds.longitude.item(),
        "lat": ds.latitude.item(),
        "spacing_deg": 0.01,
    }
    for i, t in enumerate(ds.time.values):
        if ds.covered_mask.values[i].any():
            stamp = np.datetime_as_string(t, unit="ms", timezone="UTC")
            result["records"].append(
                _summary(
                    str(stamp[:10]),
                    ds.data.values[i],
                    ds.valid_mask.values[i],
                    utc=str(stamp),
                    id=str(ds.system_index.values[i]),
                )
            )
    return result


def query(roots, aoi, start, end, requested, *, tile, track, root_map):
    results = {}
    for kind in sorted({v.split(".")[0] for v in requested}):
        try:
            if kind == "s1":
                results.update(_radar(roots["s1"], aoi, start, end, requested, tile, track))
            elif kind == "s2":
                results["s2.ndvi"] = _optical(roots, aoi, start, end, tile, root_map)
            elif kind == "hls":
                results["hls.ndvi"] = _hls(roots["hls"], aoi, start, end, tile)
            elif kind == "s5p":
                results["s5p.no2"] = _s5p(roots["s5p"], aoi, start, end)
            elif kind == "landsat":
                from .landsat import read_landsat

                results.update(read_landsat(roots[kind], aoi, start, end, requested, tile))
            elif kind in ("ntl", "s3", "era5"):
                from .geographic import read_batches

                try:
                    results.update(read_batches(kind, roots[kind], aoi, start, end, requested))
                except ImportError:
                    from .batches import worker

                    args = [list(map(str, roots[kind])), aoi, start, end, sorted(requested)]
                    results.update(worker(kind, "read", args))
        except OutsideGrid:
            for key in requested:
                if key.startswith(kind + "."):
                    results[key] = {"status": "outside_grid"}
        except SelectionRequired as exc:
            for key in requested:
                if key.startswith(kind + "."):
                    results[key] = {"status": "needs_selection", "field": exc.field, "choices": exc.choices}
    return results
