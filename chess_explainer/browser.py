"""Running the explainer in a web browser (Pyodide), with no server.

The page runs this module in a Web Worker under Pyodide and runs Stockfish
itself, as WebAssembly, in workers of its own.  Python can't wait for a
JavaScript promise, so the page hands it plain callables (``hooks``):

``hooks.search(job) -> str``
    Run one search and return its lines.  It blocks until they are ready
    (the page waits on a SharedArrayBuffer, which is why it must be
    cross-origin isolated).  ``job`` and the answer are JSON::

        job:    {"key": "...", "fen": "<root FEN>", "moves": ["e2e4", ...],
                 "multipv": 3, "go": "go depth 16 movetime 10000",
                 "urgent": true}
                ("fresh": true as well: send ucinewgame first, so the search
                starts from an empty hash table)
        answer: [{"pv": ["e7e5", ...], "cp": 31, "depth": 16}, ...]
                (best first; "mate": n instead of "cp"; scores from the
                side to move's point of view, as UCI gives them), or
                {"error": "..."} when the page's engines failed

``hooks.prefetch(job)``
    Queue a search the analysis will ask for soon (``"urgent": false``);
    returns at once.

``hooks.emit(event)``
    One event of the analysis, as a JSON string: the same events, in the
    same order, as ``POST /api/analyse`` streams (see :mod:`.server`).

``hooks.maia(job) -> str``
    Only when the page runs Maia-3 (``maia=True``): blocks, like
    ``search``.  ``{"load": true}`` waits until the network is loaded and
    answers ``{"ready": true}``; otherwise ``job`` is what
    maia3_bridge.py reads, plus the legal moves::

        job:    {"fens": ["<oldest>", ..., "<current>"], "moves": ["e2e4", ...],
                 "self": [600, 700, ...], "oppo": 1500}
        answer: {"moves": ["e2e4", ...], "p": [[...], ...]}

    or ``{"error": "..."}``.  The page's Maia-3 code is AGPL-3, like the
    bridge, and runs in a worker of its own.

Nothing here imports Pyodide's ``js`` module, so it runs (and is tested)
under CPython too.
"""

from __future__ import annotations

import dataclasses
import json
import threading
from typing import Optional, Protocol

import chess
import chess.engine

from . import explain_game, read_game
from .engine import AnalysisCache, Engine, EngineLine, EngineSettings
from .human import MAIA3_GRID, Maia3Set

ENGINE_NAME = "Stockfish 19 Lite (in your browser)"
# Depth 16 halves the time of depth 18 (a 90-move game: 47 s against 95 s,
# measured with four engines) and changed 5% of the error calls.
DEFAULT_DEPTH = 16


class Hooks(Protocol):
    def search(self, job: str) -> str: ...
    def prefetch(self, job: str) -> None: ...
    def emit(self, event: str) -> None: ...
    def maia(self, job: str) -> str: ...


class BrowserEngine(Engine):
    """An :class:`Engine` whose searches the page runs.

    It keeps the base class's interface (``analyse``, ``prefetch``,
    ``threat``) and its cache keys, but owns no processes or threads: a
    search that is waited for goes to ``hooks.search``, one that is only
    wanted soon to ``hooks.prefetch``, and the page decides which of its
    engines runs what.
    """

    def __init__(self, hooks: Hooks, settings: EngineSettings, name: str = ENGINE_NAME):
        # Deliberately not Engine.__init__: there is no binary to find or start.
        self.settings = settings
        self.cache = AnalysisCache(None)
        self.name = name
        self.capped_searches = 0
        self._hooks = hooks
        self._processes = []
        self._threads = []
        self._closed = False
        self._cond = threading.Condition()  # _note_depth() counts capped searches under it

    @property
    def workers(self) -> int:
        return self.settings.worker_count

    def close(self) -> None:
        self._closed = True

    def want(self, board, *, multipv=1, depth=None, root_moves=None, fresh=False) -> None:
        """A search wanted shortly: handed to the page as a prefetch, so its idle engines start on it."""
        if board.is_game_over(claim_draw=False):
            return
        self._lookup_or_queue(board, multipv, depth, list(root_moves) if root_moves else None, None,
                              priority=(1, 0), fresh=fresh)

    def _lookup_or_queue(self, board, multipv, depth, root_moves, max_time, priority, fresh=False):
        """Cached lines; otherwise run the search (``priority`` (0,)) and
        return its lines, or queue it (a prefetch) and return None."""
        if self._closed:
            raise chess.engine.EngineTerminatedError("engine closed")
        key = self._key(board, multipv, depth, root_moves, max_time, fresh)
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        urgent = priority[0] == 0
        job = json.dumps(search_job(key, board, multipv, self.settings.limit(depth, max_time), root_moves, urgent,
                                    fresh))
        if not urgent:
            self._hooks.prefetch(job)
            return None
        answer = json.loads(self._hooks.search(job))
        if isinstance(answer, dict):  # {"error": "..."}: the page's engines failed
            raise chess.engine.EngineTerminatedError(answer.get("error") or "the engine failed")
        lines = parse_lines(board, answer)
        self.cache.put(key, lines)
        return lines


