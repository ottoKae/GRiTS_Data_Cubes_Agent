"""Run the real point reader and producer kernels on tiny, synthetic GeoTIFFs."""

import io
import json
import math
import sys

import pytest

pytest.importorskip("s1grits")
pytest.importorskip("s2grits")
pytest.importorskip("hlsgrits")
pytest.importorskip("landsat_grits")

import landsat_grits.catalog
import numpy as np
import rasterio
import zarr
from rasterio.transform import from_origin
from rasterio.warp import transform
from test_point_cube import POINT, Response, s2_item

from grits_agent import GRiTS, Project, catalogues, manager, pixels, point_cube, ranges
from grits_agent.point_assets import ASF, LP, PC

START, END = "2025-11-01", "2025-12-01"
TILE = "49QHE"
TRACK = f"{TILE}_ASCENDING_TK11"
KEYS = ["s1.vv", "s1.vh", "s2.ndvi", "hls.ndvi", "landsat.red", "landsat.ndvi"]


def tiff(value, dtype, side):
    x, y = transform("EPSG:4326", "EPSG:32649", [POINT["lon"]], [POINT["lat"]])
    x, y = math.floor(x[0] / 60) * 60, math.ceil(y[0] / 60) * 60
    with rasterio.io.MemoryFile() as file:
        with file.open(
            driver="GTiff",
            width=512,
            height=512,
            count=1,
            dtype=dtype,
            crs="EPSG:32649",
            transform=from_origin(x - 256 * side, y + 256 * side, side, side),
            tiled=True,
            blockxsize=128,
            blockysize=128,
        ) as ds:
            ds.write(np.full((512, 512), value, dtype=dtype), 1)
        return file.read()


class Samples:
    """Build public catalogue responses whose links resolve only in memory."""

    def __init__(self):
        self.files = {}
        self.requests = []
        self.pages = {}

    def sentinel(self, scl=4):
        item = s2_item()
        for k, (value, dtype, side) in {
            "red": (3000, "uint16", 10),
            "nir": (7000, "uint16", 10),
            "scl": (scl, "uint8", 20),
        }.items():
            asset = item["assets"][k]
            data = self.files[asset["href"]] = tiff(value, dtype, side)
            asset["file:size"] = len(data)
        self.pages[catalogues.S2_COLLECTION] = [item]

    def landsat(self, mss=False, qa=0):
        prefix = "LM03_L1TP" if mss else "LC09_L2SP"
        collection = "landsat-c2-l1" if mss else "landsat-c2-l2"
        name = f"{prefix}_122044_20251114"
        stem = f"{name}_20251115_02_T1"
        root = f"https://{PC}/landsat-c2/level-{1 if mss else 2}/standard/example/{stem}"
        item = {
            "id": name + "_02_T1",
            "collection": collection,
            "assets": {},
            "properties": {
                "platform": "landsat-3" if mss else "landsat-9",
                "datetime": "2025-11-14T03:15:00Z",
                "proj:shape": [512, 512],
                "instruments": ["mss" if mss else "oli"],
            },
        }
        bands = {"qa_pixel": ("QA_PIXEL", qa), "qa_radsat": ("QA_RADSAT", 0)}
        if mss:
            bands["red"] = ("B5", 91)
        else:
            bands.update(red=("SR_B4", 12000), nir08=("SR_B5", 22000))
        for k, (suffix, value) in bands.items():
            url = f"{root}/{stem}_{suffix}.TIF"
            self.files[url] = tiff(value, "uint8" if mss and k == "red" else "uint16", 60 if mss else 30)
            item["assets"][k] = {"href": url}
        self.pages[collection] = [item]

    def granule(self, product, day, values):
        utc = f"2025-11-{day:02d}T03:00:00Z"
        fields = {}
        if product.startswith("HLS"):
            name = f"HLS.{product[3:]}.T{TILE}.2025{304 + day}T030000.v2.0"
            root = f"https://{LP}/lp-prod-protected/{product}.020/{name}/{name}."
        else:
            date = f"202511{day:02d}"
            name = f"OPERA_L2_RTC-S1_T011-000001-IW1_{date}T030000Z_{date}T050000Z_S1A_30_v1.0"
            fields["AdditionalAttributes"] = [
                {"Name": "ASCENDING_DESCENDING", "Values": ["ASCENDING"]},
                {"Name": "PATH_NUMBER", "Values": ["11"]},
            ]
            root = f"https://{ASF}/OPERA/OPERA_L2_RTC-S1/{name}/{name}_"
        files, links = [], []
        for k, v in values.items():
            url = f"{root}{k}.tif"
            dtype = "uint8" if k == "Fmask" else "int16" if k.startswith("B") else "float32"
            data = self.files[url] = tiff(v, dtype, 30)
            files.append({"Name": url.rsplit("/", 1)[-1], "SizeInBytes": len(data)})
            links.append({"URL": url})
        umm = dict(
            GranuleUR=name,
            TemporalExtent={"RangeDateTime": {"BeginningDateTime": utc}},
            DataGranule={"ArchiveAndDistributionInformation": files},
            RelatedUrls=links,
            **fields,
        )
        self.pages.setdefault(product, []).append({"umm": umm})


