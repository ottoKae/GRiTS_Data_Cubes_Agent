"""Four synthetic native grids sharing a point, written offline with the pinned producers."""

import json
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest

from grits_agent import GRiTS

for module in ("landsat_grits", "nltgrits", "s3_grits", "era5grits"):
    pytest.importorskip(module)

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import xarray as xr
import zarr

LON, LAT = 113.971149, 22.527422
POINT = GRiTS.point(LON, LAT)
START, STOP = "2025-12-01", "2025-12-02"
KEYS = ["landsat.ndvi", "ntl.a2", "s3.lst", "era5.t2m"]
WHEN = datetime(2025, 12, 1, 4, tzinfo=UTC)


def landsat(root):
    import rasterio
    from landsat_grits.bands import PRODUCTS
    from landsat_grits.grid import GridSpec
    from landsat_grits.storage import SceneStore
    from pyproj import Transformer
    from rasterio.transform import from_origin
    from shapely.geometry import box, mapping

    x, y = Transformer.from_crs(4326, 32649, always_xy=True).transform(LON, LAT)
    grid = GridSpec(
        "49QHE",
        "EPSG:32649",
        from_origin(x - 135, y + 45, 30, 30),
        7,
        5,
        30,
        mapping(box(113, 22, 114, 23)),
        "fixture.parquet",
        "a" * 64,
    )
    product = PRODUCTS["oli-l2"]
    assets = {}
    root.mkdir()
    for name in [b.asset_key for b in product.optical_bands] + ["qa_pixel", "qa_radsat"]:
        values = np.full((5, 7), 0 if name.startswith("qa") else 10000, dtype="uint16")
        if name == "nir08":
            values[1, 4] = 20000
        if name == "qa_pixel":
            values[1, 3] = 8
            values[1, 5] = 16
        path = root / (name + ".tif")
        with rasterio.open(
            path,
            "w",
            driver="GTiff",
            width=7,
            height=5,
            count=1,
            dtype="uint16",
            crs=grid.crs,
            transform=grid.transform,
        ) as dst:
            dst.write(values, 1)
        assets[name] = {"href": str(path)}
    store = SceneStore(root / "oli-l2" / "30m.zarr", product, grid, chunk=16)
    assert store.append(
        {
            "type": "Feature",
            "id": "fixture-scene",
            "collection": product.collection,
            "geometry": grid.geometry,
            "properties": {"datetime": WHEN.isoformat(), "platform": product.platforms[0]},
            "assets": assets,
        }
    )


def lights(root, product="VNP46A2", year=2025):
    from nltgrits.blackmarble import _SPECS, GAP, QA, RAD, STEP, N, grid_metadata, locate
    from nltgrits.cube import VERSION, init_store
    from nltgrits.metadata import tile_metadata

    tile, r, c = locate(LON, LAT)
    folder = root / tile
    folder.mkdir(parents=True)
    x, y = 110 + np.arange(N) * STEP, 30 - np.arange(N) * STEP
    grid = grid_metadata(tile, x, y)
    start = date.fromisoformat(START)
    stop = start
    if product == "VNP46A2":
        data = {
            RAD: [0, 7, 8, 9, 10, -999.9],
            GAP: [99] * 6,
            QA: [0, 1, 0, 0, 0, 0],
            "Snow_Flag": [0, 0, 1, 0, 0, 0],
            "QF_Cloud_Mask": [48, 48, 48, 112, 49, 48],
        }
    elif product == "VNP46A1":
        data = {"DNB_At_Sensor_Radiance": [1, 2], "QF_Cloud_Mask": [48, 48], "QF_DNB": [0, 4]}
    else:
        band = "AllAngle_Composite_Snow_Free"
        if product == "VNP46A4":
            start = date(year, 1, 1)
        stop = date(year, 12, 31)
        data = {band: [2], band + "_Quality": [0], band + "_Num": [15]}
    layers = {}
    for key in data:
        dtype, fill, scale, offset, unit = _SPECS[product][key]
        layers[key] = {
            "dtype": np.dtype(dtype).name,
            "source_fill_value": np.dtype(dtype).type(fill).item(),
            "source_scale_factor": scale,
            "source_offset": offset,
            "source_units": unit,
        }
    entries = [
        SimpleNamespace(day=start + timedelta(days=i), product=product)
        for i in range(len(next(iter(data.values()))))
    ]
    cube, sig = init_store(folder, entries, grid, x, y, layers)
    for name, values in data.items():
        cube[name][:, r, c] = np.array(values, dtype=layers[name]["dtype"])
    rows = [
        dict(
            **grid,
            product=product,
            collection="002",
            date=g.day,
            time_index=i,
            range_start=g.day.isoformat(),
            range_end=max(stop, g.day).isoformat(),
            zarr_path=tile + "/cube.zarr",
            processing_signature=sig,
            schema_version=VERSION,
            platform="SUOMI-NPP",
        )
        for i, g in enumerate(entries)
    ]
    cube.attrs.update(tile_metadata(product, rows, grid, layers))
    pq.write_table(pa.Table.from_pylist(rows), root / "catalog.parquet")


