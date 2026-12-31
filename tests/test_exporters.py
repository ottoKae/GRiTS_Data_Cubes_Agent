"""Exercise the public, offline series guide against its actual catalog and readers."""

import copy
import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("grits_resolver")
import numpy as np
from affine import Affine

from examples.shenzhen_bay import queries, read_context, read_cubes

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("n,threshold", [(81, 65), (729, 584)])
def test_quality_threshold_and_zero(n, threshold):
    values = np.zeros(n)
    valid = np.arange(n) < threshold
    assert read_cubes.summarize(values, valid) == (threshold, 0)
    values[0] = np.nan
    assert read_cubes.summarize(values, valid) == (threshold - 1, None)


def test_ndvi_applies_metadata_and_screening():
    # A scaled zero can be a valid value. A zero denominator and nodata are invalid.
    raw = {"red": np.full(10, 12), "nir_broad": np.full(10, 16)}
    raw["red"][0] = 0
    classes = np.array([4] * 8 + [6, 9])
    assets = {k: {"raster:bands": [{"scale": 0.1, "offset": -1, "nodata": 0}]} for k in ("red", "nir")}
    count, value = read_cubes.optical_value(raw, classes, assets)
    assert count == 8 and value == pytest.approx(0.5)
    raw["red"][1] = raw["nir_broad"][1] = 10
    assert read_cubes.optical_value(raw, classes, assets) == (7, None)


def test_projected_windows_share_exact_outer_edges():
    fine = SimpleNamespace(
        crs="EPSG:32649", width=10980, height=10980, transform=Affine(10, 0, 799980, 0, -10, 2500020)
    )
    radar = SimpleNamespace(crs=fine.crs, width=7387, height=4670, transform=(30, 0, 775770, 0, -30, 2530290))
    read_cubes.check_grid(fine, read_cubes.FINE, 10)
    read_cubes.check_grid(radar, read_cubes.RADAR, 30)
    radar.transform = (30, 0, 775785, 0, -30, 2530290)
    with pytest.raises(ValueError, match="grid"):
        read_cubes.check_grid(radar, read_cubes.RADAR, 30)


def test_context_checks_source_grid_clock_and_duplicate_days(tmp_path):
    assert read_context.read_context(tmp_path) == {}
    file = tmp_path / "era.json"
    t = datetime(2025, 12, 1, 6, tzinfo=UTC)
    row = ["20251201T06", 114, 22.5, t.timestamp() * 1000, 285]
    payload = {
        "collection": "ECMWF/ERA5/HOURLY",
        "rows": [["id", "longitude", "latitude", "time", "temperature_2m"], row],
        "projection": {"crs": "EPSG:4326", "transform": [0.25, 0, -180.125, 0, -0.25, 90.125]},
    }
    file.write_text(json.dumps(payload), encoding="utf-8")
    assert read_context.earth_engine_rows([file], "era") == [(t, [285])]
    with pytest.raises(ValueError, match="duplicate"):
        read_context.earth_engine_rows([file, file], "era")
    for idx, replacement in ((0, "20251201T07"), (1, 113.9), (3, t.timestamp() * 1000 + 3600000)):
        altered = copy.deepcopy(payload)
        altered["rows"][1][idx] = replacement
        file.write_text(json.dumps(altered), encoding="utf-8")
        with pytest.raises(ValueError):
            read_context.earth_engine_rows([file], "era")


def test_plans_and_temporal_reduction_are_offline():
    plan = queries.sentinel_hub("2025-12")
    assert plan["input"]["bounds"]["bbox"] == [113.97, 22.52, 113.98, 22.53]
    assert plan["output"]["width"] == plan["output"]["height"] == 1
    with pytest.raises(ValueError):
        queries.sentinel_hub("2018-04")
    with pytest.raises(ValueError):
        queries.earth_engine(None, "era", 2019, 2021)
    results = read_context.summarize([("2025-01", 0), ("2025-01", 4), ("2025-02", None)])
    assert results == [
        {"month": "2025-01", "total": 2, "count": 2, "value": 2},
        {"month": "2025-02", "total": 1, "count": 0, "value": None},
    ]