@pytest.fixture
def client(tmp_path, monkeypatch):
    db = GRiTS(tmp_path)
    db.init()
    samples = Samples()

    def page(url, params, *, cmr=False):
        return samples.pages[params["short_name" if cmr else "collections"]]

    class Connection:
        def __init__(self, host, timeout):
            self.host = host

        def request(self, method, selector, headers):
            assert method == "GET"
            data = samples.files[f"https://{self.host}{selector}"]
            start, end = map(int, headers["Range"].removeprefix("bytes=").split("-"))
            end = min(end, len(data) - 1)
            samples.requests.append(end - start + 1)
            self.reply = Response(
                206,
                data[start : end + 1],
                Content_Range=f"bytes {start}-{end}/{len(data)}",
                Content_Length=str(end - start + 1),
                ETag='"sample"',
            )

        def getresponse(self):
            return self.reply

        def close(self):
            pass

    def in_process(python, target, job, rows):
        assert python == sys.executable
        with monkeypatch.context() as child:
            child.chdir(target)
            child.setattr(sys, "stdin", io.StringIO(json.dumps([job, rows])))
            try:
                pixels.main()
            except SystemExit as exc:
                return exc.code
            return 0

    monkeypatch.setattr(catalogues, "_pages", page)
    monkeypatch.setattr(ranges, "HTTPSConnection", Connection)
    monkeypatch.setattr(landsat_grits.catalog, "sign_href", lambda href: href)
    monkeypatch.setattr(manager, "interpreter", lambda key: sys.executable)
    monkeypatch.setattr(point_cube, "_run", in_process)
    return db, samples


def confirm(client, keys, cap=8, tile=TILE):
    db, samples = client
    kwargs = {"aoi": POINT, "start": START, "end": END, "variables": keys, "tile": tile, "point_cube": True}
    before = len(samples.requests)
    (job,) = db.online_plan(**kwargs)["jobs"]
    assert len(samples.requests) == before
    result = db.handoff(**kwargs, job_id=job["job_id"], max_mib=cap)
    assert result["transferred_bytes"] == sum(samples.requests[before:]) <= cap * 2**20
    assert result["status"] == "registered"
    path = db.workspace / result["directory"]
    z = zarr.open_group(str(path / "cube.zarr"), mode="r")
    assert z.metadata.zarr_format == 3 and z.attrs["point"] == POINT
    assert z[keys[0]].metadata.dimension_names == ("time", "lat", "lon")
    assert z[keys[0]].shape == (1, 1, 1)
    assert "https://" not in json.dumps(dict(z.attrs))
    return path, z


def four_sources(samples):
    samples.sentinel()
    samples.landsat()
    for day, vv, vh in [(1, 0.01, 0.001), (13, 0.19, 0.019), (25, 1, 0)]:
        samples.granule("OPERA_L2_RTC-S1_V1", day, {"VV": vv, "VH": vh})
    for day, b04, nir, qa in [
        (1, 2500, 7000, 0),
        (2, 1000, 6000, 32),
        (4, 2000, 5000, 0),
        (5, 5000, 4000, 4),
    ]:
        l30 = day % 2 == 0
        samples.granule(
            "HLSL30" if l30 else "HLSS30", day, {"B04": b04, "B05" if l30 else "B8A": nir, "Fmask": qa}
        )


