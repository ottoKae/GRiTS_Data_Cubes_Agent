"""Split catalogue work by source lattice and local time gaps, before any network request."""

import math

import numpy as np
import shapely

from . import acquisition
from .area_grid import clip
from .catalogues import _tile
from .native import OutsideGrid
from .online import MAX_WINDOWS


def _parts(geometry, source):
    west, south, east, north = geometry.bounds
    if source == "era5":
        try:
            w = clip(geometry, np.arange(-180, 180, 0.25), np.arange(90, -90.25, -0.25), 0.25)
        except OutsideGrid:
            return
        left, right = float(w.x[0]), float(w.x[-1])
        bottom, top = float(w.y[-1]), float(w.y[0])
        # NCSS requires a rectangle even when only one node is selected.
        if left == right:
            if right < 179.75:
                right += 0.25
            else:
                left -= 0.25
        if bottom == top:
            if top < 90:
                top += 0.25
            else:
                bottom -= 0.25
        yield {"subset_bounds": [left, bottom, right, top], "target_centres": int(w.inside.sum())}
        return
    size, count = (10, 2400) if source == "ntl" else (1, 100)
    cols = range(math.floor(west / size) * size, math.ceil(east / size) * size, size)
    rows = range(math.floor(south / size) * size, math.ceil(north / size) * size, size)
    if len(cols) * len(rows) > MAX_WINDOWS:
        raise ValueError("Split the region into at most 64 candidate source tiles")
    offset = (np.arange(count) + 0.5) * (size / count)
    for x in cols:
        for y in rows:
            try:
                w = clip(geometry, x + offset, y + size - offset, size / count)
            except OutsideGrid:
                continue
            yield {"source_grid": [x, y], "target_centres": int(w.inside.sum())}


def _matches(source, part, row):
    if source == "era5":
        return True
    x, y = part["source_grid"]
    if source == "ntl":
        return row["source_tile"] == _tile(x + 5, y + 5)
    return row["source_grid"] == part["source_grid"]


def build(result, area, registrations, tile, track, online):
    """An observation in one tile never fills an empty bin in its neighbour."""
    geometry = shapely.geometry.shape(area)
    groups = result["series"]
    fixed = {k.split(".")[0] for k in groups} & {"ntl", "s3", "era5"}
    raw = {k: g.get("records", []) for k, g in groups.items()}
    plan = acquisition.build(result, registrations, set(), tile, track, online=online)
    if not fixed:
        return plan
    plan["searches"] = [s for s in plan["searches"] if s["source"] not in fixed]
    for source in sorted(fixed):
        keys = [k for k in groups if k.startswith(source + ".")]
        parts = list(_parts(geometry, source))
        for key in keys:
            groups[key]["target_centres"] = sum(p["target_centres"] for p in parts)
            groups[key]["source_grids"] = len(parts)
            if not parts:
                groups[key]["next"] = "no_centres"
        for part in parts:
            selected = {}
            for key in keys:
                g = groups[key]
                if g.get("synthetic") or g["status"] in ("needs_selection", "unavailable"):
                    continue
                matches = [r for r in raw[key] if _matches(source, part, r)]
                if source == "era5" and any(r["total"] < part["target_centres"] for r in matches):
                    # An overlapping NCSS subset could duplicate hours already registered.
                    g["next"] = "review_spatial_coverage"
                    continue
                selected[key] = {"status": "pass" if matches else "missing_input", "records": matches}
            local = acquisition.build(
                dict(result, series=selected), registrations, set(), tile, track, online=online
            )
            for search in local["searches"]:
                plan["searches"].append(dict(search, **part))
                for key in search["variables"]:
                    groups[key]["next"] = local["series"][key]["next"]
    return plan


def configure(job, search, info):
    """Keep the polygon and properties local. The producer check point only selects an exact tile."""
    source = job["source"]
    job.update(region_id=info["region_id"], bounds=info["bounds"])
    if "target_centres" in search:
        job["target_centres"] = search["target_centres"]
    if source in ("ntl", "s3"):
        x, y = search["source_grid"]
        job["source_grid"] = [x, y]
        delta = 5 if source == "ntl" else 0.5
        lon, lat = x + delta, y + delta
        if source == "ntl":
            job["tile"] = _tile(lon, lat)
    elif source == "era5":
        job["subset_bounds"] = search["subset_bounds"]
        lon, lat = search["subset_bounds"][:2]
        job["spatial_scope"] = "native_node_subset"
    else:
        job["spatial_scope"] = "region_bbox"
        return
    job["verification_point"] = {"lon": lon, "lat": lat, "window_m": 0}
