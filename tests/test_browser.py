"""The browser engine (chess_explainer.browser): the explainer as the page runs
it under Pyodide, with searches answered through hooks instead of engine
processes.

Here the hooks answer with a local Stockfish driven over raw UCI, parsing its
``info`` lines the way the page does (web/src/lib/local/enginePool.ts), so these tests
check the job and answer formats as well as the plumbing.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import chess
import pytest

from chess_explainer import Engine, EngineNotFoundError, EngineSettings, explain_game, read_game
from chess_explainer import browser
from chess_explainer.engine import find_engine

try:
    ENGINE_PATH = find_engine()
except EngineNotFoundError:
    ENGINE_PATH = None

needs_engine = pytest.mark.skipif(ENGINE_PATH is None, reason="Stockfish is not installed")

GAMES = Path(__file__).parent / "games"
DEPTH = 10

# The same pattern as parseInfo() in web/src/lib/local/enginePool.ts.
INFO = re.compile(r"^info .*?\bdepth (\d+)\b.*?\bmultipv (\d+)\b.*?\bscore (cp|mate) (-?\d+)\b.*?\bpv (.+)$")


class UciHooks:
    """Answers jobs with one Stockfish process, as one of the page's workers would."""

    def __init__(self):
        self.proc = subprocess.Popen([ENGINE_PATH], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        self._send("uci")
        self._until(lambda line: line == "uciok")
        self._send("setoption name Hash value 256")  # what Engine gives its one process
        self.events: list[dict] = []
        self.searches: list[dict] = []
        self.prefetched: list[dict] = []

    def _send(self, command: str) -> None:
        self.proc.stdin.write(command + "\n")

    def _until(self, done) -> list[str]:
        lines = []
        while True:
            line = self.proc.stdout.readline().strip()
            lines.append(line)
            if done(line):
                return lines

    def search(self, job: str) -> str:
        data = json.loads(job)
        self.searches.append(data)
        self._send(f"setoption name MultiPV value {data['multipv']}")
        moves = " moves " + " ".join(data["moves"]) if data["moves"] else ""
        self._send(f"position fen {data['fen']}{moves}")
        self._send(data["go"])
        found = {}
        for line in self._until(lambda line: line.startswith("bestmove")):
            m = INFO.search(line) if line.startswith("info") else None  # bound scores too, like python-chess
            if m:
                depth, multipv, kind, value, pv = m.groups()
                found[int(multipv)] = {"pv": pv.split(), kind: int(value), "depth": int(depth)}
        return json.dumps([found[k] for k in sorted(found)])

    def prefetch(self, job: str) -> None:
        self.prefetched.append(json.loads(job))

    def emit(self, event: str) -> None:
        self.events.append(json.loads(event))

    def close(self) -> None:
        self._send("quit")
        self.proc.wait(timeout=10)


@pytest.fixture
def hooks():
    h = UciHooks()
    yield h
    h.close()


def request(pgn: str, **extra) -> str:
    return json.dumps({"pgn": pgn, "game": 1, "perspective": None, **extra})


def test_search_job_sends_history_and_limits():
    board = chess.Board()
    for san in ("e4", "e5", "Nf3"):
        board.push_san(san)
    limit = EngineSettings(depth=16).limit()
    job = browser.search_job("k", board, 3, limit, [chess.Move.from_uci("b8c6")], urgent=True)
    assert job["fen"] == chess.STARTING_FEN
    assert job["moves"] == ["e2e4", "e7e5", "g1f3"]
    assert job["go"] == "go depth 16 movetime 10000 searchmoves b8c6"
    assert job["multipv"] == 3 and job["urgent"] is True
    assert "fresh" not in job
    assert browser.search_job("k", board, 1, limit, None, urgent=True, fresh=True)["fresh"] is True


def test_parse_lines_turns_scores_to_white():
    board = chess.Board("4k3/8/8/8/8/8/8/R3K3 b - - 0 1")  # Black to move
    lines = browser.parse_lines(board, [{"pv": ["e8d7"], "cp": -500, "depth": 12},
                                        {"pv": ["e8f7"], "mate": -3, "depth": 12},
                                        {"pv": [], "cp": 0, "depth": 1}])
    assert [line.score for line in lines] == [chess.engine.Cp(500), chess.engine.Mate(3)]
    assert lines[0].pv == (chess.Move.from_uci("e8d7"),)


def test_bad_request_is_refused_without_events():
    class Silent:
        def search(self, job):
            raise AssertionError("no search expected")

        def prefetch(self, job):
            raise AssertionError("no search expected")

        def emit(self, event):
            raise AssertionError("no event expected")

    assert browser.analyse(request("not a game"), Silent(), workers=1) == "This game has no moves to explain."
    assert "PGN" in browser.analyse(json.dumps({"pgn": ""}), Silent(), workers=1)


def test_status_names_the_browser_engine():
    status = browser.status(workers=4)
    assert status["ok"] and "browser" in status["engine"] and status["settings"].startswith("depth 16")


@needs_engine
def test_streams_the_same_events_as_the_server(hooks):
    pgn = (GAMES / "scholar.pgn").read_text()
    assert browser.analyse(request(pgn), hooks, workers=1, depth=DEPTH) is None
    kinds = [event["type"] for event in hooks.events]
    total = hooks.events[0]["total"]
    assert kinds == ["start"] + ["move"] * total + ["report"]
    report = hooks.events[-1]["report"]
    assert report["engine"] == browser.ENGINE_NAME
    assert len(report["moves"]) == total
    # 4.Qxf7# is mate, and the explainer says so from the browser engine's lines.
    assert "mate" in json.dumps(hooks.events[-2]["move"]).lower()


@needs_engine
def test_matches_the_engine_exactly(hooks):
    """Same game, depth and hash, one engine each: the browser path asks the
    same searches as the process path and reads the same lines from them."""
    game = read_game((GAMES / "opera.pgn").read_text())
    settings = EngineSettings(depth=DEPTH, workers=1, max_time=None)
    native = explain_game(game, settings=settings).to_dict()
    ours = explain_game(game, engine=browser.BrowserEngine(hooks, settings)).to_dict()
    assert ours.pop("engine") == browser.ENGINE_NAME
    native.pop("engine")
    assert ours == native


@needs_engine
def test_prefetches_with_several_workers(hooks):
    pgn = (GAMES / "scholar.pgn").read_text()
    browser.analyse(request(pgn), hooks, workers=4, depth=DEPTH)
    assert hooks.prefetched and not any(job["urgent"] for job in hooks.prefetched)
    assert all(job["urgent"] for job in hooks.searches)


@needs_engine
def test_explore_one_move(hooks):
    pgn = '[SetUp "1"]\n[FEN "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5Q2/PPPP1PPP/RNB1K1NR w KQkq - 2 4"]\n\n4. Qxf7# *'
    assert browser.analyse(request(pgn, explore=True), hooks, workers=2, depth=DEPTH) is None
    assert [event["type"] for event in hooks.events] == ["start", "move", "report"]


def test_engine_has_no_processes():
    engine = browser.BrowserEngine(None, EngineSettings(workers=3))
    assert engine.workers == 3
    engine.close()  # nothing to stop
    with pytest.raises(chess.engine.EngineTerminatedError):
        engine.analyse(chess.Board())
    assert isinstance(engine, Engine)


def test_counts_searches_the_time_cap_cut_short():
    class Shallow:
        def search(self, job):
            return json.dumps([{"pv": ["e2e4"], "cp": 30, "depth": 9}])

    engine = browser.BrowserEngine(Shallow(), EngineSettings(depth=16, workers=1))
    engine.analyse(chess.Board())
    assert engine.capped_searches == 1


def test_engine_failure_in_the_page_stops_the_analysis():
    class Broken:
        def search(self, job):
            return json.dumps({"error": "The chess engine stopped unexpectedly."})

    engine = browser.BrowserEngine(Broken(), EngineSettings(workers=1))
    with pytest.raises(chess.engine.EngineTerminatedError, match="stopped unexpectedly"):
        engine.analyse(chess.Board())


class FakeMaia:
    """The page's Maia-3 worker: every legal move equally likely, at every rating."""

    def __init__(self, loads: bool = True):
        self.loads, self.jobs = loads, []

    def maia(self, job: str) -> str:
        data = json.loads(job)
        self.jobs.append(data)
        if data.get("load"):
            return json.dumps({"ready": True} if self.loads else {"error": "Could not load Maia-3 (404)."})
        n = len(data["moves"])
        return json.dumps({"moves": data["moves"], "p": [[1 / n] * n for _ in data["self"]]})


def test_status_offers_levels_with_maia():
    status = browser.status(workers=4, maia=True)
    assert status["human_model"] == "maia3" and status["human_levels"][0] == 600 and status["human_levels"][-1] == 2600
    assert "human_levels" not in browser.status(workers=4)


def test_maia_query_sends_history_and_legal_moves():
    fake = FakeMaia()
    human = browser.browser_human(fake)
    assert human is not None
    board = chess.Board()
    for san in ("e4", "e5", "Nf3"):
        board.push_san(san)
    grid = human.predict_grid(board, 1500)
    job = fake.jobs[-1]
    assert job["fens"][0] == chess.Board().fen() and len(job["fens"]) == 4
    assert job["fens"][-1] == board.fen() and job["oppo"] == 1500 and job["self"] == list(range(600, 2601, 100))
    assert sorted(job["moves"]) == sorted(m.uci() for m in board.legal_moves)
    assert set(grid) == set(range(600, 2601, 100)) and abs(sum(p for _, p in grid[1500]) - 1) < 1e-6


def test_no_human_model_when_maia_does_not_load():
    assert browser.browser_human(FakeMaia(loads=False)) is None


@needs_engine
def test_analysis_with_maia_judges_each_side_at_its_level(hooks):
    fake = FakeMaia()
    hooks.maia = fake.maia
    pgn = (GAMES / "scholar.pgn").read_text()
    ratings = {"white": {"rating": 1200, "pool": "lichess_rapid"}, "black": {"rating": 1800, "pool": "lichess_rapid"}}
    assert browser.analyse(request(pgn, ratings=ratings), hooks, workers=1, depth=DEPTH, maia=True) is None
    report = hooks.events[-1]["report"]
    assert report["human_model"] == "maia3"
    assert report["ratings"]["white"]["rating"] == 1200 and report["ratings"]["black"]["rating"] == 1800
    assert len(fake.jobs) > 1


@needs_engine
def test_analysis_goes_on_without_maia_when_it_does_not_load(hooks):
    hooks.maia = FakeMaia(loads=False).maia
    pgn = (GAMES / "scholar.pgn").read_text()
    assert browser.analyse(request(pgn), hooks, workers=1, depth=DEPTH, maia=True) is None
    assert hooks.events[-1]["type"] == "report" and not hooks.events[-1]["report"].get("human_model")