def slstr(root, indices=(0, 1, 5)):
    from s3_grits.demo import _simulate
    from s3_grits.grid import Grid
    from s3_grits.store import build

    grid = Grid(113, 22)
    paths = []
    for i in indices:
        t = WHEN + timedelta(hours=i * 12)
        name = (
            f"S3A_SL_2_LST____{t:%Y%m%dT%H%M%S}_{t + timedelta(minutes=3):%Y%m%dT%H%M%S}_"
            f"{t + timedelta(days=1):%Y%m%dT%H%M%S}_0179_001_{i + 1:03}_0540_SIM_O_NT_004.SEN3"
        )
        path = root.parent / name
        _simulate(path, grid, t, i)
        paths.append(path)
    build(paths, root, grid, synthetic=True)


def weather(root, variable="t2m", offset=0):
    from era5grits.config import VARIABLES
    from era5grits.cube import build_cube

    source_name, _, unit, _ = VARIABLES[variable]

    root.mkdir()
    values = np.array([[[0, 1], [2, 289]], [[0, 1], [2, 290]]], dtype="float32")
    raw = root / "source.nc"
    source = xr.Dataset(
        {source_name: (("time", "latitude", "longitude"), values, {"units": unit})},
        coords={
            "time": np.array(["2025-12-01T00", "2025-12-01T01"], dtype="datetime64[ns]")
            + np.timedelta64(offset, "h"),
            "latitude": [22.25, 22.5],
            "longitude": [113.75, 114.0],
        },
    )
    source.to_netcdf(raw)
    begin = WHEN.replace(hour=offset)
    end = begin + timedelta(hours=2)
    store = root / "field.zarr"
    build_cube(
        [raw],
        store,
        variable=variable,
        source_variable=source_name,
        start=begin,
        end=end,
        bbox=(113.75, 22.25, 114, 22.5),
    )
    record = {
        "product": "surface",
        "variable": variable,
        "start": begin.isoformat(),
        "end_exclusive": end.isoformat(),
        "path": store.name,
    }
    pq.write_table(pa.Table.from_pylist([record]), root / "catalog.parquet")
    return record


@pytest.fixture(scope="module")
def cubes(tmp_path_factory):
    root = tmp_path_factory.mktemp("joint")
    db = GRiTS(root)
    db.init()
    for kind, build in (("landsat", landsat), ("ntl", lights), ("s3", slstr), ("era5", weather)):
        build(root / kind)
        db.add(kind, root / kind)
    return db


