"""Read public metadata only. No provider credentials, asset requests or remote commands."""

import json
import math
import re
from datetime import UTC, datetime, timedelta
from http.client import HTTPException, HTTPSConnection
from itertools import pairwise
from urllib.parse import parse_qs, urlencode, urlsplit

from .geographic import NIGHT

CMR = "https://cmr.earthdata.nasa.gov/search/granules.umm_json"
PC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
EARTH_SEARCH = "https://earth-search.aws.element84.com/v1/search"
GDEX = "https://gdex.ucar.edu/api/datasets/d633000/filelist"
CDSE = "https://catalogue.dataspace.copernicus.eu/odata/v1/Products"
ERA5 = {
    "t2m": "167_2t",
    "d2m": "168_2d",
    "u10": "165_10u",
    "v10": "166_10v",
    "sp": "134_sp",
    "msl": "151_msl",
}
NTL_NAME = re.compile(r"(VNP46A[1-4])\.A(\d{7})\.(h\d\dv\d\d)\.002\.\d{13}\.h5", re.ASCII)
S3_CORE = ("lst-in", "slstr-geodetic-in", "slstr-flags-in", "slstr-time-in", "safe-manifest")
S3_COLLECTION = "sentinel-3-slstr-lst-l2-netcdf"
S2_COLLECTION = "sentinel-2-c1-l2a"
MGRS = r"(?:0[1-9]|[1-5][0-9]|60)[C-HJ-NP-X][A-HJ-NP-Z]{2}"
PAGE_LIMIT = 64
BYTE_LIMIT = 12 * 1024**2


class Incomplete(ValueError):
    """The result cannot be interpreted as a complete catalogue answer."""


def _get(url, params, headers):
    # Endpoints are constants. No .netrc, cookies, automatic redirects or returned asset URLs.
    endpoint = urlsplit(url)
    path = endpoint.path + ("?" + urlencode(params) if params else "")
    for attempt in range(2):
        connection = HTTPSConnection(endpoint.hostname, timeout=30)
        try:
            connection.request(
                "GET",
                path,
                headers={"Accept": "application/json", "User-Agent": "GRiTS-Agent/0.1", **headers},
            )
            with connection.getresponse() as response:
                if response.status >= 500 and not attempt:
                    continue
                if response.status != 200:
                    raise Incomplete(f"http_{response.status}")
                data = response.read(BYTE_LIMIT + 1)
                if len(data) > BYTE_LIMIT:
                    raise Incomplete("page_too_large")
                length = response.headers.get("Content-Length")
                if length is not None and int(length) != len(data):
                    raise OSError("Truncated response")
                return json.loads(data), response.headers
        except (HTTPException, OSError, json.JSONDecodeError):
            if attempt:
                raise Incomplete("request_failed") from None
        finally:
            connection.close()


def _pages(url, params, *, cmr=False):
    cursor, seen, total, count = None, set(), None, 0
    field = "next" if url == EARTH_SEARCH else "token"
    for _ in range(PAGE_LIMIT):
        headers = {"CMR-Search-After": cursor} if cmr and cursor else {}
        query = params if not cursor or cmr else {**params, field: cursor}
        page, response = _get(url, query, headers)
        rows = page["items"] if cmr else page["features"]
        if not isinstance(rows, list):
            raise Incomplete("invalid_page")
        reported = page["hits"] if cmr else page.get("numberMatched")
        if total is None:
            total = reported
        if reported != total or (total is not None and (type(total) is not int or total < 0)):
            raise Incomplete("catalogue_changed")
        count += len(rows)
        yield from rows
        if cmr:
            cursor = response.get("CMR-Search-After") if count < total else None
        else:
            links = [x for x in page["links"] if x["rel"] == "next"]
            cursor = None
            if links:
                (link,) = links
                href = link["href"]
                if href.partition("?")[0] != url or link.get("method", "GET") != "GET":
                    raise Incomplete("invalid_page_link")
                (cursor,) = parse_qs(urlsplit(href).query)[field]
        if not cursor:
            if total is not None and count != total:
                raise Incomplete("incomplete_pages")
            return
        if not rows or cursor in seen or len(cursor) > 4096 or not cursor.isprintable():
            raise Incomplete("invalid_cursor")
        seen.add(cursor)
    raise Incomplete("page_limit")


