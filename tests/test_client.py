"""Exercise the same client from a Python session and the installed CLI."""

import csv
import json
import subprocess
import sys

import pytest

from grits_agent import GRiTS, manager, series

HEADER = "variable,lon,lat,window_m,date,unit,support,valid,total,value,id\n"
TABLE = (
    HEADER
    + "s1.vv,5,-2,90,2024-02-15,dB,monthly,8,9,0.0,private-key\n"
    + "s1.vv,5,-2,90,2024-01-01,dB,monthly,4,9,,a\n"
    + "s1.vv,5,-2,90,2024-03-01,dB,monthly,9,9,-7.4,b\n"
    + "s2.ndvi,5,-2,90,2024-02-08,1,scene,81,81,-0.3,one\n"
    + "s2.ndvi,5,-2,90,2024-02-08,1,scene,79,81,0.3,two\n"
    + "s2.ndvi,6,-2,90,2024-01-23,1,scene,80,81,0.2,other\n"
)
POINT = GRiTS.point(5, -2, 90)
CALL = (POINT, "2024-01-01", "2024-03-01", ["s1.vv", "s2.ndvi"])


def cli(*args, cwd, success=True):
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-m", "grits_agent", *args],
        capture_output=True,
        cwd=cwd,
        text=True,
        check=False,
    )
    assert (result.returncode == 0) == success, result.stderr
    if success:
        return json.loads(result.stdout)
    assert "Traceback" not in result.stderr


def test_published_calendar_is_an_actual_reduction(tmp_path):
    path = series.CATALOG.with_name("shenzhen.csv")
    with path.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 108
    assert all(set(row) == {"month", "s2", "hls"} and {row["s2"], row["hls"]} <= {"1", "0"} for row in rows)
    real = GRiTS.shenzhen(details=True)
    assert [
        real[k] for k in ("expected", "s2", "hls", "both", "s2_only", "hls_only", "neither", "any_pass")
    ] == [108, 58, 84, 53, 5, 31, 19, 89]
    assert cli("shenzhen", "--details", cwd=tmp_path) == real
    for y in range(2017, 2026):
        single = GRiTS.shenzhen(f"{y}-01", f"{y + 1}-01")
        assert single["expected"] == 12
        assert single["any_pass"] == sum(r["month"].startswith(str(y)) and "1" in r.values() for r in rows)
    assert GRiTS.shenzhen("2017-01", "2017-02")["expected"] == 1
    for bad in ("2016-01", "2026-01", "2017-1", "2021-13"):
        with pytest.raises(ValueError):
            GRiTS.shenzhen(bad)


def test_install_is_explicit_and_offline_by_default(tmp_path):
    products = GRiTS.tools()
    plan = cli("install", "--profile", "all", cwd=tmp_path)
    assert len(plan) == len(products) == 12
    assert [p["id"] for p in plan] == [p["id"] for p in products]
    assert [p["id"] for p in GRiTS.plan(profile="optical")] == ["s2", "landsat", "hls"]
    for p in plan:
        assert p["repository"].startswith("https://github.com/ottoKae/")
        assert len(p["revision"]) in (40, 64) and int(p["revision"], 16)
        assert p["commands"] and p["version"]
    for profile in manager.PROFILES:
        assert GRiTS.plan(profile=profile)
    assert not list(tmp_path.iterdir())
    with pytest.raises(ValueError):
        GRiTS.plan(["https://example.org/unregistered"])
    with pytest.raises(ValueError):
        GRiTS.plan(["s1"], "all")
    with pytest.raises(ValueError):
        manager.run("s1", "python", [])
    cli("install", "../example", cwd=tmp_path, success=False)


def test_provider_requirements_separate_installs_with_optional_libraries():
    expected = {
        "aef": "download",
        "ps": "quad,scenes",
        "ntl": "download",
        "phenocam": "earthdata",
        "era5": "spatial",
        "s5p": "export",
    }
    for spec in GRiTS.plan(profile="all"):
        key = spec["id"]
        suffix = f"[{expected[key]}]" if key in expected else ""
        archive = f"{spec['repository']}/archive/{spec['revision']}.zip"
        assert manager._requirement(spec) == f"{spec['package']}{suffix} @ {archive}"
        base = manager._directory({**spec, "extras": []})
        assert base.name == spec["revision"]
        assert (manager._directory(spec) != base) == bool(suffix)


