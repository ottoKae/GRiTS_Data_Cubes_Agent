"""Exercise the public wire formats offline. No catalogue or data account is needed."""

import csv
import json
import subprocess

import pytest

from grits_agent import GRiTS, cli, handoff, manager, online
from grits_agent import catalogues as cat

POINT = GRiTS.point(113.971149, 22.527422)
START, END = "2025-12-01", "2026-01-01"
NIGHT = POINT, START, END, ["ntl.a2"]


@pytest.fixture
def db(tmp_path, monkeypatch):
    client = GRiTS(tmp_path)
    client.init()
    monkeypatch.setattr(cat, "_get", lambda *_: pytest.fail("Unexpected network request"))
    monkeypatch.setattr(manager, "executable", lambda *_: pytest.fail("Unexpected provider execution"))
    return client


def granule(day=1, size=40, tile="h29v06", stamp="2026001130059"):
    doy = f"2025{334 + day:03d}"
    name = f"VNP46A2.A{doy}.{tile}.002.{stamp}.h5"
    return {
        "umm": {
            "CollectionReference": {"ShortName": "VNP46A2", "Version": "2"},
            "TemporalExtent": {"RangeDateTime": {"BeginningDateTime": f"2025-12-{day:02d}T00:00:00Z"}},
            "DataGranule": {
                "Identifiers": [{"IdentifierType": "ProducerGranuleId", "Identifier": name}],
                "ArchiveAndDistributionInformation": [{"SizeInBytes": size}],
            },
        }
    }


def cmr(monkeypatch, *rows):
    def get(url, params, headers):
        assert url == cat.CMR and params["version"] == "2" and not headers
        return {"items": list(rows), "hits": len(rows)}, {}

    monkeypatch.setattr(cat, "_get", get)


def test_preview_only_local_empty_bins_and_utc_limits(db, monkeypatch, tmp_path):
    # Exercise the real local gap builder, with one valid zero and one QC-only label.
    (tmp_path / "catalog.parquet").touch()
    monkeypatch.setattr("grits_agent.geographic.catalog_keys", lambda *_: {"ntl.a2"})
    db.add("ntl", tmp_path)
    monkeypatch.setattr(
        db,
        "_native",
        lambda *_: {
            "ntl.a2": {
                "unit": "nW cm-2 sr-1",
                "records": [{"date": "2025-12-01", "value": 0}, {"date": "2025-12-03", "value": None}],
            }
        },
    )
    args = POINT, START, "2025-12-05", ["ntl.a2"]
    assert not db.acquisition_plan(*args)["remote_checked"]
    calls = []

    def get(url, params, headers):
        assert url == cat.CMR and not headers
        assert params["point"] == "113.971149,22.527422"
        calls.append(params["temporal"])
        return {"items": [granule(n) for n in range(1, 6)] + [granule(2, tile="h28v06")], "hits": 6}, {}

    monkeypatch.setattr(cat, "_get", get)
    result = db.online_plan(*args)
    assert calls == ["2025-12-02T00:00:00Z,2025-12-03T00:00:00Z", "2025-12-04T00:00:00Z,2025-12-05T00:00:00Z"]
    assert result["series"]["ntl.a2"]["qc_only_bins"] == 1
    assert result["series"]["ntl.a2"]["accepted_bins"] == 1
    assert (
        result["estimated_bytes"] == 80 and result["confirmation_required"] and not result["download_started"]
    )
    assert [j["candidates"] for j in result["jobs"]] == [1, 1]
    assert len({j["job_id"] for j in result["jobs"]}) == 2
    assert "VNP46A2.A" not in json.dumps(result) and str(tmp_path) not in json.dumps(result)
    assert not (tmp_path / ".grits/requests").exists()


