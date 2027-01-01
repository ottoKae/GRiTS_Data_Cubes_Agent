"""Build fixed native commands and run one freshly reviewed job in a new directory."""

import csv
import hashlib
import json
import math
import shutil
import subprocess
from datetime import date, timedelta

from . import manager
from .catalogues import NTL_NAME, S2_COLLECTION, _utc

CONFIG = ["--config", "config.yaml"]
LAADS = "https://ladsweb.modaps.eosdis.nasa.gov/archive/allData/5200/"


def _month_config(source, tile, track, first, last):
    config = {
        "roi": {"manual_mgrs_tiles": [tile]},
        "time": {"years": [first.year], "months": list(range(first.month, last.month + 1))},
        "output": {"base_dir": "./archive"},
        "parallel": {"enabled": False, "max_workers": 1},
    }
    if source == "s1":
        config["workflow"] = "scenes"
        _, direction, orbit = track.split("_")
        config["roi"].update(flight_direction=direction, track_numbers=[int(orbit[2:])], polarization="VV+VH")
        config["processing"] = {"monthly": {"enabled": True, "only": True}}
    else:
        config["roi"]["search_cloud_cover_max"] = 100
        config["output"]["formats"] = {"cog": False, "zarr": True}
        config["processing"] = {
            "products": ["HLSL30", "HLSS30"],
            "spectral_bands": ["B04", "B05"],
            "indices": ["NDVI"],
            "apply_scale_factor": True,
            "fmask_mode": "bitfield",
        }
    return config


