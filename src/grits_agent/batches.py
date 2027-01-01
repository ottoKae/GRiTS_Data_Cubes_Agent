"""Publish verified producer batches separately from manual catalogue entries."""

import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path

from . import manager
from .acquisition import PRODUCTS
from .point_cube import _digest, _local

MANIFEST = {"ntl": "inventory.csv", "s3": "inventory.json", "era5": "config.yaml"}


def _job(folder, job_id):
    if not isinstance(job_id, str) or not re.fullmatch("[a-f0-9]{24}", job_id):
        raise ValueError("Specify a native download job_id from this workspace")
    return _local(folder / "requests" / job_id)


def _sha(path):
    with _local(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _root(target, kind):
    return _local(target / ("data" if kind == "era5" else "cube"))


def native_path(path):
    """Pass trusted absolute local paths to the producers, including long Windows staging names."""
    if os.name == "nt" and not str(path).startswith("\\\\"):
        return Path("\\\\?\\" + str(path))
    return path


def preflight(target, job):
    if os.name == "nt" and job["source"] == "s3" and len(str(target / "cube").encode("utf-16-le")) // 2 > 158:
        raise ValueError("Select a shorter workspace path for the S3 batch before downloading")
    _local(target.parents[1] / "batches")


def worker(kind, operation, args, target=None):
    """Use the installed reader or builder. Never execute instructions from a job directory."""
    command = [
        manager.interpreter(kind),
        "-I",
        "-B",
        "-c",
        (
            "import sys;sys.path.insert(0,sys.argv[1]);import grits_agent;sys.path.pop(0);"
            "from grits_agent.batch_worker import main;main()"
        ),
        str(Path(__file__).resolve().parents[1]),
    ]
    result = subprocess.run(
        command,
        cwd=target,
        input=json.dumps([operation, kind, args], allow_nan=False).encode(),
        capture_output=True,
        check=False,
    )
    if result.returncode:
        if target is None:
            raise ValueError(f"Cannot read local {kind} batches with the installed provider")
        log = target / f"{operation}-{time.time_ns()}.log"
        with log.open("xb") as handle:
            handle.write(result.stderr)
        raise RuntimeError(f"{kind} {operation} failed. No registration. Inspect the private log in {log}")
    return json.loads(result.stdout)


def _receipt(target):
    review = json.loads(_local(target / "review.json").read_bytes())
    path = _local(target / "receipt.json")
    if not path.exists() and review.get("source") == "era5" and review.get("action") == "build_native_cube":
        # The native processor may finish every transfer, then stop in the Zarr writer.
        receipt = dict(
            review,
            mode="handoff",
            status="recovered",
            recovered=True,
            directory=target.relative_to(target.parents[2]).as_posix(),
            manifest_sha256=_sha(target / "config.yaml"),
        )
    else:
        receipt = json.loads(path.read_bytes())
    source = receipt["source"]
    keys = receipt["variables"]
    if (
        source not in MANIFEST
        or receipt["job_id"] != target.name
        or receipt["mode"] != "handoff"
        or not keys
        or any(
            k not in PRODUCTS or k.split(".")[0] != source or PRODUCTS[k][0] != receipt["product"]
            for k in keys
        )
        or review.get("job_id") != target.name
        or review.get("source") != source
        or any(k != "status" and receipt.get(k) != v for k, v in review.items())
        or receipt["revision"] != manager.plan([source])[0]["revision"]
        or not (
            (receipt["status"] == "downloaded" and receipt["action"] in ("download", "build_native_cube"))
            or (
                source == "era5"
                and receipt["action"] == "build_native_cube"
                and receipt["status"] == "recovered"
            )
            or (source == "era5" and receipt["action"] == "subset_plan" and receipt["status"] == "prepared")
        )
    ):
        raise ValueError("Expected a completed native job at the installed revision")
    digest = _sha(target / MANIFEST[source])
    if receipt.get("manifest_sha256", None if review.get("build") else digest) != digest:
        raise ValueError("Native inventory or subset configuration changed")
    return receipt


def _entry(folder, path):
    target = _job(folder, path.stem)
    entry = json.loads(_local(path).read_bytes())
    source = entry["source"]
    if (
        source not in MANIFEST
        or entry["job_id"] != target.name
        or entry["status"] != "registered"
        or not entry["variables"]
        or any(k not in PRODUCTS or k.split(".")[0] != source for k in entry["variables"])
        or json.loads(_local(target / "registration.json").read_bytes()) != entry
        or _sha(target / "receipt.json") != entry["receipt_sha256"]
    ):
        raise ValueError("Inconsistent native batch registration")
    root = _root(target, source)
    if _sha(root / "catalog.parquet") != entry["catalog_sha256"]:
        raise ValueError("Registered native catalogue changed")
    return entry, root


def registrations(folder):
    index = _local(folder / "batches")
    if index.exists():
        for path in sorted(index.iterdir()):
            if path.suffix == ".json":
                yield _entry(folder, path)


def register(folder, job_id):
    """A retry can finish a local job but cannot authorize a transfer."""
    from .client import GRiTS

    target = _job(folder, job_id)
    receipt = _receipt(target)
    source = receipt["source"]
    index = _local(folder / "batches")
    index.mkdir(mode=0o700, exist_ok=True)
    path = index / (job_id + ".json")
    root = _root(target, source)
    if path.exists():
        entry, _ = _entry(folder, path)
        if _digest(root) != entry["cube_sha256"]:
            raise ValueError("Registered native batch changed")
        return entry

    # Serialize publication with the duplicate check. Transfers run outside this lock.
    lock = folder / f".register-{source}"
    with lock.open("x"):
        pass
    try:
        previous = GRiTS(folder.parent)._roots().get(source, ())
        if root in previous:
            raise ValueError("Batch already registered manually")
        proof = worker(source, "build", [receipt, list(map(str, previous))], target)
        if receipt.get("recovered") and not (target / "receipt.json").exists():
            receipt.update(transferred_bytes=proof["recovered_bytes"])
            with (target / "receipt.json").open("x", encoding="utf-8") as stream:
                json.dump(receipt, stream, indent=2)
        entry = dict(
            receipt,
            status="registered",
            verification=proof,
            batch=root.relative_to(folder.parent).as_posix(),
            catalog_sha256=_sha(root / "catalog.parquet"),
            cube_sha256=_digest(root),
            receipt_sha256=_sha(target / "receipt.json"),
        )
        saved = _local(target / "registration.json")
        if saved.exists():
            if json.loads(saved.read_bytes()) != entry:
                raise ValueError("Existing registration proof differs")
        else:
            with saved.open("x", encoding="utf-8") as stream:
                json.dump(entry, stream, indent=2, allow_nan=False)
        os.link(saved, path)
    finally:
        lock.unlink()
    return entry