def test_local_review_blocks_lookup(db, tmp_path, monkeypatch):
    (tmp_path / "catalog.parquet").touch()
    db.add("s2", tmp_path)
    data = db.online_plan(POINT, START, END, ["s2.ndvi", "ntl.a4"])
    assert data["series"]["s2.ndvi"]["status"] == "needs_companion"
    assert not data["remote_checked"] and not data["jobs"] and data["estimated_bytes"] is None
    monkeypatch.setattr("grits_agent.geographic.catalog_keys", lambda *_: {"ntl.a2"})
    db.add("ntl", tmp_path)
    for group in (
        {"status": "unavailable"},
        {"synthetic": True, "records": []},
        {"status": "needs_selection"},
    ):
        monkeypatch.setattr(db, "_native", lambda *_, group=group: {"ntl.a2": dict(group)})
        assert not db.online_plan(*NIGHT)["remote_checked"]
    monkeypatch.setattr(db, "_native", lambda *_: {"ntl.a2": {"status": "outside_grid"}})
    assert not db.acquisition_plan(*NIGHT)["searches"]
    cmr(monkeypatch, granule())
    outside = db.online_plan(*NIGHT)
    assert outside["series"]["ntl.a2"]["basis"] == "outside_registered_grid"
    assert outside["jobs"][0]["candidates"] == 1


def test_prevent_unbounded_or_invalid_lookups(db):
    for values in [None, [], ["ntl.typo"]]:
        with pytest.raises(ValueError, match="variables"):
            db.online_plan(POINT, START, END, values)
    for options in (
        {"tile": "../x"},
        {"tile": "99QHE"},
        {"track": "49QHE_ASCENDING_TK200"},
        {"tile": "49QGE", "track": "49QHE_ASCENDING_TK11"},
    ):
        with pytest.raises(ValueError):
            db.online_plan(*NIGHT, **options)
    with pytest.raises(ValueError, match="point"):
        db.online_plan(GRiTS.point(2, 1, 30), START, END, ["ntl.a1"])
    with pytest.raises(ValueError, match="64"):
        db.online_plan(POINT, "1900-01-01", "2025-01-01", ["s1.vv"])
    with pytest.raises(ValueError, match="job_id"):
        db.handoff(*NIGHT, job_id="all")


def test_cmr_cursor_duplicates_and_empty_are_not_errors(db, monkeypatch):
    def get(url, params, headers):
        if headers:
            assert headers == {"CMR-Search-After": "C"}
            return {"hits": 3, "items": [granule(1), granule(2)]}, {}
        return {"hits": 3, "items": [granule(1)]}, {"CMR-Search-After": "C"}

    monkeypatch.setattr(cat, "_get", get)
    result = db.online_plan(*NIGHT)
    assert result["estimated_bytes"] == 80 and result["jobs"][0]["candidate_bins"] == 2
    assert result["jobs"][0]["unmatched_bins"] == 29
    assert result["jobs"][0]["unmatched_windows"] == [{"start": "2025-12-03", "end_exclusive": END}]
    cmr(monkeypatch)
    (job,) = db.online_plan(*NIGHT)["jobs"]
    assert job["status"] == "no_matches" and job["estimated_bytes"] == 0 and "job_id" not in job


@pytest.mark.parametrize(
    "bad",
    [
        [granule(size=True)],
        [granule(size=-2)],
        [granule(stamp="../../evil")],
        [granule(), granule(size=43)],
        [granule(), granule(stamp="2026001121212")],
    ],
)
def test_ambiguous_or_invalid_inventory_cannot_be_confirmed(db, monkeypatch, bad):
    cmr(monkeypatch, *bad)
    result = db.online_plan(*NIGHT)
    (job,) = result["jobs"]
    assert result["incomplete_jobs"] == 1 and job["status"] == "incomplete"
    assert job["estimated_bytes"] is None and "job_id" not in job


