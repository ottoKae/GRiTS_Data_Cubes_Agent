"""Exercise the public, non-AI project path with real local Zarr and Parquet files."""

import asyncio
import base64
import csv
import json
import socket
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import numpy as np
import pytest
import shapely
import yaml

from grits_agent import GRiTS, Project, areas, budget, cli, project_chunks, regional
from grits_agent.area_grid import clip
from grits_agent.area_store import Frames, publish
from grits_agent.explorer import snapshot

BOX = GRiTS.bbox(113.98, 22.48, 114.02, 22.52)
START, END = "2024-01-01", "2024-02-01"


def run(*args):
    return cli.dispatch(cli.parser().parse_args(list(map(str, args))))


def sample(project, path, *, stamp=START, value=0.0, invalid=False, **labels):
    (project.index / "areas").mkdir(exist_ok=True)
    stage = Frames(project.area, START, "2024-04-01", path=path)
    w = clip(stage.geometry, [113.985, 113.995, 114.005, 114.015], [22.515, 22.505, 22.495, 22.485], 0.01)
    good = w.inside.copy()
    covered = good.copy()
    covered[0, 0] = False
    good[1, 0] = False
    if invalid:
        good[:, 1] = False
    stage.emit(
        project.config["variables"][0],
        w,
        stamp,
        np.full(w.inside.shape, value),
        good,
        covered=covered,
        **labels,
    )
    stage.finish()
    return publish(project.index, stage.path)


def test_first_run_configuration_offline_and_cli(tmp_path, monkeypatch):
    def blocked(*args):
        pytest.fail("No network on the default path")

    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    folder = tmp_path / "project with spaces"
    c = run(
        "project",
        "init",
        folder,
        "--name",
        "Lake",
        "--bbox",
        113.98,
        22.48,
        114.02,
        22.52,
        "--sources",
        "s1",
        "s2",
        "hls",
        "landsat",
        "ntl",
        "s3",
        "era5",
        "--start",
        START,
        "--end",
        END,
    )
    assert len(c["variables"]) == 8 and c["budget_mib"] == 0
    assert yaml.safe_load((folder / "project.yaml").read_text(encoding="utf8")) == c
    plan = run("--workspace", folder, "project", "plan")
    assert not plan["remote_checked"] and not plan["download_started"] and not plan["jobs"]
    assert len(plan["tasks"]) == 7 and len({s["region_id"] for s in plan["tasks"]}) == 1
    assert not (folder / ".grits/project-preview.json").exists()
    assert not run("project", "build", folder)["new_records"]
    assert run("project", "series", folder) == []
    with pytest.raises(ValueError, match="budget"):
        run("project", "download", folder, "--confirm", "f" * 24, "--max-mib", "1")
    with pytest.raises(ValueError, match="already exists"):
        Project.create(folder, BOX, START, END, sources=["s2"])
    monkeypatch.chdir(folder)
    assert run("project", "status")["budget"]["attempts"] == 0
    assert run("explore", "--no-open")["report"].endswith(".html")
    assert not (folder / ".grits/requests").exists()


def test_administrative_init_reuses_workspace_and_detects_changes(tmp_path):
    feature = {"type": "Feature", "properties": {"code": "001", "secret": "never copied"}, "geometry": BOX}
    path = tmp_path / "area.geojson"
    path.write_text(json.dumps(feature), encoding="utf8")
    folder = tmp_path / "study"
    db = GRiTS(folder)
    db.init()
    db.add_region("existing", BOX)
    c = run(
        "project",
        "init",
        folder,
        "--geojson",
        path,
        "--field",
        "code",
        "--admin",
        "001",
        "--variables",
        "s2.ndvi",
        "--start",
        START,
        "--end",
        END,
    )
    p = Project(folder)
    assert c["region_id"] == areas.describe(db.region("existing"))["region_id"]
    assert all("never copied" not in f.read_text(encoding="utf8") for f in p.index.glob("boundaries/*.json"))
    text = p.path.read_text(encoding="utf8")
    p.path.write_text(text.replace("'" + START + "'", START), encoding="utf8")
    assert Project(folder).status() == p.status()
    p.path.write_text(text.replace("budget_mib: 0", "budget_mib: 2"), encoding="utf8")
    with pytest.raises(ValueError, match="changed"):
        p.plan()
    p.path.write_text(text.replace(c["region_id"], "0" * 24), encoding="utf8")
    with pytest.raises(ValueError, match="boundary changed"):
        Project(folder)


