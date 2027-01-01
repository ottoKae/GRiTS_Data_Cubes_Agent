"""Resolve only the reviewed science and quality assets of a point request."""

import math
import re
from urllib.parse import urlsplit

from .catalogues import Incomplete, _instant, _size

ASF = "cumulus.asf.earthdatacloud.nasa.gov"
LP = "data.lpdaac.earthdatacloud.nasa.gov"
S2 = "e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com"
PC = "landsateuwest.blob.core.windows.net"
HOSTS = {"s1": ASF, "hls": LP, "s2": S2, "landsat": PC}


def nasa(row, item, files):
    """NASA supplies a whole-granule size for HLS, but individual files for RTC."""
    name = row["id"]
    urls = {link["URL"] for link in item["RelatedUrls"]}
    row["utc"] = item["TemporalExtent"]["RangeDateTime"]["BeginningDateTime"]
    if name.startswith("HLS."):
        product = name.split(".")[1]
        prefix = f"https://{LP}/lp-prod-protected/HLS{product}.020/{name}/{name}."
        keys = ["B04", "B05" if product == "L30" else "B8A", "Fmask"]
        sizes = {}
    else:
        match = re.fullmatch(
            r"OPERA_L2_RTC-S1_T(\d{3})-\d{6}-IW[123]_(\d{8}T\d{6}Z)_\d{8}T\d{6}Z_S1[A-D]_30_v1\.0", name
        )
        if (
            not match
            or not row["track"].endswith(f"_TK{int(match[1])}")
            or match[2][:8] != row["date"].replace("-", "")
        ):
            raise Incomplete("invalid_rtc_identity")
        prefix = f"https://{ASF}/OPERA/OPERA_L2_RTC-S1/{name}/{name}_"
        keys = ["VV", "VH"]
        sizes = {f["Name"]: f.get("SizeInBytes") for f in files}
    assets = {}
    for key in keys:
        url = prefix + key + ".tif"
        if url not in urls:
            raise Incomplete("missing_point_asset")
        assets[key] = {"url": url, "bytes": _size(sizes[url.rsplit("/", 1)[1]]) if sizes else None}
    row["assets"] = assets
    return row


def stac(row, item, variables):
    """Do not retain a SAS, a path supplied by a caller or an arbitrary STAC link."""
    name = row["id"]
    props = item["properties"]
    row["utc"] = props["datetime"]
    spectral = "tile" in row
    if spectral:
        if not re.fullmatch(rf"S2[A-D]_T{row['tile']}_\d{{8}}T\d{{6}}_L2A", name):
            raise Incomplete("invalid_sentinel_identity")
        filenames = {"red": "B04.tif", "nir": "B08.tif", "scl": "SCL.tif"}
        host, prefix = S2, "/sentinel-2-c1-l2a/"
    else:
        if not re.fullmatch(r"L[CETM]0[1-9]_L[12][A-Z0-9]{2}_\d{6}_\d{8}_02_(T1|T2|RT)", name):
            raise Incomplete("invalid_landsat_identity")
        row.update(platform=props["platform"], collection=item["collection"])
        if row["platform"] != f"landsat-{name[3]}":
            raise Incomplete("invalid_platform")
        level = name[6]
        host, prefix = PC, f"/landsat-c2/level-{level}/standard/"
        stem = urlsplit(item["assets"]["red"]["href"]).path.split("/")[-2]
        if not re.fullmatch(name[:-6] + r"_\d{8}" + name[-6:], stem):
            raise Incomplete("invalid_landsat_path")
        red = (
            ("B5" if name[3] in "123" else "B2")
            if name[1] == "M"
            else ("SR_B4" if name[1] == "C" else "SR_B3")
        )
        bands = {"red": red, "qa_pixel": "QA_PIXEL", "qa_radsat": "QA_RADSAT"}
        if "landsat.ndvi" in variables:
            bands["nir08"] = "SR_B5" if name[1] == "C" else "SR_B4"
        filenames = {k: f"{stem}_{v}.TIF" for k, v in bands.items()}
    assets = {}
    for key, filename in filenames.items():
        asset = item["assets"][key]
        path = urlsplit(asset["href"])
        if (
            path.scheme != "https"
            or path.netloc != host
            or path.query
            or path.fragment
            or not path.path.startswith(prefix)
            or not re.fullmatch(r"/[A-Za-z0-9_./-]+", path.path)
            or ".." in path.path
            or not path.path.endswith(f"/{name if spectral else stem}/{filename}")
        ):
            raise Incomplete("invalid_asset_path")
        info = {"url": path.geturl(), "bytes": _size(asset["file:size"]) if "file:size" in asset else None}
        if spectral and key != "scl":
            (band,) = asset["raster:bands"]
            info.update(scale=band["scale"], offset=band.get("offset", 0), nodata=band["nodata"])
            if (
                not all(
                    type(info[n]) in (int, float) and math.isfinite(info[n])
                    for n in ("scale", "offset", "nodata")
                )
                or info["scale"] <= 0
            ):
                raise Incomplete("invalid_calibration")
        assets[key] = info
    row["assets"] = assets
    if _instant(row["utc"]).date().isoformat() != row["date"]:
        raise Incomplete("invalid_scene_date")
    return row


def describe(job, rows):
    """A whole asset or granule size is not the transfer size of a COG window."""
    if job["source"] != "landsat":
        job["reference_bytes"] = job["known_bytes"] or None
    for option in job.get("tile_options", {}).values():
        option["reference_bytes"] = option.pop("estimated_bytes")
    job.update(
        asset_count=sum(len(r["assets"]) for r in rows),
        bands=sorted({k for r in rows for k in r["assets"]}),
        reference_basis=job["size_basis"],
        known_bytes=0,
        estimated_bytes=None,
        size_basis="COG byte ranges, including quality layers. Transfer depends on block layout.",
        requires="Earthdata Login via netrc" if job["source"] in ("s1", "hls") else "public HTTPS",
    )
