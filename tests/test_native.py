"""Use real producer writers with tiny synthetic arrays and no accounts."""

import pytest

from grits_agent import GRiTS


def test_hls_monthly_uses_grid_and_observation_counts(tmp_path):
    pytest.importorskip("grits_resolver")
    pytest.importorskip("hlsgrits")
    import numpy as np
    from affine import Affine
    from hlsgrits.hls_io import SpatialMeta, open_or_create_zarr_store, write_monthly_zarr

    cube = tmp_path / "HLS_monthly.zarr"
    grid = SpatialMeta(32631, Affine(30, 0, 499955, 0, -30, 45), 3, 3)
    store = open_or_create_zarr_store(cube, "31NEA", grid, {})
    values = np.zeros((3, 3), dtype="float32")
    valid = np.full((3, 3), 3, dtype="uint8")
    sources = np.ones_like(valid)
    for month, count in [("2024-01", 3), ("2024-02", 2)]:
        valid[1, 1] = count
        sources[0, 0] = 0
        write_monthly_zarr(store, month, {"NDVI": values}, valid, sources, (3, 3))
    client = GRiTS(tmp_path)
    client.init()
    assert GRiTS.discover(cube)[0]["kind"] == "hls"
    client.add("hls", cube)
    aoi = client.point(3, 0, 90)
    call = (aoi, "2024-01-01", "2024-03-01", ["hls.ndvi"])
    result = client.timeseries(*call)["series"]["hls.ndvi"]
    assert result["status"] == "partial" and result["tile"] == "31NEA"
    assert [(r["valid"], r["value"]) for r in result["records"]] == [(8, 0.0), (7, None)]
    assert result["grid"]["bounds"] == [499955, -45, 500045, 45]
    plan = client.acquisition_plan(aoi, "2024-01-01", "2024-04-01", ["hls.ndvi"])
    assert plan["series"]["hls.ndvi"]["qc_only_bins"] == 1
    assert plan["searches"][0]["windows"] == [{"start": "2024-03-01", "end_exclusive": "2024-04-01"}]
    with pytest.raises(ValueError, match="odd"):
        client.timeseries(client.point(3, 0, 60), *call[1:])
    outside = client.timeseries(client.point(4, 0), *call[1:])
    assert outside["series"]["hls.ndvi"]["status"] == "outside_grid"
    with pytest.raises(ValueError, match="tile"):
        client.timeseries(*call, tile="49QHE")
    polygon = client.bbox(2.9996, -0.0004, 3.0004, 0.0004)
    region = client.build_region(polygon, *call[1:])
    assert region["status"] == "registered"
    subset = client.timeseries(polygon, *call[1:])["series"]["hls.ndvi"]
    assert [(r["total"], r["valid"], r["value"]) for r in subset["records"]] == [(9, 8, 0.0), (9, 7, None)]
    store["time"][1] = store["time"][0]
    with pytest.raises(ValueError, match="time"):
        client.timeseries(*call)


def test_s5p_single_target_cell_preserves_units_and_utc(tmp_path):
    pytest.importorskip("s5p_grits")
    import numpy as np
    import pandas as pd
    import zarr
    from s5p_grits.grid import parse_grid_id
    from s5p_grits.products import product_spec
    from s5p_grits.store import OrbitStore

    grid = parse_grid_id("N00_E000")
    spec = product_spec("no2", "offl")
    path = tmp_path / "zarr" / "cube.zarr"
    store = OrbitStore(path, spec, grid)
    rows = []
    for hour, value in enumerate([-1e-6, np.nan, 0.0]):
        ms = pd.Timestamp(f"2024-01-01 {hour:02}:00", tz="UTC").value // 1_000_000
        x = np.full((len(spec.bands), 100, 100), value, dtype="float32")
        index = store.write(str(hour), grid, x, np.isfinite(x), ms, 100 + hour)
        rows.append(
            {
                "product_key": "no2",
                "collection_id": spec.collection_id,
                "parent_grid_id": grid.parent_grid_id,
                "task_kind": "grid",
                "grid_id": "N00_E000",
                "time_start_ms": ms,
                "system_index": str(hour),
                "orbit": 100 + hour,
                "zarr_path": "zarr/cube.zarr",
                "observation_index": index,
                "synthetic": True,
            }
        )
    zarr.open_group(str(path), mode="a").attrs["synthetic"] = True
    catalog = tmp_path / "catalog" / "plan.parquet"
    catalog.parent.mkdir()
    pd.DataFrame(rows).to_parquet(catalog, index=False)
    client = GRiTS(tmp_path)
    client.init()
    assert GRiTS.discover(catalog)[0]["kind"] == "s5p"
    client.add("s5p", catalog)
    aoi = client.point(0.006, 0.009, 270)
    result = client.timeseries(aoi, "2024-01-01", "2024-01-02", ["s5p.no2"])["series"]["s5p.no2"]
    assert result["synthetic"] and result["unit"] == "mol m-2" and result["accepted"] == 2
    assert result["grid"]["lon"] == result["grid"]["lat"] == 0.005
    first, second, third = result["records"]
    assert first["value"] == pytest.approx(-1e-6) and first["utc"].endswith("Z")
    assert second["value"] is None and third["value"] == 0.0
    empty = client.coverage(aoi, "2023-12-31", "2024-01-01", ["s5p.no2"])
    assert empty["series"]["s5p.no2"]["status"] == "no_record"


def test_automatic_tile_discovery_requires_unique_support():
    from types import SimpleNamespace

    pytest.importorskip("grits_resolver")
    from grits_agent.native import SelectionRequired, _tile

    aoi = GRiTS.point(3, 0)
    rows = [
        SimpleNamespace(
            crs="EPSG:32631",
            transform=(30, 0, 499955, 0, -30, 45),
            width=3,
            height=3,
            tile_id=tile,
            grid_id=tile,
        )
        for tile in ("first", "second")
    ]
    assert _tile(rows[:1], aoi, None) == "first"
    assert _tile(rows, aoi, "second") == "second"
    with pytest.raises(SelectionRequired) as error:
        _tile(rows, aoi, None)
    assert error.value.choices == ["first", "second"]
