"""Exercise real producer writers and the Agent registry with synthetic files only."""

import hashlib
import json
import shutil
import subprocess
import sys
from contextlib import chdir
from datetime import UTC, datetime

import pytest

for package in ("nltgrits", "s3_grits", "era5grits"):
    pytest.importorskip(package)

import h5py
import httpx
import numpy as np
import xarray as xr
from test_online import POINT, START, cmr, granule

from grits_agent import GRiTS, Project, batch_worker, batches, catalogues, cli, manager

END = "2025-12-02"
MONTH = "e5.oper.an.sfc.128_167_2t.ll025sc.2025120100_2025123123.nc"
NCSS = "https://tds.gdex.ucar.edu/thredds/ncss/grid/files/d633000/" + MONTH


@pytest.fixture
def db(tmp_path, monkeypatch):
    workspace = GRiTS(tmp_path)
    workspace.init()
    monkeypatch.setattr(manager, "interpreter", lambda _: sys.executable)
    monkeypatch.setattr(catalogues, "_get", lambda *_: pytest.fail("Unexpected network access"))
    return workspace


def black_marble(path):
    from nltgrits.blackmarble import _SPECS, GROUP, RAD, STEP, N, locate

    _, row, col = locate(POINT["lon"], POINT["lat"])
    offset = (np.arange(N) + 0.5) * STEP
    with h5py.File(path, "x") as hdf:
        hdf.attrs.update(
            ShortName="VNP46A2",
            VersionID="002",
            LocalGranuleID=path.name,
            PlatformShortName="SUOMI-NPP",
            ProductionTime="2026-01-01 13:00:59.000",
            RangeBeginningDate=START,
            RangeEndingDate=START,
        )
        fields = hdf.create_group(GROUP)
        fields["lon"], fields["lat"] = 110 + offset, 30 - offset
        for name, (dtype, fill, scale, bias, unit) in _SPECS["VNP46A2"].items():
            layer = fields.create_dataset(name, (N, N), dtype=dtype, chunks=(64, 64), fillvalue=fill)
            layer.attrs.update(
                _FillValue=np.array([fill], dtype=dtype), scale_factor=scale, offset=bias, units=unit
            )
            layer[row, col] = {RAD: 17.5, "QF_Cloud_Mask": 48}.get(name, 0)


@pytest.mark.parametrize(
    "area", [None, GRiTS.bbox(113.971, 22.526, 113.974, 22.528)], ids=["point", "region"]
)
def test_ntl_handoff_builds_then_registers_verified_native_tile(db, tmp_path, monkeypatch, area):
    item = granule()
    name = item["umm"]["DataGranule"]["Identifiers"][0]["Identifier"]
    fixture = tmp_path / name
    black_marble(fixture)
    cmr(monkeypatch, granule(size=fixture.stat().st_size))
    args = area or POINT, START, END, ["ntl.a2"]
    (job,) = db.online_plan(*args, build=True)["jobs"]
    if area:
        project = Project.create(tmp_path, *args, budget_mib=job["minimum_mib"])
    # Substitute only the authenticated fetch. Keep the real build, replay and query.
    original = subprocess.run

    def run(command, **options):
        if command[0] != "fixture-fetch":
            return original(command, **options)
        assert command[1] == "fetch"
        raw = options["cwd"] / "raw/VNP46A2/2025/335"
        raw.mkdir(parents=True)
        shutil.copyfile(fixture, raw / name)
        options["stdout"].write(json.dumps({"transferred_bytes": fixture.stat().st_size}).encode())
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(manager, "executable", lambda _: "fixture-fetch")
    monkeypatch.setattr(subprocess, "run", run)
    result = db.handoff(*args, build=True, job_id=job["job_id"], max_mib=job["minimum_mib"])
    assert result["status"] == "registered" and result["verification"]["replayed"]
    assert result["transferred_bytes"] == fixture.stat().st_size
    assert db.inventory()["variables"] == ["ntl.a2"]
    assert db.timeseries(*args)["series"]["ntl.a2"]["records"][0]["value"] == 17.5
    assert db.online_plan(*args, build=True)["jobs"] == []
    if area:
        assert project.budget["charged_bytes"] == fixture.stat().st_size
        assert len(project.series()) == 1
        subset = result.pop("regional")
        assert subset["status"] == "registered"
        assert subset["region_id"] == job["region_id"]
        assert db.timeseries(*args)["series"]["ntl.a2"]["origin"] == "regional_cube"
    assert db.build(job["job_id"]) == result
    catalog = tmp_path / result["batch"] / "catalog.parquet"
    catalog.write_bytes(b"modified synthetic catalogue")
    with pytest.raises(ValueError, match="catalogue changed"):
        db.timeseries(*args)