def _size(n):
    if type(n) is not int or n <= 0:
        raise Incomplete("invalid_size")
    return n


def _instant(stamp):
    value = datetime.fromisoformat(stamp)
    if value.tzinfo is None:
        raise Incomplete("missing_timezone")
    return value.astimezone(UTC)


def _utc(day):
    return _instant(day + "T00:00:00Z" if len(day) == 10 else day)


def _tile(lon, lat):
    return f"h{math.floor((180 + lon) / 10):02d}v{math.floor((90 - lat) / 10):02d}"


def _nasa(name, lon, lat, start, end, tile, track, *, point_cube=False, bounds=None):
    from .point_assets import nasa

    params = {
        "short_name": name,
        "version": "2" if name in NIGHT else "2.0" if name.startswith("HLS") else "1",
        "point": f"{lon},{lat}",
        "temporal": f"{start}T00:00:00Z,{end}T00:00:00Z",
        "page_size": 150,
    }
    if bounds is not None:
        del params["point"]
        params["bounding_box"] = ",".join(map(str, bounds))
    for record in _pages(CMR, params, cmr=True):
        item = record["umm"]
        info = item["DataGranule"]
        day = _instant(item["TemporalExtent"]["RangeDateTime"]["BeginningDateTime"]).date().isoformat()
        # CMR intersects time intervals, including the granule ending at the left edge.
        if not start <= day < end:
            continue
        files = info["ArchiveAndDistributionInformation"]
        if name in NIGHT:
            ref = item["CollectionReference"]
            if ref["ShortName"] != name or ref["Version"] != "2":
                raise Incomplete("unexpected_collection")
            (filename,) = [
                q["Identifier"] for q in info["Identifiers"] if q["IdentifierType"] == "ProducerGranuleId"
            ]
            match = NTL_NAME.fullmatch(filename)
            if not match or match[1] != name or match[2] != _utc(day).strftime("%Y%j"):
                raise Incomplete("unexpected_granule")
            if match[3] != _tile(lon, lat):
                continue
            datetime.strptime(filename.split(".")[-2], "%Y%j%H%M%S")
            (file,) = files
            yield {"id": filename, "date": day, "bytes": _size(file["SizeInBytes"])}
        elif name.startswith("HLS"):
            identity = item["GranuleUR"]
            found = re.fullmatch(rf"HLS\.{name[3:]}\.T({MGRS})\.\d{{7}}T\d{{6}}\.v2\.0", identity)
            if not found:
                raise Incomplete("unexpected_granule")
            if not tile or found[1] == tile:
                row = {
                    "id": identity,
                    "date": day,
                    "tile": found[1],
                    "bytes": _size(sum(_size(f["SizeInBytes"]) for f in files)),
                }
                yield nasa(row, item, files) if point_cube else row
        else:
            attrs = {a["Name"]: a["Values"] for a in item["AdditionalAttributes"]}
            direction = attrs["ASCENDING_DESCENDING"][0]
            relative = int(attrs["PATH_NUMBER"][0])
            orbit = f"{direction}_TK{relative}"
            if direction not in ("ASCENDING", "DESCENDING") or not 1 <= relative <= 175:
                raise Incomplete("invalid_orbit")
            if track and track.split("_", 1)[1] != orbit:
                continue
            sizes = {f["Name"].rsplit("_", 1)[-1]: f.get("SizeInBytes") for f in files}
            if {"VV.tif", "VH.tif"} <= sizes.keys():
                row = {
                    "id": item["GranuleUR"],
                    "date": day,
                    "track": orbit,
                    "bytes": _size(sizes["VV.tif"]) + _size(sizes["VH.tif"]),
                }
                yield nasa(row, item, files) if point_cube else row