def test_four_sources_auto_register_and_compare_offline(client):
    db, samples = client
    four_sources(samples)
    for source in ("s1", "s2", "hls", "landsat"):
        keys = [k for k in KEYS if k.startswith(source + ".")]
        path, z = confirm(client, keys)
        if source in ("s1", "hls"):
            assert z["contributing_count"][0, 0, 0] == (2 if source == "s1" else 3)
    assert sorted(KEYS) == db.available_variables()
    samples.pages.clear()
    samples.files.clear()
    assert db.online_plan(POINT, START, END, KEYS, point_cube=True)["jobs"] == []
    groups = db.timeseries(POINT, START, END, KEYS, track=TRACK)["series"]
    expected = [-10, -20, 0.5, 0.5, 0.13, 0.275 / 0.535]
    for key, value in zip(KEYS, expected, strict=True):
        (row,) = groups[key]["records"]
        assert row["value"] == pytest.approx(value, abs=1e-5)
        assert row["origin"] == "point_cube"
        assert row["cells"][0]["pixel_m"] == (10 if key == "s2.ndvi" else 30)
    assert db.compare(POINT, START, END, KEYS)["shared"] == ["2025-11"]
    for place in (dict(POINT, window_m=30), dict(POINT, lat=22.53)):
        assert db.compare(place, START, END, KEYS)["status"] == "missing_input"
    with (path / "cube.zarr" / "zarr.json").open("ab") as out:
        out.write(b" ")
    with pytest.raises(ValueError, match="has changed"):
        db.online_plan(POINT, START, END, KEYS, point_cube=True)


def test_qc_rejections_stay_in_the_inventory(client):
    db, samples = client
    samples.sentinel(scl=10)
    samples.landsat(qa=8)
    samples.granule("HLSL30", 7, {"B04": 2000, "B05": 6000, "Fmask": 0})
    samples.granule("HLSS30", 8, {"B04": 2000, "B8A": 6000, "Fmask": 0})
    keys = ["s2.ndvi", "hls.ndvi", "landsat.ndvi"]
    for key in keys:
        _, z = confirm(client, [key])
        assert np.isnan(z[key][0, 0, 0]) and not z[key + "_valid"][0, 0, 0]
    samples.pages.clear()
    plan = db.online_plan(POINT, START, END, keys, point_cube=True)
    assert not plan["jobs"] and not plan["remote_checked"]
    assert all(v["next"] == "review_qc" and v["qc_only_bins"] == 1 for v in plan["series"].values())
    assert db.compare(POINT, START, END, keys)["union"] == []


def test_mss_keeps_60m_dn_and_no_ndvi(client):
    db, samples = client
    samples.landsat(mss=True)
    _, z = confirm(client, ["landsat.mss_red_dn"], tile=None)
    assert z["landsat.mss_red_dn"].attrs["units"] == "DN"
    (row,) = db.timeseries(POINT, START, END)["series"]["landsat.mss_red_dn"]["records"]
    assert row["cells"][0]["pixel_m"] == 60 and row["value"] == 91
    assert db.available_variables() == ["landsat.mss_red_dn"]


def test_exhaustion_never_registers_partial_work_and_allows_fresh_confirmation(client):
    db, samples = client
    for day in range(1, 10):
        samples.granule(
            "HLSL30" if day % 2 else "HLSS30",
            day,
            {"B04": 1000, "B05" if day % 2 else "B8A": 3000, "Fmask": 0},
        )
    with pytest.raises(RuntimeError, match="budget"):
        confirm(client, ["hls.ndvi"], cap=1)
    attempts = db.workspace / ".grits" / "requests"
    (failed,) = attempts.glob("*-failed-*")
    report = json.loads((failed / "transfer.json").read_bytes())
    assert 0 < report["bytes"] == sum(samples.requests) <= 2**20
    assert not db.available_variables() and not (failed / "receipt.json").exists()
    confirm(client, ["hls.ndvi"], cap=4)
    assert db.available_variables() == ["hls.ndvi"] and failed.is_dir()