def test_s3_replays_and_rejects_simulation_in_a_download_job(db, tmp_path):
    from s3_grits.demo import _simulate
    from s3_grits.grid import Grid
    from s3_grits.planetary import ROOT

    job_id = "b" * 24
    name = (
        "S3A_SL_2_LST____20251201T040000_20251201T040300_20251202T040000_0179_001_001_0540_SIM_O_NT_004.SEN3"
    )
    target = tmp_path / ".grits/requests" / job_id
    raw = batches.native_path(target / "raw") / name
    raw.parent.mkdir(parents=True)
    _simulate(raw, Grid(113, 22), datetime(2025, 12, 1, 4, tzinfo=UTC), 0)
    (raw / "xfdumanifest.xml").write_text("<synthetic/>", encoding="utf-8")
    assets = [
        {
            "file": p.name,
            "href": ROOT + "2025/12/01/" + name + "/" + p.name,
            "size": p.stat().st_size,
            "md5": hashlib.md5(p.read_bytes(), usedforsecurity=False).hexdigest(),
        }
        for p in raw.iterdir()
    ]
    size = sum(a["size"] for a in assets)
    manifest = {
        "provider": "pc",
        "grid": [113, 22],
        "start": START,
        "end": END,
        "products": [{"name": name, "size": size, "assets": assets}],
    }
    (target / "inventory.json").write_text(json.dumps(manifest), encoding="utf-8")
    job = {
        "source": "s3",
        "product": "SL_2_LST___",
        "variables": ["s3.lst"],
        "start": START,
        "end_exclusive": END,
        "job_id": job_id,
        "action": "download",
        "max_mib": 2,
        "candidates": 1,
        "estimated_bytes": size,
        "revision": manager.plan(["s3"])[0]["revision"],
    }
    (target / "review.json").write_text(json.dumps(job), encoding="utf-8")
    (target / "receipt.json").write_text(
        json.dumps(dict(job, mode="handoff", status="downloaded")), encoding="utf-8"
    )
    with pytest.raises(RuntimeError, match="No registration"):
        db.build(job_id)
    assert "non-synthetic" in next(target.glob("build-*.log")).read_text(encoding="utf-8")
    assert (target / "cube/catalog.parquet").exists()
    assert db.catalog() == {}


def _hourly_asset():
    from researchdatahub.core.models import SourceAsset, SourceMetadata, TemporalExtent

    date = datetime(2025, 12, 1, tzinfo=UTC)
    attrs = {"source_id": "ncar", "dataset_id": "d633000", "access_route": "https", "origin_uri": NCSS}
    return SourceAsset(
        **attrs,
        asset_id="test",
        file_name="hourly.nc",
        size_bytes=0,
        discovered_at=date,
        time_slice=TemporalExtent(start=date, end=datetime(2025, 12, 2, tzinfo=UTC)),
        metadata=SourceMetadata(
            **attrs,
            display_name="Synthetic NCSS response",
            provider="fixture",
            retrieved_at=date,
            extensions={
                "rda.variable_names": ["t2m"],
                "rda.file_name": MONTH,
                "transfer.head_probe": "skip",
                "transfer.dynamic_size": True,
            },
        ),
    )


def _ncar(url, params, headers):
    assert url == catalogues.GDEX + "/202529/"
    group = {
        "gindex": 202529,
        "paginator": {"cur_page": 0},
        "total_file_count": 1,
        "rows": [[{"value": MONTH}, {"value": 10**9}]],
    }
    return {"data": {"groups": [group]}}, {}


def _stub_ncss(monkeypatch, payload, *, changed=False):
    from era5grits import pipeline

    requests = []

    def response(request):
        assert str(request.url) == NCSS and request.method == "GET"
        requests.append(request.method)
        return httpx.Response(200, content=payload, headers={"Content-Type": "application/x-netcdf"})

    # Exercise the producer transport and its byte accounting without a public service.
    transport = httpx.MockTransport(response)
    monkeypatch.setattr(httpx.Client, "_transport_for_url", lambda *_: transport)
    asset = _hourly_asset()
    if changed:
        asset.metadata.extensions["rda.file_name"] = "new-revision.nc"
    monkeypatch.setattr(pipeline, "discover", lambda _: [asset])
    monkeypatch.setattr(catalogues, "_get", _ncar)
    original = batches.worker

    def run(kind, operation, args, target=None):
        if operation != "download":
            return original(kind, operation, args, target)
        with chdir(target):
            return batch_worker._download(*args)

    monkeypatch.setattr(batches, "worker", run)
    return requests