def test_no_partial_total_and_isolated_failure(db, monkeypatch):
    def get(url, params, headers):
        if url == cat.CMR:
            return {"hits": 1, "items": [granule()]}, {}
        if url == cat.PC:
            raise OSError("a private path")
        assert url == cat.EARTH_SEARCH
        return {"features": [], "links": [], "numberMatched": 3}, {}

    monkeypatch.setattr(cat, "_get", get)
    plan = db.online_plan(POINT, START, END, ["s3.lst", "ntl.a2", "s2.ndvi"])
    assert plan["known_bytes"] == 40 and plan["estimated_bytes"] is None
    assert [j["status"] for j in plan["jobs"]] == ["incomplete", "candidates", "incomplete"]
    assert "a private path" not in json.dumps(plan)


def s2(tile, size=8):
    return {
        "id": "scene" + tile,
        "collection": cat.S2_COLLECTION,
        "properties": {"datetime": "2025-12-19T00:00:00Z", "grid:code": "MGRS-" + tile},
        "assets": {n: {"file:size": size} for n in ("red", "nir", "scl")},
    }


def test_tile_choice_and_point_geometry(db, monkeypatch):
    def get(url, params, headers):
        assert url == cat.EARTH_SEARCH and "bbox" not in params
        assert json.loads(params["intersects"])["coordinates"] == [POINT["lon"], POINT["lat"]]
        if "next" in params:
            assert params["next"] == "batch+2"
            return {"features": [s2("49QGE", None)], "links": [], "numberMatched": 2}, {}
        return {
            "features": [s2("49QHE")],
            "links": [{"rel": "next", "href": url + "?next=batch%2B2"}],
            "numberMatched": 2,
        }, {}

    monkeypatch.setattr(cat, "_get", get)
    args = POINT, START, END, ["s2.ndvi"]
    (job,) = db.online_plan(*args)["jobs"]
    assert job["next"] == "select_tile"
    assert job["tile_options"] == {
        "49QGE": {"candidates": 1, "estimated_bytes": None},
        "49QHE": {"candidates": 1, "estimated_bytes": 24},
    }
    assert job["estimated_bytes"] is None and job["known_bytes"] == 24 and "job_id" not in job
    (selected,) = db.online_plan(*args, tile="49QHE")["jobs"]
    assert selected["estimated_bytes"] == 24 and selected["action"] == "pipeline_preflight"
    assert selected["provider_args"][0][-1] == "--dry-run"


@pytest.mark.parametrize("href", ["https://invalid.example/?next=x", cat.EARTH_SEARCH + "?next=repeat"])
def test_reject_foreign_or_repeated_cursors(db, monkeypatch, href):
    def get(url, params, headers):
        assert url == cat.EARTH_SEARCH
        return {"features": [s2("49QHE")], "links": [{"rel": "next", "href": href}]}, {}

    monkeypatch.setattr(cat, "_get", get)
    (job,) = db.online_plan(POINT, START, END, ["s2.ndvi"])["jobs"]
    assert job["status"] == "incomplete" and job["candidates"] is None


def test_only_confirmed_job_within_cap_runs_once(db, monkeypatch, tmp_path):
    cmr(monkeypatch, granule(size=2**20 + 1))
    plan = db.online_plan(*NIGHT)
    token = plan["jobs"][0]["job_id"]
    for limit in (None, 0, True, 1):
        with pytest.raises(ValueError, match="max-mib"):
            db.handoff(*NIGHT, job_id=token, max_mib=limit)
    with pytest.raises(ValueError, match="matching"):
        db.handoff(POINT, START, "2025-12-04", ["ntl.a2"], job_id=token, max_mib=2)
    cmr(monkeypatch, granule(size=2**20 + 2))
    with pytest.raises(ValueError, match="matching"):
        db.handoff(*NIGHT, job_id=token, max_mib=2)
    assert not (tmp_path / ".grits/requests").exists()
    cmr(monkeypatch, granule(size=2**20 + 1))
    calls = []
    monkeypatch.setattr(manager, "executable", lambda source: "test-" + source)

    def run(command, **kwargs):
        calls.append(command)
        assert kwargs["stdin"] == subprocess.DEVNULL and not kwargs.get("shell")
        with (kwargs["cwd"] / "inventory.csv").open(newline="") as f:
            (row,) = csv.DictReader(f)
        assert row["relative_path"].startswith("VNP46A2/2025/335/")
        assert row["url"] == handoff.LAADS + row["relative_path"]
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", run)
    result = db.handoff(*NIGHT, job_id=token, max_mib=2)
    assert result["status"] == "downloaded" and (tmp_path / result["directory"] / "receipt.json").is_file()
    with pytest.raises(ValueError, match="already used"):
        db.handoff(*NIGHT, job_id=token, max_mib=2)
    assert len(calls) == 1 and calls[0][:2] == ["test-ntl", "fetch"]
    assert calls[0][-3:] == ["--max-bytes", str(2 * 2**20), "--execute"]


