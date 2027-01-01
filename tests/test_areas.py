"""Small offline regional contracts for every client platform."""

import asyncio
import json
import sys

import pytest

from grits_agent import GRiTS, areas, cli

pytest.importorskip("shapely")
import numpy as np
import shapely
import zarr

from grits_agent.area_grid import NoCentres, clip
from grits_agent.area_store import Frames, publish
from grits_agent.native import OutsideGrid

BOX = GRiTS.bbox(0, 0, 3, 3)
HOLE = {"type": "Polygon", "coordinates": [*BOX["coordinates"], *GRiTS.bbox(1, 1, 2, 2)["coordinates"]]}
START, END = "2025-01-01", "2025-01-02"


def feature(name, code, geom):
    return {
        "type": "Feature",
        "geometry": geom,
        "properties": {"name": name, "code": code, "other": "not exported"},
    }


@pytest.mark.parametrize(
    "bad",
    [
        (1, 0, 1, 1),
        (0, -91, 1, 2),
        (179, 0, -179, 1),
        (-120, 0, 140, 1),
        (0, 0, True, 1),
        (0, 0, np.inf, 1),
        (0, 0, 1, float("nan")),
    ],
)
def test_bad_box(bad):
    with pytest.raises(ValueError, match="WGS84"):
        GRiTS.bbox(*bad)


@pytest.mark.parametrize(
    "bad",
    [
        {"type": "Point", "coordinates": [0, 0]},
        {"type": "Polygon", "coordinates": [[[0, 0], [1, 1], [1, 0], [0, 1], [0, 0]]]},
        {"type": "Polygon", "coordinates": [[[0, 0], [1, 1], [1, 0], [0, 1]]]},
        {"type": "Polygon", "coordinates": [[[0, 0], [1, 1], [1, None], [0, 0]]]},
        dict(BOX, crs={"type": "name", "properties": {"name": "EPSG:3857"}}),
        {"type": "FeatureCollection", "features": [BOX]},
        "https://invalid.example/admin.geojson",
    ],
)
def test_invalid_geometry_fails_before_any_selection(bad):
    with pytest.raises(ValueError):
        GRiTS.geojson(bad)


def test_administrative_name_code_and_multipart_selection(tmp_path):
    features = [feature("城区", 12, HOLE), feature("另一行政区", "007", GRiTS.bbox(5, 0, 6, 1))]
    data = {"type": "FeatureCollection", "features": features}
    path = tmp_path / "admin.geojson"
    path.write_text(json.dumps(data), encoding="utf-8-sig")
    a = GRiTS.geojson(path, admin="城区")
    assert a == GRiTS.geojson(data, admin="12", field="code")
    assert GRiTS.geojson(data, admin="007", field="code") == GRiTS.geojson(features[1])
    assert areas.describe(GRiTS.geojson(data))["parts"] == 2
    assert areas.describe(a)["region_id"] != areas.describe(BOX)["region_id"]
    assert areas.describe(GRiTS.geojson(data)) == areas.describe(
        GRiTS.geojson(dict(data, features=features[::-1]))
    )
    features[1]["properties"]["name"] = "城区"
    for name in ("城", "城区", "missing"):
        with pytest.raises(ValueError, match="exact"):
            GRiTS.geojson(data, admin=name)
    db = GRiTS(tmp_path)
    db.init()
    added = db.add_region("城区-12", a)
    assert db.region("城区-12") == a and db.regions() == [added]
    assert db.inventory()["regions"] == [added]
    with pytest.raises(FileExistsError):
        db.add_region("城区-12", BOX)
    with pytest.raises(ValueError, match="name"):
        db.region("../outside")
    (saved,) = (tmp_path / ".grits" / "boundaries").iterdir()
    assert "not exported" not in saved.read_text(encoding="utf8")
    saved.write_text(json.dumps(dict(json.loads(saved.read_bytes()), geometry=BOX)), encoding="utf8")
    with pytest.raises(ValueError, match="identity"):
        db.region("城区-12")


