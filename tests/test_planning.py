"""Offline plans must never imply remote availability or convert QC failures into gaps."""

import json
import subprocess
import sys

import pytest

from grits_agent import GRiTS
from grits_agent.acquisition import ENTRY, PRODUCTS, _gaps

POINT = GRiTS.point(113.971149, 22.527422)
KEYS = ["landsat.ndvi", "ntl.a2", "s3.lst", "era5.t2m"]


def test_empty_workspace_search_preview(tmp_path):
    with pytest.raises(ValueError, match="workspace"):
        GRiTS().acquisition_plan(POINT, "2017-01-01", "2026-01-01", KEYS)
    db = GRiTS(tmp_path)
    with pytest.raises(ValueError, match="index"):
        db.acquisition_plan(POINT, "2017-01-01", "2026-01-01", KEYS)
    db.init()
    with pytest.raises(ValueError, match="plannable"):
        db.acquisition_plan(POINT, "2017-01-01", "2026-01-01")
    inventory = db.inventory()
    assert inventory["inputs"] == {} and inventory["variables"] == []
    assert inventory["plannable"] == sorted(PRODUCTS)
    assert len(PRODUCTS) == 19 and {key.split(".")[0] for key in PRODUCTS} == ENTRY.keys()
    with pytest.raises(ValueError, match="Unknown native key"):
        db.acquisition_plan(POINT, "2017-01-01", "2026-01-01", ["ntl.typo"])
    plan = db.acquisition_plan(POINT, "2017-01-01", "2026-01-01", KEYS)
    assert plan["mode"] == "local_plan" and plan["aoi"] == POINT
    assert not plan["remote_checked"] and plan["confirmation_required"]
    assert plan["estimated_bytes"] is None and plan["estimated_cost"] is None
    assert all(g["next"] == "check_registration" and not g["registered"] for g in plan["series"].values())
    assert [plan["series"][key]["empty_bins"] for key in KEYS] == [108, 3287, 108, 78888]
    assert [p["variables"] for p in plan["searches"]] == [[k] for k in KEYS]
    assert [plan["series"][key]["expected_unit"] for key in KEYS] == ["1", "nW cm-2 sr-1", "K", "K"]
    assert all(p["grid_reference"] for p in plan["searches"])
    assert all(len(p["windows"]) == 1 and p["help"].endswith("--help") for p in plan["searches"])
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-m",
            "grits_agent",
            "--workspace",
            str(tmp_path),
            "query",
            "--lon",
            str(POINT["lon"]),
            "--lat",
            str(POINT["lat"]),
            "--start",
            "2017-01-01",
            "--end",
            "2026-01-01",
            "--variables",
            *KEYS,
            "--plan",
        ],
        cwd=tmp_path,
        capture_output=True,
        check=True,
    )
    assert json.loads(result.stdout) == plan
    assert not list((tmp_path / ".grits").iterdir())


def test_group_only_equal_products_and_windows(tmp_path):
    db = GRiTS(tmp_path)
    db.init()
    variables = [
        "s1.vv",
        "s1.vh",
        "landsat.ndvi",
        "landsat.red",
        "landsat.mss_red_dn",
        "ntl.a1",
        "ntl.a2",
        "ntl.a3",
        "ntl.a4",
        "era5.t2m",
        "era5.sp",
    ]
    plan = db.acquisition_plan(POINT, "2024-02-29", "2024-04-10", variables, tile="49QHE", track="track")
    assert (plan["tile"], plan["track"]) == ("49QHE", "track")
    assert [s["variables"] for s in plan["searches"]] == [
        ["s1.vv", "s1.vh"],
        ["landsat.ndvi", "landsat.red"],
        ["landsat.mss_red_dn"],
        ["ntl.a1"],
        ["ntl.a2"],
        ["ntl.a3"],
        ["era5.t2m", "era5.sp"],
    ]
    assert plan["series"]["ntl.a4"]["next"] == "check_dates"
    assert plan["series"]["ntl.a3"]["bins"] == 1
    assert plan["series"]["s1.vv"]["bins"] == 2
    assert plan["series"]["landsat.ndvi"]["bins"] == 3
    assert plan["series"]["ntl.a1"]["bins"] == 41
    assert plan["searches"][0]["windows"] == [{"start": "2024-03-01", "end_exclusive": "2024-04-10"}]
    assert plan["searches"][5]["windows"] == [{"start": "2024-03-01", "end_exclusive": "2024-04-01"}]


