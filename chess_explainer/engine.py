"""Thin wrapper around a UCI engine (Stockfish) with an optional on-disk cache.

The explainer never asks the engine to *explain* anything; it only asks for
evaluations and principal variations.  Everything else is derived from the
board.  Results are cached by position (including the recent move history,
which matters for repetition draws) so that re-running the explainer on the
same game is instant.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import itertools
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional, Sequence

import chess
import chess.engine

Score = chess.engine.Score


class EngineNotFoundError(RuntimeError):
    """Raised when no UCI engine binary can be located."""


@dataclass(frozen=True)
class EngineLine:
    """One principal variation returned by the engine.

    ``score`` is always from White's point of view, so it can be compared and
    cached without knowing whose turn it was.
    """

    pv: tuple[chess.Move, ...]
    score: Score
    depth: int

    @property
    def move(self) -> Optional[chess.Move]:
        return self.pv[0] if self.pv else None

    def pov(self, color: chess.Color) -> Score:
        """The score from ``color``'s point of view."""
        return self.score if color == chess.WHITE else -self.score


def performance_cores() -> int:
    """CPU cores worth running a search on: on Apple silicon only the
    performance cores (efficiency cores are much slower), elsewhere the CPUs
    this process may use."""
    if sys.platform == "darwin":
        # Intel Macs have no perflevels; count their physical cores rather
        # than os.cpu_count()'s hyperthreads, which would double the engines.
        for name in ("hw.perflevel0.physicalcpu", "hw.physicalcpu"):
            try:
                out = subprocess.run(["sysctl", "-n", name], capture_output=True, text=True, timeout=2)
                cores = int(out.stdout.strip())
                if cores > 0:
                    return cores
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
    try:
        cpus = os.sched_getaffinity(0)
    except AttributeError:
        return os.cpu_count() or 1
    return max(1, min(_physical_cores(cpus), _cgroup_cpu_limit() or len(cpus)))


def _physical_cores(cpus, root: Path = Path("/sys/devices/system/cpu")) -> int:
    """Distinct physical cores among ``cpus`` (Linux): hyperthread siblings
    share a core, and two engines on one core each run at half speed."""
    cores = set()
    for cpu in cpus:
        topology = root / f"cpu{cpu}" / "topology"
        try:
            cores.add((topology.joinpath("physical_package_id").read_text().strip(),
                       topology.joinpath("core_id").read_text().strip()))
        except OSError:
            return len(cpus)
    return len(cores) or len(cpus)


def _cgroup_cpu_limit(path: Path = Path("/sys/fs/cgroup/cpu.max")) -> Optional[int]:
    """The CPU quota of a container (cgroup v2 ``cpu.max``), if any."""
    try:
        quota, period = path.read_text().split()[:2]
        if quota != "max":
            return max(1, int(int(quota) / int(period)))
    except (OSError, ValueError):
        pass
    return None


