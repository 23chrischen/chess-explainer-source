"""Local web server for the web viewer: ``chess-explainer serve``.

It serves the built web app (``chess_explainer/webapp/``, made by
``cd web && npm install && npm run build``) and a small JSON API:

``GET /api/status``
    ``{"ok": true, "engine": "Stockfish 17.1", "settings": "depth 18 (max 10s
    per position)", "workers": 4, "version": "0.1.0"}``, or ``{"ok": false,
    "error": "..."}`` when the engine can't be started.

``POST /api/analyse`` (``Content-Type: application/json``)
    Body ``{"pgn": "...", "game": 1, "perspective": "white" | "black" | null,
    "ratings": {"white": {"rating": 1450, "pool": "chesscom_rapid"}}}`` (ratings
    optional: each side's level for the human model, else the PGN's).
    Bad input gets a 4xx answer with ``{"error": "..."}``.  Otherwise the
    answer is a stream of JSON lines (``application/x-ndjson``)::

        {"type": "start", "headers": {...}, "total": N, "engine": "...",
         "settings": "...", "moves": [{ply, move_number, color, san, uci, ref,
                                        fen_before, fen_after}, ...]}
        {"type": "queued"}                    (only if another analysis runs)
        {"type": "move", "move": {...}}       (one per move, in order)
        {"type": "report", "report": {...}}   (GameReport.to_dict())
    or, at any point after "start", ``{"type": "error", "message": "..."}``.

    One analysis runs at a time.  Closing the connection stops it (the engine
    processes are shut down and the analysis cache is saved).

``GET /source/maia3_bridge.py``
    The source of the program that runs Maia-3 (AGPL-3), offered to everyone
    who uses the site; ``/api/status`` says ``"human_model": "maia3"`` when
    it is in use.

The server binds to 127.0.0.1 by default.  While bound to a loopback address
it only answers requests addressed to localhost, 127.0.0.1 or [::1], which
stops other web sites from reaching it through DNS rebinding.  It sends no
CORS headers, and the API only accepts JSON bodies, so other sites can't
start an analysis either.
"""

from __future__ import annotations

import base64
import collections
import concurrent.futures
import dataclasses
import errno
import hmac
import html
import ipaddress
import json
import logging
import os
import queue
import re
import signal
import socket
import socketserver
import sys
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional, TextIO
from urllib.parse import unquote, urlsplit

import chess
import chess.engine
import chess.pgn

from . import __version__, explain_game, read_game
from .ratings import POOLS
from .engine import AnalysisCache, Engine, EngineNotFoundError, EngineSettings, find_engine
from .lines import move_ref

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
MAX_BODY = 2 * 1024 * 1024  # bytes accepted in a POST body
WEB_DIR_ENV = "CHESS_EXPLAINER_WEB_DIR"
PASSWORD_ENV = "CHESS_EXPLAINER_PASSWORD"
MAIA3_SOURCE_PATH = "/source/maia3_bridge.py"  # offered to users: Maia-3 is AGPL-3
MAIA3_UPSTREAM = "https://github.com/CSSLab/maia3"
# Hosted (--public) defaults: longest game and analyses per visitor per hour.
PUBLIC_MAX_PLIES = 240
PUBLIC_RATE_LIMIT = 15
# Moves a reader tries on the board ("explore": one move from a FEN) are cheap, so they have their own, looser
# hourly limit, run beside a game analysis rather than queueing behind it, one at a time, on a small engine.
PUBLIC_EXPLORE_RATE_LIMIT = 300
EXPLORE_WORKERS = 2
EXPLORE_HASH_MB = 64
AUTH_FAILURES = (10, 600.0)  # wrong passwords allowed per client, per this many seconds
PACKAGED_WEB_DIR = Path(__file__).resolve().parent / "webapp"

# Host names a browser uses for this computer.  While the server listens on a
# loopback address, requests naming any other host are refused.
LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "[::1]"})

# Set explicitly rather than taken from the ``mimetypes`` module, whose answers
# depend on the system (on some, .js is text/plain, which browsers refuse to
# run as a module).
MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".map": "application/json",
    ".webmanifest": "application/manifest+json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".avif": "image/avif",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".txt": "text/plain; charset=utf-8",
    ".pgn": "application/x-chess-pgn",
    ".wasm": "application/wasm",
    ".zip": "application/zip",
}

SHUTDOWN_MESSAGE = "The server is shutting down."


def default_web_dir() -> Path:
    """``$CHESS_EXPLAINER_WEB_DIR``, or the web app inside the package."""
    env = os.environ.get(WEB_DIR_ENV)
    return Path(env).expanduser() if env else PACKAGED_WEB_DIR


def is_loopback(host: str) -> bool:
    host = host.strip().lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def _url_host(host: str) -> str:
    """``host`` as it appears in a URL: IPv6 addresses go in brackets."""
    host = host.strip()
    return f"[{host}]" if ":" in host and not host.startswith("[") else host


def _host_header_name(value: str) -> Optional[str]:
    """The host name in a Host header ("localhost:8765" -> "localhost",
    "[::1]:8765" -> "[::1]"), lower-cased; None when malformed."""
    value = value.strip().lower()
    if value.startswith("["):
        end = value.find("]")
        if end < 0:
            return None
        name, rest = value[:end + 1], value[end + 1:]
    else:
        name, colon, port = value.partition(":")
        rest = colon + port
    if rest and not re.fullmatch(r":[0-9]{1,5}", rest):
        return None
    return name or None


