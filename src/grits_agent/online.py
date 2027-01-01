"""Resolve empty local bins against public catalogues without contacting a download endpoint."""

import hashlib
import json
import re
from datetime import UTC, datetime

from . import catalogues as cat
from .acquisition import PRODUCTS, _bounds, _empty_ranges, _slot

# The catalogue may report an entire granule even when the point worker reads only blocks.
SCOPE = {
    "ntl": ("NASA CMR", "native_10_degree_tile", "HDF5 files"),
    "s3": ("Planetary Computer", "intersects_1_degree_cell", "five SLSTR core files per NTC product"),
    "s1": ("NASA CMR", "point", "VV and VH TIFFs of intersecting OPERA bursts"),
    "hls": ("NASA CMR", "point", "whole HLS v2 L30 and S30 granules"),
    "s2": ("Earth Search", "point", "C1 L2A red, NIR and SCL assets"),
    "landsat": ("Planetary Computer", "point", "decoded full-scene bands and QA, reference only"),
    "era5": ("NCAR GDEX", "global_month", "global NetCDF files, reference only"),
    "s5p": ("Copernicus Data Space", "point", "OFFL NO2 L2 orbits, reference only for Earth Engine L3"),
}
TRACK = rf"{cat.MGRS}_(?:ASCENDING|DESCENDING)_TK(?:[1-9]|[1-9][0-9]|1[0-6][0-9]|17[0-5])"
MAX_WINDOWS = 64


def validate(aoi, variables, tile, track, job_id, max_mib):
    if not variables or any(v not in PRODUCTS for v in variables):
        raise ValueError("Specify native --variables from catalog list (plannable)")
    if "type" not in aoi and (aoi["window_m"] or aoi["lon"] == 180 or abs(aoi["lat"]) == 90):
        raise ValueError("Online lookup requires a point, longitude in [-180, 180) and latitude in (-90, 90)")
    if tile is not None and not re.fullmatch(cat.MGRS, tile):
        raise ValueError("Use an MGRS tile such as 49QHE")
    if track is not None and (not re.fullmatch(TRACK, track) or (tile and track[:5] != tile)):
        raise ValueError("Use a matching S1 track such as 49QHE_ASCENDING_TK11")
    if job_id is not None and not re.fullmatch("[0-9a-f]{24}", job_id):
        raise ValueError("Confirm exactly one job_id from the current online plan")
    if max_mib is not None and (job_id is None or type(max_mib) is not int or max_mib < 1):
        raise ValueError("Use a positive integer --max-mib with --confirm for a download")


def _records(job, point, cache):
    # A bbox search uses the complete extent. No single point represents the polygon.
    spatial = {"bounds": job["bounds"]} if job["spatial_scope"] == "region_bbox" else {}
    args = point.get("lon", 0), point.get("lat", 0), job["start"], job["end_exclusive"]
    assets = bool(job.get("point_cube") or job.get("area_cube"))
    source, tile = job["source"], job.get("tile")
    if source == "era5":
        yield from cat._ncar(job["variables"], args[2], args[3], cache)
    elif source == "s5p":
        yield from cat._offl(*args)
    elif source in ("s1", "hls", "ntl"):
        names = {"s1": ["OPERA_L2_RTC-S1_V1"], "hls": ["HLSL30", "HLSS30"]}.get(source, [job["product"]])
        for name in names:
            yield from cat._nasa(name, *args, tile, job.get("track"), point_cube=assets, **spatial)
    else:
        landsat = "landsat-c2-l1" if "MSS" in job["product"] else "landsat-c2-l2"
        collection = {"s2": cat.S2_COLLECTION, "s3": cat.S3_COLLECTION}.get(source, landsat)
        yield from cat._stac(
            collection, *args, tile, point_variables=job["variables"] if assets else (), **spatial
        )