@pytest.mark.parametrize(
    "line", ["name: duplicate", "secret: hidden", "!!python/object:os.system {}", "bad: ["]
)
def test_rejects_invalid_yaml(tmp_path, line):
    p = Project.create(tmp_path, BOX, START, END, sources=["s2"])
    with p.path.open("a", encoding="utf8") as out:
        out.write(line + "\n")
    with pytest.raises(ValueError):
        Project(tmp_path)


def test_no_implicit_variables_download_or_shortening(tmp_path):
    for value in (None, [], ["s2.ndvi"] * 2, ["s5p.no2"], ["unknown"]):
        with pytest.raises(ValueError):
            Project.create(tmp_path, BOX, START, END, value)
    with pytest.raises(ValueError):
        Project.create(tmp_path, BOX, START, END, sources=["s1"], variables=["s2.ndvi"])
    with pytest.raises(ValueError):
        Project.create(tmp_path, BOX, START, END, sources=["s1"], budget_mib=True)
    p = Project.create(tmp_path, BOX, START, END, sources=["s1"], budget_mib=2)
    with pytest.raises(ValueError, match="plan --online"):
        p.download("a" * 24, max_mib=1)
    with pytest.raises(ValueError):
        p.download([], max_mib=1)
    with pytest.raises(ValueError, match="shorten"):
        p.update(end="2024-01-20")
    assert Project(tmp_path).config == p.config


def test_parts_respect_holes_and_do_not_double_count_boundaries():
    area = {
        "type": "Polygon",
        "coordinates": [
            *GRiTS.bbox(0, 0, 0.2, 0.2)["coordinates"],
            *GRiTS.bbox(0.04, 0.04, 0.07, 0.07)["coordinates"],
        ],
    }
    pieces = [shapely.geometry.shape(p) for p in project_chunks.parts(area, "s2")]
    assert len(pieces) == 4
    for x in [0, 0.02, 0.06, 0.1, 0.16, 0.2]:
        for y in [0, 0.02, 0.06, 0.1, 0.16, 0.2]:
            assert sum(shapely.intersects_xy(p, x, y) for p in pieces) == int(
                shapely.intersects_xy(shapely.geometry.shape(area), x, y)
            )
    assert len(list(project_chunks.parts(GRiTS.bbox(-1.01, 1, 8.1, 2), "s3"))) == 2
    assert list(project_chunks.periods("2023-12-31", "2024-03-01", "era5")) == [
        ("2023-12-31", START),
        (START, END),
        (END, "2024-03-01"),
    ]
    assert list(project_chunks.periods("2023-12-31", END, "s2")) == [("2023-12-31", START), (START, END)]


def test_status_report_csv_and_qc_never_confuse_zero_with_missing(tmp_path):
    p = Project.create(
        tmp_path, BOX, START, "2024-04-01", ["s2.ndvi"], name="</script><script>bad()</script>"
    )
    sample(p, tmp_path / "accepted", platform="=1+1")
    sample(p, tmp_path / "bad", stamp=END, invalid=True)
    stats = p.status()["series"]["s2.ndvi"]
    assert (stats["months_with_value"], stats["months_qc_only"], stats["months_without_label"]) == (1, 1, 1)
    assert [r["value"] for r in p.series()] == [0, None]
    path = tmp_path / "series.csv"
    assert run("project", "series", tmp_path, "--csv", path, "--variable", "s2.ndvi")["records"] == 2
    assert b"\r\r" not in path.read_bytes()
    with path.open(encoding="utf-8", newline="") as stream:
        first, last = csv.DictReader(stream)
    assert first["platform"] == "'=1+1" and first["value"] == "0.0" and not last["value"]
    assert first["covered"] == "15" and first["valid"] == "14"
    assert (first["crs"], first["step"], first["step_unit"]) == ("EPSG:4326", "0.01", "degree")
    report = tmp_path / "snapshot.html"
    run("project", "report", tmp_path, "--output", report, "--lang", "zh")
    page = report.read_text(encoding="utf8")
    assert 'lang="zh"' in page and "connect-src 'none'" in page
    assert str(tmp_path) not in page and "</script><script>bad()" not in page
    content = page.split('<script id="data" type="application/json">')[1].split("</script>")[0]
    payload = json.loads(content)
    assert payload["name"] == p.config["name"]
    (view,) = payload["views"]
    assert view["scale"] == [-0.3, 0.9]
    codes = base64.b64decode(view["rows"][0][5])
    assert len(codes) == 16 and codes[0] == 1 and codes[4] == 2 and codes[5] > 2
    with pytest.raises(ValueError):
        p.report(report)
    with pytest.raises(ValueError):
        p.series(csv_path=path)
    with pytest.raises(ValueError):
        p.report(tmp_path / "x.exe")