def test_confirmation_is_bound_to_workspace_and_inventory(db, tmp_path, monkeypatch):
    cmr(monkeypatch, granule())
    token = db.online_plan(*NIGHT)["jobs"][0]["job_id"]
    other = GRiTS(tmp_path / "other")
    other.init()
    with pytest.raises(ValueError, match="matching"):
        other.handoff(*NIGHT, job_id=token, max_mib=1)
    (tmp_path / "catalog.parquet").touch()
    monkeypatch.setattr("grits_agent.geographic.catalog_keys", lambda *_: {"ntl.a2"})
    db.add("ntl", tmp_path)
    monkeypatch.setattr(db, "_native", lambda *_: {"ntl.a2": {"records": [{"date": START, "value": 0}]}})
    with pytest.raises(ValueError, match="matching"):
        db.handoff(*NIGHT, job_id=token, max_mib=1)


def test_cli_rejects_implicit_actions(db, tmp_path, monkeypatch, capsys):
    args = [
        "--workspace",
        str(tmp_path),
        "query",
        "--lon",
        "113.97",
        "--lat",
        "22.52",
        "--start",
        START,
        "--end",
        END,
        "--variables",
        "ntl.a2",
    ]
    for flags in (["--confirm", "a" * 24], ["--online", "--max-mib", "10"], ["--online", "--plan"]):
        with pytest.raises(SystemExit):
            cli.main(args + flags)
    cmr(monkeypatch, granule())
    cli.main(args + ["--online"])
    assert json.loads(capsys.readouterr().out)["jobs"][0]["minimum_mib"] == 1
    assert not list((tmp_path / ".grits").iterdir())


def slstr(version="004", day="20251212"):
    name = (
        f"S3A_SL_2_LST____{day}T141617_{day}T141917_20251214T023406_0180_134_196_0360_PS1_O_NT_{version}.SEN3"
    )
    files = ("LST_in.nc", "geodetic_in.nc", "flags_in.nc", "time_in.nc", "xfdumanifest.xml")
    return {
        "id": "example",
        "collection": cat.S3_COLLECTION,
        "properties": {
            "start_datetime": "2025-12-12T14:16:17Z",
            "s3:processing_timeliness": "NT",
            "platform": "Sentinel-3A",
        },
        "assets": {
            key: {
                "file:size": 10,
                "file:checksum": "a" * 32,
                "href": f"https://example.invalid/{name}/{part}",
            }
            for key, part in zip(cat.S3_CORE, files, strict=True)
        },
    }