def test_region_cli_and_exclusive_modes(tmp_path):
    db = GRiTS(tmp_path)
    db.init()
    path = tmp_path / "boundary.geojson"
    path.write_text(json.dumps(feature("test", 7, BOX)), encoding="utf8")

    def run(*flags):
        return cli.dispatch(cli.parser().parse_args(["--workspace", str(tmp_path), *flags]))

    added = run("region", "add", "district", "--geojson", str(path), "--field", "code", "--admin", "7")
    assert run("region", "list") == [added]
    query = ["query", "--start", START, "--end", END, "--variables", "era5.t2m"]
    saved = [*query, "--region", "district"]
    result = run(*saved)
    assert result == run(*query, "--bbox", "0", "0", "3", "3") == run(*query, "--geojson", str(path))
    assert result["series"]["era5.t2m"]["status"] == "missing_input"
    assert run(*saved, "--build")["status"] == "no_data"
    assert db.inventory()["regional_batches"] == []
    for flags in (
        ("--lon", "1", "--lat", "1"),
        ("--window-m", "90"),
        ("--admin", "7"),
        ("--build", "--coverage"),
        ("--online", "--point-cube"),
    ):
        with pytest.raises(ValueError):
            run(*saved, *flags)


def test_centres_hole_boundary_and_size_guard(monkeypatch):
    g = shapely.geometry.shape(HOLE)
    w = clip(g, [-0.5, 0.5, 1.5, 2.5, 3.5], [2.5, 1.5, 0.5], 1)
    assert w.slices == (slice(0, 3), slice(1, 4))
    assert w.inside.sum() == 8 and not w.inside[1, 1]
    assert clip(shapely.box(0, 0, 1, 1), [0, 1], [1, 0], 1).inside.all()
    with pytest.raises(NoCentres):
        clip(shapely.box(0.1, 0.1, 0.2, 0.2), [0], [0], 1)
    with pytest.raises(OutsideGrid):
        clip(g, [18], [7], 1)
    with pytest.raises(ValueError, match="regular"):
        clip(g, [0, 0], [1, 0], 1)
    monkeypatch.setattr("grits_agent.area_grid.MAX_CELLS", 4)
    with pytest.raises(ValueError, match="Split"):
        clip(g, [0.5, 1.5, 2.5], [2.5, 1.5, 0.5], 1)


def sample(db, stage, variable="era5.t2m"):
    f = Frames(HOLE, START, END, path=stage)
    w = clip(f.geometry, [0.5, 1.5, 2.5], [2.5, 1.5, 0.5], 1)
    data = np.arange(9, dtype=float).reshape(3, 3)
    data[1, 1] = 9999
    for h in range(2):
        covered = np.ones((3, 3), bool)
        covered[0, 0] = False
        valid = np.ones_like(covered)
        valid[0, 1] = h == 0
        f.emit(variable, w, START, data, valid, covered=covered, utc=f"{START}T0{h}:00:00Z", hour_utc=h)
    f.finish()
    return publish(db.workspace / ".grits", stage)


def test_observed_fraction_roundtrip_reuse_and_integrity(tmp_path):
    db = GRiTS(tmp_path)
    db.init()
    folder = tmp_path / ".grits" / "areas"
    folder.mkdir()
    first = sample(db, folder / ".first")
    assert sample(db, folder / ".second") == first
    query = (HOLE, START, END, ["era5.t2m"])
    grp = db.timeseries(*query)["series"]["era5.t2m"]
    assert grp["origin"] == "regional_cube" and grp["missing_hours"] == 22
    assert [(r["total"], r["covered"], r["valid"], r["value"]) for r in grp["records"]] == [
        (8, 7, 7, 5),
        (8, 7, 6, None),
    ]
    assert db.timeseries(BOX, *query[1:])["series"]["era5.t2m"]["status"] == "missing_input"
    assert db.timeseries(db.point(1, 1), *query[1:])["series"]["era5.t2m"]["status"] == "missing_input"
    root = tmp_path / first["batch"]
    z = zarr.open_group(str(root / "cube.zarr"), mode="r+")
    assert z.attrs["schema"] == "grits.region.v1"
    g = z["g0"]
    assert g["value"].shape == (2, 3, 3) and g["valid"][:].sum() == 13
    assert np.isnan(g["value"][:, 1, 1]).all() and not g["inside"][1, 1]
    assert not g["covered"][0, 0, 0] and g["covered"][1, 0, 1] and not g["valid"][1, 0, 1]
    g["value"][0, 0, 1] = -99
    with pytest.raises(ValueError, match="cube changed"):
        db.timeseries(*query)
    (root / "catalog.parquet").write_bytes(b"invalid")
    with pytest.raises(ValueError, match="catalogue changed"):
        db.inventory()


