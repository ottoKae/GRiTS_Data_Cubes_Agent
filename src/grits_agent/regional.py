"""Coordinate explicit polygon selections across independently registered sources."""

import json
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from . import acquisition, area_geographic, area_store, areas, native
from .area_grid import NoCentres
from .client import _check, _day, _s2_issue
from .geographic import NIGHT
from .point_cube import _local

SUPPORT = {
    "s1": "calendar month on the selected track",
    "s2": "L2A scene with SCL",
    "hls": "monthly NDVI",
    "landsat": "Collection 2 scene",
    "s3": "SLSTR overpass and phase",
    "era5": "hourly surface analysis",
}


def _inputs(client, area, start, end, variables, tile, track):
    import re

    from .online import TRACK, cat

    if _day(start) >= _day(end):
        raise ValueError("Start must precede the exclusive end")
    if tile is not None and not re.fullmatch(cat.MGRS, tile):
        raise ValueError("Use a valid MGRS tile")
    if track is not None and (not re.fullmatch(TRACK, track) or (tile and track[:5] != tile)):
        raise ValueError("Specify a matching S1 track")
    folder = client._index()
    if not folder.is_dir():
        raise ValueError("Initialize the workspace first")
    if not isinstance(area, dict):
        raise TypeError("Use a WGS84 region")
    area = areas.geojson(area)
    if variables is None:
        sources = client._inventory()
        keys = {k for source in area_store.ORIGINS for k in (sources.get(source) or ())}
        for _, e in area_store.registrations(folder, areas.describe(area)["region_id"]):
            keys.update(e["variables"])
        variables = sorted(keys)
    if (
        not isinstance(variables, (list, tuple))
        or not variables
        or any(not isinstance(v, str) for v in variables)
        or len(set(variables)) != len(variables)
        or any(k not in acquisition.PRODUCTS or k.split(".")[0] not in area_store.ORIGINS for k in variables)
    ):
        raise ValueError("Choose distinct regional variables from S1, S2, HLS, Landsat, NTL, S3 or ERA5")
    return folder, area, variables


def _extract(client, roots, out, keys, tile, track):
    from .landsat import read_landsat

    for source in sorted({k.split(".")[0] for k in keys} & roots.keys()):
        requested = {k for k in keys if k.startswith(source + ".")} & _check(source, roots[source])
        if not requested:
            continue
        if source == "s2" and (issue := _s2_issue(roots)):
            out.status["s2.ndvi"] = issue
            continue
        first = len(out.rows)
        try:
            if source in ("ntl", "s3", "era5"):
                reader = {
                    "ntl": area_geographic.night,
                    "s3": area_geographic.thermal,
                    "era5": area_geographic.weather,
                }[source]
                for root in roots[source]:
                    reader(out, root, requested)
                continue
            args = ({}, out.start, out.end)
            if source == "s1":
                list(native._radar(roots[source], *args, requested, tile, track, region=out))
            elif source == "s2":
                native._optical(roots, *args, tile, client._root_map(roots, requested), region=out)
            elif source == "hls":
                native._hls(roots[source], *args, tile, region=out)
            else:
                result = read_landsat(roots[source], *args, requested, tile, region=out)
                for key, group in result.items():
                    if group.get("status"):
                        out.status[key] = group["status"]
            for k in requested:
                out.status.setdefault(k, "no_record")
        except (native.OutsideGrid, native.SelectionRequired) as exc:
            if len(out.rows) != first:
                raise
            if isinstance(exc, native.SelectionRequired):
                state = {"status": "needs_selection", "field": exc.field, "choices": exc.choices}
            else:
                state = "no_centres" if isinstance(exc, NoCentres) else "outside_grid"
            out.status.update(dict.fromkeys(requested, state))