def test_same_point_four_native_grids(cubes):
    found = GRiTS.discover(cubes.workspace, children=True)
    assert {entry["kind"] for entry in found} == {"ntl", "s3", "landsat", "era5"}
    assert cubes.available_variables() == sorted(KEYS + ["landsat.red"])
    data = cubes.timeseries(POINT, START, STOP)
    groups = data["series"]
    assert set(groups) == set(cubes.available_variables())
    assert {g["grid"]["crs"] for g in groups.values()} == {"EPSG:32649", "EPSG:4326"}
    sr = groups["landsat.red"]
    assert (sr["grid"]["row"], sr["grid"]["col"]) == (1, 4)
    assert sr["records"][0]["value"] == pytest.approx(0.075)
    assert groups["landsat.ndvi"]["records"][0]["value"] == pytest.approx(0.275 / 0.425)
    assert groups["ntl.a2"]["records"][0]["value"] == 0
    assert groups["ntl.a2"]["accepted"] == 1
    lst = groups["s3.lst"]
    assert lst["synthetic"] and lst["unit"] == "K" and lst["accepted"] == 2
    assert [r["phase"] for r in lst["records"]] == ["night", "day"]
    assert lst["records"][1]["uncertainty_k"] == pytest.approx(0.8)
    temp = groups["era5.t2m"]
    assert temp["grid"]["global_col"] == 456 and temp["grid"]["global_row"] == 270
    assert [r["value"] for r in temp["records"]] == [289, 290]
    assert temp["status"] == "partial" and temp["expected_hours"] == 24 and temp["missing_hours"] == 22
    assert [r["hour_utc"] for r in temp["records"]] == [0, 1]
    assert cubes.compare(POINT, START, STOP, KEYS)["shared"] == ["2025-12"]
    assert json.loads(json.dumps(data, allow_nan=False)) == data
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-m",
            "grits_agent",
            "--workspace",
            str(cubes.workspace),
            "query",
            "--lon",
            str(LON),
            "--lat",
            str(LAT),
            "--start",
            START,
            "--end",
            STOP,
            "--compare",
        ],
        cwd=cubes.workspace,
        capture_output=True,
        check=True,
    )
    assert json.loads(result.stdout) == cubes.compare(POINT, START, STOP)


def test_proposals_use_observed_labels_and_never_fill_failed_qc(cubes):
    result = cubes.acquisition_plan(POINT, START, STOP, KEYS)
    assert [request["source"] for request in result["searches"]] == ["era5"]
    assert result["searches"][0]["windows"] == [
        {"start": "2025-12-01T02:00:00Z", "end_exclusive": "2025-12-02T00:00:00Z"}
    ]
    by_source = result["series"]
    assert by_source["s3.lst"]["next"] == "synthetic_only"
    assert by_source["ntl.a2"]["accepted_bins"] == 1
    assert by_source["era5.t2m"]["empty_bins"] == by_source["era5.t2m"]["missing_hours"] == 22
    assert all("records" not in group for group in by_source.values())
    rejected = cubes.acquisition_plan(GRiTS.point(LON, LAT, 90), START, STOP, ["landsat.ndvi"])
    assert rejected["searches"] == []
    assert rejected["series"]["landsat.ndvi"]["next"] == "review_qc"
    week = cubes.acquisition_plan(POINT, START, "2025-12-08", ["ntl.a2"])
    assert week["series"]["ntl.a2"]["qc_only_bins"] == 5
    assert week["searches"][0]["windows"] == [{"start": "2025-12-07", "end_exclusive": "2025-12-08"}]
    outside = cubes.acquisition_plan(GRiTS.point(0, 0), START, STOP, ["ntl.a2"])
    assert outside["series"]["ntl.a2"]["next"] == "check_grid"
    assert outside["searches"] == [] and "empty_bins" not in outside["series"]["ntl.a2"]