def test_wrong_raster_type_or_s1_tile_stops_before_registration(client):
    db, samples = client
    samples.sentinel()
    item = samples.pages[catalogues.S2_COLLECTION][0]
    asset = item["assets"]["scl"]
    samples.files[asset["href"]] = tiff(4, "int8", 20)
    with pytest.raises(RuntimeError, match="not registered"):
        confirm(client, ["s2.ndvi"])
    assert not db.available_variables()
    samples.requests.clear()
    samples.granule("OPERA_L2_RTC-S1_V1", 1, {"VV": 0.1, "VH": 0.01})
    with pytest.raises(RuntimeError, match="not registered"):
        confirm(client, ["s1.vv"], tile="50SMK")
    assert not samples.requests and not db.available_variables()


AREA = GRiTS.bbox(113.9702, 22.5269, 113.9723, 22.5280)


def test_four_regional_cog_jobs_keep_native_windows_and_quality(client):
    db, samples = client
    four_sources(samples)
    for source in ("s1", "s2", "hls", "landsat"):
        keys = [k for k in KEYS if k.startswith(source + ".")]
        args = AREA, START, END, keys
        before = len(samples.requests)
        (job,) = db.online_plan(*args, tile=TILE, build=True)["jobs"]
        assert len(samples.requests) == before and job["action"] == "build_region_cube"
        assert "point" not in job and job["bounds"] == [113.9702, 22.5269, 113.9723, 22.5280]
        result = db.handoff(*args, tile=TILE, build=True, job_id=job["job_id"], max_mib=16)
        assert result["transferred_bytes"] == sum(samples.requests[before:]) <= 16 * 2**20
        region = result["regional"]
        assert region["status"] == "registered" and region["job_id"] == job["job_id"]
        z = zarr.open_group(str(db.workspace / region["batch"] / "cube.zarr"), mode="r")
        assert z["g0"]["value"].shape[1] > 1 and z["g0"]["value"].shape[2] > 1
        assert "https://" not in json.dumps(dict(z.attrs))
    samples.pages.clear()
    assert not db.online_plan(AREA, START, END, KEYS, build=True)["jobs"]
    assert len(db.inventory()["regional_batches"]) == 4
    groups = db.timeseries(AREA, START, END, KEYS, track=TRACK)["series"]
    for key, value in zip(KEYS, [-10, -20, 0.5, 0.5, 0.13, 0.275 / 0.535], strict=True):
        (row,) = groups[key]["records"]
        assert row["valid"] == row["total"] > 1 and row["value"] == pytest.approx(value, abs=1e-5)
        assert groups[key]["grids"][row["grid_id"]]["step"] == (10 if key == "s2.ndvi" else 30)
    assert db.compare(AREA, START, END, KEYS)["shared"] == ["2025-11"]
    assert db.compare(POINT, START, END, KEYS)["status"] == "missing_input"


def test_confirmation_binds_polygon_and_budget_failure_stays_private(client):
    db, samples = client
    samples.sentinel(scl=8)
    # A changed boundary can have the same bounding box.
    triangle = {"type": "Polygon", "coordinates": [[AREA["coordinates"][0][i] for i in (0, 1, 2, 0)]]}
    area = GRiTS.bbox(113.954, 22.512, 113.988, 22.542)
    query = START, END, ["s2.ndvi"]
    (item,) = db.online_plan(AREA, *query, build=True)["jobs"]
    with pytest.raises(ValueError, match="matching current job"):
        db.handoff(triangle, *query, build=True, job_id=item["job_id"], max_mib=8)
    assert not samples.requests
    (job,) = db.online_plan(area, *query, build=True)["jobs"]
    with pytest.raises(RuntimeError, match="budget"):
        db.handoff(area, *query, build=True, job_id=job["job_id"], max_mib=1)
    assert 0 < sum(samples.requests) <= 2**20 and not db.inventory()["regional_batches"]
    result = db.handoff(AREA, *query, build=True, job_id=item["job_id"], max_mib=8)
    assert result["regional"]["status"] == "registered"
    group = db.timeseries(AREA, *query)["series"]["s2.ndvi"]
    assert group["status"] == "rejected" and group["records"][0]["value"] is None
    assert not db.online_plan(AREA, *query, build=True)["jobs"]