@pytest.mark.parametrize("area", [None, GRiTS.bbox(113.74, 22.49, 114.01, 22.76)], ids=["point", "region"])
def test_era5_full_processor_and_offline_recovery(db, tmp_path, monkeypatch, capsys, area):
    values = np.arange(24 * 2 * 2, dtype="float32").reshape((24, 2, 2)) + 250
    raw = tmp_path / "synthetic.nc"
    xr.Dataset(
        {"VAR_2T": (("time", "latitude", "longitude"), values, {"units": "K"})},
        coords={
            "time": np.arange("2025-12-01", "2025-12-02", dtype="datetime64[h]").astype("datetime64[ns]"),
            "latitude": [22.75, 22.5],
            "longitude": [113.75, 114.0],
        },
    ).to_netcdf(raw)
    payload = raw.read_bytes()
    requests = _stub_ncss(monkeypatch, payload)
    args = area or POINT, START, END, ["era5.t2m"]
    (job,) = db.online_plan(*args, build=True)["jobs"]
    if area:
        project = Project.create(tmp_path, *args, budget_mib=2)
    result = db.handoff(*args, job_id=job["job_id"], build=True, max_mib=2)
    assert result["status"] == "registered" and result["transferred_bytes"] == len(payload)
    group = db.timeseries(*args)["series"]["era5.t2m"]
    assert group["returned"] == 24 and group["missing_hours"] == 0
    assert not db.online_plan(*args, build=True)["remote_checked"]
    if area:
        assert project.budget["charged_bytes"] == len(payload)
        assert project.status()["series"]["era5.t2m"]["labelled_hours"] == 24
        assert job["target_centres"] == 4 and job["subset"]["bbox"] == [113.75, 22.5, 114, 22.75]
        assert result["regional"]["records"] == 24 and group["origin"] == "regional_cube"
        assert [r["value"] for r in group["records"]] == np.median(values, axis=(1, 2)).tolist()
        return
    assert [r["value"] for r in group["records"]] == values[:, 1, 1].tolist()

    # Keep only the staged plan, transfer evidence and cached NetCDF in a separate test workspace.
    other = GRiTS(tmp_path / "retry")
    other.init()
    target = tmp_path / result["directory"]
    retry = other.workspace / result["directory"]
    for path in ["review.json", "config.yaml", "data/plans", "data/raw", "data/runs"]:
        dest = retry / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        if (target / path).is_dir():
            shutil.copytree(target / path, dest)
        else:
            shutil.copyfile(target / path, dest)
    cached = next(retry.glob("data/raw/*/*.nc"))
    cached.write_bytes(b"invalid")
    with pytest.raises(RuntimeError, match="No registration"):
        other.build(job["job_id"])
    assert not other.catalog() and not (retry / "receipt.json").exists()
    cached.write_bytes(payload)
    capsys.readouterr()
    cli.main(["--workspace", str(other.workspace), "catalog", "build", job["job_id"]])
    report = json.loads(capsys.readouterr().out)
    assert report == other.build(job["job_id"])
    assert report["recovered"] and report["verification"]["recovered_bytes"] == len(payload)
    assert other.timeseries(*args) == db.timeseries(*args) and requests == ["GET"]


@pytest.mark.parametrize("changed", [True, False], ids=["changed-source", "over-budget"])
def test_era5_stops_before_registering_unreviewed_data(db, tmp_path, monkeypatch, changed):
    from era5grits.transfer import BudgetExceeded

    requests = _stub_ncss(monkeypatch, b"x" * (3 * 2**20), changed=changed)
    args = POINT, START, END, ["era5.t2m"]
    (job,) = db.online_plan(*args, build=True)["jobs"]
    target = tmp_path / ".grits/requests" / job["job_id"]
    with pytest.raises((BudgetExceeded, ValueError)) as error:
        db.handoff(*args, job_id=job["job_id"], build=True, max_mib=2)
    if changed:
        assert "source files changed" in str(error.value) and not requests
    else:
        (log,) = target.glob("data/runs/*/run.json")
        budget = json.loads(log.read_bytes())["budget"]
        assert requests == ["GET"] and budget["stop_reason"] == "data_chunk_budget"
        assert 0 < budget["data_chunk_bytes"] <= 2 * 2**20
    assert not (target / "receipt.json").exists()
    assert not (target / "data/catalog.parquet").exists()
    assert not db.catalog()
