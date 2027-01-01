"""Exercise the loopback UI against real project ledgers and the regional store."""

import json
import re
import threading
from http.client import HTTPConnection

import pytest
from test_point_cube import s2_item
from test_project import BOX, END, START, sample

from grits_agent import GRiTS, Project, catalogues, cli, manager
from grits_agent.explorer_server import server
from grits_agent.library import Library, Problem


def request(name="Bay"):
    return {
        "name": name,
        "area": [113.9702, 22.5269, 113.9723, 22.5280],
        "variables": ["s2.ndvi"],
        "start": "2025-11-14",
        "end": "2025-11-15",
        "tile": "49QHE",
        "budget_mib": 8,
    }


def test_local_scope_report_and_legacy_region_are_read_only(tmp_path):
    primary = tmp_path / "primary"
    archive = tmp_path / "archive"
    project = Project.create(archive / "a", BOX, START, END, ["s2.ndvi"], name="<script>unsafe()</script>")
    sample(project, tmp_path / "new")
    Project.create(archive / "nested" / "not listed", BOX, START, END, ["s2.ndvi"])
    db = GRiTS(archive / "legacy")
    db.init()
    from test_areas import HOLE
    from test_areas import sample as legacy_sample

    db.add_region("field", HOLE)
    folder = db._index() / "areas"
    folder.mkdir()
    legacy_sample(db, folder / ".new")
    before = {p: p.stat().st_mtime_ns for p in archive.rglob("*") if p.is_file()}
    library = Library(primary, [archive])
    result = library.catalog()
    assert result["skipped"] == 0 and str(tmp_path) not in json.dumps(result)
    item, region = result["items"]
    assert region["kind"] == "region" and region["name"] == "field"
    assert library.boundary(region["id"]) == db.region("field")
    assert [r[1] for r in library.view(region["id"])["views"][0]["rows"]] == [5, None]
    view = library.view(item["id"])
    assert view["series"]["s2.ndvi"]["accepted"] == 1
    assert view["views"][0]["rows"][0][1] == 0.0
    assert len(view["views"][0]["corners"]) == 3
    with pytest.raises(Problem, match="readonly"):
        library.plan(key=item["id"])
    with pytest.raises(Problem, match="changed"):
        library.view(str(project.path))
    assert before == {p: p.stat().st_mtime_ns for p in archive.rglob("*") if p.is_file()}
    assert not list(primary.iterdir())


@pytest.mark.parametrize(
    "override",
    [
        {"area": "secret.geojson"},
        {"area": [183, 10, 184, 11]},
        {"area": [0, 0, 45, 45]},
        {"start": "2026-01-01"},
        {"variables": ["unknown"]},
        {"tile": "bad"},
        {"name": "\n"},
        {"budget_mib": True},
        {"folder": "../root"},
        {"url": "https://example.invalid"},
    ],
)
def test_inputs_rejected_before_catalogue_or_files(tmp_path, monkeypatch, override):
    monkeypatch.setattr(catalogues, "_pages", lambda *a, **kw: pytest.fail("unexpected catalogue lookup"))
    lib = Library(tmp_path)
    with pytest.raises(ValueError):
        lib.plan(params={**request(), **override})
    assert not list(tmp_path.iterdir())


def test_scope_is_fresh_single_use_and_keeps_the_ledger(tmp_path, monkeypatch):
    seen = []

    def page(url, params, **kwargs):
        seen.append(params)
        return [s2_item()]

    monkeypatch.setattr(catalogues, "_pages", page)
    monkeypatch.setattr(manager, "interpreter", lambda *_: pytest.fail("unexpected transfer"))
    lib = Library(tmp_path)
    assert lib.catalog()["items"] == [] and not seen
    first = lib.plan(params=request())
    (job,) = first["jobs"]
    assert job["estimated_bytes"] is None and job["candidates"] == 1
    assert "https://" not in json.dumps(first)
    assert not list(tmp_path.iterdir())
    second = lib.plan(params=request())
    assert not list(tmp_path.iterdir()) and len(seen) == 2
    with pytest.raises(Problem, match="expired"):
        lib.download(first["ticket"], [job["job_id"]], 8)
    with pytest.raises(Problem, match="selection"):
        lib.download(second["ticket"], [job["job_id"]], 8)
    with pytest.raises(Problem, match="expired"):
        lib.download(second["ticket"], [second["jobs"][0]["job_id"]], 8)
    for cap in [True, 0, 9]:
        result = lib.plan(params=request())
        with pytest.raises(Problem, match="limit"):
            lib.download(result["ticket"], [result["jobs"][0]["job_id"]], cap)
    assert not list(tmp_path.iterdir())
    project = Project.create(tmp_path / "existing", **dict(request(), area=GRiTS.bbox(*request()["area"])))
    (item,) = lib.catalog()["items"]
    result = lib.plan(key=item["id"])
    path = project.index / "project-preview.json"
    altered = json.loads(path.read_bytes())
    altered["checked_utc"] = "changed"
    path.write_text(json.dumps(altered))
    with pytest.raises(Problem, match="expired"):
        lib.download(result["ticket"], [result["jobs"][0]["job_id"]], 4)
    assert project.budget["attempts"] == 0