def test_qc_dates_and_missing_inputs(cubes):
    coverage = cubes.coverage(POINT, START, "2025-12-08")["series"]
    assert all("records" not in group for group in coverage.values())
    assert coverage["ntl.a2"]["rejected"] == 5
    assert coverage["s3.lst"]["rejected"] == 1
    no_input = cubes.compare(POINT, START, STOP, ["ntl.a3", "s3.lst", "era5.u10"])
    assert no_input["status"] == "missing_input" and set(no_input["missing"]) == {"ntl.a3", "era5.u10"}
    end_only = cubes.timeseries(POINT, "2025-11-01", START)
    assert {g["status"] for g in end_only["series"].values()} == {"no_record"}
    wide = cubes.timeseries(GRiTS.point(LON, LAT, 90), START, STOP, KEYS)["series"]
    ndvi = wide["landsat.ndvi"]["records"][0]
    assert (ndvi["valid"], ndvi["total"], ndvi["value"]) == (7, 9, None)
    assert all(wide[key]["records"][0]["total"] == 1 for key in KEYS[1:])
    assert cubes.compare(POINT, STOP, "2025-12-05", KEYS)["shared"] == []


def test_outside_is_per_source_and_never_the_nearest_edge(cubes):
    point = GRiTS.point(113.45, 22.43)
    series = cubes.timeseries(point, START, STOP, KEYS)["series"]
    assert series["landsat.ndvi"]["status"] == series["era5.t2m"]["status"] == "outside_grid"
    assert series["ntl.a2"]["status"] == "rejected"
    assert series["s3.lst"]["returned"] == 2
    assert cubes.compare(point, START, STOP, KEYS)["status"] == "outside_grid"
    assert cubes.timeseries(GRiTS.point(0, 0), START, STOP, ["ntl.a2"])["series"]["ntl.a2"] == {
        "status": "outside_grid"
    }


@pytest.mark.parametrize("product", ["VNP46A1", "VNP46A3", "VNP46A4"])
def test_radiance_products_do_not_share_a_quantity(tmp_path, product):
    db = GRiTS(tmp_path)
    db.init()
    lights(tmp_path / "n", product)
    db.add("ntl", tmp_path / "n")
    key = "ntl." + product[-2:].lower()
    assert db.available_variables() == [key]
    group = db.timeseries(POINT, "2025-01-01", "2026-01-01")["series"][key]
    assert group["accepted"] == 1 and group["product"] == product
    assert group["records"][0]["period_end_exclusive"] == (STOP if product.endswith("1") else "2026-01-01")
    planned = db.acquisition_plan(POINT, "2025-01-01", "2026-01-01", [key])["series"][key]
    assert planned["accepted_bins"] == 1
    assert planned["bins"] == {"1": 365, "3": 12, "4": 1}[product[-1]]
    if product.endswith("1"):
        assert group["rejected"] == 1
    if product.endswith("4"):
        assert db.coverage(POINT, START, STOP)["series"][key]["status"] == "no_record"


@pytest.mark.parametrize("variable", ["d2m", "u10", "v10", "sp", "msl"])
def test_surface_analyses_use_the_producer_units(tmp_path, variable):
    from era5grits.config import VARIABLES

    root = tmp_path / "archive"
    weather(root, variable)
    db = GRiTS(tmp_path)
    db.init()
    db.add("era5", root)
    assert db.available_variables() == ["era5." + variable]
    result = db.timeseries(POINT, START, STOP)["series"]["era5." + variable]
    assert result["unit"] == VARIABLES[variable][2]
    assert result["accepted"] == 2
    cube = zarr.open_group(root / "field.zarr", mode="r+")
    cube.attrs["source_variable"] = "VAR_2T"
    with pytest.raises(ValueError, match="Unexpected ERA5"):
        db.timeseries(POINT, START, STOP)


def test_era5_joins_distinct_hours_and_checks_overlaps_across_batches(tmp_path):
    db = GRiTS(tmp_path)
    db.init()
    early, late = tmp_path / "early", tmp_path / "late"
    weather(late, offset=2)
    weather(early)
    db.add("era5", late, also=[early])
    hourly = db.timeseries(POINT, START, STOP)["series"]["era5.t2m"]
    assert [r["hour_utc"] for r in hourly["records"]] == list(range(4))
    assert hourly["missing_hours"] == 20
    (request,) = db.acquisition_plan(POINT, START, STOP)["searches"]
    assert request["windows"][0]["start"] == START + "T04:00:00Z"
    duplicate = tmp_path / "duplicate"
    weather(duplicate)
    other = GRiTS(tmp_path / "other")
    other.init()
    other.add("era5", early, also=[duplicate])
    with pytest.raises(ValueError, match="Duplicate"):
        other.timeseries(POINT, START, STOP)


