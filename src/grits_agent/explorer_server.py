"""Single-user, loopback-only UI for the same projects as the Python and CLI clients."""

import json
import secrets
import subprocess
import sys
import threading
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from time import monotonic

from . import areas, explorer, manager
from .library import Library, Problem, root
from .project import DEFAULTS

ASSETS = {
    "/viewer.js": "text/javascript",
    "/viewer.css": "text/css",
    "/library.js": "text/javascript",
    "/library.css": "text/css",
    "/map.js": "text/javascript",
}
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "connect-src 'self'; img-src 'self' https://tile.openstreetmap.org; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


def choose_directory():
    # Keep Tk on the main thread of a short-lived process, including on macOS.
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                (
                    "import sys, tkinter as tk; from tkinter.filedialog import askdirectory; "
                    "w=tk.Tk(); w.withdraw(); w.attributes('-topmost',True); "
                    "sys.stdout.buffer.write(askdirectory(parent=w,mustexist=True).encode('utf8'))"
                ),
            ],
            capture_output=True,
            timeout=300,
            check=True,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        raise Problem("picker") from exc
    return result.stdout.decode("utf8")


class Session:
    def __init__(self, library, allow_install=False):
        self.library = library
        self.token = secrets.token_urlsafe()
        self.lock = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.future = None
        self.allow_install = allow_install
        self.stop = threading.Event()
        self.activity = None

    def _before(self, progress):
        self.activity = progress
        return not self.stop.is_set()

    def request(self, action, args):
        if not isinstance(args, dict):
            raise Problem("form")
        if action in ("catalog", "pick"):
            if action == "pick" and (path := choose_directory()):
                self.library.roots.add(root(path))
            return dict(**self.library.catalog(), allow_install=self.allow_install)
        if action == "boundary":
            return self.library.boundary(args["key"])
        if action == "view":
            return self.library.view(args["key"])
        if action not in ("demo", "build", "plan", "download", "install", "progress", "stop"):
            raise Problem("form")
        with self.lock:
            if action in ("progress", "stop"):
                if self.future is None or args.get("id") != self.job["id"]:
                    raise Problem("expired")
                if action == "stop" and self.job["action"] == "download":
                    self.stop.set()
                status = dict(
                    self.job,
                    elapsed=int(monotonic() - self.started),
                    activity=self.activity,
                    stopping=self.stop.is_set(),
                )
                if self.future.done():
                    status["result"] = self.future.result()
                return status
            if self.future is not None and not self.future.done():
                raise Problem("busy")
            self.stop.clear()
            self.activity = None
            if action == "install":
                source = args.get("source")
                if not self.allow_install or source not in DEFAULTS:
                    raise Problem("disabled")
                (spec,) = manager.plan([source])
                if args.get("revision") != spec["revision"]:
                    raise Problem("changed")
                self.future = self.pool.submit(manager.install, [source])
            else:
                fn = {
                    "demo": self.library.demo,
                    "plan": self.library.plan,
                    "build": self.library.build,
                    "download": self.library.download,
                }[action]
                if action == "download":
                    args = dict(args, before_job=self._before)
                self.future = self.pool.submit(fn, **args)
            self.started = monotonic()
            self.job = {"id": secrets.token_hex(12), "action": action}
            return self.job


def _json(value):
    return json.dumps(value, allow_nan=False, ensure_ascii=False, separators=(",", ":")).encode("utf8")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(20)

    def reply(self, status, data=b"", mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (ConnectionError, TimeoutError):
            pass

    def do_GET(self):
        if self.headers.get_all("Host") != [self.server.host]:
            return self.reply(403)
        if self.path == "/":
            html = explorer.asset("library.html").replace("__LANG__", self.server.language)
            return self.reply(
                200, html.replace("__VIEW__", explorer.asset("viewer.html")).encode(), "text/html"
            )
        if self.path not in ASSETS:
            return self.reply(404)
        self.reply(200, explorer.asset(self.path[1:]).encode(), ASSETS[self.path])

    def do_POST(self):
        session = self.server.session
        if (
            self.headers.get_all("Host") != [self.server.host]
            or self.headers.get_all("Origin") != ["http://" + self.server.host]
            or not secrets.compare_digest(
                self.headers.get("X-GRiTS-Session", "").encode(), session.token.encode()
            )
        ):
            return self.reply(403, _json({"error": "session"}))
        if not self.path.startswith("/api/"):
            return self.reply(404)
        if self.headers.get_content_type() != "application/json" or "Transfer-Encoding" in self.headers:
            return self.reply(415)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= areas.MAX_FILE + 65536:
                return self.reply(413, _json({"error": "size"}))
            args = json.loads(self.rfile.read(size).decode("utf8"))
            data = session.request(self.path[5:], args)
            self.reply(200, _json(data))
        except Problem as exc:
            self.reply(400, _json({"error": str(exc)}))
        except ImportError:
            self.reply(400, _json({"error": "dependency"}))
        except (
            OSError,
            ValueError,
            TypeError,
            RuntimeError,
            LookupError,
            AttributeError,
            ArithmeticError,
            subprocess.SubprocessError,
        ):
            # Provider exceptions may contain signed URLs, credentials or absolute paths.
            self.reply(400, _json({"error": "failed"}))


def server(directory, catalog_roots=(), *, port=0, language="en", allow_install=False):
    if language not in ("en", "zh") or type(port) is not int or not 0 <= port <= 65535:
        raise ValueError("Choose en or zh and a loopback port between 0 and 65535")
    library = Library(directory, catalog_roots)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.host = "127.0.0.1:" + str(httpd.server_port)
    httpd.language = language
    httpd.session = Session(library, allow_install)
    return httpd


def serve(directory, catalog_roots=(), *, launch=True, **options):
    with server(directory, catalog_roots, **options) as httpd, httpd.session.pool:
        link = "http://" + httpd.host + "/#" + httpd.session.token
        print(link, flush=True)
        print("GRiTS Explorer | Ctrl+C to stop", flush=True)
        if launch:
            webbrowser.open(link)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            httpd.session.stop.set()
