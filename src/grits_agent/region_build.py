"""Execute one freshly reviewed regional job using the existing transfer limits."""

import json
from datetime import timedelta
from importlib import import_module

from . import area_store, handoff, point_cube, regional
from .areas import describe
from .catalogues import _utc
from .client import GRiTS


def execute(folder, job, rows, files, max_mib, area):
    if not job.get("build") or job["region_id"] != describe(area)["region_id"]:
        raise ValueError("Review this boundary before building a region")
    index = point_cube._local(folder / "areas")
    index.mkdir(mode=0o700, exist_ok=True)
    source = job["source"]
    if job.get("area_cube"):
        target, receipt = point_cube.transfer(folder, job, rows, max_mib, region=area)
        registered = area_store.publish(folder, target / "region", job=receipt)
        result = dict(receipt, regional=registered)
        with (target / "receipt.json").open("x", encoding="utf-8") as stream:
            json.dump(result, stream, indent=2, allow_nan=False)
        return result
    # Check the reader before authorizing a transfer. Keep the verified native
    # batch independently useful even if materializing the spatial subset fails.
    import_module({"ntl": "nltgrits.metadata", "s3": "s3_grits.grid", "era5": "xarray"}[source])
    receipt = handoff.run(folder, job, rows, files, max_mib)
    root = point_cube._local(folder.parent / receipt["batch"])
    end = _utc(job["end_exclusive"])
    stop = (end.date() + timedelta(days=int(bool(end.hour)))).isoformat()
    registered = regional.query(
        GRiTS(folder.parent),
        area,
        job["start"][:10],
        stop,
        job["variables"],
        None,
        None,
        build=True,
        inputs={source: (root,)},
        receipt=receipt,
    )
    if registered["status"] != "registered":
        raise ValueError("Native batch retained. Inspect grid coverage before building the region offline.")
    return dict(receipt, regional=registered)
