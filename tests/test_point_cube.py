"""Offline transfer contract. No producer installation, account or network needed."""

import hashlib
import io
import json
from email.message import Message

import pytest

from grits_agent import GRiTS, catalogues, cli, manager, point_cube, ranges
from grits_agent.point_assets import ASF, S2

POINT = GRiTS.point(113.971149, 22.527422)
DAY = "2025-11-14"
ARGS = (POINT, DAY, "2025-11-15", ["s2.ndvi"])


class Response(io.BytesIO):
    def __init__(self, status=206, body=b"data", **headers):
        super().__init__(body)
        self.status = status
        self.headers = Message()
        for key, value in headers.items():
            self.headers[key.replace("_", "-")] = value
        self.reads = []

    def info(self):
        return self.headers

    def read(self, length):
        self.reads.append(length)
        return super().read(length)


def partial(body=b"data", **changes):
    headers = {"Content_Range": "bytes 0-3/4", "Content_Length": "4", "ETag": '"first"'}
    return Response(206, body, **dict(headers, **changes))


def serve(monkeypatch, *replies):
    calls = []
    responses = iter(replies)

    class Connection:
        def __init__(self, host, timeout):
            self.host = host

        def request(self, method, selector, headers):
            assert method == "GET"
            calls.append((self.host, {k.lower(): v for k, v in headers.items()}))

        def getresponse(self):
            return next(responses)

        def close(self):
            pass

    monkeypatch.setattr(ranges, "HTTPSConnection", Connection)
    return calls


def test_one_budget_for_all_files_and_seeks(monkeypatch):
    calls = serve(monkeypatch, partial(), partial())
    t = ranges.Transfer("s2", 8)
    for name in ("B04", "SCL"):
        band = t.open({"url": f"https://{S2}/{name}.tif", "bytes": 4})
        assert band.read(4) == b"data"
        band.seek(-2, 2)
        assert band.read() == b"ta"
    assert t.used == 8 and len(calls) == 2
    with pytest.raises(ranges.TransferError, match="budget"):
        t.open({"url": f"https://{S2}/B08.tif", "bytes": None})
    assert len(calls) == 2


@pytest.mark.parametrize(
    "response",
    [
        Response(status=200),
        Response(status=401),
        Response(status=302, Location="https://example.org/unreviewed"),
        partial(Content_Range="bytes 1-4/5"),
        partial(Content_Length="8"),
        partial(Content_Encoding="gzip"),
        partial(Transfer_Encoding="chunked"),
        partial(ETag='W/"first"'),
        partial(ETag='"changed"'),
    ],
)
def test_refuse_unreviewed_body_before_read(monkeypatch, response):
    calls = serve(monkeypatch, response)
    transfer = ranges.Transfer("s2", 4)
    with pytest.raises(ranges.TransferError):
        transfer.fetch(f"https://{S2}/asset", 0, 3, '"first"')
    assert calls[0][1]["if-match"] == '"first"'
    assert not response.reads and transfer.used == 0 and len(calls) == 1


def test_truncation_and_changed_size_still_consume_budget(monkeypatch):
    serve(monkeypatch, partial(b"ab"), partial())
    t = ranges.Transfer("s2", 8)
    asset = {"url": f"https://{S2}/asset", "bytes": 5}
    with pytest.raises(ranges.TransferError, match="Truncated"):
        t.open(asset)
    with pytest.raises(ranges.TransferError, match="size"):
        t.open(asset)
    assert t.used == 8


def test_login_is_scoped_to_earthdata(monkeypatch):
    monkeypatch.setattr(ranges, "_authorization", lambda: "test-only")
    target = "bucket.s3.us-west-2.amazonaws.com"
    calls = serve(
        monkeypatch,
        Response(302, Location=f"https://{ranges.LOGIN}/oauth/authorize?client_id=test"),
        Response(302, Location=f"https://{ASF}/callback"),
        Response(302, Location=f"https://{target}/item"),
        partial(),
    )
    t = ranges.Transfer("s1", 4)
    t.open({"url": f"https://{ASF}/item", "bytes": 4})
    assert t.used == 4
    assert [host for host, headers in calls if "authorization" in headers] == [ranges.LOGIN]
    assert [host for host, headers in calls if "range" in headers] == [ASF, ASF, target]
    assert "cookie" not in calls[-1][1]


def s2_item(tile="49QHE"):
    name = f"S2A_T{tile}_20251114T030000_L2A"
    root = f"https://{S2}/sentinel-2-c1-l2a/example/{name}"
    item = {
        "collection": catalogues.S2_COLLECTION,
        "id": name,
        "properties": {"datetime": DAY + "T03:00:00Z", "grid:code": "MGRS-" + tile},
        "assets": {},
    }
    for key, band in (("red", "B04"), ("nir", "B08"), ("scl", "SCL")):
        item["assets"][key] = {
            "href": f"{root}/{band}.tif",
            "file:size": 123456,
            "raster:bands": [{"scale": 0.0001, "offset": -0.1, "nodata": 0}],
        }
    return item