def default_workers(threads: int = 1) -> int:
    """Engines to run side by side: one per performance core (each with
    ``threads`` threads), at most 8."""
    return max(1, min(8, performance_cores() // max(1, threads)))


@dataclass
class EngineSettings:
    path: Optional[str] = None
    depth: int = 18
    movetime: Optional[float] = None  # seconds per position; overrides depth
    multipv: int = 3
    # A game is analysed by several engine processes at once, each searching
    # its own position.  That is far faster than one engine with many
    # threads: at a fixed depth, extra threads add little speed (measured: 4
    # single-threaded engines did a game's 105 searches in 15s, one engine
    # with 4 threads took 72s).
    threads: int = 1                  # threads per engine process
    workers: Optional[int] = None     # engine processes (None: default_workers())
    hash_mb: int = 256                # total, shared out between the processes
    threat_depth: int = 12  # depth for null-move ("what does this threaten?") searches
    # Hard cap per search, in seconds (None or 0: none).  Depth alone is not a
    # safe limit: newer Stockfish versions, especially with many threads, can
    # need minutes to finish depth 18 in sharp middlegames.
    max_time: Optional[float] = 10.0

    def limit(self, depth: Optional[int] = None, max_time: Optional[float] = None) -> chess.engine.Limit:
        cap = max_time or self.max_time or None
        if depth is not None:
            return chess.engine.Limit(depth=depth, time=cap)
        if self.movetime:
            return chess.engine.Limit(time=self.movetime)
        return chess.engine.Limit(depth=self.depth, time=cap)

    def limit_key(self, depth: Optional[int] = None, max_time: Optional[float] = None) -> str:
        cap_value = max_time or self.max_time
        cap = f"/max{cap_value:g}" if cap_value else ""
        if depth is not None:
            return f"d{depth}{cap}"
        if self.movetime:
            return f"t{self.movetime}"
        return f"d{self.depth}{cap}"

    @property
    def threat_max_time(self) -> Optional[float]:
        """Null-move threat searches are shallow; give them a tighter cap."""
        return max(1.0, self.max_time / 3) if self.max_time else None

    @property
    def worker_count(self) -> int:
        return max(1, self.workers) if self.workers else default_workers(self.threads)

    def describe(self) -> str:
        """"depth 18 (max 10s per position)" / "2s per position"."""
        if self.movetime:
            return f"{self.movetime:g}s per position"
        cap = f" (max {self.max_time:g}s per position)" if self.max_time else ""
        return f"depth {self.depth}{cap}"


def find_engine(explicit: Optional[str] = None) -> str:
    """Locate a Stockfish binary.

    Order: explicit path, ``$STOCKFISH_PATH``, ``stockfish`` on ``$PATH``, then
    common install locations.
    """
    if explicit:
        # An explicit choice is never silently replaced by another engine.
        found = explicit if os.path.isfile(explicit) else shutil.which(explicit)
        if found and os.access(found, os.X_OK):
            return found
        raise EngineNotFoundError(f"Engine not found or not executable: {explicit}")
    candidates = [
        os.environ.get("STOCKFISH_PATH"),
        shutil.which("stockfish"),
        "/usr/games/stockfish",
        "/usr/local/bin/stockfish",
        "/opt/homebrew/bin/stockfish",
        "/usr/bin/stockfish",
    ]
    for candidate in candidates:
        if candidate and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    raise EngineNotFoundError(
        "Could not find Stockfish. Install it (e.g. `apt install stockfish` or "
        "`brew install stockfish`), or pass --engine /path/to/stockfish, or set "
        "STOCKFISH_PATH."
    )


# ---------------------------------------------------------------------------
# Score (de)serialisation for the cache
# ---------------------------------------------------------------------------

def score_to_json(score: Score) -> dict:
    if score.is_mate():
        mate = score.mate()
        if mate == 0:
            # Mate(-0) means "the side this score is for is mated"; MateGiven
            # means "has delivered mate".
            return {"mate": 0, "won": score > chess.engine.Cp(0)}
        return {"mate": mate}
    return {"cp": score.score()}


def score_from_json(data: dict) -> Score:
    if "cp" in data:
        return chess.engine.Cp(int(data["cp"]))
    mate = int(data["mate"])
    if mate == 0:
        return chess.engine.MateGiven if data.get("won") else chess.engine.Mate(-0)
    return chess.engine.Mate(mate)


class AnalysisCache:
    """A JSON file mapping position keys to engine lines.  Safe to use from
    several threads."""

    def __init__(self, path: Optional[os.PathLike] = None):
        self.path = Path(path) if path else None
        self._data: dict[str, list] = {}
        self._dirty = False
        self._last_save = time.monotonic()
        self._lock = threading.RLock()
        if self.path and self.path.exists():
            try:
                self._data = json.loads(self.path.read_text())
            except (OSError, ValueError):
                self._data = {}

    def get(self, key: str) -> Optional[list[EngineLine]]:
        with self._lock:
            raw = self._data.get(key)
        if raw is None:
            return None
        return [
            EngineLine(
                pv=tuple(chess.Move.from_uci(u) for u in item["pv"]),
                score=score_from_json(item["score"]),
                depth=item.get("depth", 0),
            )
            for item in raw
        ]

    def put(self, key: str, lines: Sequence[EngineLine]) -> None:
        raw = [
            {"pv": [m.uci() for m in line.pv], "score": score_to_json(line.score), "depth": line.depth}
            for line in lines
        ]
        with self._lock:
            self._data[key] = raw
            self._dirty = True

    def save(self) -> None:
        with self._lock:
            # Set first, so that if saving fails autosave() waits before
            # trying again rather than retrying after every search.
            self._last_save = time.monotonic()
            if self.path and self._dirty:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                # Keep what another process (the CLI, the web server) saved
                # since this cache was loaded.
                try:
                    on_disk = json.loads(self.path.read_text())
                except (OSError, ValueError):
                    on_disk = None
                if isinstance(on_disk, dict):
                    on_disk.update(self._data)
                    self._data = on_disk
                tmp = self.path.with_suffix(self.path.suffix + ".tmp")
                tmp.write_text(json.dumps(self._data))
                tmp.replace(self.path)
                self._dirty = False

    def autosave(self, interval: float = 15.0) -> None:
        """Save if there is unsaved work and the last save is ``interval``
        seconds old, so an interrupted run loses little."""
        with self._lock:
            if self._dirty and time.monotonic() - self._last_save >= interval:
                self.save()


def position_key(board: chess.Board) -> str:
    """Identify a position *including* the history relevant for repetitions.

    Positions before the last irreversible move can never repeat, so the
    moves since then (bounded by the half-move clock) are enough.
    """
    recent = board.move_stack[-board.halfmove_clock:] if board.halfmove_clock else []
    return board.fen() + "|" + " ".join(m.uci() for m in recent)


@dataclass
class _Job:
    """One search, queued for (or running on) one of the engine processes."""

    key: str
    board: chess.Board
    limit: chess.engine.Limit
    multipv: int
    root_moves: Optional[list[chess.Move]]
    priority: tuple
    seq: int
    future: concurrent.futures.Future = field(default_factory=concurrent.futures.Future)
    fresh: bool = False  # search with an empty hash table (repeatable)


class Engine:
    """Stockfish wrapper.  Use as a context manager or call :meth:`close`.

    Runs ``settings.worker_count`` engine processes.  :meth:`analyse` blocks
    until its search is done, but :meth:`prefetch` can queue the searches a
    game will need, so the idle processes work ahead; a search someone is
    waiting for always goes first.
    """

    def __init__(self, settings: Optional[EngineSettings] = None, cache: Optional[AnalysisCache] = None):
        self.settings = settings or EngineSettings()
        self.cache = cache or AnalysisCache(None)
        self.path = find_engine(self.settings.path)
        self.capped_searches = 0  # searches the time cap stopped short of the depth
        self._cond = threading.Condition()
        self._queue: list[_Job] = []           # waiting to start
        self._jobs: dict[str, _Job] = {}       # waiting or running, by cache key
        self._seq = itertools.count()
        self._closed = False
        count = self.settings.worker_count
        hash_mb = max(16, self.settings.hash_mb // count)
        with concurrent.futures.ThreadPoolExecutor(count) as pool:
            starts = [pool.submit(self._start_process, hash_mb) for _ in range(count)]
        self._processes: list[chess.engine.SimpleEngine] = []
        errors = []
        for start in starts:
            try:
                self._processes.append(start.result())
            except Exception as exc:  # noqa: BLE001 - re-raised below
                errors.append(exc)
        if errors:
            self._quit_processes()
            raise errors[0]
        self.name = self._processes[0].id.get("name", os.path.basename(self.path))
        self._alive = len(self._processes)  # workers whose engine process still runs
        self._threads = [threading.Thread(target=self._work, args=(process,), daemon=True,
                                          name="chess-explainer-engine") for process in self._processes]
        for thread in self._threads:
            thread.start()

    def _start_process(self, hash_mb: int) -> chess.engine.SimpleEngine:
        process = chess.engine.SimpleEngine.popen_uci(self.path)
        options = {}
        if "Threads" in process.options:
            options["Threads"] = self.settings.threads
        if "Hash" in process.options:
            options["Hash"] = hash_mb
        if options:
            process.configure(options)
        return process

    @property
    def workers(self) -> int:
        return len(self._processes)

    # -- lifecycle -----------------------------------------------------------
    def close(self) -> None:
        with self._cond:
            self._closed = True
            waiting, self._queue = self._queue, []
            self._cond.notify_all()
        for job in waiting:
            job.future.cancel()
        try:
            self._quit_processes()
            for thread in self._threads:
                thread.join(timeout=5)  # each returns as soon as its process has quit
        finally:
            # Saved last, so a search that finished while closing is kept too.
            self.cache.save()

    def _quit_processes(self) -> None:
        for process in getattr(self, "_processes", []):
            try:
                process.quit()  # also stops a search in progress
            except Exception:  # noqa: BLE001 - hung (timed out), or already dead, e.g. killed by Ctrl-C
                pass
            # Kills the process if quit() failed; a no-op after a clean quit.
            # (Catching the timeout by type is not enough: before Python 3.11
            # it is asyncio.TimeoutError, not concurrent.futures.TimeoutError,
            # and a hung engine would outlive us.)
            process.close()

    def __enter__(self) -> "Engine":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- analysis ------------------------------------------------------------
    def analyse(
        self,
        board: chess.Board,
        *,
        multipv: int = 1,
        depth: Optional[int] = None,
        root_moves: Optional[Iterable[chess.Move]] = None,
        max_time: Optional[float] = None,
        fresh: bool = False,
    ) -> list[EngineLine]:
        """Return up to ``multipv`` lines, best first (scores from White's POV).

        ``max_time`` overrides the settings' per-search time cap.  ``fresh``
        searches with an empty hash table, so the answer doesn't depend on
        what the process searched before: the same every run."""
        if board.is_game_over(claim_draw=False):
            return []
        root_moves = list(root_moves) if root_moves else None
        found = self._lookup_or_queue(board, multipv, depth, root_moves, max_time, priority=(0,), fresh=fresh)
        lines = found if isinstance(found, list) else found.future.result()
        wanted = depth if depth is not None else (None if self.settings.movetime else self.settings.depth)
        self._note_depth(lines, wanted)
        return [_tidy(board, line) for line in lines]

    def want(self, board: chess.Board, *, multipv: int = 1, depth: Optional[int] = None,
             root_moves: Optional[Iterable[chess.Move]] = None, fresh: bool = False) -> None:
        """Queue a search that :meth:`analyse` will be asked for shortly, ahead
        of the game's prefetches, so idle processes start on it now."""
        if board.is_game_over(claim_draw=False):
            return
        self._lookup_or_queue(board, multipv, depth, list(root_moves) if root_moves else None, None,
                              priority=(0, 1), fresh=fresh)

    def prefetch(self, positions: Iterable[chess.Board]) -> None:
        """Queue the searches a game analysis will ask for, in game order:
        each position's lines and its null-move threat search."""
        if self.workers < 2:
            return  # nobody would be idle to work ahead
        for i, board in enumerate(positions):
            if board.is_game_over(claim_draw=False):
                continue
            self._lookup_or_queue(board, self.settings.multipv, None, None, None, priority=(1, i))
            passed = _passed(board) if i else None
            if passed is not None:
                self._lookup_or_queue(passed, 1, self.settings.threat_depth, None,
                                      self.settings.threat_max_time, priority=(1, i))

    def _key(self, board, multipv, depth, root_moves, max_time, fresh: bool = False) -> str:
        key_material = "|".join([
            self.name,
            self.settings.limit_key(depth, max_time) + ("/fresh" if fresh else ""),
            f"mpv{multipv}",
            ",".join(sorted(m.uci() for m in root_moves)) if root_moves else "",
            position_key(board),
        ])
        return hashlib.sha1(key_material.encode()).hexdigest()

    def _lookup_or_queue(self, board, multipv, depth, root_moves, max_time, priority, fresh: bool = False):
        """Cached lines, or the job that will produce them (queued if new;
        moved up to ``priority`` if already waiting)."""
        key = self._key(board, multipv, depth, root_moves, max_time, fresh)
        with self._cond:
            job = self._jobs.get(key)
            if job is not None:
                job.priority = min(job.priority, priority)
                return job
            cached = self.cache.get(key)
            if cached is not None:
                return cached
            if self._closed:
                raise chess.engine.EngineTerminatedError("engine closed")
            if not self._alive:
                raise chess.engine.EngineTerminatedError("all engine processes have died")
            job = _Job(key=key, board=board.copy(), limit=self.settings.limit(depth, max_time),
                       multipv=multipv, root_moves=root_moves, priority=priority, seq=next(self._seq),
                       fresh=fresh)
            self._jobs[key] = job
            self._queue.append(job)
            self._cond.notify()
            return job

    def _work(self, process: chess.engine.SimpleEngine) -> None:
        """One engine process's loop: run the most urgent waiting search."""
        while True:
            with self._cond:
                while not self._queue and not self._closed:
                    self._cond.wait()
                if self._closed:
                    return
                job = min(self._queue, key=lambda j: (j.priority, j.seq))
                self._queue.remove(job)
            try:
                lines = self._search(process, job)
                # Cached before the job leaves _jobs, so a lookup always finds
                # one or the other.
                self.cache.put(job.key, lines)
            except BaseException as exc:  # noqa: BLE001 - handed to whoever waits for it
                with self._cond:
                    self._jobs.pop(job.key, None)
                job.future.set_exception(exc)
                if isinstance(exc, chess.engine.EngineTerminatedError):
                    self._process_died()
                    return
                continue
            with self._cond:
                self._jobs.pop(job.key, None)
            job.future.set_result(lines)
            try:
                self.cache.autosave()
            except Exception:  # noqa: BLE001 - e.g. an unwritable cache file
                # Best effort: an exception here would end this worker (and,
                # once every worker hit it, leave callers waiting forever).
                # close() saves again and reports the error.
                pass

    def _process_died(self) -> None:
        """A worker's engine process is gone.  If it was the last one, fail
        the searches still queued: nobody is left to run them, and their
        callers would otherwise wait forever."""
        with self._cond:
            self._alive -= 1
            if self._alive:
                return
            orphans, self._queue = self._queue, []
            for job in orphans:
                self._jobs.pop(job.key, None)
        for job in orphans:
            job.future.set_exception(chess.engine.EngineTerminatedError("all engine processes have died"))

    @staticmethod
    def _search(process: chess.engine.SimpleEngine, job: _Job) -> list[EngineLine]:
        infos = process.analyse(
            job.board,
            job.limit,
            multipv=job.multipv,
            root_moves=job.root_moves,
            info=chess.engine.INFO_SCORE | chess.engine.INFO_PV,
            # A new game object makes python-chess send ucinewgame, which clears the hash.
            **({"game": object()} if job.fresh else {}),
        )
        if isinstance(infos, dict):
            infos = [infos]
        lines = []
        for info in infos:
            if "score" not in info or not info.get("pv"):
                continue
            lines.append(EngineLine(
                pv=tuple(info["pv"]),
                score=info["score"].white(),
                depth=int(info.get("depth", 0)),
            ))
        return lines

    def _note_depth(self, lines: Sequence[EngineLine], wanted: Optional[int]) -> None:
        """Count searches that the time cap stopped short of the depth."""
        if wanted and lines and max(line.depth for line in lines) < wanted:
            with self._cond:  # analyse() may run on several threads
                self.capped_searches += 1

    def threat(self, board: chess.Board) -> Optional[EngineLine]:
        """What would the side that just moved play if it could move again?

        This "null move" search reveals what a move *threatens*.  It is not
        defined when the side to move is in check (passing would leave the
        king capturable) or the game is over.
        """
        passed = _passed(board)
        if passed is None:
            return None
        lines = self.analyse(passed, multipv=1, depth=self.settings.threat_depth,
                             max_time=self.settings.threat_max_time)
        return lines[0] if lines else None


def _passed(board: chess.Board) -> Optional[chess.Board]:
    """The position with the side to move passing (a null move), or None
    when passing is illegal or pointless (in check, game over)."""
    if board.is_check() or board.is_game_over(claim_draw=False):
        return None
    passed = board.copy(stack=False)
    passed.push(chess.Move.null())
    passed = chess.Board(passed.fen())
    return passed if passed.is_valid() else None


def _tidy(board: chess.Board, line: EngineLine) -> EngineLine:
    """Show a pointless underpromotion as a queen promotion.

    When the promoted piece is captured on the very next move, the engine's
    choice of piece is arbitrary (it may well pick a bishop), but "dxe1=B"
    reads as if the underpromotion mattered.
    """
    pv = list(line.pv)
    changed = False
    b = board.copy(stack=False)
    for i, move in enumerate(pv):
        if (move.promotion not in (None, chess.QUEEN) and i + 1 < len(pv)
                and pv[i + 1].to_square == move.to_square):
            queen = chess.Move(move.from_square, move.to_square, promotion=chess.QUEEN)
            if queen in b.legal_moves:
                test = b.copy(stack=False)
                test.push(queen)
                if pv[i + 1] in test.legal_moves:
                    pv[i] = move = queen
                    changed = True
        if move not in b.legal_moves:
            break
        b.push(move)
    return EngineLine(pv=tuple(pv), score=line.score, depth=line.depth) if changed else line