@pytest.mark.parametrize("changed", [True, False])
def test_recheck_s3_native_inventory_and_checksums_before_transfer(db, monkeypatch, changed):
    def get(url, params, headers):
        assert url == cat.PC and params["bbox"] == "113,22,114,23"
        return {"features": [slstr("003"), slstr()], "links": []}, {}

    monkeypatch.setattr(cat, "_get", get)
    args = POINT, START, END, ["s3.lst"]
    (job,) = db.online_plan(*args)["jobs"]
    assert job["estimated_bytes"] == 50 and job["candidates"] == 1
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        if command[1] == "inventory":
            parts = [
                {
                    "file": a["href"].rsplit("/", 1)[-1],
                    "md5": "b" * 32 if changed else a["file:checksum"],
                    "size": 10,
                }
                for a in slstr()["assets"].values()
            ]
            name = slstr()["assets"]["lst-in"]["href"].split("/")[-2]
            data = {
                "provider": "pc",
                "grid": [113, 22],
                "start": START,
                "end": END,
                "products": [{"name": name, "size": 50, "assets": parts}],
            }
            (kwargs["cwd"] / "inventory.json").write_text(json.dumps(data))
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(manager, "executable", lambda source: "test-" + source)
    monkeypatch.setattr(subprocess, "run", run)
    if changed:
        with pytest.raises(ValueError, match="inventory changed"):
            db.handoff(*args, job_id=job["job_id"], max_mib=2)
        assert len(calls) == 1
    else:
        result = db.handoff(*args, job_id=job["job_id"], max_mib=2)
        assert result["status"] == "downloaded"
        assert calls[-1] == [
            "test-s3",
            "download",
            "inventory.json",
            "raw",
            "--max-mib",
            "2",
            "--workers",
            "1",
        ]


def test_era5_file_is_a_reference_and_windows_are_hourly(db, monkeypatch):
    def get(url, params, headers):
        assert url == cat.GDEX + "/202529/" and params == {}
        name = "e5.oper.an.sfc.128_167_2t.ll025sc.2025120100_2025123123.nc"
        group = {
            "gindex": 202529,
            "paginator": {"cur_page": 0},
            "total_file_count": 1,
            "rows": [[{"value": name}, {"value": 1000000}]],
        }
        return {"data": {"groups": [group]}}, {}

    monkeypatch.setattr(cat, "_get", get)
    plan = db.online_plan(POINT, START, "2025-12-02", ["era5.t2m"])
    (job,) = plan["jobs"]
    assert job["candidate_hours"] == {"era5.t2m": 24}
    (partial,) = db.online_plan(POINT, "2025-11-30", END, ["era5.t2m"])["jobs"]
    assert partial["next"] == "review_source_coverage" and "job_id" not in partial
    assert job["estimated_bytes"] is None and job["reference_bytes"] == 1000000
    data = handoff.prepare(job, POINT)["config.yaml"]
    assert data["start"] == START + "T00:00:00Z" and data["end"] == "2025-12-02T00:00:00Z"
    assert data["bbox"] == [113.75, 22.5, 114.0, 22.75]
    assert job["provider_args"] == [["plan", "--config", "config.yaml"]]
    args = POINT, START, "2025-12-02", ["era5.t2m"]
    (native,) = db.online_plan(*args, build=True)["jobs"]
    assert native["estimated_bytes"] is None and native["reference_bytes"] == 1000000
    assert native["subset"]["bbox"] == data["bbox"] and native["subset"]["workers"] == 1
    assert native["job_id"] != job["job_id"] and native["minimum_mib"] == 2
    assert native["register"] and not native["provider_args"]
    with pytest.raises(ValueError, match="at least 2"):
        db.handoff(*args, build=True, job_id=native["job_id"], max_mib=1)
    (partial,) = db.online_plan(POINT, "2025-11-30", END, ["era5.t2m"], build=True)["jobs"]
    assert partial["next"] == "review_source_coverage" and "job_id" not in partial


