"""Read only byte ranges of approved COGs. GDAL never receives an HTTP URL."""

import base64
import os
import re
from http.client import HTTPSConnection
from http.cookiejar import CookieJar
from netrc import NetrcParseError, netrc
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request

from .point_assets import ASF, HOSTS, LP

LOGIN = "urs.earthdata.nasa.gov"
BLOCK = 32 * 1024
# Earthdata's distribution hosts are specific to the archive. Never send cookies to them.
DISTRIBUTION = {ASF: "d1bctmng8vmwga.cloudfront.net", LP: "d1nklfio7vscoe.cloudfront.net"}


class TransferError(ValueError):
    """Safe diagnostic with no remote message, URL or credentials."""


def _authorization():
    location = Path(os.environ.get("NETRC") or Path.home() / ".netrc")
    if not location.is_absolute() or str(location).startswith(("//", "\\\\")):
        raise TransferError("Use a local absolute netrc path")
    if not os.getenv("NETRC") and os.name == "nt" and not location.exists():
        location = location.with_name("_netrc")
    try:
        credentials = netrc() if not os.getenv("NETRC") and os.name != "nt" else netrc(location)
        user, _, password = credentials.hosts[LOGIN]
    except (KeyError, OSError, ValueError, NetrcParseError):
        raise TransferError("Configure Earthdata Login in a private netrc") from None
    if not user or not password:
        raise TransferError("Incomplete Earthdata Login configuration")
    return "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode("ascii")


def _allowed(origin, target):
    if target.scheme != "https" or target.fragment:
        return False
    if target.netloc == origin:
        return True
    if origin not in (ASF, LP):
        return False
    if target.netloc == LOGIN:
        return target.path == "/oauth/authorize"
    if target.netloc == DISTRIBUTION[origin]:
        return bool(target.query)
    return bool(re.fullmatch(r"(?:[a-z0-9.-]+\.)?s3(?:[.-]us-west-2)?\.amazonaws\.com", target.netloc))


class Transfer:
    """One counter for every band of every acquisition in this job, including QA."""

    def __init__(self, source, limit):
        self.source = source
        self.origin = HOSTS[source]
        self.limit = limit
        self.used = 0
        self.cookies = CookieJar()

    def open(self, asset):
        url = asset["url"]
        path = urlsplit(url)
        if path.netloc != self.origin or not _allowed(self.origin, path) or path.query:
            raise TransferError("Unexpected asset location")
        if self.source == "landsat":
            from landsat_grits.catalog import sign_href

            url = sign_href(url)
            if url.partition("?")[0] != asset["url"]:
                raise TransferError("Unexpected signed location")
        return Band(self, url, asset["bytes"])

    def fetch(self, url, first, last, etag):
        if first < 0 or not 0 < last - first + 1 <= self.limit - self.used:
            raise TransferError("Product byte budget exhausted")
        name = urlsplit(url).path.rsplit("/", 1)[-1]
        for _ in range(10):
            target = urlsplit(url)
            if not _allowed(self.origin, target):
                raise TransferError("Unexpected asset redirect")
            request = Request(url, headers={"Accept-Encoding": "identity", "User-Agent": "GRiTS-Agent"})
            if target.netloc == LOGIN:
                request.add_header("Authorization", _authorization())
            else:
                request.add_header("Range", f"bytes={first}-{last}")
                if etag:
                    request.add_header("If-Match", etag)
            if target.netloc in (self.origin, LOGIN):
                self.cookies.add_cookie_header(request)
            conn = HTTPSConnection(target.netloc, timeout=45)
            try:
                conn.request("GET", request.selector, headers=dict(request.header_items()))
                with conn.getresponse() as reply:
                    if target.netloc in (self.origin, LOGIN):
                        self.cookies.extract_cookies(reply, request)
                    if reply.status in (301, 302, 303, 307, 308):
                        if target.netloc not in (self.origin, LOGIN) or not reply.headers.get("Location"):
                            raise TransferError("Unexpected distribution redirect")
                        url = urljoin(url, reply.headers["Location"])
                        continue
                    if reply.status != 206 or target.netloc == LOGIN:
                        raise TransferError(f"Expected a partial response, received HTTP {reply.status}")
                    if target.path.rsplit("/", 1)[-1] != name:
                        raise TransferError("Unexpected asset name")
                    headers = reply.headers
                    span = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", headers.get("Content-Range", ""))
                    marker = headers.get("ETag", "")
                    if not span or not re.fullmatch(r'"[!#-~]+"', marker) or (etag and marker != etag):
                        raise TransferError("Missing or changed range validator")
                    a, b, total = map(int, span.groups())
                    length = b - a + 1
                    if (
                        any(
                            len(headers.get_all(k, [])) != 1
                            for k in ("ETag", "Content-Length", "Content-Range")
                        )
                        or a != first
                        or b != min(last, total - 1)
                        or length <= 0
                        or headers.get("Content-Encoding", "identity") != "identity"
                        or int(headers.get("Content-Length", "-1")) != length
                        or "Transfer-Encoding" in headers
                    ):
                        raise TransferError("Invalid content range or length")
                    # Charge the entire range even if the connection breaks during the read.
                    self.used += length
                    chunk = reply.read(length)
                    if len(chunk) != length:
                        raise TransferError("Truncated range")
                    return url, marker, total, chunk
            finally:
                conn.close()
        raise TransferError("Too many redirects")


class Band:
    """Small seekable reader for rasterio's opener callback, scoped to one band."""

    def __init__(self, transfer, url, size):
        self.transfer, self.url, self.size = transfer, url, size
        self.etag = None
        self.pos = 0
        self.error = None
        self.blocks = []
        self._load(0, BLOCK)

    def _load(self, start, count):
        left = self.transfer.limit - self.transfer.used
        limit = min(count, left, 16 * 1024**2)
        if self.size is not None:
            limit = min(limit, self.size - start)
        self.url, self.etag, total, data = self.transfer.fetch(self.url, start, start + limit - 1, self.etag)
        if self.size is not None and total != self.size:
            raise TransferError("Asset size differs from the reviewed catalogue")
        self.size = total
        self.blocks.append((start, data))

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def opener(self, name, mode="rb"):
        if str(name) != "pixel.tif" or mode not in ("r", "rb"):
            raise FileNotFoundError
        self.pos = 0
        return self

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = (0, self.pos, self.size)[whence] + offset
        if self.pos < 0:
            raise TransferError("Invalid seek")
        return self.pos

    def read(self, n=-1):
        # GDAL can swallow callback exceptions. The caller checks error before publishing.
        if self.error:
            return b""
        out = bytearray()
        try:
            end = min(self.size, self.pos + n) if n >= 0 else self.size
            if end - self.pos > 16 * 1024**2:
                raise TransferError("Unexpectedly large TIFF block")
            while self.pos < end:
                for offset, block in self.blocks:
                    if offset <= self.pos < offset + len(block):
                        chunk = block[self.pos - offset : end - offset]
                        out.extend(chunk)
                        self.pos += len(chunk)
                        break
                else:
                    if end - self.pos > self.transfer.limit - self.transfer.used:
                        raise TransferError("Product byte budget exhausted")
                    self._load(self.pos, max(BLOCK, end - self.pos))
        except Exception as exc:  # noqa: BLE001 - propagate every callback failure outside GDAL
            self.error = exc
            return b""
        return bytes(out)