def test_first_regional_read_over_stdio(tmp_path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    db = GRiTS(tmp_path)
    db.init()
    db.add_region("islands", HOLE)
    folder = tmp_path / ".grits" / "areas"
    folder.mkdir()
    sample(db, folder / ".batch")

    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=["-I", "-B", "-m", "grits_agent", "--workspace", str(tmp_path), "mcp"],
            cwd=str(tmp_path),
        )
        async with stdio_client(params) as io, ClientSession(*io) as session:
            async with asyncio.timeout(60):
                await session.initialize()
                catalog = await session.call_tool("local_catalog", {})
                assert not catalog.isError and catalog.structuredContent["regions"][0]["name"] == "islands"
                query = {
                    "region": "islands",
                    "start": START,
                    "end": END,
                    "variables": ["era5.t2m"],
                    "view": "records",
                }
                result = await session.call_tool("query_series", query)
                assert not result.isError and str(tmp_path) not in str(result.structuredContent)
                rows = result.structuredContent["series"]["era5.t2m"]["records"]
                assert [(r["valid"], r["total"], r["value"]) for r in rows] == [(7, 8, 5), (6, 8, None)]

    asyncio.run(run())


def test_workspace_mcp_accepts_boundaries_without_file_access(tmp_path):
    from grits_agent.server import build_server

    db = GRiTS(tmp_path)
    db.init()
    db.add_region("sample", BOX)
    server = build_server(db)
    params = {"start": START, "end": END, "variables": ["s2.ndvi"]}

    async def run():
        tools = {tool.name: tool for tool in await server.list_tools()}
        props = tools["query_series"].inputSchema["properties"]
        assert {"bbox", "region"} <= props.keys()
        assert not {"geojson", "file", "build", "admin", "path"} & props.keys()
        answers = []
        for location in ({"region": "sample"}, {"bbox": [0, 0, 3, 3]}):
            _, answer = await server.call_tool("query_series", {**params, **location})
            answers.append(answer)
        assert answers[0] == answers[1] and answers[0]["mode"] == "regional"
        assert str(tmp_path) not in str(answers) and "coordinates" not in str(answers)

    asyncio.run(run())


def test_metadata_plan_uses_bbox_and_all_native_tiles_without_sending_polygons(tmp_path, monkeypatch):
    from grits_agent import catalogues

    db = GRiTS(tmp_path)
    db.init()
    calls = []

    def pages(url, params, *, cmr=False):
        calls.append((url, params))
        return []

    monkeypatch.setattr(catalogues, "_pages", pages)
    aoi = db.bbox(119.99, 22.47, 120.01, 22.51)
    args = aoi, START, "2025-02-01", ["ntl.a2", "s3.lst", "s1.vv", "s2.ndvi", "hls.ndvi", "landsat.red"]
    assert not db.acquisition_plan(*args)["remote_checked"] and not calls
    plan = db.online_plan(*args, build=True)
    assert len(plan["jobs"]) == 8 and not plan["download_started"]
    assert {j["tile"] for j in plan["jobs"] if j["source"] == "ntl"} == {"h29v06", "h30v06"}
    assert [j["source_grid"] for j in plan["jobs"] if j["source"] == "s3"] == [[119, 22], [120, 22]]
    assert len(calls) == 9
    for _, params in calls:
        if params.get("short_name") == "VNP46A2":
            assert params["point"] in ("115,25", "125,25")
        elif params.get("collections") == catalogues.S3_COLLECTION:
            assert params["bbox"] in ("119,22,120,23", "120,22,121,23")
        else:
            assert (params.get("bbox") or params.get("bounding_box")) == "119.99,22.47,120.01,22.51"
            assert "intersects" not in params and "point" not in params
    assert "coordinates" not in json.dumps(plan)
    assert not (tmp_path / ".grits/requests").exists()
    calls.clear()
    aoi = db.bbox(119.9901, 22.4701, 119.9902, 22.4702)
    empty = db.online_plan(aoi, START, END, ["ntl.a2", "s3.lst", "era5.t2m"], build=True)
    assert not empty["jobs"] and {g["next"] for g in empty["series"].values()} == {"no_centres"}
    with pytest.raises(ValueError, match="64"):
        db.online_plan(db.bbox(-50, 10, -30, 21), START, END, ["s3.lst"], build=True)
    with pytest.raises(ValueError, match="--build"):
        db.handoff(*args, job_id="0" * 24, max_mib=2)
    assert not calls