def test_views_preserve_phase_and_grid(tmp_path):
    p = Project.create(tmp_path, BOX, START, END, ["s3.lst"])
    for phase in ("night", "day"):
        sample(p, tmp_path / phase, phase=phase, platform="S3A", value=280, invalid=phase == "night")
    views = snapshot(p, details=True)["views"]
    assert {v["phase"]: v["rows"][0][1] for v in views} == {"day": 280, "night": None}
    assert len({tuple(v["scale"]) for v in views}) == 1


def test_build_resume_update_append_and_conflict(tmp_path, monkeypatch):
    p = Project.create(tmp_path, BOX, START, "2024-03-01", ["s2.ndvi"])
    observations = {START: 0.25}
    calls = []

    def extract(client, roots, out, keys, tile, track):
        calls.append(out.start)
        w = clip(out.geometry, [114], [22.5], 0.1)
        for day, value in observations.items():
            if out.start <= day < out.end:
                out.emit("s2.ndvi", w, day, [[value]], [[True]])

    monkeypatch.setattr(regional, "_extract", extract)
    assert p.build()["new_records"] == 1
    again = Project(tmp_path).build()
    assert len(calls) == 1 and again["tasks"][0]["status"] == "reused"
    observations[END] = 0.75
    assert p.update()["new_records"] == 1
    assert p.update()["new_records"] == 0
    observations["2024-03-01"] = 0.1
    assert p.update(end=date(2024, 4, 1))["new_records"] == 1
    assert [r["value"] for r in Project(tmp_path).series()] == [0.25, 0.75, 0.1]
    observations[START] = 9
    with pytest.raises(ValueError, match="conflicts"):
        p.update()
    assert len(p.series()) == 3
    cube = next((p.index / "areas").glob("*/cube.zarr"))
    (cube / "tampered").write_bytes(b"x")
    with pytest.raises(ValueError, match="checkpoint"):
        p.build()
    with pytest.raises(ValueError, match="cube changed"):
        p.report()


def test_resume_after_interrupted_chunk(tmp_path, monkeypatch):
    p = Project.create(tmp_path, BOX, "2023-12-01", END, ["s2.ndvi"])
    calls = []

    def extract(client, roots, out, keys, tile, track):
        calls.append(out.start)
        if len(calls) == 2:
            raise RuntimeError("interrupted")
        w = clip(out.geometry, [114], [22.5], 0.1)
        out.emit("s2.ndvi", w, out.start, [[0.5]], [[True]])

    monkeypatch.setattr(regional, "_extract", extract)
    with pytest.raises(RuntimeError, match="interrupted"):
        p.build()
    assert len(p.series()) == 1
    assert [x["status"] for x in Project(tmp_path).build()["tasks"]] == ["reused", "registered"]
    assert calls == ["2023-12-01", START, START]