def test_era5_grid_times_and_catalog_paths(tmp_path):
    db = GRiTS(tmp_path)
    db.init()
    root = tmp_path / "weather"
    row = weather(root)
    db.add("era5", root)
    for path in ("../field.zarr", str(tmp_path / "outside.zarr")):
        pq.write_table(pa.Table.from_pylist([dict(row, path=path)]), root / "catalog.parquet")
        with pytest.raises(ValueError, match="inside"):
            db.timeseries(POINT, START, STOP)
    pq.write_table(pa.Table.from_pylist([row, row]), root / "catalog.parquet")
    with pytest.raises(ValueError, match="Duplicate"):
        db.timeseries(POINT, START, STOP)
    pq.write_table(pa.Table.from_pylist([row]), root / "catalog.parquet")
    cube = zarr.open_group(root / "field.zarr", mode="r+")
    cube["t2m"][0, 0, 1] = np.nan
    series = db.timeseries(POINT, START, STOP)["series"]["era5.t2m"]
    assert series["rejected"] == 1 and series["missing_hours"] == 22
    cube["t2m"].attrs["units"] = "degC"
    with pytest.raises(ValueError, match="units"):
        db.timeseries(POINT, START, STOP)
    cube["t2m"].attrs["units"] = "K"
    cube["global_col"][0] = 0
    with pytest.raises(ValueError, match="indices"):
        db.timeseries(POINT, START, STOP)


def test_era5_wrapping_and_ties():
    from grits_agent.geographic import _global_node

    assert _global_node(GRiTS.point(149, 89.99))["global_col"] == 0
    assert _global_node(GRiTS.point(-0.25, 51))["global_col"] == 1439
    assert _global_node(GRiTS.point(-0.125, 0))["global_col"] == 0
    assert _global_node(GRiTS.point(0, 0.125))["global_row"] == 359
    assert _global_node(GRiTS.point(-180, -10)) == _global_node(GRiTS.point(180, -10))


def test_landsat_reader_refuses_uncommitted_tail_and_changed_scale(tmp_path_factory):
    # Leave room for the writer and Zarr atomic filenames on Windows.
    tmp_path = tmp_path_factory.mktemp("ls")
    root = tmp_path / "tile"
    landsat(root)
    store = root / "oli-l2" / "30m.zarr"
    db = GRiTS(tmp_path)
    db.init()
    db.add("landsat", store)
    before = {p: p.stat().st_mtime_ns for p in store.parent.rglob("*") if p.is_file()}
    assert db.coverage(POINT, START, STOP)["series"]["landsat.red"]["accepted"] == 1
    assert before == {p: p.stat().st_mtime_ns for p in store.parent.rglob("*") if p.is_file()}
    z = zarr.open_group(store, mode="r+")
    z["optical/scale"][0, :] = 1
    with pytest.raises(ValueError, match="calibration"):
        db.timeseries(POINT, START, STOP)
    z["optical/time"].resize((2,))
    with pytest.raises(ValueError, match="Uncommitted"):
        db.timeseries(POINT, START, STOP)


