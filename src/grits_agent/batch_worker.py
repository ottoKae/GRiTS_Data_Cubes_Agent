"""Fixed operations run in one pinned producer environment, with JSON on stdin/stdout."""

import json
import math
import sys
from contextlib import redirect_stdout
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from .batches import native_path
from .catalogues import _utc
from .geographic import catalog_keys, read_batches
from .point_cube import _local


def _sizes(job, sizes):
    if len(sizes) != job["candidates"] or sum(sizes) != job["estimated_bytes"]:
        raise ValueError("Downloaded inventory differs from the reviewed size or count")
    if not 0 < sum(sizes) <= job["max_mib"] * 2**20:
        raise ValueError("Inventory exceeds this job's transfer limit")


def _night(job, raw, root):
    from nltgrits.cube import build_batch
    from nltgrits.inventory import select
    from nltgrits.verify import verify_batch

    first = date.fromisoformat(job["start"])
    last = date.fromisoformat(job["end_exclusive"]) - timedelta(days=1)
    tiles = [job["tile"]]
    entries = list(select(raw.parent / "inventory.csv", job["product"], first, last, tiles))
    _sizes(job, [e.size for e in entries])
    build_batch(entries, raw, native_path(root), first, last, tiles)
    proof = verify_batch(native_path(root), raw)
    if proof["granules"] != len(entries) or proof["product"] != job["product"]:
        raise ValueError("Incomplete Black Marble replay")
    h, v = int(tiles[0][1:3]), int(tiles[0][4:])
    return (10 * h - 175, 85 - 10 * v), {"granules": len(entries), "replayed": True}


def _thermal(job, raw, root):
    from s3_grits.cli import _inputs, _plan
    from s3_grits.grid import Grid
    from s3_grits.store import build, validate

    plan = _plan(raw.parent / "inventory.json")
    raw = native_path(raw)
    products = plan["products"]
    if plan["provider"] != "pc" or (plan["start"], plan["end"]) != (job["start"], job["end_exclusive"]):
        raise ValueError("Inconsistent SLSTR inventory")
    w, s = plan["grid"]
    check = job.get("verification_point", job.get("point"))
    if check and [math.floor(check[key]) for key in ("lon", "lat")] != [w, s]:
        raise ValueError("Unexpected SLSTR grid")
    _sizes(job, [item["size"] for item in products])
    build(_inputs(plan, raw), root, Grid(w, s), inventory=products)
    proof = validate(root, raw)
    if not proof["replayed"] or not proof["observations"] or proof["synthetic"]:
        raise ValueError("Expected verified, non-synthetic SLSTR observations")
    return (w + 0.5, s + 0.5), {"observations": proof["observations"], "replayed": True}


def _config(job):
    from era5grits.config import load_config

    path = _local(Path.cwd() / "config.yaml")
    config = load_config(path)
    if (
        config.output_root != Path.cwd() / "data"
        or config.product != "surface"
        or config.download_route != "ncss"
        or config.workers != 1
        or ["era5." + v for v in config.variables] != job["variables"]
        or config.start != _utc(job["start"])
        or config.end != _utc(job["end_exclusive"])
        or ("subset" in job and json.loads(path.read_bytes()) != job["subset"])
    ):
        raise ValueError("ERA5 configuration differs from the reviewed subset")
    return config.model_copy(update={"output_root": native_path(config.output_root)})


def _download(job, rows):
    """Only this operation may start NCSS requests. Existing plans are never executed."""
    from era5grits import pipeline
    from era5grits.transfer import RunBudget

    config = _config(job)
    if config.output_root.exists():
        raise ValueError("A fresh ERA5 job directory is required")
    payload = pipeline.plan(config)
    wanted = {(r["variable"], r["id"]) for r in rows}
    found = set()
    for _, _, assets in pipeline.planned_months(payload, config.output_root, config):
        for asset in assets:
            meta = asset.metadata.extensions
            uri = urlsplit(asset.origin_uri)
            if (
                uri.scheme != "https"
                or uri.netloc != "tds.gdex.ucar.edu"
                or not uri.path.startswith("/thredds/ncss/grid/files/")
            ):
                raise ValueError("Unexpected NCSS endpoint")
            found.add(("era5." + meta["rda.variable_names"][0], meta["rda.file_name"]))
    if not wanted or found != wanted:
        raise ValueError("ERA5 source files changed. Review the new catalogue.")

    # RDH reports progress after writing a chunk. One worker, no retry, one chunk of headroom.
    chunk = pipeline.TransferConfig().chunk_size_bytes
    limit = job["max_mib"] * 2**20
    budget = RunBudget(max_data_bytes=limit - chunk)
    result = pipeline.process(
        config,
        budget=budget,
        max_attempts=1,
        stop_on_failure=True,
        stop_on_rate_limit=True,
        success_interval_seconds=60,
        rate_limit_cooldown_seconds=7200,
    )
    if result["status"] != "complete" or result["failures"] or not 0 < budget.data_bytes <= limit:
        raise ValueError("ERA5 transfer did not complete within the reviewed limit")
    return {"transferred_bytes": budget.data_bytes, "request_id": config.request_id}