def engine_summary(status: dict, settings: EngineSettings) -> str:
    """"Stockfish 17.1, depth 18, max 10s per position, 4 engine processes"."""
    if not status.get("ok"):
        return "analysis unavailable: no engine"
    # describe() reads "depth 18 (max 10s per position)"; avoid nested brackets.
    search = settings.describe().replace(" (", ", ").replace(")", "")
    workers = status.get("workers", 1)
    processes = "1 engine process" if workers == 1 else f"{workers} engine processes"
    return f"{status['engine']}, {search}, {processes}"


# ---------------------------------------------------------------------------
# One analysis
# ---------------------------------------------------------------------------

class _ClientGone(Exception):
    """Raised from ``on_move`` to stop an analysis nobody is waiting for."""


_DONE = object()  # end of an analysis's events


class _Analysis:
    """One ``/api/analyse`` request.

    The analysis runs on its own thread and queues its events; the request's
    thread writes them to the client and watches the connection.  When the
    client goes away (or the server stops), :meth:`cancel` closes the engine,
    which aborts the search in progress, so the analysis stops at once
    instead of after the current move.
    """

    def __init__(self, server: "ExplainerServer", game: chess.pgn.Game, perspective: Optional[chess.Color],
                 ratings: Optional[dict] = None, explore: bool = False):
        self.server = server
        self.explore = explore  # one move the reader tried on the board
        self.game = game
        self.perspective = perspective
        self.ratings = ratings
        self.events: "queue.Queue[Any]" = queue.Queue()
        self.cancelled = threading.Event()
        self.cancel_reason: Optional[str] = None
        self._lock = threading.Lock()
        self._engine: Optional[Engine] = None
        self.thread = threading.Thread(target=self._run, name="chess-explainer-analysis", daemon=True)

    def start(self) -> None:
        self.server._add_job(self)
        self.thread.start()

    def cancel(self, reason: Optional[str] = None) -> None:
        """Stop as soon as possible.  ``reason`` is sent to the client as an
        error event if it is still listening."""
        if reason and self.cancel_reason is None:
            self.cancel_reason = reason
        self.cancelled.set()
        self._close_engine()

    def _close_engine(self) -> None:
        with self._lock:
            engine, self._engine = self._engine, None
        if engine is not None:
            try:
                engine.close()  # stops the processes and saves the cache
            except Exception:  # noqa: BLE001 - e.g. the cache file can't be written
                self.server.log_exception("Could not close the engine cleanly")

    def _run(self) -> None:
        lock = self.server.explore_lock if self.explore else self.server.analysis_lock
        try:
            # Wait a moment before saying "queued": when a viewer cancels an
            # analysis and starts another, the first takes a moment to stop.
            if not lock.acquire(timeout=1.0):
                self.events.put({"type": "queued"})
                while not lock.acquire(timeout=0.25):
                    if self.cancelled.is_set():
                        self._report_cancel()
                        return
            try:
                self._analyse()
            finally:
                lock.release()
        except Exception:  # noqa: BLE001 - never leave the client hanging
            self.server.log_exception("The analysis failed")
            self.events.put({"type": "error", "message": "The analysis failed unexpectedly."})
        finally:
            self.server._remove_job(self)
            self.events.put(_DONE)

    def _report_cancel(self) -> None:
        if self.cancel_reason:
            self.events.put({"type": "error", "message": self.cancel_reason})

    def _analyse(self) -> None:
        if self.cancelled.is_set():
            return self._report_cancel()
        server = self.server
        try:
            # A fresh cache object each time re-reads the file, so analyses
            # made meanwhile on the command line are used.
            if self.explore:
                # Small and uncached: it runs beside a game analysis, whose cache file it mustn't overwrite.
                settings = dataclasses.replace(server.settings, workers=min(EXPLORE_WORKERS, server.settings.worker_count),
                                               hash_mb=min(EXPLORE_HASH_MB, server.settings.hash_mb))
                engine = Engine(settings, AnalysisCache(None))
            else:
                engine = Engine(server.settings, AnalysisCache(server.cache_path))
        except Exception as exc:  # noqa: BLE001 - reported to the client
            message = f"Could not start the engine: {exc}"
            if isinstance(exc, (EngineNotFoundError, OSError)):
                sys.stderr.write(f"chess-explainer: {message}\n")
            else:
                server.log_exception("Could not start the engine")
            self.events.put({"type": "error", "message": message})
            return
        with self._lock:
            self._engine = engine
        try:
            if self.cancelled.is_set():
                return self._report_cancel()

            def on_move(move) -> None:
                if self.cancelled.is_set():
                    raise _ClientGone()
                self.events.put({"type": "move", "move": dataclasses.asdict(move)})

            report = explain_game(self.game, engine=engine, perspective=self.perspective, on_move=on_move,
                                  human=server.human, ratings=self.ratings)
            if self.cancelled.is_set():
                return self._report_cancel()
            self.events.put({"type": "report", "report": report.to_dict()})
        except Exception as exc:  # noqa: BLE001 - reported to the client
            if isinstance(exc, (chess.engine.EngineTerminatedError, concurrent.futures.CancelledError)):
                # Ctrl-C in the terminal also stops the engine processes,
                # possibly a moment before the server cancels this analysis.
                self.cancelled.wait(0.5)
            if self.cancelled.is_set():
                return self._report_cancel()  # the engine was closed under it on purpose
            server.log_exception("The analysis failed")
            if isinstance(exc, chess.engine.EngineTerminatedError):
                message = f"The engine stopped unexpectedly: {exc}"
            else:
                message = f"The analysis failed: {exc}"
            self.events.put({"type": "error", "message": message})
        finally:
            self._close_engine()


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