def test_ledger_serializes_reservations_and_never_releases_unknown_bytes(tmp_path):
    p = Project.create(tmp_path, BOX, START, END, ["s2.ndvi"], budget_mib=8)

    def attempt(i):
        try:
            return budget.reserve(p.index, str(i), 5), str(i)
        except ValueError as exc:
            assert "budget" in str(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        pair = list(pool.map(attempt, [1, 2]))
    ((debit, job),) = [r for r in pair if r]
    assert Project(tmp_path).budget["held_bytes"] == 5 * budget.MIB
    with pytest.raises(ValueError):
        budget.settle(p.index, debit, {"job_id": job, "transferred_bytes": 6 * budget.MIB})
    budget.settle(p.index, debit, {"job_id": job, "reserved_bytes": 123})
    assert p.budget["held_bytes"] == 0 and p.budget["remaining_bytes"] == 8 * budget.MIB - 123
    with pytest.raises(ValueError):
        budget.settle(p.index, debit, {"job_id": job, "transferred_bytes": 1})
    with pytest.raises(ValueError):
        p.download("a" * 24, max_mib=8)


def test_catalogue_preview_is_explicit_and_bound_to_configuration(tmp_path, monkeypatch):
    from grits_agent import catalogues

    calls = []

    def pages(url, params, **opts):
        calls.append(params)
        return []

    monkeypatch.setattr(catalogues, "_pages", pages)
    p = Project.create(tmp_path, BOX, START, END, ["s2.ndvi", "s3.lst"], budget_mib=1)
    assert not p.plan()["remote_checked"] and not calls
    answer = run("project", "plan", tmp_path, "--online")
    assert answer["remote_checked"] and len(answer["jobs"]) == 3 and len(calls) == 3
    assert "coordinates" not in json.dumps(answer) and "https://" not in json.dumps(answer)
    assert p.status()["catalogue"]["jobs_for_review"] == 0
    assert not (p.index / "requests").exists()
    with pytest.raises(ValueError):
        p.download("f" * 24, max_mib=1)
    assert len(calls) == 3
    assert p.update(end="2024-03-01")["download_started"] is False
    assert p.status()["catalogue"] is None and len(calls) == 3


def test_incomplete_catalogue_never_shows_a_partial_size_as_the_total(tmp_path, monkeypatch):
    from test_online import granule

    from grits_agent import catalogues

    def pages(url, params, *, cmr=False):
        if cmr:
            return [granule(size=500)]
        raise OSError("offline fixture")

    monkeypatch.setattr(catalogues, "_pages", pages)
    p = Project.create(tmp_path, BOX, "2025-12-01", "2025-12-02", ["ntl.a2", "s2.ndvi"])
    preview = p.plan(online=True)
    assert preview["incomplete_jobs"] == preview["jobs_for_review"] == 1
    assert preview["jobs"][0]["estimated_bytes"] == 500
    assert preview["estimated_bytes"] is None and p.status()["catalogue"]["incomplete_jobs"] == 1
    assert not (p.index / "requests").exists()


def test_monthly_product_does_not_silently_expand_a_partial_request(tmp_path):
    p = Project.create(tmp_path, BOX, "2024-01-11", END, sources=["s1", "hls"])
    result = p.plan(online=True)
    assert not result["remote_checked"] and all(t["next"].startswith("whole_months") for t in result["tasks"])


def test_demo_is_deterministic_and_offline_only(tmp_path):
    info = run("project", "demo", tmp_path)
    assert info["synthetic"] and info["months"] == 60 and len(info["series"]) == 4
    p = Project(tmp_path)
    assert p.status() == info and all(row["synthetic"] for row in p.series())
    assert len(p.series("s2.ndvi")) == 58
    assert p.series("s2.ndvi")[0]["step_unit"] == "m"
    assert p.report().is_file()
    with pytest.raises(ValueError):
        p.plan(online=True)
    with pytest.raises(ValueError):
        p.update()
    with pytest.raises(ValueError):
        Project.demo(tmp_path)


def test_optional_mcp_gets_summary_only(tmp_path):
    pytest.importorskip("mcp")
    from grits_agent.server import build_server

    p = Project.create(tmp_path, BOX, START, END, ["s2.ndvi"], name="private-project-name")
    sample(p, tmp_path / "batch")
    server = build_server(p.db)

    async def check():
        methods = {tool.name: tool for tool in await server.list_tools()}
        assert methods["project_status"].annotations.readOnlyHint
        assert "project_download" not in methods and "project_build" not in methods
        _, answer = await server.call_tool("project_status", {})
        assert answer["series"] == p.status()["series"]
        for private in ("private-project-name", "coordinates", str(tmp_path), "region_id"):
            assert private not in str(answer)

    asyncio.run(check())