def _stac(collection, lon, lat, start, end, tile, *, point_variables=(), bounds=None):
    from .point_assets import stac

    west, south = math.floor(lon), math.floor(lat)
    grid = collection == S3_COLLECTION
    bbox = [west, south, west + 1, south + 1] if grid else bounds or [lon, lat, lon, lat]
    params = {
        "collections": collection,
        "bbox": ",".join(map(str, bbox)),
        "datetime": f"{start}T00:00:00Z/{end}T00:00:00Z",
        "limit": 100,
    }
    url = EARTH_SEARCH if collection == S2_COLLECTION else PC
    selected = {}
    if collection == S2_COLLECTION and bounds is None:
        del params["bbox"]
        params["intersects"] = json.dumps({"type": "Point", "coordinates": [lon, lat]}, separators=(",", ":"))
    for item in _pages(url, params):
        if item["collection"] != collection:
            raise Incomplete("unexpected_collection")
        props, assets = item["properties"], item["assets"]
        day = _instant(props["start_datetime" if grid else "datetime"]).date().isoformat()
        if not start <= day < end:
            continue
        row = {"id": item["id"], "date": day}
        if grid:
            if props["s3:processing_timeliness"] != "NT" or props["platform"] not in (
                "Sentinel-3A",
                "Sentinel-3B",
            ):
                continue
            name = assets["lst-in"]["href"].split("/")[-2]
            match = re.fullmatch(
                r"(S3[AB])_SL_2_LST____\d{8}T\d{6}_\d{8}T\d{6}_(\d{8}T\d{6})_\d{4}_(\d{3}_\d{3}_\d{4})_[A-Z0-9]{3}_[OR]_NT_(\d{3})\.SEN3",
                name,
            )
            if not match:
                raise Incomplete("invalid_slstr")
            key = match[1], match[3]
            rank = match[4], match[2], name
            parts = sorted(
                (
                    assets[n]["href"].rsplit("/", 1)[-1],
                    _size(assets[n]["file:size"]),
                    assets[n]["file:checksum"].lower(),
                )
                for n in S3_CORE
            )
            if {p[0] for p in parts} != {
                "LST_in.nc",
                "geodetic_in.nc",
                "flags_in.nc",
                "time_in.nc",
                "xfdumanifest.xml",
            } or not all(re.fullmatch("[0-9a-f]{32}", p[2]) for p in parts):
                raise Incomplete("invalid_slstr_assets")
            row.update(id=name, bytes=sum(f[1] for f in parts), parts=parts)
            if key not in selected or rank > selected[key][0]:
                selected[key] = (rank, row)
        elif collection == S2_COLLECTION:
            code = props["grid:code"].removeprefix("MGRS-")
            if not re.fullmatch(MGRS, code):
                raise Incomplete("invalid_tile")
            if tile and code != tile:
                continue
            if not {"red", "nir", "scl"} <= assets.keys():
                if point_variables:
                    raise Incomplete("missing_point_asset")
                continue
            sizes = [assets[key].get("file:size") for key in ("red", "nir", "scl")]
            row.update(tile=code, bytes=None if None in sizes else sum(map(_size, sizes)))
            yield stac(row, item, point_variables) if point_variables else row
        else:
            mss = collection == "landsat-c2-l1"
            if mss != ("mss" in props["instruments"]):
                continue
            require_nir = not mss and (not point_variables or "landsat.ndvi" in point_variables)
            if not {"red", "qa_pixel", "qa_radsat"} <= assets.keys() or (
                require_nir and "nir08" not in assets
            ):
                if point_variables:
                    raise Incomplete("missing_point_asset")
                continue
            rows, cols = props["proj:shape"]
            # Uncompressed reference planes only. PC COG range transfer depends on the tile and compression.
            per_pixel = 5 if mss else 8 if require_nir else 6
            row.update(bytes=None, reference_bytes=_size(rows) * _size(cols) * per_pixel)
            yield stac(row, item, point_variables) if point_variables else row
    yield from (r for _, r in selected.values())


