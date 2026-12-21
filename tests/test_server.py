"""Tests for the web viewer's server (chess_explainer/server.py).

Most tests run without an engine: the server is given a missing engine path.
The ones marked ``engine`` run Stockfish at a low depth and are skipped when
it isn't installed.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import pytest

from chess_explainer import EngineNotFoundError, EngineSettings
from chess_explainer.cli import build_serve_parser, engine_settings
from chess_explainer.engine import find_engine
from chess_explainer.server import MAX_BODY, make_server

GAMES = Path(__file__).parent / "games"
NO_ENGINE = EngineSettings()  # with the no_engine fixture: nothing is found
INDEX = b"<!doctype html><title>the app</title>"

try:
    ENGINE_PATH = find_engine()
except EngineNotFoundError:
    ENGINE_PATH = None
needs_engine = pytest.mark.skipif(ENGINE_PATH is None, reason="Stockfish is not installed")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

@contextmanager
def running(**kwargs):
    server = make_server("127.0.0.1", 0, **kwargs)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.stop()
        thread.join(5)


def request(server, method, path, body=None, headers=None):
    """(status, headers, body) of one request; ``headers`` may replace Host."""
    headers = dict(headers or {})
    conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=15)
    try:
        conn.putrequest(method, path, skip_host="Host" in headers, skip_accept_encoding=True)
        for name, value in headers.items():
            conn.putheader(name, value)
        if body is not None and "Content-Length" not in headers:
            conn.putheader("Content-Length", str(len(body)))
        conn.endheaders(body)
        response = conn.getresponse()
        return response.status, response.headers, response.read()
    finally:
        conn.close()


def raw_request(server, data: bytes) -> bytes:
    """Send bytes as they are and return everything the server answers."""
    with socket.create_connection(("127.0.0.1", server.server_port), timeout=15) as sock:
        sock.sendall(data)
        chunks = []
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                return b"".join(chunks)
            chunks.append(chunk)


def post_analyse(server, payload, headers=None):
    body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    return request(server, "POST", "/api/analyse", body,
                   {"Content-Type": "application/json", **(headers or {})})


class Stream:
    """An /api/analyse request read one event at a time."""

    def __init__(self, server, payload, headers=None):
        body = json.dumps(payload).encode()
        extra = "".join(f"{name}: {value}\r\n" for name, value in (headers or {}).items()).encode()
        self.sock = socket.create_connection(("127.0.0.1", server.server_port), timeout=60)
        self.sock.sendall(
            b"POST /api/analyse HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nContent-Type: application/json\r\n"
            b"Content-Length: %d\r\n" % (server.server_port, len(body)) + extra + b"\r\n" + body)
        self.file = self.sock.makefile("rb")
        status_line = self.file.readline()
        self.status = int(status_line.split()[1])
        self.headers = {}
        while True:
            line = self.file.readline().strip()
            if not line:
                break
            name, _, value = line.decode().partition(":")
            self.headers[name.lower()] = value.strip()

    def next(self):
        """The next event, or None at the end of the stream."""
        while True:
            line = self.file.readline()
            if not line:
                return None
            if line.strip():
                return json.loads(line)

    def rest(self):
        events = []
        while True:
            event = self.next()
            if event is None:
                return events
            events.append(event)

    def close(self):
        self.file.close()
        self.sock.close()


def wait_until(condition, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return condition()


def engine_children():
    """Stockfish processes started by this test process (Linux only; None
    elsewhere)."""
    proc = Path("/proc")
    if not proc.is_dir():
        return None
    found = []
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text()
        except OSError:
            continue
        name = stat[stat.find("(") + 1:stat.rfind(")")]
        ppid = int(stat[stat.rfind(")") + 2:].split()[1])
        if ppid == os.getpid() and "stockfish" in name.lower():
            found.append(int(entry.name))
    return found


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def no_engine(monkeypatch):
    """Make the engine impossible to find (one may be installed)."""
    def find_engine(explicit=None):
        raise EngineNotFoundError("Could not find Stockfish (nonexistent in this test).")
    monkeypatch.setattr("chess_explainer.engine.find_engine", find_engine)
    monkeypatch.setattr("chess_explainer.server.find_engine", find_engine)


@pytest.fixture
def web_dir(tmp_path):
    root = tmp_path / "webapp"
    (root / "assets").mkdir(parents=True)
    (root / "samples").mkdir()
    (root / "index.html").write_bytes(INDEX)
    (root / "assets" / "index-abc123.js").write_text("console.log('app')")
    (root / "assets" / "inter-latin.woff2").write_bytes(b"wOF2")
    (root / "samples" / "index.json").write_text("[]")
    (root / "favicon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
    (root / "site.webmanifest").write_text("{}")
    (root / ".env").write_text("TOP SECRET")
    (tmp_path / "secret.txt").write_text("TOP SECRET")
    return root


@pytest.fixture
def server(no_engine, web_dir, tmp_path):
    with running(settings=NO_ENGINE, web_dir=web_dir, cache_path=tmp_path / "cache.json") as srv:
        yield srv


@pytest.fixture
def fake_engine_server(no_engine, web_dir, tmp_path):
    """A server whose status claims an engine, but no engine can start: the
    stream machinery runs and ends with an error event."""
    with running(settings=NO_ENGINE, web_dir=web_dir, cache_path=tmp_path / "cache.json") as srv:
        srv.engine_name = lambda: "Fakefish 1"
        yield srv


SCHOLAR = (GAMES / "scholar.pgn").read_text()


# ---------------------------------------------------------------------------
# Status and API errors
# ---------------------------------------------------------------------------

def test_status_without_engine(server):
    status, headers, body = request(server, "GET", "/api/status")
    assert status == 200
    assert headers["Content-Type"] == "application/json"
    data = json.loads(body)
    assert data["ok"] is False
    assert "nonexistent" in data["error"]
    assert "Access-Control-Allow-Origin" not in headers


def test_unknown_api_paths_and_methods(server):
    status, headers, body = request(server, "GET", "/api/nothing")
    assert status == 404 and "error" in json.loads(body)
    status, headers, body = request(server, "GET", "/api/analyse")
    assert status == 405 and headers["Allow"] == "POST" and "error" in json.loads(body)
    status, headers, body = request(server, "POST", "/api/status", b"{}", {"Content-Type": "application/json"})
    assert status == 405
    status, headers, body = request(server, "PUT", "/api/analyse", b"{}")
    assert status == 501 and "error" in json.loads(body)
    status, headers, body = request(server, "OPTIONS", "/api/analyse")
    assert status == 501 and "Access-Control-Allow-Origin" not in headers


@pytest.mark.parametrize("payload, fragment", [
    (b"pgn=1.e4", "not valid JSON"),
    (b"\xff\xfe{}", "not valid JSON"),
    (b"[" * 100000 + b"]" * 100000, "not valid JSON"),
    (b"[]", "JSON object"),
    ({}, "Missing 'pgn'"),
    ({"pgn": "   "}, "Missing 'pgn'"),
    ({"pgn": 42}, "Missing 'pgn'"),
    ({"pgn": SCHOLAR, "game": 0}, "'game'"),
    ({"pgn": SCHOLAR, "game": "1"}, "'game'"),
    ({"pgn": SCHOLAR, "game": True}, "'game'"),
    ({"pgn": SCHOLAR, "game": 1.5}, "'game'"),
    ({"pgn": SCHOLAR, "perspective": "red"}, "'perspective'"),
    ({"pgn": SCHOLAR, "game": 2}, "no game 2"),
    ({"pgn": SCHOLAR, "game": 10 ** 30}, "no game"),
    ({"pgn": "1. e4 e5 2. Qxf7 *"}, "illegal san"),
    ({"pgn": "hello world"}, "no moves"),
    ({"pgn": '[Event "No moves"]\n\n*'}, "no moves"),
    ({"pgn": '[Variant "Crazyhouse"]\n\n1. e4 e5 *'}, "Only standard chess"),
    # Positions Stockfish must never see: a pawn on the first rank, the side
    # not to move in check.
    ({"pgn": '[SetUp "1"]\n[FEN "4k3/8/8/8/8/8/8/P3K3 w - - 0 1"]\n\n1. Kd2 *'}, "not a legal chess position"),
    ({"pgn": '[SetUp "1"]\n[FEN "4k3/8/8/8/8/8/8/4RK2 w - - 0 1"]\n\n1. Kf2 *'}, "not a legal chess position"),
    ({"pgn": '[SetUp "1"]\n[FEN "this is not a fen"]\n\n1. e4 *'}, "fen"),
    # A pass can leave a position Stockfish must not see (here: the side not
    # to move in check), and viewers can't play it.
    ({"pgn": "1. e4 -- 2. d4 *"}, "1...-- is a null move"),
    ({"pgn": "1. e4 f6 2. Qh5+ -- 3. Qxe8 *"}, "2...-- is a null move"),
])
def test_analyse_rejects_bad_input(server, payload, fragment):
    status, headers, body = post_analyse(server, payload)
    assert status == 400, body
    assert headers["Content-Type"] == "application/json"
    assert fragment.lower() in json.loads(body)["error"].lower()


def test_analyse_needs_json_content_type(server):
    body = json.dumps({"pgn": SCHOLAR}).encode()
    for headers in ({}, {"Content-Type": "text/plain"}, {"Content-Type": "application/x-www-form-urlencoded"},
                    {"Content-Type": "multipart/form-data; boundary=x"}):
        status, _, answer = request(server, "POST", "/api/analyse", body, headers)
        assert status == 415, headers
        assert "error" in json.loads(answer)
    status, _, _ = request(server, "POST", "/api/analyse", body, {"Content-Type": "Application/JSON; charset=UTF-8"})
    assert status == 503  # accepted; no engine


def test_analyse_without_engine_is_503(server):
    status, _, body = post_analyse(server, {"pgn": SCHOLAR})
    assert status == 503
    assert "nonexistent" in json.loads(body)["error"]


@pytest.mark.parametrize("length, expected", [
    (None, 411), ("abc", 400), ("-5", 400), ("+5", 400), ("1e3", 400), ("٣", 400), ("99999999999999999999", 400),
])
def test_analyse_content_length_checks(server, length, expected):
    head = (b"POST /api/analyse HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n"
            + (b"" if length is None else f"Content-Length: {length}\r\n".encode()) + b"\r\n")
    answer = raw_request(server, head + b'{"pgn": "1. e4 *"}')
    assert answer.startswith(b"HTTP/1.0 %d" % expected), answer[:80]
    assert b'"error"' in answer


def test_analyse_rejects_conflicting_lengths_and_chunked(server):
    answer = raw_request(server, b"POST /api/analyse HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n"
                                 b"Content-Length: 4\r\nContent-Length: 40\r\n\r\n{}{}")
    assert answer.startswith(b"HTTP/1.0 400")
    answer = raw_request(server, b"POST /api/analyse HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n"
                                 b"Transfer-Encoding: chunked\r\n\r\n2\r\n{}\r\n0\r\n\r\n")
    assert answer.startswith(b"HTTP/1.0 411")


def test_analyse_short_body_and_too_large(server):
    # A body shorter than announced: the server times out at most once.
    start = time.monotonic()
    with socket.create_connection(("127.0.0.1", server.server_port), timeout=15) as sock:
        sock.sendall(b"POST /api/analyse HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n"
                     b"Content-Length: 50\r\n\r\n{}")
        sock.shutdown(socket.SHUT_WR)
        answer = sock.recv(4096)
    assert answer.startswith(b"HTTP/1.0 400") and time.monotonic() - start < 5

    body = json.dumps({"pgn": "1. e4 " * (MAX_BODY // 6)}).encode()
    assert len(body) > MAX_BODY
    status, _, answer = post_analyse(server, body)
    assert status == 413 and "too large" in json.loads(answer)["error"]

    # Claiming a huge body without sending it gets a prompt answer, at once
    # when the client waits for a go-ahead before sending it.
    start = time.monotonic()
    answer = raw_request(server, b"POST /api/analyse HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n"
                                 b"Content-Length: 999999999\r\n\r\n")
    assert answer.startswith(b"HTTP/1.0 413") and time.monotonic() - start < 6
    start = time.monotonic()
    answer = raw_request(server, b"POST /api/analyse HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n"
                                 b"Expect: 100-continue\r\nContent-Length: 999999999\r\n\r\n")
    assert answer.startswith(b"HTTP/1.0 413") and time.monotonic() - start < 1


def test_origin_check(server):
    status, _, body = post_analyse(server, {"pgn": SCHOLAR}, {"Origin": "http://evil.example"})
    assert status == 403
    status, _, body = post_analyse(server, {"pgn": SCHOLAR}, {"Origin": "null"})
    assert status == 403
    for origin in ("http://localhost:5173", f"http://127.0.0.1:{server.server_port}", "http://[::1]:8765"):
        status, _, body = post_analyse(server, {"pgn": SCHOLAR}, {"Origin": origin})
        assert status == 503, origin  # past the origin check; no engine


# ---------------------------------------------------------------------------
# Host header guard (DNS rebinding)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("host", [
    "evil.example", "evil.example:8765", "localhost.evil.example", "127.0.0.1.nip.io", "localhost:abc",
    "localhost:8765@evil.example", "evil.example:80@localhost", "[::1", "", "127.0.0.2", "0.0.0.0", "localhost.",
])
def test_host_guard_rejects(server, host):
    for path in ("/api/status", "/", "/assets/index-abc123.js"):
        status, _, body = request(server, "GET", path, headers={"Host": host})
        assert status == 403, (host, path)
        assert INDEX not in body and b'"ok"' not in body


@pytest.mark.parametrize("host", ["localhost", "localhost:8765", "LOCALHOST:1", "127.0.0.1:8765", "[::1]:8765", "[::1]"])
def test_host_guard_accepts_local_names(server, host):
    status, _, body = request(server, "GET", "/api/status", headers={"Host": host})
    assert status == 200 and json.loads(body)["ok"] is False


def test_host_guard_missing_or_duplicate(server):
    assert raw_request(server, b"GET /api/status HTTP/1.0\r\n\r\n").startswith(b"HTTP/1.0 403")
    answer = raw_request(server, b"GET /api/status HTTP/1.1\r\nHost: localhost\r\nHost: evil.example\r\n\r\n")
    assert answer.startswith(b"HTTP/1.0 400")
    answer = raw_request(server, b"GET http://evil.example/api/status HTTP/1.1\r\nHost: evil.example\r\n\r\n")
    assert answer.startswith(b"HTTP/1.0 403")
    # An absolute URL names the host itself; a localhost Host header doesn't excuse it.
    answer = raw_request(server, b"GET http://evil.example/api/status HTTP/1.1\r\nHost: localhost\r\n\r\n")
    assert answer.startswith(b"HTTP/1.0 403")
    answer = raw_request(server, b"GET http://localhost:1/api/status HTTP/1.1\r\nHost: localhost\r\n\r\n")
    assert answer.startswith(b"HTTP/1.0 200")


def test_host_guard_off_when_not_loopback(no_engine, web_dir):
    srv = make_server("0.0.0.0", 0, settings=NO_ENGINE, web_dir=web_dir)
    thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        assert not srv.loopback and srv.url.startswith("http://127.0.0.1:")
        status, _, body = request(srv, "GET", "/api/status", headers={"Host": "my-laptop.local:8765"})
        assert status == 200 and json.loads(body)["ok"] is False
        # Cross-site writes are still refused.
        status, _, _ = post_analyse(srv, {"pgn": SCHOLAR}, {"Host": "my-laptop.local:8765",
                                                            "Origin": "http://evil.example"})
        assert status == 403
        status, _, _ = post_analyse(srv, {"pgn": SCHOLAR}, {"Host": "my-laptop.local:8765",
                                                            "Origin": "http://my-laptop.local:8765"})
        assert status == 503
    finally:
        srv.shutdown()
        srv.stop()
        thread.join(5)


# ---------------------------------------------------------------------------
# Static files
# ---------------------------------------------------------------------------

def test_static_files(server):
    status, headers, body = request(server, "GET", "/")
    assert status == 200 and body == INDEX
    assert headers["Content-Type"] == "text/html; charset=utf-8"
    assert headers["Cache-Control"] == "no-cache"

    status, headers, body = request(server, "GET", "/assets/index-abc123.js")
    assert status == 200 and body == b"console.log('app')"
    assert headers["Content-Type"] == "text/javascript; charset=utf-8"
    assert "immutable" in headers["Cache-Control"]
    assert headers["X-Content-Type-Options"] == "nosniff"

    for path, mime in [("/assets/inter-latin.woff2", "font/woff2"), ("/favicon.svg", "image/svg+xml"),
                       ("/samples/index.json", "application/json"),
                       ("/site.webmanifest", "application/manifest+json")]:
        status, headers, _ = request(server, "GET", path)
        assert status == 200 and headers["Content-Type"] == mime, path

    status, headers, body = request(server, "HEAD", "/")
    assert status == 200 and body == b"" and headers["Content-Length"] == str(len(INDEX))
    status, headers, _ = request(server, "POST", "/", b"x", {"Content-Type": "application/json"})
    assert status == 405


def test_browser_mode_app_is_isolated(server, web_dir):
    """A browser-mode build (it has browser/python.json) needs cross-origin isolation; a server-mode one
    gets no such headers."""
    _, headers, _ = request(server, "GET", "/")
    assert "Cross-Origin-Embedder-Policy" not in headers
    (web_dir / "browser" / "pyodide").mkdir(parents=True)
    (web_dir / "browser" / "python.json").write_text('{"files": {}}')
    (web_dir / "browser" / "pyodide" / "python_stdlib.zip").write_bytes(b"PK")
    for path in ("/", "/browser/python.json", "/api/status"):
        _, headers, _ = request(server, "GET", path)
        assert headers["Cross-Origin-Opener-Policy"] == "same-origin", path
        assert headers["Cross-Origin-Embedder-Policy"] == "require-corp", path
    status, headers, _ = request(server, "GET", "/browser/pyodide/python_stdlib.zip")
    assert status == 200 and headers["Content-Type"] == "application/zip"


def test_unchanged_files_are_not_sent_again(server, web_dir):
    """The browser keeps what it downloaded and checks it on each visit: an unchanged file is a 304."""
    status, headers, body = request(server, "GET", "/favicon.svg")
    assert status == 200 and headers["Cache-Control"] == "no-cache" and headers["ETag"]
    etag = headers["ETag"]
    status, headers, body = request(server, "GET", "/favicon.svg", headers={"If-None-Match": etag})
    assert status == 304 and body == b"" and headers["ETag"] == etag
    time.sleep(0.01)
    (web_dir / "favicon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'><g/></svg>")
    status, headers, body = request(server, "GET", "/favicon.svg", headers={"If-None-Match": etag})
    assert status == 200 and b"<g/>" in body and headers["ETag"] != etag


def test_spa_fallback(server):
    for path in ("/game/123", "/analyse", "/index", "/?sample=opera", "/assets"):
        status, headers, body = request(server, "GET", path)
        assert status == 200 and body == INDEX, path
        assert headers["Cache-Control"] == "no-cache"
    # Missing files with an extension are real 404s, not the app.
    for path in ("/samples/missing.json", "/assets/missing.js", "/favicon.ico"):
        status, _, body = request(server, "GET", path)
        assert status == 404 and body != INDEX, path


@pytest.mark.parametrize("path", [
    "/../secret.txt",
    "/../pyproject.toml",
    "/%2e%2e/secret.txt",
    "/%2E%2E%2Fsecret.txt",
    "/assets/..%2f..%2fsecret.txt",
    "/assets/%2e%2e/%2e%2e/secret.txt",
    "/..%5csecret.txt",
    "/%5c..%5csecret.txt",
    "/..\\secret.txt",
    "/%252e%252e/secret.txt",
    "/.env",
    "/%2eenv",
    "/assets/../.env",
    "//etc/passwd",
    "/%2fetc%2fpasswd",
    "/C:%5cWindows%5cwin.ini",
    "/%00",
    "/index.html%00.js",
    "/" + "a" * 5000 + ".js",
    "/" + "a" * 5000,
])
def test_path_traversal_is_refused(server, web_dir, path):
    for target in (path, f"http://127.0.0.1:{server.server_port}{path}"):
        answer = raw_request(server, f"GET {target} HTTP/1.1\r\nHost: localhost\r\n\r\n".encode())
        status = int(answer.split(b" ", 2)[1])
        body = answer.split(b"\r\n\r\n", 1)[1]
        assert b"TOP SECRET" not in answer and b"root:" not in answer and b"[project]" not in answer
        assert status in (400, 404) or (status == 200 and body == INDEX), (target, answer[:200])
    for secret in (web_dir.parent / "secret.txt", Path("/etc/passwd")):
        status, _, body = request(server, "GET", "/" + str(secret).lstrip("/"))
        assert b"TOP SECRET" not in body and b"root:" not in body


@pytest.mark.skipif(not hasattr(os, "symlink") or os.name == "nt", reason="needs symlinks")
def test_symlink_out_of_the_web_dir_is_refused(server, web_dir):
    (web_dir / "link.txt").symlink_to(web_dir.parent / "secret.txt")
    status, _, body = request(server, "GET", "/link.txt")
    assert status == 404 and b"TOP SECRET" not in body


def test_not_built_page(no_engine, tmp_path):
    with running(settings=NO_ENGINE, web_dir=tmp_path / "missing") as srv:
        for path in ("/", "/some/route"):
            status, headers, body = request(srv, "GET", path)
            assert status == 200 and headers["Content-Type"].startswith("text/html")
            assert b"npm run build" in body and b"cd web" in body
        status, _, _ = request(srv, "GET", "/assets/index.js")
        assert status == 404
        status, _, body = request(srv, "GET", "/api/status")
        assert status == 200 and json.loads(body)["ok"] is False
        # Building the app while the server runs is picked up.
        (tmp_path / "missing").mkdir()
        (tmp_path / "missing" / "index.html").write_bytes(INDEX)
        assert request(srv, "GET", "/")[2] == INDEX


def test_malformed_requests(server):
    assert b"Bad request syntax" in raw_request(server, b"GARBAGE\r\n\r\n")  # HTTP/0.9: no status line
    assert b"Invalid HTTP version" in raw_request(server, b"GET / HTTP/9.9\r\nHost: localhost\r\n\r\n")
    assert raw_request(server, b"GET * HTTP/1.1\r\nHost: localhost\r\n\r\n").startswith(b"HTTP/1.0 400")
    assert raw_request(server, b"BREW /api/status HTTP/1.1\r\nHost: localhost\r\n\r\n").startswith(b"HTTP/1.0 501")
    # The server is still fine afterwards.
    assert request(server, "GET", "/api/status")[0] == 200


# ---------------------------------------------------------------------------
# Streaming without an engine: queueing, errors, disconnects
# ---------------------------------------------------------------------------

def test_stream_reports_engine_failure(fake_engine_server):
    stream = Stream(fake_engine_server, {"pgn": SCHOLAR, "perspective": "white"})
    try:
        assert stream.status == 200
        assert stream.headers["content-type"].startswith("application/x-ndjson")
        assert stream.headers["cache-control"] == "no-cache"
        assert stream.headers["x-accel-buffering"] == "no"
        events = stream.rest()
    finally:
        stream.close()
    assert [e["type"] for e in events] == ["start", "error"]
    start = events[0]
    assert start["engine"] == "Fakefish 1" and start["total"] == 7
    assert start["headers"]["White"] == "Teacher"
    assert [m["ref"] for m in start["moves"]] == ["1.e4", "1...e5", "2.Bc4", "2...Nc6", "3.Qh5", "3...Nf6", "4.Qxf7#"]
    first, last = start["moves"][0], start["moves"][-1]
    assert first == {"ply": 1, "move_number": 1, "color": "white", "san": "e4", "uci": "e2e4", "ref": "1.e4",
                     "fen_before": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
                     "fen_after": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"}
    assert last["color"] == "white" and last["uci"] == "h5f7"
    assert "nonexistent" in events[1]["message"]
    assert wait_until(lambda: fake_engine_server.active_analyses == 0)


def test_second_game_and_unicode_headers(fake_engine_server):
    pgn = SCHOLAR + '\n\n[Event "Café 😀"]\n[White "Bad \ud800 surrogate"]\n\n1. d4 d5 *\n'
    stream = Stream(fake_engine_server, {"pgn": pgn, "game": 2, "perspective": None})
    try:
        start = stream.next()
        assert start["type"] == "start" and start["total"] == 2
        assert start["headers"]["Event"] == "Café 😀"
        assert [m["ref"] for m in start["moves"]] == ["1.d4", "1...d5"]
    finally:
        stream.close()


def test_queued_while_another_analysis_runs(fake_engine_server):
    fake_engine_server.analysis_lock.acquire()
    stream = Stream(fake_engine_server, {"pgn": SCHOLAR})
    try:
        assert stream.next()["type"] == "start"
        assert stream.next() == {"type": "queued"}
        fake_engine_server.analysis_lock.release()
        assert [e["type"] for e in stream.rest()] == ["error"]  # it ran (and found no engine)
    finally:
        stream.close()


def test_no_queued_notice_when_the_previous_analysis_stops_at_once(fake_engine_server):
    # A viewer that cancels an analysis and starts another shouldn't flash
    # "queued" while the first one shuts its engines down.
    fake_engine_server.analysis_lock.acquire()
    threading.Timer(0.3, fake_engine_server.analysis_lock.release).start()
    stream = Stream(fake_engine_server, {"pgn": SCHOLAR})
    try:
        assert [e["type"] for e in stream.rest()] == ["start", "error"]
    finally:
        stream.close()


def test_disconnect_while_queued_frees_the_request(fake_engine_server):
    fake_engine_server.analysis_lock.acquire()
    try:
        stream = Stream(fake_engine_server, {"pgn": SCHOLAR})
        assert stream.next()["type"] == "start" and stream.next()["type"] == "queued"
        assert fake_engine_server.active_analyses == 1
        stream.close()
        assert wait_until(lambda: fake_engine_server.active_analyses == 0, timeout=5)
    finally:
        fake_engine_server.analysis_lock.release()


def test_half_closed_client_still_gets_the_stream(fake_engine_server):
    fake_engine_server.analysis_lock.acquire()
    stream = Stream(fake_engine_server, {"pgn": SCHOLAR})
    try:
        assert stream.next()["type"] == "start" and stream.next()["type"] == "queued"
        stream.sock.shutdown(socket.SHUT_WR)  # done sending, still reading
        time.sleep(0.6)
        assert fake_engine_server.active_analyses == 1
        fake_engine_server.analysis_lock.release()
        assert [e["type"] for e in stream.rest()] == ["error"]
    finally:
        stream.close()


def test_stop_ends_waiting_analyses(no_engine, web_dir, tmp_path):
    srv = make_server("127.0.0.1", 0, settings=NO_ENGINE, web_dir=web_dir)
    srv.engine_name = lambda: "Fakefish 1"
    thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    srv.analysis_lock.acquire()
    stream = Stream(srv, {"pgn": SCHOLAR})
    try:
        assert stream.next()["type"] == "start" and stream.next()["type"] == "queued"
        srv.shutdown()
        srv.stop(timeout=5)
        assert stream.rest() == [{"type": "error", "message": "The server is shutting down."}]
        assert srv.active_analyses == 0
    finally:
        stream.close()
        srv.analysis_lock.release()
        thread.join(5)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def test_serve_options():
    args = build_serve_parser().parse_args(["--port", "0", "--depth", "12", "--workers", "2", "--threads", "1",
                                            "--no-cache", "--web-dir", "/tmp/x", "--open", "--verbose"])
    assert args.port == 0 and args.open and args.verbose and args.web_dir == "/tmp/x" and args.no_cache
    settings = engine_settings(args)
    assert settings.depth == 12 and settings.workers == 2 and settings.worker_count == 2
    assert build_serve_parser().parse_args([]).host == "127.0.0.1"
    with pytest.raises(SystemExit):
        build_serve_parser().parse_args(["--port", "70000"])


def _start_serve(*extra, env=None):
    """Run `chess-explainer serve` in its own process group; return the
    process and the URL it printed."""
    proc = subprocess.Popen(
        [sys.executable, "-m", "chess_explainer", "serve", "--port", "0", *extra],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True,
        env={**os.environ, **(env or {})},
    )
    line = proc.stdout.readline()
    match = re.search(r"running at (http://\S+) \(.*\) — press Ctrl-C to stop", line)
    assert match, line + proc.stderr.read()
    return proc, match.group(1)


@pytest.mark.skipif(os.name == "nt", reason="POSIX signals")
def test_serve_command_stops_on_ctrl_c(tmp_path):
    proc, url = _start_serve("--web-dir", str(tmp_path / "web"), "--no-cache")
    try:
        port = int(url.rsplit(":", 1)[1])
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("GET", "/")
        assert b"npm run build" in conn.getresponse().read()
        conn.close()
        os.killpg(proc.pid, signal.SIGINT)  # what Ctrl-C in a terminal does
        out, err = proc.communicate(timeout=15)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert proc.returncode == 0, err
    assert "Stopped." in out and "Traceback" not in err


# ---------------------------------------------------------------------------
# With Stockfish
# ---------------------------------------------------------------------------

@pytest.fixture
def engine_server(web_dir, tmp_path):
    settings = EngineSettings(path=ENGINE_PATH, depth=10)
    with running(settings=settings, web_dir=web_dir, cache_path=tmp_path / "cache.json") as srv:
        yield srv


@pytest.mark.engine
@needs_engine
def test_status_with_engine(engine_server):
    status, _, body = request(engine_server, "GET", "/api/status")
    data = json.loads(body)
    assert status == 200 and data["ok"] is True
    assert data["engine"].lower().startswith("stockfish")
    assert data["settings"] == "depth 10 (max 10s per position)"
    assert isinstance(data["workers"], int) and data["workers"] >= 1
    assert data["version"]


@pytest.mark.engine
@needs_engine
def test_explore_explains_one_move_beside_a_game(engine_server):
    # A game analysis holds the lock: a tried move doesn't wait for it.
    assert engine_server.analysis_lock.acquire(timeout=5)
    try:
        stream = Stream(engine_server, {"pgn": ONE_MOVE, "explore": True})
        try:
            assert stream.status == 200
            events = stream.rest()
        finally:
            stream.close()
    finally:
        engine_server.analysis_lock.release()
    assert [e["type"] for e in events] == ["start", "move", "report"]
    move = events[1]["move"]
    assert move["ref"] == "21.Re7" and move["classification"] and move["short"] and move["line_uci"]


@pytest.mark.engine
@needs_engine
def test_analyse_streams_scholars_mate(engine_server, tmp_path):
    stream = Stream(engine_server, {"pgn": SCHOLAR, "game": 1, "perspective": "black"})
    try:
        assert stream.status == 200
        events = stream.rest()
    finally:
        stream.close()
    types = [e["type"] for e in events]
    assert types == ["start"] + ["move"] * 7 + ["report"], types
    start, moves, report = events[0], [e["move"] for e in events[1:-1]], events[-1]["report"]
    assert start["total"] == 7 and start["engine"] == report["engine"]
    assert [m["ply"] for m in moves] == list(range(1, 8))
    assert [m["ref"] for m in moves] == [m["ref"] for m in start["moves"]]
    for skeleton, move in zip(start["moves"], moves):
        for key in skeleton:
            assert move[key] == skeleton[key], key
        assert move["classification"] and move["short"]
        assert move["fen_before"] and move["fen_after"]
    assert moves[-1]["san"] == "Qxf7#"
    assert len(report["moves"]) == 7 and report["moves"][-1]["ref"] == "4.Qxf7#"
    assert "checkmate" in report["ending"]
    assert "you" in report["summary"].lower() or "your" in moves[-1]["long"].lower()  # perspective: black
    assert (tmp_path / "cache.json").is_file()  # saved
    assert wait_until(lambda: engine_server.active_analyses == 0)
    assert engine_server.analysis_lock.acquire(timeout=5)
    engine_server.analysis_lock.release()


@pytest.mark.engine
@needs_engine
def test_disconnect_stops_the_analysis(web_dir, tmp_path):
    settings = EngineSettings(path=ENGINE_PATH, depth=16, max_time=None)
    cache = tmp_path / "cache.json"
    with running(settings=settings, web_dir=web_dir, cache_path=cache) as srv:
        stream = Stream(srv, {"pgn": (GAMES / "immortal.pgn").read_text()})
        assert stream.next()["type"] == "start"
        assert stream.next()["type"] == "move"
        before = engine_children()
        assert before is None or len(before) >= 1
        stream.close()
        # The engines are shut down within a second or two, not at the end
        # of the game (which takes far longer at this depth).
        assert wait_until(lambda: srv.active_analyses == 0, timeout=5)
        assert srv.analysis_lock.acquire(timeout=5)
        srv.analysis_lock.release()
        if before is not None:
            assert wait_until(lambda: engine_children() == [], timeout=5), engine_children()
        assert cache.is_file() and json.loads(cache.read_text())  # what was analysed is kept


@pytest.mark.engine
@needs_engine
def test_second_analysis_waits_its_turn(web_dir, tmp_path):
    settings = EngineSettings(path=ENGINE_PATH, depth=14)  # the first runs well over a second
    with running(settings=settings, web_dir=web_dir, cache_path=tmp_path / "cache.json") as srv:
        first = Stream(srv, {"pgn": (GAMES / "immortal.pgn").read_text()})
        second = None
        try:
            assert first.next()["type"] == "start"
            assert first.next()["type"] == "move"  # so it surely holds the lock
            second = Stream(srv, {"pgn": SCHOLAR})
            assert second.next()["type"] == "start"
            assert second.next() == {"type": "queued"}
            assert first.next()["type"] == "move"  # the first goes on meanwhile
            first.close()  # the viewer gives up on it: the second runs
            assert [e["type"] for e in second.rest()] == ["move"] * 7 + ["report"]
        finally:
            first.close()
            if second:
                second.close()


@pytest.mark.engine
@needs_engine
@pytest.mark.skipif(os.name == "nt", reason="POSIX signals")
def test_ctrl_c_during_an_analysis(tmp_path):
    cache = tmp_path / "cache.json"
    proc, url = _start_serve("--engine", ENGINE_PATH, "--depth", "16", "--max-time", "0",
                             "--cache", str(cache), "--web-dir", str(tmp_path / "web"))
    try:
        port = int(url.rsplit(":", 1)[1])
        sock = socket.create_connection(("127.0.0.1", port), timeout=60)
        body = json.dumps({"pgn": (GAMES / "immortal.pgn").read_text()}).encode()
        sock.sendall(b"POST /api/analyse HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n"
                     b"Content-Length: %d\r\n\r\n" % len(body) + body)
        reader = sock.makefile("rb")
        while b'"type":"move"' not in reader.readline():
            pass
        os.killpg(proc.pid, signal.SIGINT)
        out, err = proc.communicate(timeout=20)
        rest = reader.read()
        sock.close()
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
    assert proc.returncode == 0, err
    assert "Stopped." in out and "Traceback" not in err
    assert cache.is_file() and json.loads(cache.read_text())
    assert b'"type":"report"' not in rest


# ---------------------------------------------------------------------------
# Hosting for other people: password, limits, hosted flag
# ---------------------------------------------------------------------------

def _basic(password, user="anyone"):
    import base64
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()}


@pytest.fixture
def protected(no_engine, web_dir, tmp_path):
    with running(settings=NO_ENGINE, web_dir=web_dir, cache_path=tmp_path / "cache.json",
                 password="s3cret-pw") as srv:
        srv.engine_name = lambda: "Fakefish 1"
        yield srv


def test_password_is_needed_for_everything_but_healthz(protected):
    for path in ("/", "/api/status", "/assets/index-abc123.js"):
        status, headers, _ = request(protected, "GET", path)
        assert status == 401, path
        assert headers["WWW-Authenticate"].startswith("Basic realm=")
    status, _, _ = post_analyse(protected, {"pgn": SCHOLAR})
    assert status == 401
    status, _, body = request(protected, "GET", "/healthz")
    assert status == 200 and json.loads(body) == {"ok": True}


def test_right_password_gets_in_with_any_user_name(protected):
    for user in ("anyone", "", "chess"):
        status, _, body = request(protected, "GET", "/api/status", headers=_basic("s3cret-pw", user))
        assert status == 200 and json.loads(body)["ok"] is True
    status, _, body = request(protected, "GET", "/", headers=_basic("s3cret-pw"))
    assert status == 200 and body == INDEX


@pytest.mark.parametrize("header", [
    _basic("wrong"), _basic("s3cret-pw ") , _basic(""), {"Authorization": "Basic !!!not-base64"},
    {"Authorization": "Bearer s3cret-pw"}, {"Authorization": "Basic"},
])
def test_wrong_password_is_refused(protected, header):
    status, _, _ = request(protected, "GET", "/api/status", headers=header)
    assert status == 401


def test_repeated_wrong_passwords_are_throttled(protected):
    for _ in range(10):
        assert request(protected, "GET", "/api/status", headers=_basic("nope"))[0] == 401
    status, headers, _ = request(protected, "GET", "/api/status", headers=_basic("s3cret-pw"))
    assert status == 429 and headers["Retry-After"] == "600"


def test_no_password_means_no_prompt(server):
    assert request(server, "GET", "/api/status")[0] == 200


def test_hosted_status_and_max_plies(no_engine, web_dir, tmp_path):
    with running(settings=NO_ENGINE, web_dir=web_dir, public=True, max_plies=6, rate_limit=0) as srv:
        srv.engine_name = lambda: "Fakefish 1"
        data = json.loads(request(srv, "GET", "/api/status")[2])
        assert data["hosted"] is True and data["max_plies"] == 6
        status, _, body = post_analyse(srv, {"pgn": SCHOLAR})  # 7 half-moves
        assert status == 400
        assert "up to 3 moves" in json.loads(body)["error"] and "has 4" in json.loads(body)["error"]


def test_local_server_is_not_hosted(server):
    server.engine_name = lambda: "Fakefish 1"
    data = json.loads(request(server, "GET", "/api/status")[2])
    assert "hosted" not in data and "max_plies" not in data


def test_public_defaults(no_engine, web_dir):
    with running(settings=NO_ENGINE, web_dir=web_dir, public=True) as srv:
        assert (srv.max_plies, srv.rate_limit) == (240, 15)
    with running(settings=NO_ENGINE, web_dir=web_dir) as srv:
        assert (srv.max_plies, srv.rate_limit) == (0, 0)


def test_rate_limit_per_visitor(no_engine, web_dir, tmp_path):
    with running(settings=NO_ENGINE, web_dir=web_dir, rate_limit=2, trust_proxy=True,
                 cache_path=tmp_path / "cache.json") as srv:
        srv.engine_name = lambda: "Fakefish 1"
        a, b = {"X-Forwarded-For": "1.2.3.4"}, {"X-Forwarded-For": "spoofed, 5.6.7.8"}
        for _ in range(2):
            stream = Stream(srv, {"pgn": SCHOLAR}, a)
            try:
                assert stream.status == 200
                stream.rest()
            finally:
                stream.close()
        status, headers, body = post_analyse(srv, {"pgn": SCHOLAR}, a)
        assert status == 429 and int(headers["Retry-After"]) > 3000
        assert "limit of analyses per hour" in json.loads(body)["error"]
        # Another visitor is not affected, and only the last forwarded address counts.
        stream = Stream(srv, {"pgn": SCHOLAR}, b)
        try:
            assert stream.status == 200
            stream.rest()
        finally:
            stream.close()


ONE_MOVE = '[SetUp "1"]\n[FEN "r2q1k1r/pp3p2/2pP2p1/7p/2p2Q2/2P5/P4PPP/3RR1K1 w - - 0 21"]\n\n21. Re7 *'


def test_explore_wants_one_move(no_engine, web_dir):
    with running(settings=NO_ENGINE, web_dir=web_dir) as srv:
        srv.engine_name = lambda: "Fakefish 1"
        status, _, body = post_analyse(srv, {"pgn": SCHOLAR, "explore": True})
        assert status == 400 and "one move" in json.loads(body)["error"]
        status, _, body = post_analyse(srv, {"pgn": ONE_MOVE, "explore": "yes"})
        assert status == 400 and "'explore'" in json.loads(body)["error"]


def test_explore_has_its_own_rate_limit(no_engine, web_dir):
    with running(settings=NO_ENGINE, web_dir=web_dir, public=True) as srv:
        assert (srv.rate_limit, srv.explore_rate_limit) == (15, 300)
    with running(settings=NO_ENGINE, web_dir=web_dir, rate_limit=1, explore_rate_limit=2) as srv:
        assert srv.rate_limited("1.2.3.4") == 0.0
        assert srv.rate_limited("1.2.3.4") > 0  # games: used up
        assert srv.rate_limited("1.2.3.4", explore=True) == 0.0  # tried moves: counted apart
        assert srv.rate_limited("1.2.3.4", explore=True) == 0.0
        assert srv.rate_limited("1.2.3.4", explore=True) > 0


def test_invalid_requests_do_not_use_up_the_rate_limit(no_engine, web_dir):
    with running(settings=NO_ENGINE, web_dir=web_dir, rate_limit=1) as srv:
        srv.engine_name = lambda: "Fakefish 1"
        for _ in range(3):
            assert post_analyse(srv, {"pgn": "not a game"})[0] == 400
        assert srv.rate_limited("127.0.0.1") == 0.0


def test_serve_parser_hosting_options():
    args = build_serve_parser().parse_args(["--public", "--max-plies", "100", "--rate-limit", "5", "--trust-proxy"])
    assert (args.public, args.max_plies, args.rate_limit, args.trust_proxy) == (True, 100, 5, True)
    args = build_serve_parser().parse_args([])
    assert (args.public, args.max_plies, args.rate_limit, args.trust_proxy) == (False, None, None, False)