def test_proxy_never_becomes_l3_availability_or_charge(db, monkeypatch):
    def get(url, params, headers):
        assert url == cat.CDSE and "POINT (113.971149 22.527422)" in params["$filter"]
        row = {
            "Name": "S5P_OFFL_L2__NO2___test",
            "ContentDate": {"Start": START + "T00:15:00Z"},
            "ContentLength": 100,
        }
        return {"value": [row], "@odata.count": 1}, {}

    monkeypatch.setattr(cat, "_get", get)
    plan = db.online_plan(POINT, START, END, ["s5p.no2"])
    (job,) = plan["jobs"]
    assert job["status"] == "reference_only" and job["reference_bytes"] == 100
    assert "candidate_bins" not in job and "unmatched_bins" not in job
    assert plan["estimated_cost"] is None and plan["estimated_bytes"] is None
    assert job["provider_args"][0][0] == "inventory" and "N22_E113" in job["provider_args"][0]
    assert "{native_plan_id}" in job["after_review"]


def test_landsat_manifest_only_and_inclusive_last_day(db, tmp_path, monkeypatch):
    def get(url, params, headers):
        assert url == cat.PC and params["collections"] == "landsat-c2-l2"
        row = {
            "id": "scene",
            "collection": params["collections"],
            "properties": {"datetime": START + "T11:00:00Z", "instruments": ["oli"], "proj:shape": [20, 10]},
            "assets": {key: {} for key in ("red", "nir08", "qa_pixel", "qa_radsat")},
        }
        return {"features": [row], "links": []}, {}

    monkeypatch.setattr(cat, "_get", get)
    args = POINT, START, END, ["landsat.red", "landsat.ndvi"]
    (job,) = db.online_plan(*args, tile="49QHE")["jobs"]
    assert job["estimated_bytes"] is None and job["reference_bytes"] == 1600 and job["candidates"] == 1
    with pytest.raises(ValueError, match="Omit"):
        db.handoff(*args, tile="49QHE", job_id=job["job_id"], max_mib=10)
    calls = []

    def run(command, **kwargs):
        calls.append(command[1])
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(manager, "executable", lambda source: "test-" + source)
    monkeypatch.setattr(subprocess, "run", run)
    result = db.handoff(*args, tile="49QHE", job_id=job["job_id"])
    assert result["status"] == "prepared" and calls == ["grid", "plan"]
    cfg = json.loads((tmp_path / result["directory"] / "config.yaml").read_bytes())
    assert cfg["end"] == "2025-12-31" and cfg["access"] == {"mode": "auto"}


def test_radar_pair_and_hls_monthly_scope(db, monkeypatch):
    def get(url, params, headers):
        name = params["short_name"]
        day = params["temporal"][:10]
        data = {"TemporalExtent": {"RangeDateTime": {"BeginningDateTime": day + "T00:10:00Z"}}}
        if name.startswith("HLS"):
            data["GranuleUR"] = f"HLS.{name[3:]}.T49QHE.{cat._utc(day):%Y%j}T001000.v2.0"
            files = [{"SizeInBytes": 50}]
        else:
            data["GranuleUR"] = "example"
            data["AdditionalAttributes"] = [
                {"Name": "ASCENDING_DESCENDING", "Values": ["ASCENDING"]},
                {"Name": "PATH_NUMBER", "Values": ["11"]},
            ]
            files = [{"Name": "test_VV.tif", "SizeInBytes": 30}, {"Name": "test_VH.tif", "SizeInBytes": 25}]
        data["DataGranule"] = {"ArchiveAndDistributionInformation": files}
        return {"hits": 1, "items": [{"umm": data}]}, {}

    monkeypatch.setattr(cat, "_get", get)
    plan = db.online_plan(POINT, START, "2026-02-01", ["s1.vv", "s1.vh", "hls.ndvi"], tile="49QHE")
    assert len(plan["jobs"]) == 4
    assert plan["estimated_bytes"] == 310
    first, second, hls, _ = plan["jobs"]
    assert first["track"] == "49QHE_ASCENDING_TK11"
    assert first["action"] == "config_check" and hls["action"] == "scene_search"
    assert first["end_exclusive"] == second["start"] == "2026-01-01"
    assert handoff.prepare(first, POINT)["config.yaml"]["time"] == {"years": [2025], "months": [12]}
    assert handoff.prepare(second, POINT)["config.yaml"]["time"] == {"years": [2026], "months": [1]}
    (partial,) = db.online_plan(POINT, START, "2025-12-17", ["s1.vv"], tile="49QHE")["jobs"]
    assert partial["next"] == "review_partial_month" and "job_id" not in partial