def test_missing_or_broken_companion_is_not_an_empty_archive(tmp_path):
    db = GRiTS(tmp_path)
    db.init()
    root = tmp_path / "s2"
    root.mkdir()
    marker = root / "catalog.parquet"
    marker.touch()
    db.add("s2", root)
    args = POINT, "2024-05-01", "2024-06-01", ["s2.ndvi", "era5.sp"]
    result = db.acquisition_plan(*args)
    assert result["series"]["s2.ndvi"]["required"] == "scl"
    assert [s["source"] for s in result["searches"]] == ["era5"]
    marker.rename(root / "moved")
    assert db.acquisition_plan(*args)["series"]["s2.ndvi"]["status"] == "unavailable"
    with pytest.raises(ValueError, match="Missing s2"):
        db.timeseries(*args)


def test_bound_scl_versions_block_search_without_exposing_marker_text(tmp_path):
    db = GRiTS(tmp_path)
    db.init()
    for kind in ("s2", "scl"):
        root = tmp_path / kind
        root.mkdir()
        (root / "catalog.parquet").touch()
        db.add(kind, root)
    marker = tmp_path / "scl" / "companion.json"
    requirements = {"numcodecs": "0.0.0", "zarr": "0.0.0", "xarray": "sensitive-marker-content"}
    marker.write_text(json.dumps({"state": "published", "contract_version": 1, "environment": requirements}))
    args = POINT, "2024-05-01", "2024-06-01", ["s2.ndvi", "ntl.a3"]
    issue = db.inventory()["reader_issues"]["s2.ndvi"]
    assert issue["reason"] == "reader_version_mismatch"
    assert issue["dependencies"]["zarr"]["required"] == "0.0.0"
    assert issue["dependencies"]["xarray"]["required"] is None
    result = db.acquisition_plan(*args)
    assert [s["source"] for s in result["searches"]] == ["ntl"]
    assert result["series"]["s2.ndvi"]["dependencies"] == issue["dependencies"]
    assert "sensitive-marker-content" not in json.dumps(result)
    marker.write_text("{}")
    assert db.acquisition_plan(*args)["series"]["s2.ndvi"]["reason"] == "check_companion"


def test_partial_scene_months_and_qc_are_not_expected_scene_counts():
    group = {}
    rows = [
        {"date": "2023-12-31", "value": None},
        {"date": "2024-02-13", "value": None},
        {"date": "2024-02-13", "value": 0.0},
    ]
    gaps = _gaps(group, rows, "2023-11-17", "2024-03-08", "scene_month")
    assert gaps == (("2023-11-17", "2023-12-01"), ("2024-01-01", "2024-02-01"), ("2024-03-01", "2024-03-08"))
    assert group == {"bin": "scene_month", "bins": 5, "accepted_bins": 1, "qc_only_bins": 1, "empty_bins": 3}


def test_hourly_gaps_cross_midnight_without_imputing_empty_values():
    group = {}
    rows = [
        {"date": "2024-02-29", "hour_utc": 0, "value": 0},
        {"date": "2024-03-01", "hour_utc": 3, "value": None},
    ]
    gaps = _gaps(group, rows, "2024-02-29", "2024-03-02", "hour")
    assert gaps == (
        ("2024-02-29T01:00:00Z", "2024-03-01T03:00:00Z"),
        ("2024-03-01T04:00:00Z", "2024-03-02T00:00:00Z"),
    )
    assert group["bins"] == 48 and group["empty_bins"] == 46 and group["qc_only_bins"] == 1


def test_discovery_is_shallow_explicit_and_does_not_register(tmp_path):
    table = tmp_path / "samples"
    table.mkdir()
    header = "variable,lon,lat,window_m,date,unit,support,valid,total,value,id\n"
    (table / "series.csv").write_text(header)
    other = tmp_path / "another" / "deep"
    other.mkdir(parents=True)
    (other / "series.csv").write_text(header)
    (tmp_path / "series.csv").write_text("unrelated\n")
    assert GRiTS.discover(tmp_path) == []
    expected = [{"path": "samples", "kind": "table", "status": "candidate"}]
    assert GRiTS.discover(tmp_path, children=True) == expected
    result = subprocess.check_output(
        [sys.executable, "-I", "-B", "-m", "grits_agent", "catalog", "discover", str(tmp_path), "--children"]
    )
    assert json.loads(result) == expected
    assert GRiTS.discover(table)[0]["path"] == "."
    assert not (tmp_path / ".grits").exists()
    with pytest.raises(ValueError):
        GRiTS.discover("//remote/share")