def test_loopback_http_checks_session_and_never_serves_local_files(tmp_path, monkeypatch):
    from grits_agent import explorer_server

    def no_access(*a, **kw):
        pytest.fail("No external access for a local view")

    monkeypatch.setattr(catalogues, "_get", no_access)
    monkeypatch.setattr(manager, "install", no_access)
    location = tmp_path / "readonly"
    p = Project.create(location, BOX, START, END, ["s2.ndvi"], name="Empty")
    monkeypatch.setattr(explorer_server, "choose_directory", lambda: str(location))
    folder = tmp_path / "library"
    with server(folder, language="zh") as httpd, httpd.session.pool:
        assert httpd.server_address[0] == "127.0.0.1"
        work = threading.Thread(target=httpd.serve_forever)
        work.start()

        def send(path, *, data=None, **extra):
            headers = {
                "Origin": "http://" + httpd.host,
                "Content-Type": "application/json",
                "X-GRiTS-Session": httpd.session.token,
                **extra,
            }
            conn = HTTPConnection(httpd.host, timeout=15)
            try:
                if data is None:
                    conn.request("GET", path, headers=headers)
                else:
                    body = json.dumps(data).encode()
                    conn.request("POST", path, body, headers=headers)
                with conn.getresponse() as res:
                    assert "Access-Control-Allow-Origin" not in res.headers
                    assert "frame-ancestors 'none'" in res.headers["Content-Security-Policy"]
                    assert res.headers["Cache-Control"] == "no-store"
                    return res.status, res.read().decode()
            finally:
                conn.close()

        try:
            status, html = send("/")
            assert status == 200 and 'lang="zh"' in html
            assert httpd.session.token not in html and "__VIEW__" not in html
            ids = re.findall(r' id="([^"]+)"', html)
            assert len(ids) == len(set(ids))
            assets = re.findall(r'(?:src|href)="(/[^"]+)"', html)
            assert len(assets) == 5
            for asset in assets:
                code, contents = send(asset)
                assert code == 200 and httpd.session.token not in contents
            for path in ["/project.yaml", "/.grits/transfers.sqlite", "/api/catalog", "/../README.md"]:
                assert send(path)[0] == 404
            assert send("/", Host="outside.invalid")[0] == 403
            action = "/api/catalog"
            for headers in [
                {"Origin": "null"},
                {"Origin": "http://example.invalid"},
                {"Host": "localhost"},
                {"X-GRiTS-Session": "bad"},
            ]:
                assert send(action, data={}, **headers)[0] == 403
            assert send(action, data={}, **{"Content-Type": "text/plain"})[0] == 415
            assert send("/api/install", data={"source": "s2"})[0] == 400
            assert send("/api/exec", data={"command": "whoami"})[0] == 400
            assert json.loads(send(action, data={})[1])["items"] == []
            status, payload = send("/api/pick", data={})
            assert status == 200 and str(location) not in payload
            (entry,) = json.loads(payload)["items"]
            assert not entry["writable"]
            status, body = send("/api/view", data={"key": entry["id"]})
            assert status == 200 and json.loads(body)["views"] == []
            status, error = send("/api/view", data={"key": str(p.path)})
            assert status == 400 and str(p.path) not in error
            assert send("/api/progress", data={"id": "missing"})[0] == 400
        finally:
            httpd.shutdown()
            work.join(timeout=5)
    assert not work.is_alive()


def test_cli_preserves_snapshot_command_and_keeps_setup_opt_in(tmp_path, monkeypatch):
    from grits_agent import explorer_server

    calls = []
    monkeypatch.setattr(explorer_server, "serve", lambda *a, **kw: calls.append((a, kw)))
    parser = cli.parser()
    cli.dispatch(parser.parse_args(["explorer", str(tmp_path), "--lang", "zh", "--no-open"]))
    ((args, options),) = calls
    assert args == (tmp_path, []) and options == {
        "language": "zh",
        "launch": False,
        "port": 0,
        "allow_install": False,
    }
    with pytest.raises(ValueError):
        cli.dispatch(parser.parse_args(["--workspace", "x", "explorer", "y"]))
    assert parser.parse_args(["explore", str(tmp_path), "--no-open"]).action == "explore"
    with pytest.raises(ValueError):
        server(tmp_path, port=-1)
    with pytest.raises(ValueError):
        server(tmp_path, language="unknown")