def test_explicit_batches_and_overlaps(tmp_path, cubes):
    first, second = tmp_path / "annual1", tmp_path / "annual2"
    lights(first, "VNP46A4", year=2024)
    lights(second, "VNP46A4")
    db = GRiTS(tmp_path / "workspace")
    db.init()
    db.add("ntl", second, also=[first, cubes.workspace / "ntl"])
    assert db.available_variables() == ["ntl.a2", "ntl.a4"]
    result = db.timeseries(POINT, "2024-01-01", "2026-01-01")["series"]
    assert [r["date"] for r in result["ntl.a4"]["records"]] == ["2024-01-01", "2025-01-01"]
    assert result["ntl.a2"]["accepted"] == 1
    duplicate = tmp_path / "duplicate"
    lights(duplicate, "VNP46A4")
    conflict = GRiTS(tmp_path / "conflict")
    conflict.init()
    conflict.add("ntl", second, also=[duplicate])
    with pytest.raises(ValueError, match="Duplicate period"):
        conflict.timeseries(POINT, "2025-01-01", "2026-01-01")
    with pytest.raises(ValueError, match="distinct"):
        db.add("s3", cubes.workspace / "s3", also=[cubes.workspace / "s3"])


def test_s3_batches_keep_time_order_and_reject_mixed_simulations(tmp_path, cubes):
    early, late = tmp_path / "first", tmp_path / "last"
    slstr(early, (0,))
    slstr(late, (1,))
    db = GRiTS(tmp_path)
    db.init()
    db.add("s3", late, also=[early])
    rows = db.timeseries(POINT, START, STOP)["series"]["s3.lst"]["records"]
    assert [r["phase"] for r in rows] == ["night", "day"]
    other = GRiTS(tmp_path / "overlap")
    other.init()
    other.add("s3", cubes.workspace / "s3", also=[early])
    with pytest.raises(ValueError, match="Duplicate"):
        other.timeseries(POINT, START, STOP)
    z = zarr.open_group(early / "cube.zarr", mode="r+")
    z["covered"][0, 47, 97] = False
    group = db.timeseries(POINT, START, STOP)["series"]["s3.lst"]
    assert group["uncovered"] == 1 and group["returned"] == 1
    z.attrs["synthetic"] = False
    with pytest.raises(ValueError, match="synthetic"):
        db.timeseries(POINT, START, STOP)
    z["lst_k"].attrs["units"] = "degC"
    with pytest.raises(ValueError, match="units"):
        db.timeseries(POINT, START, STOP)


def test_native_mcp_session_uses_only_synthetic_workspace(cubes):
    import asyncio
    import os

    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def exercise():
        params = StdioServerParameters(
            command=sys.executable,
            cwd=str(cubes.workspace),
            args=["-I", "-B", "-m", "grits_agent", "--workspace", str(cubes.workspace), "mcp"],
            env={k: os.environ[k] for k in ("PROJ_DATA", "GDAL_DATA", "PROJ_NETWORK") if k in os.environ},
        )
        async with stdio_client(params) as io, ClientSession(*io) as session:
            await session.initialize()
            params = {"lon": LON, "lat": LAT, "start": START, "end": STOP, "variables": KEYS}
            info = await session.call_tool("local_catalog", {})
            assert info.structuredContent["variables"] == sorted(KEYS + ["landsat.red"])
            for view in ("records", "coverage", "compare", "plan"):
                reply = await session.call_tool("query_series", dict(params, view=view))
                assert not reply.isError, reply.content
                result = reply.structuredContent
                assert "fixture-scene" not in json.dumps(result)
                assert str(cubes.workspace) not in str(reply.content)
                if view == "records":
                    assert "id" not in result["series"]["landsat.ndvi"]["records"][0]
                    assert result["series"]["s3.lst"]["synthetic"]
                    assert result["series"]["era5.t2m"]["records"][1]["hour_utc"] == 1
                elif view == "plan":
                    assert result == cubes.acquisition_plan(POINT, START, STOP, KEYS)
                elif view == "compare":
                    assert result["shared"] == ["2025-12"]
                else:
                    assert "records" not in result["series"]["era5.t2m"]

    asyncio.run(asyncio.wait_for(exercise(), timeout=120))