def _cached(root, asset):
    """Accept only the producer's completed local subset. Never resume from a saved URL."""
    from era5grits.pipeline import file_sha256

    path = _local(root / "raw" / asset.asset_id / asset.file_name)
    if path.parent.parent != root / "raw":
        raise ValueError("Invalid ERA5 cache path")
    record = json.loads(_local(path.with_suffix(".receipt.json")).read_bytes())
    if (
        record["asset_id"] != asset.asset_id
        or record["url"] != asset.origin_uri
        or record["path"] != path.relative_to(root).as_posix()
        or record["source_file"] != asset.metadata.extensions["rda.file_name"]
        or record["bytes"] != path.stat().st_size
        or record["sha256"] != file_sha256(path)
    ):
        raise ValueError("Invalid ERA5 raw receipt")
    return record


def _weather(job, root):
    import pyarrow.parquet as pq
    from era5grits import pipeline
    from era5grits.storage import reusable_product, unit_identity

    config = _config(job)
    plan = json.loads(_local(root / "plans" / (config.request_id + ".json")).read_bytes())
    if plan["request_id"] != config.request_id or plan["schema_version"] != "era5grits-plan-2":
        raise ValueError("Unexpected ERA5 local plan")
    for item in plan["months"]:
        if _local(root / item["path"]).parent != root / "plans" / config.request_id:
            raise ValueError("Invalid monthly plan path")
    expected = []
    windows = list(pipeline.planned_months(plan, root, config))
    if [(a, b) for a, b, _ in windows] != list(pipeline.month_windows(config.start, config.end)):
        raise ValueError("Incomplete ERA5 month list")
    proof = {}
    if job.get("recovered"):
        (log,) = (root / "runs").glob("*/run.json")
        run = json.loads(_local(log).read_bytes())
        total = sum(_cached(root, a)["bytes"] for _, _, assets in windows for a in assets)
        if (
            run["request_id"] != config.request_id
            or run["status"] not in ("interrupted", "complete")
            or run["budget"]["stop_reason"] is not None
            or run["budget"]["data_chunk_bytes"] != total
            or not 0 < total <= job["max_mib"] * 2**20
        ):
            raise ValueError("No complete, in-budget ERA5 cache to recover")
        proof["recovered_bytes"] = total
    for start, end, assets in windows:
        pipeline.validate_coverage(assets, config.model_copy(update={"start": start, "end": end}))
        for name in config.variables:
            sources = [a for a in assets if a.metadata.extensions["rda.variable_names"] == [name]]
            unit = unit_identity(config, name, start, end, sources)
            item = reusable_product(root, *unit)
            if item is None:
                receipts = [_cached(root, asset) for asset in sources]
                item = pipeline.publish_unit(config, name, start, end, receipts, unit=unit)
                if item != reusable_product(root, *unit):
                    raise ValueError("ERA5 product verification failed")
            expected.append(item)
    records = pq.ParquetFile(root / "catalog.parquet").read().to_pylist()
    if not expected or sorted(records, key=lambda r: r["path"]) != sorted(expected, key=lambda r: r["path"]):
        raise ValueError("ERA5 product manifests differ from the catalogue")
    w, s, e, n = config.bbox
    return ((w + e) / 2, (s + n) / 2), dict(proof, verified_products=len(records))


def _build(kind, job, previous):
    target = Path.cwd()
    if kind == "era5":
        root = _local(target / "data")
        center, proof = _weather(job, root)
    else:
        raw, root = _local(target / "raw"), _local(target / "cube")
        center, proof = (_night if kind == "ntl" else _thermal)(job, raw, root)
    aoi = job.get("verification_point") or job.get(
        "point", {"lon": center[0], "lat": center[1], "window_m": 0}
    )
    keys = set(job["variables"])
    if kind != "s3" and catalog_keys(kind, root) != keys:
        raise ValueError("Unexpected native variables")
    args = aoi, job["start"], job["end_exclusive"], keys
    groups = read_batches(kind, [root], *args)
    for group in groups.values():
        if "records" not in group or group.get("missing_hours"):
            raise ValueError("Point outside batch or incomplete ERA5 hours")
        if kind == "ntl" and len(group["records"]) != job["candidates"]:
            raise ValueError("Black Marble time labels disagree with the selection")
        if kind == "s3" and len(group["records"]) + group["uncovered"] != proof["observations"]:
            raise ValueError("SLSTR overpass labels disagree with the selection")
    if previous:
        # Use the same grid, overlap and duplicate rules as later local reads.
        read_batches(kind, [*map(Path, previous), root], *args)
    return proof


def main():
    action, kind, args = json.load(sys.stdin.buffer)
    with redirect_stdout(sys.stderr):
        if action == "keys":
            result = sorted(catalog_keys(kind, Path(args[0])))
        elif action == "read":
            result = read_batches(kind, list(map(Path, args[0])), *args[1:])
        elif action == "download" and kind == "era5":
            result = _download(*args)
        elif action == "build":
            result = _build(kind, *args)
        else:
            raise ValueError("Unknown native operation")
    print(json.dumps(result, allow_nan=False))