def prepare(job, point):
    """Describe the side effects in the review. Keep the actual configs in memory."""
    source, tile = job["source"], job.get("tile")
    start, end = job["start"], job["end_exclusive"]
    first, last = date.fromisoformat(start[:10]), date.fromisoformat(end[:10]) - timedelta(days=1)
    subset = job.get("point_cube") or job.get("area_cube")
    if subset and source == "landsat":
        job.pop("tile", None)
    elif source in ("s1", "s2", "landsat", "hls") and not tile:
        job["next"] = "select_tile"
        return None
    if source == "s1" and not job.get("track"):
        job["next"] = "select_track"
        return None
    if source in ("s1", "hls") and not end.endswith("-01"):
        job["next"] = "review_partial_month"
        return None
    if job.get("area_cube"):
        job.update(
            action="build_region_cube",
            register=True,
            format="Zarr v3 + Parquet",
            support="Native COG centres in the reviewed boundary",
            max_mib_required=True,
            runner="pinned provider Python",
        )
        return {}
    lon, lat = point["lon"], point["lat"]
    w, s = math.floor(lon), math.floor(lat)
    if job.get("point_cube"):
        support = {
            "s1": "RTC point, monthly median linear power converted to dB",
            "s2": "L2A point per scene with native SCL",
            "hls": "HLS point, monthly median reflectances, at least 3 valid observations",
            "landsat": "Collection 2 point per scene with pixel and saturation QA",
        }[source]
        job.update(
            action="build_point_cube",
            point=point,
            register=True,
            format="Zarr v3",
            support=support,
            max_mib_required=True,
            runner="pinned provider Python",
        )
        return {}
    files, commands = {}, []
    if source in ("s3", "ntl"):
        if job["estimated_bytes"] is None:
            job["next"] = "check_sizes"
            return None
        job.update(action="download", minimum_mib=(job["estimated_bytes"] + 2**20 - 1) // 2**20)
        if source == "ntl":
            commands.append(
                [
                    "fetch",
                    "inventory.csv",
                    "--raw-root",
                    "raw",
                    "--earthdata-cloud",
                    "--product",
                    job["product"],
                    "--tile",
                    tile,
                    "--max-bytes",
                    "{bytes}",
                    "--execute",
                ]
            )
        else:
            commands.extend(
                [
                    [
                        "inventory",
                        "--grid",
                        str(w),
                        str(s),
                        "--start",
                        start,
                        "--end",
                        end,
                        "--provider",
                        "pc",
                        "--core",
                        "inventory.json",
                    ],
                    ["download", "inventory.json", "raw", "--max-mib", "{mib}", "--workers", "1"],
                ]
            )
    elif source == "s5p":
        grid = f"{'N' if s >= 0 else 'S'}{abs(s):02d}_{'E' if w >= 0 else 'W'}{abs(w):03d}"
        job.update(action="earth_engine_inventory", requires="Earth Engine project and authentication")
        commands.append(
            [
                "inventory",
                "--products",
                "no2",
                "--processing",
                "offl",
                "--grid",
                grid,
                "--start",
                start,
                "--end",
                end,
                "--out",
                "plan",
            ]
        )
        job["after_review"] = [
            "download",
            "--plan-dir",
            "plan",
            "--confirm-plan-id",
            "{native_plan_id}",
            "--output-root",
            "data",
            "--state-root",
            "state",
            "--readers",
            "1",
        ]
    elif source == "era5":
        a, b = math.floor(lon * 4) / 4, math.floor(lat * 4) / 4
        requested_hours = int((_utc(end) - _utc(start)).total_seconds() / 3600)
        if first.year < 1940 or any(n != requested_hours for n in job["candidate_hours"].values()):
            job["next"] = "review_source_coverage"
            return None
        files["config.yaml"] = {
            "region": "area" if "region_id" in job else "point",
            "output_root": "./data",
            "product": "surface",
            "variables": [v.split(".")[1] for v in job["variables"]],
            "start": start,
            "end": end,
            "bbox": job.get("subset_bounds", [a, b, a + 0.25, b + 0.25]),
            "segment_hours": min(requested_hours, 744) if job.get("build") else 6,
            "workers": 1,
        }
        job.update(action="subset_plan", after_review=["download", *CONFIG])
        commands.append(["plan", *CONFIG])
    elif source == "landsat":
        mss = "MSS" in job["product"]
        files["config.yaml"] = {
            "mgrs_path": "grid.parquet",
            "tiles": [tile],
            "start": start,
            "end": last.isoformat(),
            "missions": [1, 2, 3, 4, 5] if mss else [4, 5, 7, 8, 9],
            "products": ["mss-l1"] if mss else ["tm-l2", "etm-l2", "oli-l2"],
            "output": "./archive",
            "access": {"mode": "auto"},
        }
        job.update(action="tile_manifest", after_review=["run", "manifest.json"])
        commands.extend(
            [
                ["grid", "--tiles", tile, "--output", "grid.parquet"],
                ["plan", "config.yaml", "--manifest", "manifest.json"],
            ]
        )
    elif source == "s2":
        files["scenes.yaml"] = {
            "workflow": "scenes",
            "roi": {"manual_mgrs_tiles": [tile]},
            "time": {"start_date": start, "end_date": last.isoformat(), "allow_recent": True},
            "source": {"collection": S2_COLLECTION, "cloud_cover_max": 100},
            "assets": {
                "resolution_mode": "native_groups",
                "resampling": "none",
                "bands": ["red", "nir", "scl"],
            },
            "output": {
                "base_dir": "./archive",
                "logs_dir": "./logs",
                "cache_dir": "./cache",
                "formats": {"zarr": True, "cog": False, "preview": False},
            },
        }
        files["config.yaml"] = {
            "workflow": "pipeline",
            "spectral": {"root": "./archive", "job_config": "scenes.yaml"},
        }
        job.update(action="pipeline_preflight", after_review=["process_pipeline", *CONFIG])
        commands.append(["process_pipeline", *CONFIG, "--dry-run"])
    elif source in ("s1", "hls"):
        files["config.yaml"] = _month_config(source, tile, job.get("track"), first, last)
        if source == "s1":
            job.update(action="config_check", after_review=["process_scenes", *CONFIG])
            commands.append(["doctor", *CONFIG])
        else:
            job.update(action="scene_search", after_review=["process", *CONFIG])
            commands.append(
                [
                    "scenes",
                    "search",
                    *CONFIG,
                    "--tile",
                    tile,
                    "--start",
                    start,
                    "--end",
                    last.isoformat(),
                    "--max-cloud",
                    "100",
                ]
            )
    else:
        raise ValueError("No supported handoff")
    if job.get("build"):
        if source == "era5":
            job.pop("after_review")
            job.update(
                minimum_mib=2,
                subset=files["config.yaml"],
                runner="ERA5-GRiTS NCSS, one worker",
                budget_scope="Product chunks across all subsets, with 1 MiB held in reserve",
            )
            commands = []
        job.update(
            action="build_native_cube",
            point=point,
            register=True,
            max_mib_required=True,
            format="Zarr v3 + Parquet",
            support={
                "ntl": "Black Marble 10 degree tile, native 15 arcsec cells",
                "s3": "SLSTR native observations and 0.01 degree cells in a 1 degree grid",
                "era5": "Hourly surface analyses on a native 0.25 degree subset",
            }[source],
        )
        if "region_id" in job:
            del job["point"]
            job["regional_subset"] = True
    job["provider_args"] = commands
    return files


def _inventory(path, rows):
    with path.open("x", newline="", encoding="utf-8") as handle:
        csvfile = csv.writer(handle)
        csvfile.writerow(["relative_path", "size_bytes", "url"])
        for row in rows:
            name = row["id"]
            match = NTL_NAME.fullmatch(name)
            if not match:
                raise ValueError("Unexpected Black Marble filename")
            relative = f"{match[1]}/{match[2][:4]}/{match[2][4:]}/{name}"
            csvfile.writerow([relative, row["bytes"], LAADS + relative])


def _verify_s3(path, job, rows):
    data = json.loads(path.read_bytes())
    expected = sorted((r["id"], r["bytes"], r["parts"]) for r in rows)
    actual = sorted(
        (p["name"], p["size"], sorted((a["file"], a["size"], a["md5"]) for a in p["assets"]))
        for p in data["products"]
    )
    if (
        data["provider"] != "pc"
        or data["grid"] != list(map(int, job["provider_args"][0][2:4]))
        or data["start"] != job["start"]
        or data["end"] != job["end_exclusive"]
        or expected != actual
    ):
        raise ValueError("S3 inventory changed. Review the new catalogue before downloading.")


def run(folder, job, rows, files, max_mib):
    if job["action"] == "build_point_cube":
        from .point_cube import build

        return build(folder, job, rows, max_mib)
    native = job["action"] == "build_native_cube"
    download = native or job["action"] == "download"
    if download:
        if max_mib is None or max_mib < job["minimum_mib"]:
            raise ValueError(
                f"Review the estimate. Download needs --max-mib of at least {job['minimum_mib']}"
            )
        if shutil.disk_usage(folder).free < (job["estimated_bytes"] or 0):
            raise ValueError("Insufficient free space for the selected files")
    elif max_mib is not None:
        raise ValueError("This job only prepares a native plan. Omit --max-mib.")

    target = folder / "requests" / job["job_id"]
    if target.resolve() != target or target.exists():
        raise ValueError("Unsafe or already used job directory. Inspect the existing receipt first.")
    from . import batches, budget

    if native:
        batches.preflight(target, job)
    executable = manager.executable(job["source"]) if job["provider_args"] else None
    debit = budget.reserve(folder, job["job_id"], max_mib) if download else None
    target.mkdir(parents=True, mode=0o700, exist_ok=False)
    receipt = dict(job, max_mib=max_mib)
    for name, data in {"review.json": receipt, **files}.items():
        with (target / name).open("x", encoding="utf-8") as stream:
            json.dump(data, stream, indent=2)
    if job["source"] == "ntl":
        _inventory(target / "inventory.csv", rows)
    for number, args in enumerate(job["provider_args"], 1):
        if job["source"] == "s3" and number == 2:
            _verify_s3(target / "inventory.json", job, rows)
        if download:
            limits = {"{bytes}": str(max_mib * 2**20), "{mib}": str(max_mib)}
            args = [limits.get(a, a) for a in args]
            if native and job["source"] == "s3" and number == 2:
                args[2] = str(batches.native_path(target / "raw"))
        with (target / f"step-{number}.log").open("xb") as log:
            completed = subprocess.run(
                [executable, *args],
                cwd=target,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=False,
            )
        if completed.returncode:
            raise RuntimeError(f"Provider step {number} failed. Inspect private logs in {target}")
    result = dict(
        receipt,
        mode="handoff",
        status="downloaded" if download else "prepared",
        directory=str(target.relative_to(folder.parent)),
    )
    if download:
        source = job["source"]
        manifest = batches.MANIFEST[source]
        result["manifest_sha256"] = hashlib.sha256((target / manifest).read_bytes()).hexdigest()
        if source == "era5":
            result.update(batches.worker(source, "download", [receipt, rows], target))
        elif native:
            field = "reserved_bytes" if source == "s3" else "transferred_bytes"
            with (target / f"step-{len(job['provider_args'])}.log").open("rb") as log:
                summary = b""
                for line in log:
                    if line.strip():
                        summary = line
            count = json.loads(summary)[field]
            if type(count) is not int or not job["estimated_bytes"] <= count <= max_mib * 2**20:
                raise ValueError("Provider transfer receipt disagrees with this job's limit")
            result[field] = count
        if debit is not None and not ("reserved_bytes" in result or "transferred_bytes" in result):
            # Legacy file-only jobs have no independently verified byte receipt.
            result["reserved_bytes"] = max_mib * budget.MIB
        budget.settle(folder, debit, result)
    with (target / "receipt.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
    return batches.register(folder, job["job_id"]) if native else result