def register(tmp_path):
    (tmp_path / "series.csv").write_text(TABLE)
    client = GRiTS(tmp_path)
    client.init()
    client.add("table", tmp_path)
    return client


def test_query_and_coverage_keep_the_explicit_support(tmp_path):
    client = register(tmp_path)
    assert client.catalog() == {"table": "registered"}
    assert client.available_variables() == CALL[3]
    data = client.timeseries(*CALL)
    assert client.timeseries(*CALL[:3]) == data
    assert client.compare(*CALL[:3]) == client.compare(*CALL)
    assert data["mode"] == "local"
    first, second = (data["series"][v] for v in CALL[3])
    assert first["unit"] == "dB" and first["status"] == "partial"
    assert [r["value"] for r in first["records"]] == [None, 0.0]
    assert [r["value"] for r in second["records"]] == [-0.3, 0.3]
    assert client.compare(*CALL)["shared"] == ["2024-02"]
    cli_call = [
        "--workspace",
        str(tmp_path),
        "query",
        "--lon",
        "5",
        "--lat",
        "-2",
        "--window-m",
        "90",
        "--start",
        CALL[1],
        "--end",
        CALL[2],
        "--variables",
        *CALL[3],
    ]
    assert cli(*cli_call, "--coverage", cwd=tmp_path) == client.coverage(*CALL)
    assert cli(*cli_call, "--compare", cwd=tmp_path) == client.compare(*CALL)
    assert "records" not in client.coverage(*CALL)["series"]["s1.vv"]
    assert client.compare(*CALL[:3], ["s1.vv", "s5p.no2"])["missing"] == ["s5p.no2"]
    state = client.timeseries(client.point(5, -2, 30), *CALL[1:])["series"]
    assert {v["status"] for v in state.values()} == {"missing_input"}
    assert (
        client.coverage(POINT, "2024-01-01", "2024-02-01", CALL[3])["series"]["s2.ndvi"]["status"]
        == "no_record"
    )
    with pytest.raises(ValueError, match="already"):
        client.add("table", tmp_path)


@pytest.mark.parametrize("args", [(181, 0), (0, -91), (0, float("nan")), (0, 0, -1), (0, 0, 0.5)])
def test_point_validation(args):
    with pytest.raises(ValueError):
        GRiTS.point(*args)


@pytest.mark.parametrize(
    "bad",
    [
        TABLE + TABLE.splitlines()[1],
        TABLE.replace("0.0,private", "NaN,private"),
        TABLE.replace("4,9,,", "10,9,,"),
        TABLE.replace("01-01,dB", "01-01,other"),
        TABLE.replace("2024-02-08", "2024-02-30"),
    ],
)
def test_invalid_local_records_are_not_measurements(tmp_path, bad):
    client = register(tmp_path)
    (tmp_path / "series.csv").write_text(bad)
    with pytest.raises(ValueError):
        client.timeseries(*CALL)


def test_no_implicit_files_or_reprojection(tmp_path, monkeypatch):
    client = register(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert GRiTS().catalog() == {}
    with pytest.raises(ValueError):
        GRiTS().case(mode="local")
    with pytest.raises(ValueError):
        client.timeseries(POINT, CALL[2], CALL[1], CALL[3])
    with pytest.raises(ValueError):
        client.timeseries(*CALL[:3], ["s1.vv", "s1.vv"])
    with pytest.raises(ValueError):
        client.timeseries(*CALL[:3], ["unknown.value"])
    foreign = tmp_path / "other"
    foreign.mkdir()
    try:
        (foreign / "series.csv").symlink_to(tmp_path / "series.csv")
    except OSError:
        return
    other = GRiTS(foreign)
    other.init()
    with pytest.raises(ValueError):
        other.add("table", foreign)


def test_two_extra_sources_and_coverage_checks():
    local = GRiTS()
    rows = local.case(details=True)
    assert rows["series"]["hls"]["records"][1]["value"] == 0.4
    assert rows["series"]["s5p"]["records"][0]["value"] == -1.0
    assert rows["coverage_checks"]["phenocam"]["stations"] == 0
    assert local.case(overlap=["hls", "s2"])["any_pass"] == 2
    for bad in (82, -1, 64):
        inputs = series.synthetic()
        inputs["extra-qc"]["l30"][0]["accepted"] = bad
        with pytest.raises(ValueError):
            series.observations(inputs)
    with pytest.raises(ValueError):
        local.case(mode="unknown")