def test_native_catalogue_hints_skip_static_and_avoid_double_listing(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq

    folder = tmp_path / "radar"
    folder.mkdir()
    row = {
        "grid_id": "grid",
        "product_type": "smonthly",
        "collection_id": "s1grits-smonthly",
        "track": 11,
        "flight_direction": "ASCENDING",
        "tile_id": "49QHE",
        "transform": [30, 0, 799980, 0, -30, 2500020],
        "crs": "EPSG:32649",
        "width": 36,
        "height": 36,
        "start_datetime": "2024-02-11",
        "end_datetime": "2024-02-17",
    }
    auxiliary = dict(
        row, product_type="static", collection_id="s1grits-static", start_datetime=None, end_datetime=None
    )
    table = pa.Table.from_pylist([row, auxiliary])
    pq.write_table(table, folder / "catalog.parquet")
    (folder / "49QHE").mkdir()
    pq.write_table(table, folder / "49QHE/catalog.parquet")
    lib = Library(tmp_path / "work", [folder, folder])
    (item,) = lib.catalog()["items"]
    assert item["kind"] == "archive" and item["source"] == "s1"
    (hint,) = lib.view(item["id"])["grids"]
    assert hint["track"] == "49QHE_ASCENDING_TK11" and hint["count"] == 1
    assert hint["start"] == "2024-02-01" and hint["last"] == "2024-02-29"
    assert 113 < hint["bounds"][0] < 114
    with pytest.raises(Problem, match="variables"):
        lib.build(request(), [item["id"]])
    assert not list(lib.folder.iterdir())


def test_approved_setup_checks_pin_and_serializes_actions(tmp_path, monkeypatch):
    from grits_agent.explorer_server import Session

    entered = threading.Event()
    release = threading.Event()
    installed = []

    def setup(sources):
        entered.set()
        assert release.wait(timeout=10)
        installed.extend(sources)
        return sources

    monkeypatch.setattr(manager, "install", setup)
    session = Session(Library(tmp_path), allow_install=True)
    with session.pool:
        with pytest.raises(Problem, match="changed"):
            session.request("install", {"source": "s2", "revision": "remote"})
        with pytest.raises(Problem, match="disabled"):
            session.request("install", {"source": "unknown"})
        (spec,) = manager.plan(["s2"])
        task = session.request("install", {"source": "s2", "revision": spec["revision"]})
        try:
            assert entered.wait(timeout=5)
            assert "result" not in session.request("progress", task)
            with pytest.raises(Problem, match="busy"):
                session.request("demo", {})
        finally:
            release.set()
        assert session.future.result(timeout=5) == ["s2"]
        assert session.request("progress", task)["result"] == ["s2"]
    assert installed == ["s2"]


def test_envelope_does_not_send_feature_properties_or_contact_other_providers(tmp_path, monkeypatch):
    seen = []

    def page(url, params):
        assert url == catalogues.EARTH_SEARCH
        seen.append(params)
        return []

    monkeypatch.setattr(catalogues, "_pages", page)
    feature = {"type": "Feature", "properties": {"name": "private label"}, "geometry": BOX}
    lib = Library(tmp_path)
    review = lib.plan(params=dict(request(), area=feature))
    assert len(seen) == 1 and seen[0]["bbox"] == "113.98,22.48,114.02,22.52"
    assert review["jobs"][0]["status"] == "no_matches"
    assert "private label" not in json.dumps([review, seen])
    assert not list(tmp_path.iterdir())


def test_review_expires_without_creating_an_empty_project(tmp_path, monkeypatch):
    from grits_agent import library

    monkeypatch.setattr(catalogues, "_pages", lambda *a, **kw: [s2_item()])
    lib = Library(tmp_path)
    review = lib.plan(params=request())
    later = library.monotonic() + 1801
    monkeypatch.setattr(library, "monotonic", lambda: later)
    with pytest.raises(Problem, match="expired"):
        lib.download(review["ticket"], [review["jobs"][0]["job_id"]], 8)
    assert not list(tmp_path.iterdir())


def test_s2_local_build_requires_quality_companion(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq

    raw = tmp_path / "raw"
    raw.mkdir()
    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "tile_id": "49QHE",
                    "collection_id": "s2grits-scenes-native",
                    "product_type": "scenes",
                    "grid_id": "g",
                }
            ]
        ),
        raw / "catalog.parquet",
    )
    lib = Library(tmp_path / "work", [raw])
    (entry,) = lib.catalog()["items"]
    with pytest.raises(Problem, match="companion"):
        lib.build(request(), [entry["id"]])
    assert not list(lib.folder.iterdir())


def test_detached_read_only_root_does_not_hide_writable_cubes(tmp_path):
    source = tmp_path / "external"
    source.mkdir()
    lib = Library(tmp_path / "work", [source])
    demo = lib.demo()
    source.rmdir()
    catalog = lib.catalog()
    assert catalog["items"] == [demo]
    assert catalog["skipped"] == 1
