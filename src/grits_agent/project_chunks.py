"""Deterministic work units for a project. Distinct grids and tracks stay distinct."""

from collections import defaultdict
from datetime import date
from itertools import pairwise
from math import ceil, floor, inf, nextafter

from . import acquisition, areas

# Conservative search envelopes, not new pixel grids. Monthly COG stacks need extra headroom.
SPAN = {"s1": 0.07, "hls": 0.07, "s2": 0.16, "landsat": 0.4}


def _cuts(start, stop, span):
    n = max(1, ceil((stop - start) / span - 1e-10))
    return [start, *(start + i * (stop - start) / n for i in range(1, n)), stop]


def parts(area, source):
    """Cut only large requests. Fixed geographic producers already partition by native tile."""
    import shapely

    geom = shapely.geometry.shape(area)
    w, s, e, n = geom.bounds
    if source in SPAN:
        x, y = (_cuts(a, b, SPAN[source]) for a, b in [(w, e), (s, n)])
    elif source in ("s3", "ntl"):
        size = 1 if source == "s3" else 10
        x, y = ([a, *range((floor(a / size) + 8) * size, ceil(b), 8 * size), b] for a, b in [(w, e), (s, n)])
    else:
        yield area
        return
    if len(x) == len(y) == 2:
        yield area
        return
    shapely.prepare(geom)
    for b, t in pairwise(y):
        for left, right in pairwise(x):
            # Shared edges belong to the east/north child. Avoid double-counting centres.
            box = shapely.box(
                left, b, nextafter(right, -inf) if right < e else right, nextafter(t, -inf) if t < n else t
            )
            if not geom.intersects(box):
                continue
            cut = geom.intersection(box)
            polygons = [g for g in shapely.get_parts(cut) if g.area > 0]
            if polygons:
                yield areas.geojson(shapely.geometry.mapping(shapely.union_all(polygons)))


def periods(start, end, source):
    first, stop = date.fromisoformat(start), date.fromisoformat(end)
    while first < stop:
        monthly = source in ("era5", "s3") and first.month < 12
        edge = (
            date(first.year, first.month + 1, 1)
            if monthly
            else (date(first.year + 1, 1, 1) if first.year != stop.year else stop)
        )
        last = min(stop, edge)
        yield first.isoformat(), last.isoformat()
        first = last


def groups(config):
    grouped = defaultdict(list)
    for k in config["variables"]:
        source = k.split(".")[0]
        grouped[source, acquisition.PRODUCTS[k][0]].append(k)
    for (source, _), keys in grouped.items():
        tile = config.get("tile") if source in SPAN else None
        track = config.get("track") if source == "s1" else None
        yield source, keys, tile, track


def chunks(config, area):
    for source, keys, tile, track in groups(config):
        for part in parts(area, source):
            for start, end in periods(config["start"], config["end"], source):
                yield {
                    "aoi": part,
                    "start": start,
                    "end": end,
                    "variables": keys,
                    "tile": tile,
                    "track": track,
                }


def choices(task, series):
    for group in series.values():
        if group["status"] == "needs_selection":
            key = group["field"]
            if key in ("tile", "track") and not task[key]:
                return [dict(task, **{key: value}) for value in group["choices"]]
    return []