def _ncar(variables, start, end, cache):
    first, stop = _utc(start), _utc(end)
    periods = {key: [] for key in variables}
    for year in range(first.year, (stop - timedelta(hours=1)).year + 1):
        if year not in cache:
            if len(cache) >= PAGE_LIMIT:
                raise Incomplete("year_limit")
            rows = []
            for page in range(PAGE_LIMIT):
                data, _ = _get(f"{GDEX}/{year}29/", {"page": page} if page else {}, {})
                (group,) = data["data"]["groups"]
                if str(group["gindex"]) != f"{year}29" or group["paginator"]["cur_page"] != page:
                    raise Incomplete("invalid_page")
                rows.extend((r[0]["value"], r[1]["value"]) for r in group["rows"])
                if len(rows) >= group["total_file_count"]:
                    break
                if not group["rows"]:
                    raise Incomplete("incomplete_pages")
            if len({n for n, _ in rows}) != len(rows) or len(rows) != group["total_file_count"]:
                raise Incomplete("incomplete_pages")
            cache[year] = rows
        for name, size in cache[year]:
            for key in variables:
                token = ERA5[key.split(".")[1]]
                if not name.startswith(f"e5.oper.an.sfc.128_{token}."):
                    continue
                match = re.search(r"\.(\d{10})_(\d{10})\.nc$", name)
                if match is None:
                    raise Incomplete("invalid_file_period")
                left, right = (_utc(f"{t[:4]}-{t[4:6]}-{t[6:8]}T{t[8:]}:00:00Z") for t in match.groups())
                if left > right:
                    raise Incomplete("invalid_file_period")
                a, b = max(left, first), min(right + timedelta(hours=1), stop)
                if a < b:
                    periods[key].append((a, b))
                    yield {
                        "id": name,
                        "date": a.date().isoformat(),
                        "variable": key,
                        "bytes": None,
                        "reference_bytes": _size(size),
                        "hours": int((b - a).total_seconds() / 3600),
                    }

    for intervals in periods.values():
        intervals.sort()
        if any(right > next_left for (_, right), (next_left, _) in pairwise(intervals)):
            raise Incomplete("overlapping_intervals")


def _offl(lon, lat, start, end):
    total = None
    filters = (
        "Collection/Name eq 'SENTINEL-5P' and contains(Name,'S5P_OFFL_L2__NO2___') and "
        f"OData.CSC.Intersects(area=geography'SRID=4326;POINT ({lon} {lat})') and "
        f"ContentDate/Start ge {start}T00:00:00.000Z and ContentDate/Start lt {end}T00:00:00.000Z"
    )
    for page in range(PAGE_LIMIT):
        data, _ = _get(
            CDSE,
            {
                "$filter": filters,
                "$top": 250,
                "$skip": page * 250,
                "$count": "true",
                "$orderby": "ContentDate/Start asc,Id asc",
                "$select": "Name,ContentDate,ContentLength,Id",
            },
            {},
        )
        rows = data["value"]
        if not isinstance(rows, list) or len(rows) > 250 or type(data["@odata.count"]) is not int:
            raise Incomplete("invalid_page")
        if total is None:
            total = data["@odata.count"]
        if total != data["@odata.count"] or page * 250 + len(rows) > total:
            raise Incomplete("catalogue_changed")
        for row in rows:
            if not row["Name"].startswith("S5P_OFFL_L2__NO2___"):
                raise Incomplete("unexpected_product")
            day = _instant(row["ContentDate"]["Start"]).date().isoformat()
            if start <= day < end:
                yield {
                    "id": row["Name"],
                    "date": day,
                    "bytes": None,
                    "reference_bytes": _size(row["ContentLength"]),
                }
        if page * 250 + len(rows) == total:
            return
        if len(rows) != 250:
            raise Incomplete("incomplete_pages")
    raise Incomplete("page_limit")
