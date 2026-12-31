"""Exercise the public, offline series guide against its actual catalog and readers."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, ValidationError

from grits_agent import series

ROOT = Path(__file__).resolve().parents[1]


def test_catalog_and_published_links():
    schema = json.loads((series.CATALOG.parent / "cube.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    profiles = series.tools()
    assert len(profiles) == len({p["id"] for p in profiles}) == len({p["repository"] for p in profiles}) == 12
    assert set(series.SERIES) <= {p["id"] for p in profiles}
    for profile in profiles:
        validator.validate(profile)
        for filename in ("README.md", "README.zh-CN.md"):
            assert profile["repository"] + "/blob/main/" in (ROOT / filename).read_text(encoding="utf-8")
    incomplete = dict(profiles[0])
    del incomplete["spatial"]
    with pytest.raises(ValidationError):
        validator.validate(incomplete)
    assert {p["id"] for p in series.tools("temperature")} == {"s3", "era5"}
    assert not series.tools("imaginary instrument")


def test_cli_from_arbitrary_directory(tmp_path):
    def run(*args):
        return subprocess.run(
            [sys.executable, "-I", "-B", str(ROOT / "examples/series.py"), *args],
            cwd=tmp_path,
            capture_output=True,
            encoding="utf-8",
            check=True,
        ).stdout

    assert json.loads(run("--find", "VIIRS"))[0]["id"] == "ntl"
    demo = json.loads(run("--demo", "--month", "2025-12"))
    assert demo["mode"] == "synthetic"
    assert json.loads(run("--demo", "--overlap", "s1", "s2"))["months"] == ["2025-12"]
    assert len(demo["series"]) == 9
    (tmp_path / "fine.json").write_text(json.dumps(series.synthetic()["fine"]), encoding="utf-8")
    state = json.loads(run("--input", str(tmp_path), "--month", "2025-12"))
    assert state["series"]["ntl"]["status"] == "missing_input"
    assert state["series"]["s1"]["records"][0]["value"] == [0.0, -12.0]
    assert str(tmp_path) not in json.dumps(state)
    assert [p.name for p in tmp_path.iterdir()] == ["fine.json"]


def test_demo_preserves_status_and_annual_support():
    data = series.synthetic()
    report = series.report(data, mode="synthetic")["series"]
    assert report["s1"]["status"] == "partial"
    assert report["aef"]["expected_slots"] == 1
    assert report["s2"]["empty_slots"] == ["2025-11"]
    assert "expected_slots" not in report["landsat"]
    nov = series.report(data, mode="synthetic", month="2025-11")["series"]
    assert nov["s2"]["status"] == "no_record"
    assert nov["s1"]["status"] == "rejected"
    assert nov["s1"]["records"][0]["value"] is None
    assert nov["aef"]["records"][0]["label"] == "2025"
    dec = series.report(data, mode="synthetic", month="2025-12")["series"]
    assert dec["ntl"]["records"][0]["value"] == 0
    assert dec["s3"]["records"][0]["value"] is None
    older = series.report(data, mode="synthetic", month="2018-02")["series"]
    assert all(r["status"] == "outside_sample" for r in older.values())


def test_multiple_scenes_remain_separate_and_duplicates_fail():
    data = series.synthetic()
    data["landsat"].append({**data["landsat"][0], "scene": "another-scene", "track": "another-path"})
    rows = series.observations(data)
    assert len(rows["landsat"]) == 2
    data["landsat"].append(data["landsat"][0])
    with pytest.raises(ValueError, match="duplicate"):
        series.observations(data)


@pytest.mark.parametrize(
    "change",
    [
        {"count": -1},
        {"count": 82},
        {"count": True},
        {"count": 64},
        {"vh": float("inf")},
        {"vv": None},
        {"month": "2025-13"},
    ],
)
def test_invalid_radar_rows_fail_closed(change):
    data = series.synthetic()
    data["fine"]["radar"][1].update(change)
    with pytest.raises(ValueError):
        series.observations(data)


def test_geometry_and_sparse_source_boundaries():
    data = series.synthetic()
    data["fine"]["bounds"][1] -= 10
    with pytest.raises(ValueError, match="footprint"):
        series.observations(data)
    with pytest.raises(ValueError, match="time zone"):
        series.utc_day("2025-12-01")
    assert series.utc_day("2025-12-01T00:15+08:00") == "2025-11-30"
    spans = series.calendar("s3", "2017-01", "2026-01")
    assert len(spans) == 92 and spans[0] == "2018-05"
    assert series.calendar("landsat", "1973-01", "2026-01") == []


def test_intersection_preserves_support_and_missing_inputs():
    data = series.synthetic()
    group = series.MONTHLY
    assert series.overlap(data, group, mode="synthetic")["all_pass"] == 0
    monthly = series.overlap(data, group, mode="local")
    assert monthly["expected"] == 90
    assert monthly["any_pass"] == 2
    data["fine"]["optical"].append({**data["fine"]["optical"][0], "item": "second"})
    pair = series.overlap(data, ["s1", "s2"], mode="synthetic")
    assert pair["months"] == ["2025-12"] and pair["all_pass"] == 1
    assert pair["expected"] == 2 and pair["any_pass"] == 1
    del data["context"]["s3"]
    partial = series.overlap(data, group, mode="synthetic")
    assert partial["missing"] == ["s3"] and "all_pass" not in partial
    for names in [["s1"], ["s1", "s1"], ["s1", "aef"], ["s2", "landsat"]]:
        with pytest.raises(ValueError):
            series.overlap(data, names, mode="synthetic")


def test_notebook_runs_offline_without_stored_outputs():
    notebook = json.loads((ROOT / "examples/shenzhen_bay.ipynb").read_text(encoding="utf-8"))
    cells = []
    for cell in notebook["cells"]:
        if cell["cell_type"] == "code":
            assert cell["execution_count"] is None and not cell["outputs"]
            cells.append("".join(cell["source"]))
    cells.append("assert counts['any_pass'] == 89 and export_folder is None and dec['mode'] == 'synthetic'")
    subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", "-"],
        cwd=ROOT / "examples",
        input="\n\n".join(cells).encode("utf-8"),
        check=True,
    )
