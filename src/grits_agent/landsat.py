"""Read committed Landsat-GRiTS scene stores in their native (time, band, x, y) order."""

import json
from functools import partial

from .native import OutsideGrid, _summary, _window

L2 = {"landsat.red", "landsat.ndvi"}
MSS = {"landsat.mss_red_dn"}
PRODUCTS = {"tm-l2": L2, "etm-l2": L2, "oli-l2": L2, "mss-l1": MSS}


def stores(root):
    """Accept a single store with its sidecars, or the known layouts under one tile."""
    candidates = (
        [(root, None)]
        if (root / ".zattrs").is_file()
        else [(root / p / ("60m.zarr" if keys == MSS else "30m.zarr"), p) for p, keys in PRODUCTS.items()]
    )
    found = []
    for path, expected in candidates:
        if path.resolve() != path:
            raise ValueError("Expected local Landsat stores inside the tile")
        if not path.is_dir():
            continue
        attrs = path / ".zattrs"
        ledger = path.with_name(path.name + ".commits.json")
        provenance = path.with_name(path.name + ".provenance")
        if any(p.resolve() != p for p in (attrs, ledger, provenance)) or not ledger.is_file():
            raise ValueError("Expected a local Landsat commit ledger and sidecars")
        meta = json.loads(attrs.read_text(encoding="utf-8"))
        product = meta["contract"]["product"]
        if product not in PRODUCTS or (expected and expected != product):
            raise ValueError("Expected a TM/ETM+/OLI L2 or MSS L1 store")
        found.append((path, meta, PRODUCTS[product]))
    if not found:
        raise ValueError("Register a committed Landsat .zarr or its MGRS tile directory")
    return found


def _band(z, groups, indices, x, y, kind, name):
    import numpy as np

    group, spec = z[kind], groups[kind]

    index = [b.name for b in spec].index(name)
    band = spec[index]
    data = group["data"].oindex[indices, index, x, y]
    valid = group["valid"].oindex[indices, index, x, y]
    present = group["present"].oindex[indices, index]
    for key in ("scale", "offset"):
        if not np.all(group[key].oindex[indices, index][present] == getattr(band, key)):
            raise ValueError("Unexpected Landsat calibration")
    valid &= present[:, None, None]
    if band.nodata is not None:
        valid &= data != band.nodata
    if band.kind == "surface_reflectance":
        data = data.astype(float) * band.scale + band.offset
        valid &= (data >= 0) & (data <= 1)
    return data, valid


def read_landsat(root, aoi, start, end, requested, tile, *, region=None):
    import numpy as np
    from landsat_grits.bands import PRODUCTS as SPECS
    from landsat_grits.grid import GridSpec
    from landsat_grits.observations import read_observations
    from landsat_grits.storage import SceneStore

    results = {}
    empty = set()
    for path, meta, keys in stores(root):
        keys = keys & requested
        if not keys:
            continue
        contract = meta["contract"]
        product = contract["product"]
        mss = product == "mss-l1"
        grid = GridSpec.from_dict(meta["grid"])
        if grid.resolution != (60 if mss else 30):
            raise ValueError("Unexpected Landsat pixel size")
        if tile and tile != grid.tile_id:
            continue
        try:
            w = _window(grid, dict(aoi, window_m=0) if mss else aoi, region=region)
        except OutsideGrid as exc:
            if region is not None:
                from .area_grid import NoCentres

                if isinstance(exc, NoCentres):
                    empty.update(keys)
            continue
        for key in sorted(keys):
            group = results.setdefault(
                key,
                {
                    "unit": "DN" if mss else "1",
                    "support": "MSS L1 scene, centre cell" if mss else "L2 surface reflectance scene",
                    "tile": grid.tile_id,
                    "grid": w,
                    "records": [],
                },
            )
            if region is None and (group["grid"] != w or group["tile"] != grid.tile_id):
                raise ValueError("Landsat scenes are on different grids")
        # The pinned producer's read-only open checks the full grid, bands and commit lengths.
        # Do not call list_scenes here. It creates a lock file even for immutable snapshots.
        store = SceneStore(path, SPECS[product], grid, chunk=contract["chunk"])
        z, commits = store._open(recover=False)
        scenes = [r for r in read_observations(path, z, commits) if start <= r["time"][:10] < end]
        if any(
            r["platform"] not in store.product.platforms or r["collection"] != store.product.collection
            for r in scenes
        ):
            raise ValueError("Unexpected Landsat platform or collection")
        if not scenes:
            continue
        if region is not None:
            from .area_grid import MAX_CELLS

            y, x = w["region"].slices
            block = max(1, MAX_CELLS // w["region"].inside.size)
        else:
            x = slice(w["col"], w["col"] + w["size"])
            y = slice(w["row"], w["row"] + w["size"])
            block = len(scenes)
        for first in range(0, len(scenes), block):
            subset = scenes[first : first + block]
            indices = [r["index"] for r in subset]
            band = partial(_band, z, store.groups, indices, x, y)

            red, valid = band("optical", "red")
            pixel, pixel_ok = band("qa", "qa_pixel")
            saturation, sat_ok = band("qa", "qa_radsat")
            valid &= pixel_ok & sat_ok & (saturation == 0) & ((pixel & (1 if mss else 63)) == 0)
            values = {"landsat.mss_red_dn" if mss else "landsat.red": (red, valid)}
            if "landsat.ndvi" in keys:
                nir, nir_ok = band("optical", "nir08")
                total = nir + red
                ratio = np.divide(nir - red, total, out=np.zeros_like(red), where=total > 0)
                values["landsat.ndvi"] = (ratio, valid & nir_ok & (total > 0))
            if store._read_commits() != commits:
                raise ValueError("Landsat archive changed during the query")
            for key in sorted(keys):
                data, mask = values[key]
                for i, scene in enumerate(subset):
                    meta = {
                        "utc": scene["time"],
                        "id": scene["scene_id"],
                        "product": product,
                        "platform": scene["platform"],
                    }
                    stamp = scene["time"][:10]
                    if region is not None:
                        # Landsat arrays use x, y. All output arrays use north-up y, x.
                        region.emit(
                            key,
                            w["region"],
                            stamp,
                            data[i].T,
                            mask[i].T,
                            tile=grid.tile_id,
                            source_track=scene["track"],
                            **meta,
                        )
                    else:
                        results[key]["records"].append(
                            _summary(stamp, data[i], mask[i], track=scene["track"], **meta)
                        )
    for key in requested:
        if key.startswith("landsat."):
            results.setdefault(key, {"status": "no_centres" if key in empty else "outside_grid"})
    for group in results.values():
        if "records" in group:
            group["records"].sort(key=lambda row: row["utc"])
    return results