class _BadRequest(Exception):
    def __init__(self, status: int, message: str, headers: Optional[dict] = None):
        super().__init__(message)
        self.status, self.message, self.headers = status, message, headers or {}


class _Handler(BaseHTTPRequestHandler):
    server: "ExplainerServer"
    server_version = f"chess-explainer/{__version__}"
    _body_read = False  # whether the request body has been read (or drained)
    protocol_version = "HTTP/1.0"  # one request per connection; a stream ends when the connection closes
    timeout = 30  # seconds a client may stall while sending a request or receiving an answer

    def version_string(self) -> str:
        return self.server_version

    # -- logging: quiet unless --verbose (server-side failures are always shown)
    def log_message(self, format: str, *args) -> None:  # noqa: A002 - base class signature
        if self.server.verbose:
            sys.stderr.write(f"{self.address_string()} - [{self.log_date_time_string()}] {format % args}\n")

    # -- methods -------------------------------------------------------------
    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_HEAD(self) -> None:
        self._dispatch("HEAD")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def _dispatch(self, method: str) -> None:
        try:
            path = self._request_path()
            api = path is not None and (path == "/api" or path.startswith("/api/"))
            try:
                self._check_host()
                if path is None:
                    raise _BadRequest(400, "Bad request path.")
                if path == "/healthz":  # for load balancers: no password, no work
                    self._send_json(200, {"ok": True}, head=method == "HEAD")
                    return
                self._check_auth()
                if path == MAIA3_SOURCE_PATH and method != "POST":
                    self._send_maia3_source(head=method == "HEAD")
                elif api:
                    self._api(method, path)
                elif method == "POST":
                    raise _BadRequest(405, "Method not allowed.", {"Allow": "GET, HEAD"})
                else:
                    self._static(path, head=method == "HEAD")
            except _BadRequest as exc:
                self._send_error(exc.status, exc.message, api=api, head=method == "HEAD", headers=exc.headers)
        except OSError:  # BrokenPipeError, ConnectionResetError, timeout...: the client went away
            self.close_connection = True

    def send_error(self, code: int, message: Optional[str] = None, explain: Optional[str] = None) -> None:
        """Errors the base class detects (malformed requests, unknown methods)."""
        self.log_message("code %d, message %s", code, message)
        path = getattr(self, "path", "") or ""
        self._send_error(code, message or self._phrase(code), api=path.startswith("/api"),
                         head=getattr(self, "command", "") == "HEAD")

    # -- request parsing -------------------------------------------------------
    def _request_path(self) -> Optional[str]:
        """The percent-decoded path of the request, or None when unusable."""
        target = self.path
        if "://" in target.split("?", 1)[0]:  # absolute form, as sent to proxies
            target = urlsplit(target).path or "/"
        if not target.startswith("/"):
            return None
        path = unquote(target.split("?", 1)[0].split("#", 1)[0])
        if "\x00" in path:
            return None
        return path

    def _check_host(self) -> None:
        """Refuse requests for other host names while bound to loopback: a web
        page whose domain now resolves to 127.0.0.1 (DNS rebinding) sends its
        own name."""
        hosts = self.headers.get_all("Host") or []
        if len(hosts) > 1:
            raise _BadRequest(400, "More than one Host header.")
        if not self.server.loopback:
            return
        names = [_host_header_name(hosts[0]) if hosts else None]
        if "://" in self.path.split("?", 1)[0]:  # an absolute URL names the host itself
            names.append(_host_header_name(urlsplit(self.path).netloc))
        if any(name not in self.server.allowed_hosts for name in names):
            raise _BadRequest(403, f"This server only answers requests for {self.server.url}.")

    def _client_ip(self) -> str:
        """The visitor's address. Behind a proxy (--trust-proxy) that is the
        last address in X-Forwarded-For, the one the proxy itself added."""
        if self.server.trust_proxy:
            forwarded = (self.headers.get("X-Forwarded-For") or "").split(",")[-1].strip()
            if forwarded:
                return forwarded
        return self.client_address[0]

    def _check_auth(self) -> None:
        """HTTP Basic with one shared password (any user name), when one is set."""
        password = self.server.password
        if not password:
            return
        ip = self._client_ip()
        if self.server.too_many_wrong_passwords(ip):
            raise _BadRequest(429, "Too many wrong passwords. Try again in a few minutes.", {"Retry-After": "600"})
        header = self.headers.get("Authorization") or ""
        given = ""
        if header[:6].lower() == "basic ":
            try:
                given = base64.b64decode(header[6:].strip()).decode("utf-8").partition(":")[2]
            except ValueError:  # bad base64 or UTF-8 (binascii.Error and UnicodeDecodeError are ValueErrors)
                given = ""
        if hmac.compare_digest(given.encode("utf-8"), password.encode("utf-8")):
            return
        if header:
            self.server.note_wrong_password(ip)
        raise _BadRequest(401, "A password is needed.",
                          {"WWW-Authenticate": 'Basic realm="Chess Explainer", charset="UTF-8"'})

    def _check_origin(self) -> None:
        """Refuse API writes from pages served by other hosts (defence in
        depth: browsers already block them, as no CORS headers are sent)."""
        origin = self.headers.get("Origin")
        if origin is None:
            return
        parts = urlsplit(origin.strip())
        if self.server.loopback:
            name = parts.hostname or ""
            name = f"[{name}]" if ":" in name else name
            ok = name in self.server.allowed_hosts
        else:
            ok = bool(parts.netloc) and parts.netloc.lower() == (self.headers.get("Host") or "").strip().lower()
        if not ok:
            raise _BadRequest(403, "Requests from other web sites are not allowed.")

    def _read_body(self) -> bytes:
        if self.headers.get("Transfer-Encoding"):
            raise _BadRequest(411, "Send the request body with a Content-Length header.")
        lengths = self.headers.get_all("Content-Length") or []
        if not lengths:
            raise _BadRequest(411, "Send the request body with a Content-Length header.")
        if len(set(v.strip() for v in lengths)) > 1 or not re.fullmatch(r"[0-9]{1,15}", lengths[0].strip()):
            raise _BadRequest(400, "Invalid Content-Length header.")
        length = int(lengths[0])
        if length > MAX_BODY:
            raise _BadRequest(413, f"The request is too large (the limit is {MAX_BODY // (1024 * 1024)} MB).")
        self._body_read = True
        try:
            body = self.rfile.read(length)
        except socket.timeout:
            raise _BadRequest(408, "Timed out reading the request.") from None
        if len(body) < length:
            raise _BadRequest(400, "The request body is shorter than its Content-Length.")
        return body

    def _drain_body(self, limit: int = 16 * 1024 * 1024, seconds: float = 3.0) -> None:
        """Read and drop a request body that won't be used, before answering
        with an error: closing a connection with unread data resets it, and
        the client may then never see the answer.  At most ``limit`` bytes
        for at most ``seconds``; nothing if the client waits for a go-ahead
        (``Expect: 100-continue``) before sending it."""
        headers = getattr(self, "headers", None)
        if self._body_read or headers is None:
            return
        self._body_read = True
        if "100-continue" in (headers.get("Expect") or "").lower():
            return
        length = (headers.get("Content-Length") or "").strip()
        if re.fullmatch(r"[0-9]{1,15}", length):
            remaining = min(int(length), limit)
        elif length or headers.get("Transfer-Encoding"):
            remaining = limit  # unknown length: whatever arrives without a pause
        else:
            return
        deadline = time.monotonic() + seconds
        try:
            self.connection.settimeout(0.5)
            while remaining > 0 and time.monotonic() < deadline:
                chunk = self.rfile.read1(min(remaining, 65536))
                if not chunk:
                    break
                remaining -= len(chunk)
        except OSError:
            pass
        finally:
            self.connection.settimeout(self.timeout)

    # -- API -------------------------------------------------------------------
    def _api(self, method: str, path: str) -> None:
        if path == "/api/status":
            if method not in ("GET", "HEAD"):
                raise _BadRequest(405, "Use GET.", {"Allow": "GET, HEAD"})
            self._send_json(200, self.server.status(), head=method == "HEAD")
        elif path == "/api/analyse":
            if method != "POST":
                raise _BadRequest(405, "Use POST.", {"Allow": "POST"})
            self._analyse()
        else:
            raise _BadRequest(404, "Unknown API endpoint.")

    def _analyse(self) -> None:
        self._check_origin()
        body = self._read_body()
        content_type = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise _BadRequest(415, "Send the request as JSON (Content-Type: application/json).")
        game, perspective, ratings = _parse_analyse_request(body)
        explore = _parse_explore(body)
        plies = sum(1 for _ in game.mainline_moves())
        limit = self.server.max_plies
        if explore and plies != 1:
            raise _BadRequest(400, "An 'explore' request explains one move: send a PGN with a FEN header and one move.")
        if limit and plies > limit:
            raise _BadRequest(400, f"This server analyses games of up to {limit // 2} moves; this one has "
                                   f"{(plies + 1) // 2}. Cut it down, or run Chess Explainer on your own computer.")
        wait = self.server.rate_limited(self._client_ip(), explore=explore)
        if wait:
            minutes = max(1, round(wait / 60))
            what = "moves tried on the board" if explore else "analyses"
            raise _BadRequest(429, f"That is the limit of {what} per hour on this server. Try again in "
                                   f"about {minutes} minute{'s' if minutes != 1 else ''}.",
                              {"Retry-After": str(int(wait) + 1)})
        status = self.server.status()
        if not status["ok"]:
            raise _BadRequest(503, status["error"])

        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "close")
        self._security_headers()
        self.end_headers()
        self.close_connection = True
        moves = move_skeletons(game)
        self._write_event({
            "type": "start",
            "headers": dict(game.headers),
            "total": len(moves),
            "engine": status["engine"],
            "settings": status["settings"],
            "moves": moves,
        })
        job = _Analysis(self.server, game, perspective, ratings, explore=explore)
        job.start()
        try:
            self._stream(job)
        except BaseException:
            job.cancel()
            raise

    def _stream(self, job: _Analysis) -> None:
        """Write the analysis's events as they come; stop it when the client
        has gone."""
        watch = True
        while True:
            try:
                event = job.events.get(timeout=0.25)
            except queue.Empty:
                if watch:
                    state = self._peer_state()
                    if state == "gone":
                        job.cancel()
                        return
                    watch = state == "open"
                continue
            if event is _DONE:
                return
            try:
                self._write_event(event)
            except (OSError, ValueError):  # BrokenPipeError, ConnectionResetError, timeout...
                job.cancel()
                return

    def _peer_state(self) -> str:
        """"open", "gone", or "half-closed" (the client closed its sending
        side but may still be reading)."""
        sock = self.connection
        try:
            sock.settimeout(0)
            try:
                data = sock.recv(1, socket.MSG_PEEK)
            finally:
                sock.settimeout(self.timeout)
        except (BlockingIOError, InterruptedError):
            return "open"
        except OSError:
            return "gone"
        if data:
            return "open"
        # EOF.  Browsers close both directions at once, but a client may
        # just have shut down its sending side.  Tell them apart by writing
        # blank lines (NDJSON readers skip them): once the client has closed
        # the connection, its system answers the first with a reset, and a
        # later write fails.
        try:
            for _ in range(3):
                self.wfile.write(b"\n")
                time.sleep(0.05)
        except OSError:
            return "gone"
        return "half-closed"

    def _write_event(self, event: dict) -> None:
        self.wfile.write(json.dumps(event, separators=(",", ":")).encode("utf-8") + b"\n")
        self.wfile.flush()

    # -- static files ------------------------------------------------------------
    def _static(self, path: str, head: bool) -> None:
        segments = [s for s in path.split("/") if s not in ("", ".")]
        # No "..", hidden files, or anything a Windows path could misread.
        if any(s.startswith(".") or "\\" in s or ":" in s for s in segments):
            raise _BadRequest(404, "Not found.")
        spa_route = not segments or "." not in segments[-1]
        root = self.server.web_dir.resolve()
        index = root / "index.html"
        if not _is_file(index):
            if spa_route:
                return self._send_bytes(200, not_built_page(self.server), "text/html; charset=utf-8",
                                        head=head, cache="no-cache")
            raise _BadRequest(404, "Not found.")
        target = index
        if segments:
            try:
                candidate = root.joinpath(*segments).resolve()
            except (OSError, RuntimeError, ValueError):
                raise _BadRequest(404, "Not found.") from None
            if candidate != root and root not in candidate.parents:
                raise _BadRequest(404, "Not found.")
            if _is_file(candidate):
                target = candidate
            elif not spa_route:
                raise _BadRequest(404, "Not found.")
        immutable = (root / "assets") in target.parents  # Vite's content-hashed files
        self._send_file(target, head, "public, max-age=31536000, immutable" if immutable else "no-cache")

    def _send_file(self, path: Path, head: bool, cache: str) -> None:
        try:
            handle = open(path, "rb")
        except OSError:
            raise _BadRequest(404, "Not found.") from None
        with handle:
            stat = os.fstat(handle.fileno())
            size = stat.st_size
            # "no-cache" files are kept by the browser and checked on each visit: an unchanged one (the same
            # ETag) is answered 304 without its body, so Pyodide and Stockfish (16 MB) download once per deploy.
            etag = f'"{size:x}-{stat.st_mtime_ns:x}"'
            if etag in [tag.strip() for tag in (self.headers.get("If-None-Match") or "").split(",")]:
                self.send_response(304)
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", cache)
                self._security_headers()
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", MIME_TYPES.get(path.suffix.lower(), "application/octet-stream"))
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", cache)
            self.send_header("ETag", etag)
            self._security_headers()
            self.end_headers()
            if not head:
                while True:
                    chunk = handle.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)

    # -- responses -----------------------------------------------------------------
    def _send_maia3_source(self, head: bool = False) -> None:
        """Maia-3 is AGPL-3: the program that runs it here is offered to
        everyone who uses the site (with a link to Maia-3's own source)."""
        body = (Path(__file__).with_name("maia3_bridge.py").read_text(encoding="utf-8")
                + f"\n# Maia-3 itself (unmodified): {MAIA3_UPSTREAM}\n").encode("utf-8")
        self._send_bytes(200, body, "text/plain; charset=utf-8", head=head, cache="public, max-age=3600")

    def _security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        if self.server.analyses_in_browser():
            # The app analyses in the page: its Python worker waits on a SharedArrayBuffer, which
            # browsers only allow on a cross-origin isolated page.
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Cross-Origin-Embedder-Policy", "require-corp")

    def _send_bytes(self, status: int, body: bytes, content_type: str, head: bool = False,
                    cache: str = "no-store", headers: Optional[dict] = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self._security_headers()
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def _send_json(self, status: int, payload: dict, head: bool = False, headers: Optional[dict] = None) -> None:
        self._send_bytes(status, json.dumps(payload).encode("utf-8"), "application/json",
                         head=head, headers=headers)

    def _send_error(self, status: int, message: str, api: bool, head: bool = False,
                    headers: Optional[dict] = None) -> None:
        self.close_connection = True
        self._drain_body()
        if api:
            self._send_json(status, {"error": message}, head=head, headers=headers)
        else:
            self._send_bytes(status, (message + "\n").encode("utf-8"), "text/plain; charset=utf-8",
                             head=head, headers=headers)

    def _phrase(self, code: int) -> str:
        return self.responses.get(code, ("Error",))[0]


def _is_file(path: Path) -> bool:
    try:
        return path.is_file()
    except (OSError, ValueError):  # e.g. a name too long for the file system
        return False


def _parse_ratings(value) -> dict:
    """``{"white": {"rating": 1450, "pool": "chesscom_rapid"}, "black": ...}``
    (either side optional) as {color: (rating, pool)}."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise _BadRequest(400, "'ratings' must be an object like {\"white\": {\"rating\": 1450, \"pool\": \"chesscom_rapid\"}}.")
    out = {}
    for name, color in (("white", chess.WHITE), ("black", chess.BLACK)):
        item = value.get(name)
        if item is None:
            continue
        rating = item.get("rating") if isinstance(item, dict) else None
        pool = item.get("pool", "other") if isinstance(item, dict) else None
        if isinstance(rating, bool) or not isinstance(rating, int) or not 100 <= rating <= 3500:
            raise _BadRequest(400, f"The {name} rating must be a whole number from 100 to 3500.")
        if pool not in POOLS:
            raise _BadRequest(400, f"Unknown rating pool {pool!r} for {name}: use one of {', '.join(POOLS)}.")
        out[color] = (rating, pool)
    return out


def _parse_analyse_request(body: bytes) -> tuple[chess.pgn.Game, Optional[chess.Color], dict]:
    """Validate an /api/analyse body; raise _BadRequest(400) if it's wrong."""
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise _BadRequest(400, "The request body is not valid JSON.") from None
    if not isinstance(data, dict):
        raise _BadRequest(400, "Expected a JSON object with a 'pgn' field.")
    pgn = data.get("pgn")
    if not isinstance(pgn, str) or not pgn.strip():
        raise _BadRequest(400, "Missing 'pgn': paste or upload a game in PGN format.")
    number = data.get("game", 1)
    if number is None:
        number = 1
    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        raise _BadRequest(400, "'game' must be a whole number from 1 (the first game in the PGN).")
    side = data.get("perspective")
    if side is None:
        perspective = None
    elif isinstance(side, str) and side.strip().lower() in ("white", "black"):
        perspective = chess.WHITE if side.strip().lower() == "white" else chess.BLACK
    else:
        raise _BadRequest(400, "'perspective' must be \"white\", \"black\" or null.")
    ratings = _parse_ratings(data.get("ratings"))

    try:
        game = read_game(pgn, number - 1)
    except ValueError as exc:
        message = str(exc)
        if message.startswith("PGN contains fewer"):
            message = "No game found in the PGN." if number == 1 else f"The PGN has no game {number}."
        raise _BadRequest(400, message) from None
    except Exception as exc:  # noqa: BLE001 - whatever the parser trips over is the PGN's fault
        raise _BadRequest(400, f"Could not read the PGN: {exc}") from None
    board = game.board()
    if board.uci_variant != "chess":
        raise _BadRequest(400, f"Only standard chess can be analysed, not {type(board).aliases[0]}.")
    if not board.is_valid():
        raise _BadRequest(400, "The game's starting position (its FEN header) is not a legal chess position.")
    if game.next() is None:
        raise _BadRequest(400, "This game has no moves to explain.")
    for node in game.mainline():
        if not node.move:  # "--" in the PGN
            ref = move_ref(node.parent.board(), node.move)
            raise _BadRequest(400, f"{ref} is a null move (a pass), which can't be analysed.")
    return game, perspective, ratings


def _parse_explore(body: bytes) -> bool:
    """The request's 'explore' flag (the body is known to be a valid JSON object)."""
    value = json.loads(body.decode("utf-8")).get("explore", False)
    if not isinstance(value, bool):
        raise _BadRequest(400, "'explore' must be true or false.")
    return value


def move_skeletons(game: chess.pgn.Game) -> list[dict]:
    """What is known about each move before the analysis: the fields
    MoveReport starts with."""
    board = game.board()
    moves = []
    for ply, move in enumerate(game.mainline_moves(), start=1):
        item = {
            "ply": ply,
            "move_number": board.fullmove_number,
            "color": "white" if board.turn == chess.WHITE else "black",
            "san": board.san(move),
            "uci": move.uci(),
            "ref": move_ref(board, move),
            "fen_before": board.fen(),
        }
        board.push(move)
        item["fen_after"] = board.fen()
        moves.append(item)
    return moves


def not_built_page(server: "ExplainerServer") -> bytes:
    """Shown instead of the web app when it hasn't been built."""
    web_dir = html.escape(str(server.web_dir))
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Chess Explainer</title>
<style>
  :root {{ color-scheme: light dark; --bg: #f7f7f5; --fg: #1d1f21; --muted: #5f6368; --card: #fff;
           --line: #e2e2de; --code: #f0f0ec; --link: #1b61c9; }}
  @media (prefers-color-scheme: dark) {{
    :root {{ --bg: #17181a; --fg: #e8e8e6; --muted: #a0a3a8; --card: #202124; --line: #33353a;
             --code: #2a2c30; --link: #8ab4f8; }}
  }}
  body {{ margin: 0; background: var(--bg); color: var(--fg); line-height: 1.55;
          font: 16px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; }}
  main {{ max-width: 34rem; margin: 12vh auto; padding: 2rem; background: var(--card);
          border: 1px solid var(--line); border-radius: 12px; }}
  h1 {{ font-size: 1.35rem; margin: 0 0 .75rem; }}
  p {{ margin: .75rem 0; }}
  pre {{ background: var(--code); padding: .9rem 1rem; border-radius: 8px; overflow-x: auto; }}
  code {{ font: .9em ui-monospace, SFMono-Regular, Menlo, monospace; }}
  .muted {{ color: var(--muted); font-size: .9rem; }}
  a {{ color: var(--link); }}
</style>
</head>
<body>
<main>
  <h1>The web viewer isn't built yet</h1>
  <p>Chess Explainer is running and its <a href="api/status">analysis API</a> is up, but the web app
     it serves hasn't been built. From the project folder, run:</p>
  <pre><code>cd web
npm install
npm run build</code></pre>
  <p>Then reload this page. Building needs <a href="https://nodejs.org/">Node.js</a>.</p>
  <p class="muted">While working on the app, <code>cd web &amp;&amp; npm run dev</code> serves it with live
     reloading and forwards <code>/api</code> to this server.</p>
  <p class="muted">Looked for the app in <code>{web_dir}</code>.</p>
</main>
</body>
</html>
""".encode("utf-8")


# ---------------------------------------------------------------------------
# Server
# ---------------------------------------------------------------------------

class ExplainerServer(ThreadingHTTPServer):
    """The web viewer's HTTP server.  Call :meth:`stop` when done."""

    daemon_threads = True
    block_on_close = False  # stop() waits for analyses itself, with a time limit

    def __init__(
        self,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        settings: Optional[EngineSettings] = None,
        cache_path: Optional[os.PathLike] = None,
        web_dir: Optional[os.PathLike] = None,
        verbose: bool = False,
        password: Optional[str] = None,
        public: bool = False,
        max_plies: Optional[int] = None,
        rate_limit: Optional[int] = None,
        explore_rate_limit: Optional[int] = None,
        trust_proxy: bool = False,
        human=None,
    ):
        self.human = human  # optional HumanModel shared by all analyses
        self.password = password or None
        self.public = public  # hosted for other people: limits apply and the page says so
        self.max_plies = PUBLIC_MAX_PLIES if (max_plies is None and public) else (max_plies or 0)
        self.rate_limit = PUBLIC_RATE_LIMIT if (rate_limit is None and public) else (rate_limit or 0)
        self.explore_rate_limit = (PUBLIC_EXPLORE_RATE_LIMIT if (explore_rate_limit is None and public)
                                   else (explore_rate_limit or 0))
        self.trust_proxy = trust_proxy
        self._visits: dict = collections.defaultdict(collections.deque)  # client -> analysis start times
        self._explore_visits: dict = collections.defaultdict(collections.deque)  # client -> tried-move start times
        self._wrong: dict = collections.defaultdict(collections.deque)   # client -> wrong password times
        self._limits_lock = threading.Lock()
        self.settings = settings or EngineSettings()
        self.cache_path = cache_path
        self.web_dir = Path(web_dir).expanduser() if web_dir else default_web_dir()
        self.verbose = verbose
        self.analysis_lock = threading.Lock()
        self.explore_lock = threading.Lock()  # moves tried on the board: one at a time, beside a game analysis
        self.loopback = is_loopback(host)
        self.allowed_hosts = LOOPBACK_HOSTS | {_url_host(host).lower()} if self.loopback else frozenset()
        self._jobs: set[_Analysis] = set()
        self._jobs_lock = threading.Lock()
        self._engine_lock = threading.Lock()
        self._engine_name: Optional[str] = None
        self.address_family = socket.AF_INET6 if ":" in host else socket.AF_INET
        super().__init__((host.strip("[]"), port), _Handler)

    def analyses_in_browser(self) -> bool:
        """Is the app a browser-mode build (VITE_ANALYSIS=browser), which analyses games itself?"""
        return _is_file(self.web_dir / "browser" / "python.json")

    def server_bind(self) -> None:
        # HTTPServer.server_bind also looks up the host's fully qualified
        # name, which can take seconds on macOS; it isn't needed.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    @property
    def url(self) -> str:
        host = self.server_address[0]
        if host in ("", "0.0.0.0", "::"):
            host = "127.0.0.1" if self.address_family == socket.AF_INET else "::1"
        return f"http://{_url_host(host)}:{self.server_port}"

    # -- engine --------------------------------------------------------------
    def engine_name(self) -> str:
        """The engine's name, learned by starting it once (raises when it
        can't be started; tried again on the next call)."""
        with self._engine_lock:
            if self._engine_name is None:
                path = find_engine(self.settings.path)
                try:
                    process = chess.engine.SimpleEngine.popen_uci(path)
                except Exception as exc:  # noqa: BLE001 - not an engine, crashed, ...
                    raise RuntimeError(f"Could not start the engine {path}: {exc or type(exc).__name__}") from exc
                try:
                    self._engine_name = process.id.get("name", os.path.basename(path))
                finally:
                    try:
                        process.quit()
                    except Exception:  # noqa: BLE001
                        process.close()
            return self._engine_name

    def status(self) -> dict:
        try:
            name = self.engine_name()
        except Exception as exc:  # noqa: BLE001 - reported to the client
            return {"ok": False, "error": str(exc)}
        status = {
            "ok": True,
            "engine": name,
            "settings": self.settings.describe(),
            "workers": self.settings.worker_count,
            "version": __version__,
        }
        levels = getattr(self.human, "levels", None)
        if levels:
            status["human_levels"] = list(levels)  # Maia bands: the page then asks for the reader's rating
        family = getattr(self.human, "family", None)
        if family:
            status["human_model"] = family
        if self.public:
            status["hosted"] = True  # games are sent to this server: the page says so
            if self.max_plies:
                status["max_plies"] = self.max_plies
        return status

    # -- limits for a hosted server ---------------------------------------------
    @staticmethod
    def _recent(times: "collections.deque", window: float, now: float) -> "collections.deque":
        while times and now - times[0] > window:
            times.popleft()
        return times

    def rate_limited(self, client: str, explore: bool = False) -> float:
        """Count an analysis (or, with ``explore``, a move tried on the board) for
        ``client``. Returns 0 if it may go ahead, else the seconds until it may."""
        limit = self.explore_rate_limit if explore else self.rate_limit
        if not limit:
            return 0.0
        table = self._explore_visits if explore else self._visits
        now = time.monotonic()
        with self._limits_lock:
            visits = self._recent(table[client], 3600.0, now)
            if len(visits) >= limit:
                return 3600.0 - (now - visits[0])
            visits.append(now)
            if len(table) > 5000:  # forget clients that have been quiet for an hour
                for key in [k for k, v in table.items() if not self._recent(v, 3600.0, now)]:
                    del table[key]
            return 0.0

    def note_wrong_password(self, client: str) -> None:
        with self._limits_lock:
            self._wrong[client].append(time.monotonic())

    def too_many_wrong_passwords(self, client: str) -> bool:
        count, window = AUTH_FAILURES
        with self._limits_lock:
            return len(self._recent(self._wrong[client], window, time.monotonic())) >= count

    # -- analyses --------------------------------------------------------------
    def _add_job(self, job: _Analysis) -> None:
        with self._jobs_lock:
            self._jobs.add(job)

    def _remove_job(self, job: _Analysis) -> None:
        with self._jobs_lock:
            self._jobs.discard(job)

    @property
    def active_analyses(self) -> int:
        """Analyses running or waiting their turn."""
        with self._jobs_lock:
            return len(self._jobs)

    def stop(self, timeout: float = 10.0) -> None:
        """Stop the running analyses (their engines are closed and the cache
        saved), wait up to ``timeout`` seconds for them, and close the
        listening socket.  Call :meth:`shutdown` first if ``serve_forever``
        runs on another thread."""
        with self._jobs_lock:
            jobs = list(self._jobs)
        for job in jobs:
            job.cancel(SHUTDOWN_MESSAGE)
        deadline = time.monotonic() + timeout
        for job in jobs:
            job.thread.join(max(0.0, deadline - time.monotonic()))
        if self.human is not None:
            self.human.close()
        self.server_close()

    # -- errors ------------------------------------------------------------------
    def log_exception(self, message: str) -> None:
        sys.stderr.write(f"chess-explainer: {message}:\n{traceback.format_exc()}")

    def handle_error(self, request, client_address) -> None:
        if isinstance(sys.exc_info()[1], OSError) and not self.verbose:
            return  # the client went away or sent garbage; nothing to report
        super().handle_error(request, client_address)


def make_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, **kwargs) -> ExplainerServer:
    """Create (and bind) the server; run it with ``serve_forever()``."""
    return ExplainerServer(host, port, **kwargs)


def _raise_keyboard_interrupt(signum, frame) -> None:
    raise KeyboardInterrupt


def serve(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    settings: Optional[EngineSettings] = None,
    cache_path: Optional[os.PathLike] = None,
    web_dir: Optional[os.PathLike] = None,
    open_browser: bool = False,
    verbose: bool = False,
    out: TextIO = sys.stdout,
    password: Optional[str] = None,
    public: bool = False,
    max_plies: Optional[int] = None,
    rate_limit: Optional[int] = None,
    trust_proxy: bool = False,
    human=None,
) -> int:
    """Run the server until Ctrl-C.  Returns the exit status."""
    settings = settings or EngineSettings()
    if not verbose:
        # python-chess logs every PGN it can't parse; those are the client's
        # problem and already answered with a 400.
        logging.getLogger("chess.pgn").setLevel(logging.CRITICAL)
    try:
        server = make_server(host, port, settings=settings, cache_path=cache_path, web_dir=web_dir,
                             verbose=verbose, password=password, public=public, max_plies=max_plies,
                             rate_limit=rate_limit, trust_proxy=trust_proxy, human=human)
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE:
            print(f"error: port {port} is already in use. Is Chess Explainer already running? "
                  f"Pick another port with --port.", file=sys.stderr)
        else:
            print(f"error: can't listen on {_url_host(host)}:{port}: {exc}", file=sys.stderr)
        return 2

    status = server.status()
    print(f"Chess Explainer is running at {server.url} ({engine_summary(status, settings)}) "
          f"— press Ctrl-C to stop", file=out, flush=True)
    if not status["ok"]:
        print(f"warning: {status['error']} You can still open saved reports.", file=sys.stderr)
    if not (server.web_dir / "index.html").is_file():
        print(f"note: the web app isn't built ({server.web_dir} has no index.html). "
              f"Build it with: cd web && npm install && npm run build", file=sys.stderr)
    if public:
        limits = []
        if server.max_plies:
            limits.append(f"games up to {server.max_plies // 2} moves")
        if server.rate_limit:
            limits.append(f"{server.rate_limit} analyses per hour per visitor")
        print(f"Hosted mode: {'password required' if server.password else 'NO PASSWORD'}; "
              f"{', '.join(limits) or 'no limits'}.", file=out, flush=True)
    if not server.loopback and not server.password:
        print(f"warning: listening on {host or 'all interfaces'}: anyone who can reach this computer "
              f"can use the server and its engine. There is no password"
              f"{' (set $' + PASSWORD_ENV + ')' if public else ''}.", file=sys.stderr)
    if open_browser:
        threading.Thread(target=webbrowser.open, args=(server.url,), daemon=True).start()

    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, _raise_keyboard_interrupt)  # `kill` stops it as cleanly as Ctrl-C
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print(file=out)  # end the "^C" line
    finally:
        if server.active_analyses:
            print("Stopping the analysis and saving the cache...", file=out, flush=True)
        server.stop()
    print("Stopped.", file=out, flush=True)
    return 0