def _windows(search, build):
    # NTL batches are annual. Bound low-rate NCSS work and avoid Cartesian month lists.
    for window in search["windows"]:
        start, end = window["start"], window["end_exclusive"]
        if search["source"] in ("s1", "hls") or (build and search["source"] in ("ntl", "era5")):
            for year in range(int(start[:4]) + 1, int(end[:4]) + 1):
                boundary = f"{year:04d}-01-01"
                if search["source"] == "era5":
                    boundary += "T00:00:00Z"
                if boundary < end:
                    yield start, boundary
                    start = boundary
        yield start, end


def _job(plan, search, start, end):
    source = search["source"]
    catalog, support, basis = SCOPE[source]
    job = {k: search[k] for k in ("source", "product", "variables", "revision")}
    job.update(start=start, end_exclusive=end, catalogue=catalog, spatial_scope=support, size_basis=basis)
    if source in ("s1", "s2", "landsat", "hls"):
        group = plan["series"][job["variables"][0]]
        if source == "s1":
            job["track"] = plan["track"] or group.get("track")
        job["tile"] = plan["tile"] or group.get("tile") or (job.get("track") or "")[:5] or None
        validate(plan["aoi"], job["variables"], job["tile"], job.get("track"), None, None)
    if plan["aoi"].get("type") == "region":
        from .area_plan import configure

        configure(job, search, plan["aoi"])
    elif source == "ntl":
        job["tile"] = cat._tile(plan["aoi"]["lon"], plan["aoi"]["lat"])
    return job


def _collect(job, point, cache):
    items = {}
    for row in _records(job, point, cache):
        key = row["id"]
        if not isinstance(key, str) or not key or items.setdefault(key, row) != row:
            raise cat.Incomplete("conflicting_items")
    rows = [items[k] for k in sorted(items)]
    if job["source"] == "ntl":
        unit = PRODUCTS[job["variables"][0]][1]
        if len({_slot(cat._utc(r["date"]).date(), unit) for r in rows}) != len(rows):
            raise cat.Incomplete("ambiguous_reprocessing")
    return rows


def _availability(job, dates):
    """Keep catalogue labels separate from local observations and their quality."""
    unit = PRODUCTS[job["variables"][0]][1]
    start, end = job["start"], job["end_exclusive"]
    first, stop = _bounds(start, end, unit)
    hits = {_slot(cat._utc(day).date(), unit) for day in dates}
    gaps = _empty_ranges(start, end, unit, first, stop, hits)
    job.update(candidate_bins=len(hits), unmatched_bins=stop - first - len(hits))
    if gaps:
        job["unmatched_windows"] = [{"start": a, "end_exclusive": b} for a, b in gaps[:12]]
        job["additional_windows"] = max(0, len(gaps) - 12)


def _summarize(job, rows):
    source = job["source"]
    dates = sorted({row["date"] for row in rows})
    status = "candidates" if rows else "no_matches"
    if source == "s5p":
        status = "reference_only"
    job.update(status=status, candidates=len(rows), distinct_dates=len(dates))
    if rows:
        job.update(first_date=dates[0], last_date=dates[-1])
    if source not in ("era5", "s5p"):
        _availability(job, dates)
    if source == "era5":
        job["candidate_hours"] = {
            key: sum(r["hours"] for r in rows if r["variable"] == key) for key in job["variables"]
        }
    if source in ("s2", "hls"):
        tiles = sorted({r["tile"] for r in rows})
        job["tile_options"] = {}
        for tile in tiles:
            sizes = [r["bytes"] for r in rows if r["tile"] == tile]
            job["tile_options"][tile] = {
                "candidates": len(sizes),
                "estimated_bytes": sum(sizes) if None not in sizes else None,
            }
        if len(tiles) == 1:
            job["tile"] = tiles[0]
    if source == "s1":
        tracks = sorted({r["track"] for r in rows})
        job["orbits"] = tracks
        if job["tile"] and len(tracks) == 1:
            job["track"] = f"{job['tile']}_{tracks[0]}"
    if source in ("era5", "landsat", "s5p"):
        job["reference_bytes"] = sum(r["reference_bytes"] for r in rows)
    job["known_bytes"] = sum(r["bytes"] or 0 for r in rows)
    complete = source != "s5p" and all(r["bytes"] is not None for r in rows)
    if len(job.get("tile_options", {})) > 1 or len(job.get("orbits", [])) > 1:
        complete = False
    job["estimated_bytes"] = job["known_bytes"] if complete else None