def test_transport_rejects_redirects_and_truncation(monkeypatch):
    class Response:
        status = 200

        def __init__(self, host, timeout):
            self.headers = {"Content-Length": "800"}
            assert host == "cmr.earthdata.nasa.gov" and 0 < timeout <= 60

        def request(self, method, path, headers):
            assert method == "GET" and "Authorization" not in headers and "Cookie" not in headers

        def getresponse(self):
            return self

        def __enter__(self):
            return self

        def read(self, n):
            assert n == cat.BYTE_LIMIT + 1
            return b"{}"

        def __exit__(self, *_):
            pass

        def close(self):
            pass

    monkeypatch.setattr(cat, "HTTPSConnection", Response)
    with pytest.raises(cat.Incomplete, match="request_failed"):
        cat._get(cat.CMR, {}, {})
    Response.status = 302
    with pytest.raises(cat.Incomplete, match="http_302"):
        cat._get(cat.CMR, {}, {})


def test_synthetic_rows_and_reference_keys_stay_offline(db, tmp_path):
    (tmp_path / "series.csv").write_text(
        "variable,lon,lat,window_m,date,unit,support,valid,total,value,id\n"
        "s1.vv,113.971149,22.527422,0,2025-12-01,dB,monthly,1,1,0,example\n"
    )
    db.add("table", tmp_path)
    result = db.online_plan(POINT, START, END, ["s1.vv"])
    assert result["jobs"] == [] and result["series"]["s1.vv"]["next"] == "review_table"
    assert len(online.SCOPE) == 8


def test_alternative_tiles_are_not_summed_into_one_estimate(db, monkeypatch):
    monkeypatch.setattr(
        cat, "_get", lambda *_: ({"features": [s2("49QHE", 5), s2("49QGE", 10)], "links": []}, {})
    )
    plan = db.online_plan(POINT, START, END, ["s2.ndvi"])
    (job,) = plan["jobs"]
    assert job["tile_options"]["49QHE"]["estimated_bytes"] == 15
    assert job["tile_options"]["49QGE"]["estimated_bytes"] == 30
    assert plan["known_bytes"] == 45 and plan["estimated_bytes"] is None
    assert job["candidate_bins"] == 1 and job["unmatched_bins"] == 0 and "job_id" not in job


def test_era5_overlap_is_unknown_instead_of_double_counted(db, monkeypatch):
    def get(*_):
        rows = []
        for time in ("2025120100_2025120121", "2025120108_2025120109"):
            rows.append([{"value": f"e5.oper.an.sfc.128_167_2t.ll025sc.{time}.nc"}, {"value": 42}])
        group = {"gindex": 202529, "paginator": {"cur_page": 0}, "total_file_count": 2, "rows": rows}
        return {"data": {"groups": [group]}}, {}

    monkeypatch.setattr(cat, "_get", get)
    (job,) = db.online_plan(POINT, START, "2025-12-02", ["era5.t2m"])["jobs"]
    assert job["status"] == "incomplete" and job["reason"] == "overlapping_intervals"
    assert "job_id" not in job