def test_regional_native_products_keep_each_grid_and_utc_support(tmp_path, cubes):
    db = GRiTS(tmp_path)
    db.init()
    for kind in ("landsat", "ntl", "s3", "era5"):
        db.add(kind, cubes.workspace / kind)
    aoi = GRiTS.bbox(113.96, 22.49, 114.01, 22.54)
    keys = KEYS + ["landsat.red"]
    request = (aoi, START, STOP, keys)
    direct = db.timeseries(*request)
    result = db.build_region(*request)
    assert result["status"] == "registered" and result["variables"] == sorted(keys)
    assert db.build_region(*request) == result
    stored = db.timeseries(*request)
    for key in keys:
        assert stored["series"][key] == dict(direct["series"][key], origin="regional_cube")
    (landsat_row,) = stored["series"]["landsat.ndvi"]["records"]
    assert (landsat_row["valid"], landsat_row["total"], landsat_row["value"]) == (33, 35, 0)
    assert stored["series"]["landsat.ndvi"]["status"] == "partial"
    temp = stored["series"]["era5.t2m"]
    assert temp["missing_hours"] == 22 and [r["value"] for r in temp["records"]] == [289, 290]
    (ntl,) = stored["series"]["ntl.a2"]["records"]
    assert ntl["total"] == 144 and ntl["valid"] == 1 and ntl["value"] is None
    thermal = stored["series"]["s3.lst"]
    assert thermal["synthetic"] and thermal["unit"] == "K"
    assert {r["phase"] for r in thermal["records"]} == {"day", "night"}
    assert all(r["covered"] <= r["total"] for r in thermal["records"])
    assert db.compare(*request)["shared"] == []
    assert db.timeseries(POINT, START, STOP, KEYS) == cubes.timeseries(POINT, START, STOP, KEYS)
    batch = tmp_path / result["batch"]
    z = zarr.open_group(str(batch / "cube.zarr"), mode="r")
    (row,) = [
        r for r in pq.read_table(batch / "catalog.parquet").to_pylist() if r["variable"] == "landsat.ndvi"
    ]
    grid = z[row["group"]]
    assert grid["value"].shape == (1, 5, 7)
    assert grid["value"][0, 1, 4] == pytest.approx(0.275 / 0.425)
    assert not grid["valid"][0, 1, 3] and not grid["valid"][0, 1, 5]
    assert (
        db.timeseries(aoi, START, "2025-12-03", ["ntl.a2"])["series"]["ntl.a2"]["origin"]
        == "regional_and_native"
    )
    with pytest.raises(ValueError, match="Overlapping"):
        db.build_region(aoi, START, "2025-12-03", ["ntl.a2"])
    assert len(db.inventory()["regional_batches"]) == 1


def test_region_does_not_promote_nearest_neighbour_or_invalid_zero(cubes):
    small = GRiTS.bbox(113.971, 22.526, 113.974, 22.528)
    groups = cubes.timeseries(small, START, "2025-12-03", ["era5.t2m", "ntl.a2"])["series"]
    assert groups["era5.t2m"]["status"] == "no_centres"
    a, b = groups["ntl.a2"]["records"]
    assert a["total"] == 1 and a["value"] == 0 and b["value"] is None
    assert cubes.compare(small, START, STOP, ["era5.t2m", "ntl.a2"])["status"] == "incomplete"


def test_planning_rechecks_new_native_hours_in_an_existing_day(tmp_path):
    from grits_agent.regional import query

    first, second = tmp_path / "first", tmp_path / "second"
    weather(first, offset=0)
    weather(second, offset=2)
    client = GRiTS(tmp_path)
    client.init()
    area = client.bbox(113.99, 22.49, 114.01, 22.51)
    keys = ["era5.t2m"]
    query(client, area, START, STOP, keys, None, None, build=True, inputs={"era5": (first,)})
    assert client.coverage(area, START, STOP, keys)["series"]["era5.t2m"]["returned"] == 2
    client.add("era5", first, also=[second])
    assert client.coverage(area, START, STOP, keys)["series"]["era5.t2m"]["returned"] == 4
    plan = client.acquisition_plan(area, START, STOP, keys)
    assert plan["series"]["era5.t2m"]["accepted_bins"] == 4
    assert plan["searches"][0]["windows"][0]["start"] == START + "T04:00:00Z"