def test_download_projects_recheck_and_share_one_cap_without_mcp(client):
    db, samples = client
    four_sources(samples)
    p = Project.create(db.workspace, AREA, START, END, KEYS, tile=TILE, track=TRACK, budget_mib=18)
    assert not p.plan()["jobs"] and not samples.requests
    plan = p.plan(online=True)
    ids = [j["job_id"] for j in plan["jobs"]]
    assert len(ids) == 4 and plan["estimated_bytes"] is None
    assert not samples.requests and "provider_args" not in json.dumps(plan)
    with pytest.raises(ValueError, match="minimum"):
        p.download(ids, max_mib=2)
    with pytest.raises(ValueError, match="budget"):
        p.download(ids, max_mib=19)
    with pytest.raises(ValueError, match="current project plan"):
        p.download([ids[0], "0" * 24], max_mib=16)
    assert not samples.requests
    receipt = Project(db.workspace).download(ids, max_mib=16)
    assert {r["source"] for r in receipt["jobs"]} == {"s1", "s2", "hls", "landsat"}
    assert all(r["status"] == "registered" for r in receipt["jobs"])
    assert 0 < receipt["charged_bytes"] == sum(samples.requests) <= 16 * 2**20
    assert p.budget["charged_bytes"] == receipt["charged_bytes"]
    assert p.budget["held_bytes"] == 0 and p.budget["attempts"] == 4
    assert len(p.series()) == len(KEYS) and not p.build()["new_records"]
    before = list(samples.requests)
    with pytest.raises(ValueError, match="matching current job"):
        p.download(ids[0], max_mib=2)
    assert samples.requests == before and not p.plan(online=True)["jobs"]
    assert p.status()["catalogue"]["jobs_for_review"] == 0


def test_interrupted_project_transfer_reserves_unknown_bytes_across_entry_points(client):
    db, samples = client
    samples.sentinel(scl=8)
    area = GRiTS.bbox(113.954, 22.512, 113.988, 22.542)
    args = area, START, END, ["s2.ndvi"]
    project = Project.create(db.workspace, *args, budget_mib=1)
    (job,) = project.plan(online=True)["jobs"]
    with pytest.raises(RuntimeError, match="budget"):
        project.download(job["job_id"], max_mib=1)
    before = sum(samples.requests)
    assert 0 < before <= 2**20 and not project.series()
    assert Project(db.workspace).budget["held_bytes"] == 2**20
    with pytest.raises(ValueError, match="budget"):
        db.handoff(*args, build=True, job_id=job["job_id"], max_mib=1)
    assert sum(samples.requests) == before and project.budget["attempts"] == 1


def test_explorer_confirms_rechecks_and_registers_without_copying_inputs(client):
    from grits_agent.library import Library, Problem

    db, samples = client
    four_sources(samples)
    folder = db.workspace / "library"
    lib = Library(folder)
    params = {
        "name": "Subset",
        "area": AREA,
        "start": START,
        "end": END,
        "variables": KEYS,
        "tile": TILE,
        "track": TRACK,
        "budget_mib": 16,
    }
    review = lib.plan(params=params)
    jobs = [j["job_id"] for j in review["jobs"]]
    assert len(jobs) == 4 and not samples.requests and not list(folder.iterdir())
    states = []

    def stop_after_one(progress):
        states.append(progress)
        return progress["done"] == 0

    result = lib.download(review["ticket"], jobs, 16, before_job=stop_after_one)
    assert len(states) == 2 and result["stopped"]
    assert states[-1]["charged_bytes"] == sum(samples.requests) > 0
    assert len(result["jobs"]) == 1 and result["jobs"][0]["status"] == "registered"
    (item,) = lib.catalog()["items"]
    assert item["id"] == result["item"]["id"]
    with pytest.raises(Problem, match="expired"):
        lib.download(review["ticket"], jobs, 16)
    remaining = lib.plan(key=item["id"])
    rest = [j["job_id"] for j in remaining["jobs"]]
    assert len(rest) == 3
    complete = lib.download(remaining["ticket"], rest, remaining["budget"]["remaining_bytes"] // 2**20)
    assert complete["budget"]["charged_bytes"] == sum(samples.requests) <= 16 * 2**20
    assert all(v["records"] == 1 for v in lib.view(item["id"])["series"].values())
    assert not lib.plan(key=item["id"])["jobs"]