def test_native_confirmation_binds_mode_catalogue_and_limit(db, monkeypatch, tmp_path, capsys):
    cmr(monkeypatch, granule(size=2**20 + 1))
    (old,) = db.online_plan(*NIGHT)["jobs"]
    (job,) = db.online_plan(*NIGHT, build=True)["jobs"]
    assert job["action"] == "build_native_cube" and job["register"] and job["minimum_mib"] == 2
    assert job["point"] == POINT and job["job_id"] != old["job_id"]
    assert old["action"] == "download" and "register" not in old
    for review, mode in ((job, False), (old, True)):
        with pytest.raises(ValueError, match="matching current job"):
            db.handoff(*NIGHT, build=mode, job_id=review["job_id"], max_mib=2)
    for cap in (None, 0, 1, True):
        with pytest.raises(ValueError, match="max-mib"):
            db.handoff(*NIGHT, build=True, job_id=job["job_id"], max_mib=cap)
    args = [
        "--workspace",
        str(tmp_path),
        "query",
        "--lon",
        str(POINT["lon"]),
        "--lat",
        str(POINT["lat"]),
        "--start",
        START,
        "--end",
        END,
        "--variables",
        "ntl.a2",
        "--build",
    ]
    with pytest.raises(SystemExit, match="--online"):
        cli.main(args)
    cli.main([*args, "--online"])
    assert json.loads(capsys.readouterr().out)["jobs"] == [job]
    cmr(monkeypatch, granule(size=2**20 + 2))
    with pytest.raises(ValueError, match="matching current job"):
        db.handoff(*NIGHT, build=True, job_id=job["job_id"], max_mib=2)
    assert not (tmp_path / ".grits/requests").exists()


def test_native_and_point_builds_share_one_preview(db, monkeypatch):
    from test_point_cube import s2_item

    item = s2_item()

    def pages(url, params, **options):
        if url == cat.CMR:
            return [granule()]
        if url == cat.PC:
            return [slstr()]
        assert url == cat.EARTH_SEARCH
        return [item]

    monkeypatch.setattr(cat, "_pages", pages)
    keys = ["s2.ndvi", "ntl.a2", "s3.lst"]
    plan = db.online_plan(POINT, "2025-11-01", END, keys, build=True)
    assert not plan["download_started"]
    jobs = {j["source"]: j for j in plan["jobs"]}
    assert jobs["s2"]["action"] == "build_point_cube"
    assert jobs["ntl"]["action"] == jobs["s3"]["action"] == "build_native_cube"
    assert all(j["register"] and j["max_mib_required"] for j in jobs.values())


def test_build_scope_and_annual_batches(db, monkeypatch):
    for key, options in [
        ("ntl.a2", {"point_cube": True, "build": True}),
        ("s5p.no2", {"build": True}),
        ("s3.lst", {"build": 1}),
    ]:
        with pytest.raises(ValueError):
            db.online_plan(POINT, START, END, [key], **options)
    cmr(monkeypatch)
    jobs = db.online_plan(POINT, START, "2026-01-02", ["ntl.a2"], build=True)["jobs"]
    assert [(j["start"], j["end_exclusive"]) for j in jobs] == [(START, END), (END, "2026-01-02")]
    assert all(j["status"] == "no_matches" and "job_id" not in j for j in jobs)


@pytest.mark.parametrize("job_id", ["", None, "../outside", "a" * 25, "0" * 23 + "/", "F" * 24])
def test_offline_build_never_accepts_an_arbitrary_path(db, job_id):
    with pytest.raises(ValueError, match="job_id"):
        db.build(job_id)


def test_era5_year_split_preserves_hour_bounds():
    search = {
        "source": "era5",
        "windows": [{"start": "2025-12-31T23:00:00Z", "end_exclusive": "2026-01-01T02:00:00Z"}],
    }
    assert list(online._windows(search, build=True)) == [
        ("2025-12-31T23:00:00Z", "2026-01-01T00:00:00Z"),
        ("2026-01-01T00:00:00Z", "2026-01-01T02:00:00Z"),
    ]
    search["windows"][0]["end_exclusive"] = "2026-01-01T00:00:00Z"
    assert list(online._windows(search, build=True)) == [("2025-12-31T23:00:00Z", "2026-01-01T00:00:00Z")]