class BrowserMaia3:
    """Maia-3 run by the page: :class:`~.human.Maia3Bridge`'s ``query``,
    answered through ``hooks.maia``."""

    model = "maia3-5m"

    def __init__(self, hooks: Hooks):
        self._hooks = hooks

    def load(self) -> Optional[str]:
        """Wait for the page to load the network: None when it is ready, else why not."""
        try:
            answer = json.loads(self._hooks.maia(json.dumps({"load": True})))
        except Exception as exc:  # noqa: BLE001 - analyse without Maia rather than fail
            return str(exc)
        return None if answer.get("ready") else str(answer.get("error") or "Maia-3 did not load")

    def query(self, fens, selfs, oppo) -> tuple[list[str], list[list[float]]]:
        board = chess.Board(fens[-1])
        job = {"fens": list(fens), "moves": [m.uci() for m in board.legal_moves], "self": [int(e) for e in selfs],
               "oppo": int(oppo)}
        answer = json.loads(self._hooks.maia(json.dumps(job)))
        if "error" in answer:
            raise RuntimeError(f"Maia-3: {answer['error']}")
        return answer["moves"], answer["p"]

    def close(self) -> None:
        pass  # the page owns the worker


def browser_human(hooks: Hooks) -> Optional[Maia3Set]:
    """Maia-3 through the page, or None when the page could not load it (the
    game is then explained without a human model, as on a server without one)."""
    bridge = BrowserMaia3(hooks)
    return Maia3Set(bridge) if bridge.load() is None else None  # type: ignore[arg-type]


def search_job(key: str, board: chess.Board, multipv: int, limit: chess.engine.Limit,
               root_moves: Optional[list[chess.Move]], urgent: bool, fresh: bool = False) -> dict:
    """What the page needs to run one search: UCI ``position`` and ``go``.

    The moves are sent rather than just the FEN, as python-chess does, so the
    engine knows the history (repetitions)."""
    go = "go"
    if limit.depth:
        go += f" depth {limit.depth}"
    if limit.time:
        go += f" movetime {int(limit.time * 1000)}"
    if root_moves:
        go += " searchmoves " + " ".join(m.uci() for m in root_moves)
    job = {
        "key": key,
        "fen": board.root().fen(),
        "moves": [m.uci() for m in board.move_stack],
        "multipv": multipv,
        "go": go,
        "urgent": urgent,
    }
    if fresh:
        job["fresh"] = True  # ucinewgame first: an empty hash table, so the same answer every run
    return job


def parse_lines(board: chess.Board, raw: list[dict]) -> list[EngineLine]:
    """The page's answer to a search as engine lines (scores from White's
    point of view, like :meth:`Engine._search`)."""
    lines = []
    for item in raw:
        if not item.get("pv"):
            continue
        if "mate" in item:
            score: chess.engine.Score = chess.engine.Mate(int(item["mate"]))
        else:
            score = chess.engine.Cp(int(item["cp"]))
        lines.append(EngineLine(
            pv=tuple(chess.Move.from_uci(u) for u in item["pv"]),
            score=chess.engine.PovScore(score, board.turn).white(),
            depth=int(item.get("depth", 0)),
        ))
    return lines


def browser_settings(workers: int, depth: int = DEFAULT_DEPTH) -> EngineSettings:
    return EngineSettings(depth=depth, workers=max(1, workers))


def status(workers: int, depth: int = DEFAULT_DEPTH, maia: bool = False) -> dict:
    """What ``GET /api/status`` answers, for the page in browser mode."""
    from . import __version__

    out = {
        "ok": True,
        "engine": ENGINE_NAME,
        "settings": browser_settings(workers, depth).describe(),
        "workers": max(1, workers),
        "version": __version__,
    }
    if maia:
        out["human_levels"] = list(MAIA3_GRID)
        out["human_model"] = Maia3Set.family
    return out


def analyse(request: str, hooks: Hooks, workers: int, depth: int = DEFAULT_DEPTH, maia: bool = False
            ) -> Optional[str]:
    """Run one ``/api/analyse`` request (its JSON body) in the browser.
    With ``maia``, the page runs Maia-3 (``hooks.maia``), so each side's
    moves are judged at that player's level, as on a server with Maia-3.

    Returns an error message, without emitting anything, when the request
    is refused (the server's 4xx answers: a bad PGN, say).  Otherwise emits
    the events, ending with a report or an error, and returns None.
    """
    # The server's own request checks, so both modes accept the same games.
    from .server import _BadRequest, _parse_analyse_request, _parse_explore, move_skeletons

    try:
        game, perspective, ratings = _parse_analyse_request(request.encode("utf-8"))
        explore = _parse_explore(request.encode("utf-8"))
    except _BadRequest as exc:
        return exc.message
    if explore and sum(1 for _ in game.mainline_moves()) != 1:
        return "An 'explore' request explains one move: send a PGN with a FEN header and one move."

    def emit(event: dict) -> None:
        hooks.emit(json.dumps(event, default=str))

    settings = browser_settings(workers, depth)
    moves = move_skeletons(game)
    emit({
        "type": "start",
        "headers": dict(game.headers),
        "total": len(moves),
        "engine": ENGINE_NAME,
        "settings": settings.describe(),
        "moves": moves,
    })
    engine = BrowserEngine(hooks, settings)
    human = browser_human(hooks) if maia else None
    try:
        report = explain_game(game, engine=engine, perspective=perspective, ratings=ratings, human=human,
                              on_move=lambda move: emit({"type": "move", "move": dataclasses.asdict(move)}))
    except Exception as exc:  # noqa: BLE001 - reported to the page, like the server does
        emit({"type": "error", "message": f"The analysis failed: {exc}"})
        return None
    emit({"type": "report", "report": report.to_dict()})
    return None