def _series(records, keys, status, start, end):
    groups = {}
    for key in keys:
        data = [row for row in records if row["variable"] == key]
        if not data:
            state = status.get(key, "missing_input")
            groups[key] = state if isinstance(state, dict) else {"status": state}
            continue
        source = key.split(".")[0]
        product, _, unit = acquisition.PRODUCTS[key]
        support = NIGHT[product][1] if source == "ntl" else SUPPORT[source]
        group = groups[key] = {
            "unit": unit,
            "support": support,
            "grids": {},
            "records": [],
            "statistic": area_store.RULE,
        }
        for field in ("tile", "track"):
            choices = sorted({r[field] for r in data if r[field]})
            if len(choices) > 1:
                groups[key] = {"status": "needs_selection", "field": field, "choices": choices}
                break
            if choices:
                group[field] = choices[0]
        if groups[key] is not group:
            continue
        ids = set()
        variants = set()
        for row in sorted(data, key=lambda r: (r["stamp"], r["grid_id"], r["identity"])):
            if row["unit"] != unit or row["identity"] in ids:
                raise ValueError("Duplicate or incompatible regional measurement")
            ids.add(row["identity"])
            meta = json.loads(row["metadata"])
            variants.add((meta.get("synthetic"), meta.get("timeliness"), meta.get("processing")))
            if meta.get("synthetic"):
                group["synthetic"] = True
            for name in ("tile", "track"):
                if row[name]:
                    meta[name] = row[name]
            ref = row["grid_id"]
            group["grids"][ref] = json.loads(row["grid"])
            group["records"].append(
                {**meta, **{k: row[k] for k in ("date", "grid_id", "valid", "covered", "total", "value")}}
            )
        if len(variants) > 1:
            raise ValueError("Incompatible processing or synthetic status within this region")
        if source == "era5":
            hours = (date.fromisoformat(end) - date.fromisoformat(start)).days * 24
            group.update(expected_hours=hours, missing_hours=hours - len({r["stamp"] for r in data}))
        accepted = sum(r["value"] is not None for r in data)
        incomplete = (
            accepted < len(data)
            or group.get("missing_hours")
            or any(g["scope"] != "region" for g in group["grids"].values())
        )
        group.update(
            returned=len(data),
            accepted=accepted,
            rejected=len(data) - accepted,
            status="rejected" if not accepted else "partial" if incomplete else "pass",
        )
    return groups


def _unbuilt(keys, start, end, intervals):
    """Fill time outside archived snapshots, without widening an exact point request."""
    windows = {}
    for key in keys:
        cursor = start
        for a, b in sorted(intervals.get(key, ())):
            if a > cursor:
                windows.setdefault((cursor, a), set()).add(key)
            cursor = max(cursor, b)
        if cursor < end:
            windows.setdefault((cursor, end), set()).add(key)
    return windows


def query(
    client,
    area,
    start,
    end,
    variables,
    tile,
    track,
    *,
    build=False,
    incremental=False,
    planning=False,
    online=False,
    inputs=None,
    receipt=None,
):
    folder, area, keys = _inputs(client, area, start, end, variables, tile, track)
    roots = client._roots() if inputs is None else inputs
    info = areas.describe(area)
    current = area_store.catalogues(roots, keys)
    if build:
        index = _local(folder / "areas")
        index.mkdir(mode=0o700, exist_ok=True)
        with TemporaryDirectory(prefix=".build-", dir=index) as tmp:
            existing = {}
            if incremental:
                existing = {
                    r["identity"]: r
                    for r in area_store.rows(folder, info["region_id"], keys, start, end, tile, track)
                }
            out = area_store.Frames(area, start, end, path=Path(tmp) / "batch", existing=existing)
            _extract(client, roots, out, keys, tile, track)
            combined = [*existing.values(), *out.rows] if existing else out.rows
            summary = _series(combined, keys, out.status, start, end)
            for g in summary.values():
                g.pop("records", None)
            if not out.rows:
                if (
                    incremental
                    and existing
                    and not any(
                        isinstance(state, dict) and state.get("status") == "needs_selection"
                        for state in out.status.values()
                    )
                ):
                    return {"status": "unchanged", "aoi": info, "reused": len(existing), "series": summary}
                return {"status": "no_data", "aoi": info, "series": summary}
            if current != area_store.catalogues(roots, keys):
                raise ValueError("Source catalogue changed during the build")
            out.z.attrs["catalogues"] = current
            out.finish()
            batch = dict(area_store.publish(folder, out.path, job=receipt), series=summary)
            if incremental:
                batch["reused"] = out.reused
            return batch

    intervals = {}
    stored = list(
        area_store.rows(
            folder, info["region_id"], keys, start, end, tile, track, intervals=intervals, current=current
        )
    )
    cached = {r["variable"] for r in stored}
    # A new native batch may occupy a previously empty tile or hour in a
    # registered date range. Plans must check the current inventory.
    if planning:
        intervals.clear()
    registered = {r["identity"]: r for r in stored}
    fresh = []
    state = {}
    for (a, b), wanted in _unbuilt(keys, start, end, intervals).items():
        out = area_store.Frames(area, a, b)
        _extract(client, roots, out, wanted, tile, track)
        state.update(out.status)
        for row in out.rows:
            old = registered.get(row["identity"])
            if not area_store.consistent(old, row):
                fresh.append(row)
    direct = {r["variable"] for r in fresh}
    groups = _series(stored + fresh, keys, state, start, end)
    for key, g in groups.items():
        if "records" in g:
            g["origin"] = (
                "regional_and_native"
                if key in direct & cached
                else "regional_cube"
                if key in cached
                else "native_window"
            )
    result = {"mode": "regional", "aoi": info, "start": start, "end_exclusive": end, "series": groups}
    if planning:
        from .area_plan import build as build_plan

        return build_plan(result, area, roots.keys() | {k.split(".")[0] for k in cached}, tile, track, online)
    return result