@pytest.fixture
def db(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("unexpected network or installation access")

    monkeypatch.setattr(catalogues, "_get", unexpected)
    monkeypatch.setattr(manager, "interpreter", unexpected)
    client = GRiTS(tmp_path)
    client.init()
    return client


def test_preview_and_confirmation_are_bound_to_action_workspace_and_assets(db, monkeypatch, tmp_path):
    item = s2_item()
    monkeypatch.setattr(catalogues, "_pages", lambda *_: [item])
    (default,) = db.online_plan(*ARGS)["jobs"]
    plan = db.online_plan(*ARGS, point_cube=True)
    (job,) = plan["jobs"]
    assert job["job_id"] != default["job_id"]
    assert not plan["download_started"] and plan["estimated_bytes"] is None
    assert job["action"] == "build_point_cube" and job["register"] and job["max_mib_required"]
    assert job["reference_bytes"] == 3 * 123456 and job["estimated_bytes"] is None
    assert job["bands"] == ["nir", "red", "scl"] and job["asset_count"] == 3
    assert "https://" not in json.dumps(job) and "assets" not in job
    assert not (tmp_path / ".grits" / "requests").exists()
    with pytest.raises(ValueError, match="max-mib"):
        db.handoff(*ARGS, job_id=job["job_id"], point_cube=True)
    for bad in (0, -1, 0.5, True):
        with pytest.raises(ValueError, match="max-mib"):
            db.handoff(*ARGS, job_id=job["job_id"], point_cube=True, max_mib=bad)
    other = GRiTS(tmp_path / "other")
    other.init()
    for client, flag in [(other, True), (db, False)]:
        with pytest.raises(ValueError, match="matching current job"):
            client.handoff(*ARGS, job_id=job["job_id"], max_mib=1, point_cube=flag)
    item["assets"]["red"]["raster:bands"][0]["offset"] = 0
    with pytest.raises(ValueError, match="matching current job"):
        db.handoff(*ARGS, job_id=job["job_id"], max_mib=1, point_cube=True)


def test_flags_and_mixed_requests_fail_before_network(db, tmp_path, monkeypatch, capsys):
    args = [
        "--workspace",
        str(tmp_path),
        "query",
        "--lon",
        str(POINT["lon"]),
        "--lat",
        str(POINT["lat"]),
        "--start",
        DAY,
        "--end",
        "2025-11-15",
        "--variables",
        "s2.ndvi",
        "--point-cube",
    ]
    with pytest.raises(SystemExit, match="--online"):
        cli.main(args)
    for keys in (["s2.ndvi", "ntl.a2"], ["hls.ndvi"], ["s1.vv"]):
        with pytest.raises(ValueError, match="only S1|whole UTC months"):
            db.online_plan(POINT, DAY, "2025-12-01", keys, point_cube=True)
    monkeypatch.setattr(catalogues, "_pages", lambda *_: [s2_item()])
    cli.main(args + ["--online"])
    (job,) = json.loads(capsys.readouterr().out)["jobs"]
    assert job["action"] == "build_point_cube"
    with pytest.raises(SystemExit, match="max-mib"):
        cli.main(args + ["--online", "--confirm", job["job_id"]])


@pytest.mark.parametrize("change", ["foreign", "query", "wrong_band", "nonfinite"])
def test_invalid_assets_produce_no_executable_job(db, monkeypatch, change):
    item = s2_item()
    band = item["assets"]["red"]
    if change == "nonfinite":
        band["raster:bands"][0]["scale"] = float("nan")
    else:
        url = band["href"]
        band["href"] = {
            "foreign": url.replace(S2, "example.org"),
            "query": url + "?key=test",
            "wrong_band": url.replace("B04", "B08"),
        }[change]
    monkeypatch.setattr(catalogues, "_pages", lambda *_: [item])
    (job,) = db.online_plan(*ARGS, point_cube=True)["jobs"]
    assert job["status"] == "incomplete" and "job_id" not in job


def test_select_one_native_tile_first(db, monkeypatch):
    monkeypatch.setattr(catalogues, "_pages", lambda *_: [s2_item(), s2_item("49QGE")])
    (job,) = db.online_plan(*ARGS, point_cube=True)["jobs"]
    assert job["next"] == "select_tile" and "job_id" not in job
    assert job["tile_options"]["49QHE"] == {"candidates": 1, "reference_bytes": 3 * 123456}


def test_only_the_matching_distribution_can_serve_the_reviewed_file(monkeypatch):
    source = f"https://{ASF}/item"
    cdn = ranges.DISTRIBUTION[ASF]
    other = ranges.DISTRIBUTION[ranges.LP]
    for host, key in [(cdn, "changed"), (other, "item"), ("example.cloudfront.net", "item")]:
        reply = partial()
        serve(monkeypatch, Response(302, Location=f"https://{host}/{key}?test"), reply)
        with pytest.raises(ranges.TransferError):
            ranges.Transfer("s1", 4).fetch(source, 0, 3, None)
        assert not reply.reads
    calls = serve(monkeypatch, Response(302, Location=f"https://{cdn}/bucket/item?test"), partial())
    assert ranges.Transfer("s1", 4).fetch(source, 0, 3, None)[-1] == b"data"
    assert "authorization" not in calls[-1][1] and "cookie" not in calls[-1][1]


def test_portable_receipt_order_for_radar_bands(tmp_path):
    root = tmp_path / "sample.zarr"
    (root / "observations").mkdir(parents=True)
    for key in ("VV", "time", "VH"):
        (root / "observations" / key).write_bytes(key.encode())
    expected = hashlib.sha256()
    for key in ("time", "VH", "VV"):
        expected.update(f"observations/{key}".encode() + b"\0" + hashlib.sha256(key.encode()).digest())
    assert point_cube._digest(root) == expected.hexdigest()