def _key(folder, plan, job, rows, files):
    # Bind the review to workspace, local evidence, exact candidate identities, pins and action.
    evidence = {k: plan[k] for k in ("aoi", "start", "end_exclusive", "tile", "track", "series")}
    payload = [str(folder), evidence, job, rows, files]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, allow_nan=False).encode()).hexdigest()[:24]


def lookup(plan, folder, job_id, max_mib, *, point_cube=False, build=False, region=None):
    from . import point_assets
    from .handoff import prepare, run

    if type(build) is not bool or (build and point_cube):
        raise ValueError("Choose one build mode")
    if build and any(key.startswith("s5p.") for key in plan["series"]):
        raise ValueError("S5P supports an inventory only. Review it without --build.")
    if type(point_cube) is not bool or (
        point_cube and any(key.split(".")[0] not in point_assets.HOSTS for key in plan["series"])
    ):
        raise ValueError("Point cubes support only S1, S2, HLS and Landsat")
    if (
        (point_cube or build)
        and any(key.startswith(("s1.", "hls.")) for key in plan["series"])
        and not (plan["start"].endswith("-01") and plan["end_exclusive"].endswith("-01"))
    ):
        raise ValueError("S1 and HLS builds require whole UTC months")
    jobs, cache, matched = [], {}, None
    for search in plan["searches"]:
        for start, end in _windows(search, build):
            if len(jobs) >= MAX_WINDOWS:
                raise ValueError("Shorten the request to at most 64 catalogue windows")
            jobs.append(_job(plan, search, start, end))

    for job in jobs:
        if build:
            job["build"] = True
        if point_cube or (build and job["source"] in point_assets.HOSTS):
            job["point_cube" if region is None else "area_cube"] = True
        anchor = job.get("verification_point", plan["aoi"])
        try:
            rows = _collect(job, anchor, cache)
        except (ValueError, LookupError, TypeError, OSError, OverflowError, AttributeError) as exc:
            reason = str(exc) if isinstance(exc, cat.Incomplete) else "invalid_response"
            job.update(status="incomplete", reason=reason, candidates=None, estimated_bytes=None)
            continue
        _summarize(job, rows)
        if job["status"] == "no_matches":
            continue
        if region is not None and not build:
            job["next"] = "review_with_build"
            continue
        if job.get("point_cube") or job.get("area_cube"):
            point_assets.describe(job, rows)
        files = prepare(job, anchor)
        if files is None:
            continue
        job["job_id"] = _key(folder, plan, job, rows, files)
        if job["job_id"] == job_id:
            matched = job, rows, files

    if job_id is not None:
        if not matched:
            raise ValueError("No matching current job. Review the refreshed online plan before confirming.")
        if region is not None:
            from .region_build import execute

            return execute(folder, *matched, max_mib, region)
        return run(folder, *matched, max_mib)
    known = sum(job.get("known_bytes", 0) for job in jobs)
    return dict(
        plan,
        mode="online_plan",
        jobs=jobs,
        remote_checked=bool(jobs),
        incomplete_jobs=sum(j["status"] == "incomplete" for j in jobs),
        checked_utc=datetime.now(UTC).isoformat(timespec="seconds") if jobs else None,
        known_bytes=known,
        estimated_bytes=known if jobs and all(j["estimated_bytes"] is not None for j in jobs) else None,
        download_started=False,
    )