def test_an_observed_tile_never_hides_its_missing_neighbour(tmp_path, monkeypatch):
    from grits_agent import catalogues

    db = GRiTS(tmp_path)
    db.init()
    area = db.bbox(119.99, 22.47, 120.01, 22.51)
    folder = tmp_path / ".grits" / "areas"
    folder.mkdir()
    f = Frames(area, START, END, path=folder / ".prepared")
    w = clip(f.geometry, 119 + (np.arange(100) + 0.5) / 100, 23 - (np.arange(100) + 0.5) / 100, 0.01)
    f.emit(
        "s3.lst",
        w,
        START,
        np.full_like(w.inside, 300, dtype=float),
        w.inside,
        source_grid=[119, 22],
        phase="night",
        start_utc=START + "T09:00:00Z",
    )
    f.finish()
    publish(db.workspace / ".grits", f.path)
    monkeypatch.setattr(catalogues, "_pages", lambda *args: [])
    preview = db.online_plan(area, START, END, ["s3.lst"], build=True)
    (job,) = preview["jobs"]
    assert job["source_grid"] == [120, 22]
    assert preview["series"]["s3.lst"]["status"] == "partial"


def test_mixed_phases_stay_separate(tmp_path):
    db = GRiTS(tmp_path)
    db.init()
    folder = tmp_path / ".grits" / "areas"
    folder.mkdir()
    f = Frames(BOX, START, END, path=folder / ".prepared")
    w = clip(f.geometry, [0.5, 1.5, 2.5], [2.5, 1.5, 0.5], 1)
    for phase, ok in (("day", True), ("night", False)):
        mask = np.full(w.inside.shape, ok, dtype="uint8")
        mask[0, 0] = int(not ok)
        f.emit(
            "s3.lst",
            w,
            START,
            np.full(mask.shape, 280),
            mask,
            covered=mask,
            phase=phase,
            platform="S3A",
            source_grid=[0, 0],
            start_utc=START + "T09:00:00Z",
        )
    f.finish()
    publish(db.workspace / ".grits", f.path)
    group = db.timeseries(BOX, START, END, ["s3.lst"])["series"]["s3.lst"]
    assert {r["phase"]: r["value"] for r in group["records"]} == {"day": 280, "night": None}


@pytest.mark.parametrize(
    "stamp", ["2025-01-01T02:00:00Z", "2025-01-01 02:00:00+00:00", "2025-01-01 10:00:00+08:00"]
)
def test_scene_time_formats_keep_precise_utc_instant(stamp):
    from grits_agent.catalogues import _utc

    assert _utc(stamp).isoformat() == "2025-01-01T02:00:00+00:00"


def test_region_mcp_online_preview_never_writes(tmp_path, monkeypatch):
    from grits_agent import catalogues
    from grits_agent.server import build_server

    db = GRiTS(tmp_path)
    db.init()
    server = build_server(db, online=True)
    seen = []

    def empty(url, params, *, cmr=False):
        seen.append(params["bbox"])
        return []

    monkeypatch.setattr(catalogues, "_pages", empty)

    async def run():
        _, result = await server.call_tool(
            "online_plan",
            {
                "bbox": [113.96, 22.49, 114.01, 22.54],
                "variables": ["s3.lst"],
                "start": START,
                "end": END,
                "build": True,
            },
        )
        assert result["remote_checked"] and not result["download_started"]

    asyncio.run(run())
    assert seen == ["113,22,114,23", "114,22,115,23"]
    assert not (tmp_path / ".grits" / "requests").exists()
