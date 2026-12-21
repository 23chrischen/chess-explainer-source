"""The engine pool: several Stockfish processes behind one :class:`Engine`,
fed by a priority queue and :meth:`Engine.prefetch`, sharing one cache.

The tests marked ``engine`` need Stockfish (found the same way the CLI finds
one) and are skipped without it; they search shallowly, since they check the
plumbing, not the chess.  The others run without an engine.
"""

from __future__ import annotations

import collections
import json
import os
import random
import signal
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import chess
import chess.engine
import pytest

from chess_explainer import AnalysisCache, Engine, EngineNotFoundError, EngineSettings, explain_game, read_game
from chess_explainer import engine as engine_module
from chess_explainer.analysis import analyse_game
from chess_explainer.engine import EngineLine, find_engine, position_key
from chess_explainer.report import _line_moves

try:
    ENGINE_PATH = find_engine()
except EngineNotFoundError:
    ENGINE_PATH = None

needs_engine = pytest.mark.skipif(ENGINE_PATH is None, reason="Stockfish is not installed")

GAMES = Path(__file__).parent / "games"
DEPTH = 10

# Byrne-Fischer from move 17: starts from a FEN with a non-zero half-move
# clock, which matters for the cache keys (see position_key).
CENTURY_FROM_17 = """[White "Donald Byrne"]
[Black "Robert James Fischer"]
[Result "0-1"]
[SetUp "1"]
[FEN "r3r1k1/pp3pbp/1qp3p1/2B5/2BP2b1/Q1n2N2/P4PPP/3RK2R w K - 2 17"]

17. Kf1 Be6 18. Bxb6 Bxc4+ 19. Kg1 Ne2+ 20. Kf1 Nxd4+ 21. Kg1 Ne2+ 22. Kf1 Nc3+ 23. Kg1 axb6 0-1
"""

POSITIONS = {
    "start": chess.STARTING_FEN,
    "ruy lopez": "r1bqkbnr/1ppp1ppp/p1n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 0 4",
    "opera, mate in 2": "4kb1r/p2n1ppp/4q3/4p1B1/4P3/1Q6/PPP2PPP/2KR4 w k - 0 16",
    "queen vs king": "8/8/8/4k3/8/8/4K3/4Q3 w - - 0 1",
    "rook endgame": "8/5pk1/6p1/8/3R4/6P1/r4PKP/8 b - - 0 40",
}


def game_from(source: str):
    return read_game(source if "\n" in source else (GAMES / f"{source}.pgn").read_text())


def game_positions(game) -> list[chess.Board]:
    board = game.board()
    positions = [board.copy()]
    for move in game.mainline_moves():
        board.push(move)
        positions.append(board.copy())
    return positions


def search_id(board: chess.Board, limit: chess.engine.Limit, multipv, root_moves) -> tuple:
    """What makes one engine search different from another."""
    roots = tuple(sorted(m.uci() for m in root_moves)) if root_moves else ()
    return position_key(board), limit.depth, limit.time, multipv, roots


class CountingEngine(Engine):
    """Records every search the engine processes run (``searches``) and every
    search asked for through :meth:`analyse` / :meth:`threat` (``asked``)."""

    def __init__(self, *args, **kwargs):
        self.count_lock = threading.Lock()
        self.searches: collections.Counter = collections.Counter()
        self.asked: set = set()
        super().__init__(*args, **kwargs)
        # The workers are idle until something is queued, so this is in time.
        for process in self._processes:
            process.analyse = self._counted(process.analyse)

    def _counted(self, analyse):
        def counted(board, limit, **kwargs):
            with self.count_lock:
                self.searches[search_id(board, limit, kwargs.get("multipv"), kwargs.get("root_moves"))] += 1
            return analyse(board, limit, **kwargs)
        return counted

    def analyse(self, board, *, multipv=1, depth=None, root_moves=None, max_time=None):
        root_moves = list(root_moves) if root_moves else None
        if not board.is_game_over(claim_draw=False):
            with self.count_lock:
                self.asked.add(search_id(board, self.settings.limit(depth, max_time), multipv, root_moves))
        return super().analyse(board, multipv=multipv, depth=depth, root_moves=root_moves, max_time=max_time)

    def total(self) -> int:
        with self.count_lock:
            return sum(self.searches.values())


def wait_for(condition, timeout: float = 60.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.02)
    return condition()


def pool_threads() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name == "chess-explainer-engine"]


def process_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.fixture(scope="module")
def pool():
    if ENGINE_PATH is None:
        pytest.skip("Stockfish is not installed")
    eng = Engine(EngineSettings(path=ENGINE_PATH, depth=DEPTH, workers=3, hash_mb=96))
    yield eng
    eng.close()


# ---------------------------------------------------------------------------
# No engine needed
# ---------------------------------------------------------------------------

def test_cache_is_thread_safe_under_concurrent_put_and_save(tmp_path):
    path = tmp_path / "cache" / "analysis.json"
    cache = AnalysisCache(path)
    line = EngineLine(pv=(chess.Move.from_uci("e2e4"), chess.Move.from_uci("e7e5")),
                      score=chess.engine.Cp(31), depth=18)
    mate = EngineLine(pv=(chess.Move.from_uci("d1h5"),), score=chess.engine.Mate(-3), depth=12)
    errors = []
    writers_done = threading.Event()

    def writer(n: int) -> None:
        try:
            for i in range(300):
                cache.put(f"w{n}-{i}", [line, mate] if i % 2 else [line])
                if i % 20 == 0:
                    cache.autosave(interval=0)
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(exc)

    def saver() -> None:
        try:
            while not writers_done.is_set():
                cache.save()
                time.sleep(0.001)
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(exc)

    writers = [threading.Thread(target=writer, args=(n,)) for n in range(6)]
    savers = [threading.Thread(target=saver) for _ in range(2)]
    for t in writers + savers:
        t.start()
    for t in writers:
        t.join()
    writers_done.set()
    for t in savers:
        t.join()
    cache.save()

    assert errors == []
    data = json.loads(path.read_text())
    assert len(data) == 6 * 300
    reloaded = AnalysisCache(path)
    assert reloaded.get("w3-7") == [line, mate]
    assert reloaded.get("w5-298") == [line]
    assert not path.with_suffix(".json.tmp").exists()


def test_line_moves_stop_at_an_illegal_move():
    board = chess.Board()
    pv = [chess.Move.from_uci(u) for u in ("e2e4", "e7e5", "e4e5", "g1f3")]  # e4e5 is illegal
    assert _line_moves(board, pv) == (["e2e4", "e7e5"], ["e4", "e5"])
    assert _line_moves(board, pv[:2], limit=1) == (["e2e4"], ["e4"])


def _fake_sysctl(values: dict):
    def run(cmd, **kwargs):
        name = cmd[-1]
        if name in values:
            return subprocess.CompletedProcess(cmd, 0, stdout=f"{values[name]}\n", stderr="")
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr=f"sysctl: unknown oid '{name}'\n")
    return run


def _pretend_mac(monkeypatch, sysctl: dict) -> None:
    monkeypatch.setattr(engine_module, "sys", types.SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(engine_module, "subprocess", types.SimpleNamespace(
        run=_fake_sysctl(sysctl), SubprocessError=subprocess.SubprocessError))
    monkeypatch.delattr(os, "sched_getaffinity", raising=False)  # as on macOS


def test_default_workers_on_apple_silicon(monkeypatch):
    _pretend_mac(monkeypatch, {"hw.perflevel0.physicalcpu": 10, "hw.physicalcpu": 14})
    assert engine_module.performance_cores() == 10   # efficiency cores left out
    assert engine_module.default_workers() == 8      # capped
    assert engine_module.default_workers(threads=4) == 2


def test_default_workers_on_intel_mac(monkeypatch):
    # No perflevels: physical cores, not os.cpu_count()'s hyperthreads.
    _pretend_mac(monkeypatch, {"hw.physicalcpu": 4})
    monkeypatch.setattr(os, "cpu_count", lambda: 8)
    assert engine_module.default_workers() == 4


def test_default_workers_on_linux(monkeypatch):
    monkeypatch.setattr(engine_module, "sys", types.SimpleNamespace(platform="linux"))
    monkeypatch.setattr(os, "sched_getaffinity", lambda pid: {0, 2, 5}, raising=False)
    monkeypatch.setattr(engine_module, "_physical_cores", lambda cpus: len(cpus))
    monkeypatch.setattr(engine_module, "_cgroup_cpu_limit", lambda: None)
    assert engine_module.performance_cores() == 3    # the CPUs we may run on
    assert engine_module.default_workers() == 3
    assert engine_module.default_workers(threads=2) == 1
    assert EngineSettings().worker_count == 3
    assert EngineSettings(workers=5).worker_count == 5
    assert EngineSettings(threads=4).worker_count == 1



def test_linux_counts_hyperthread_siblings_once(tmp_path):
    # cpu0/cpu1 and cpu2/cpu3 are two hyperthreads of one core each.
    for cpu, core in ((0, 0), (1, 0), (2, 1), (3, 1)):
        topology = tmp_path / f"cpu{cpu}" / "topology"
        topology.mkdir(parents=True)
        (topology / "physical_package_id").write_text("0\n")
        (topology / "core_id").write_text(f"{core}\n")
    assert engine_module._physical_cores({0, 1, 2, 3}, root=tmp_path) == 2
    assert engine_module._physical_cores({0, 2}, root=tmp_path) == 2
    assert engine_module._physical_cores({0, 7}, root=tmp_path) == 2  # unknown topology: count CPUs


def test_container_cpu_quota_limits_the_engines(tmp_path):
    cpu_max = tmp_path / "cpu.max"
    cpu_max.write_text("200000 100000\n")
    assert engine_module._cgroup_cpu_limit(cpu_max) == 2
    cpu_max.write_text("max 100000\n")
    assert engine_module._cgroup_cpu_limit(cpu_max) is None
    assert engine_module._cgroup_cpu_limit(tmp_path / "missing") is None


def test_an_explicit_engine_path_is_never_replaced(tmp_path):
    with pytest.raises(EngineNotFoundError, match="typo"):
        engine_module.find_engine(str(tmp_path / "typo"))


def test_saving_keeps_entries_another_process_saved(tmp_path):
    path = tmp_path / "cache.json"
    mine, theirs = AnalysisCache(path), AnalysisCache(path)
    line = EngineLine(pv=(chess.Move.from_uci("e2e4"),), score=chess.engine.Cp(20), depth=18)
    theirs.put("theirs", [line])
    theirs.save()
    mine.put("mine", [line])
    mine.save()
    reloaded = AnalysisCache(path)
    assert reloaded.get("mine") and reloaded.get("theirs")


# ---------------------------------------------------------------------------
# The pool
# ---------------------------------------------------------------------------

@pytest.mark.engine
@needs_engine
def test_pool_results_match_a_single_engine(pool):
    assert pool.workers == 3
    # The hash budget is shared out; every process runs one thread.
    assert [(p.protocol.config.get("Hash"), p.protocol.config.get("Threads")) for p in pool._processes] == [(32, 1)] * 3
    with Engine(EngineSettings(path=ENGINE_PATH, depth=DEPTH, workers=1)) as single:
        assert single.workers == 1
        for name, fen in POSITIONS.items():
            board = chess.Board(fen)
            got = pool.analyse(board, multipv=3)
            want = single.analyse(board, multipv=3)
            assert len(got) == len(want) == min(3, board.legal_moves.count()), name
            for g, w in zip(got, want):
                assert g.depth == w.depth == DEPTH, name
                assert g.score.is_mate() == w.score.is_mate(), name
                replay = board.copy()
                for move in g.pv:
                    assert move in replay.legal_moves, name
                    replay.push(move)
            if want[0].score.is_mate():
                # A forced mate leaves no room for engine noise.
                assert got[0].score == want[0].score, name
                assert got[0].move == want[0].move, name
            else:
                assert abs(got[0].score.score() - want[0].score.score()) < 100, name
            threat_got, threat_want = pool.threat(board), single.threat(board)
            assert (threat_got is None) == (threat_want is None), name


@pytest.mark.engine
@needs_engine
@pytest.mark.parametrize("source", ["legal", pytest.param(CENTURY_FROM_17, id="century-from-17")])
def test_prefetch_then_analyse_searches_nothing_twice(source):
    game = game_from(source)
    positions = game_positions(game)
    with CountingEngine(EngineSettings(path=ENGINE_PATH, depth=DEPTH, workers=3)) as eng:
        eng.prefetch(positions)
        # One search per position's lines, one per position's threat.
        lines = [b for b in positions if not b.is_game_over(claim_draw=False)]
        threats = [b for b in positions[1:] if engine_module._passed(b) is not None]
        expected = len(lines) + len(threats)
        assert wait_for(lambda: eng.total() >= expected)
        time.sleep(0.2)  # time for a stray extra search to show up
        assert eng.total() == expected

        # The analysis asks for exactly what was prefetched.
        analyse_game(game, eng)
        assert eng.total() == expected
        assert set(eng.searches) == eng.asked

        # Explaining adds a few searches of its own, each run once.
        explain_game(game, engine=eng)
        assert all(n == 1 for n in eng.searches.values()), eng.searches.most_common(3)
        assert set(eng.searches) == eng.asked


@pytest.mark.engine
@needs_engine
def test_pool_searches_the_same_positions_as_a_single_engine():
    # With one process nothing is prefetched; the pool must not search more.
    game = game_from("opera")
    found = []
    for workers in (1, 3):
        with CountingEngine(EngineSettings(path=ENGINE_PATH, depth=DEPTH, workers=workers)) as eng:
            analyse_game(game, eng)
            assert all(n == 1 for n in eng.searches.values())
            found.append(set(eng.searches))
    assert found[0] == found[1]


@pytest.mark.engine
@needs_engine
def test_concurrent_requests_share_one_search():
    # Six callers ask for the same positions in different orders, half of
    # them prefetching first: every search must still run exactly once.
    boards = [b for b in game_positions(game_from("opera"))[:24] if not b.is_game_over()]
    results = collections.defaultdict(list)
    errors = []

    with CountingEngine(EngineSettings(path=ENGINE_PATH, depth=DEPTH, workers=3)) as eng:
        def client(seed: int) -> None:
            order = list(range(len(boards)))
            random.Random(seed).shuffle(order)
            try:
                if seed % 2:
                    eng.prefetch([boards[i] for i in order])
                for i in order:
                    results[i].append(eng.analyse(boards[i], multipv=eng.settings.multipv))
            except Exception as exc:  # pragma: no cover - reported below
                errors.append(exc)

        clients = [threading.Thread(target=client, args=(seed,)) for seed in range(6)]
        for t in clients:
            t.start()
        for t in clients:
            t.join(120)
        assert not any(t.is_alive() for t in clients)

    assert errors == []
    assert all(n == 1 for n in eng.searches.values()), eng.searches.most_common(3)
    # (The prefetches also queued threat searches.)
    line_searches = [s for s in eng.searches if s[1] == DEPTH and s[3] == eng.settings.multipv]
    assert len(line_searches) == len(boards)
    for i, answers in results.items():
        assert len(answers) == 6
        assert all(a == answers[0] for a in answers), i


@pytest.mark.engine
@needs_engine
@pytest.mark.skipif(sys.platform == "win32", reason="os.kill(pid, 0) would kill the process")
def test_close_with_queued_work_is_quick_and_leaves_nothing_running():
    before = set(pool_threads())
    eng = Engine(EngineSettings(path=ENGINE_PATH, depth=40, max_time=30, workers=2))
    pids = [p.transport.get_pid() for p in eng._processes]
    assert all(process_running(pid) for pid in pids)
    eng.prefetch(game_positions(game_from("immortal")))  # minutes of work
    time.sleep(0.3)  # let the searches start

    started = time.monotonic()
    eng.close()
    assert time.monotonic() - started < 3

    assert not any(t.is_alive() for t in eng._threads)
    assert set(pool_threads()) <= before
    assert wait_for(lambda: not any(process_running(pid) for pid in pids), timeout=3)
    with pytest.raises(chess.engine.EngineTerminatedError):
        eng.analyse(chess.Board(POSITIONS["ruy lopez"]))
    eng.close()  # closing twice is harmless


@pytest.mark.engine
@needs_engine
@pytest.mark.skipif(not hasattr(signal, "SIGKILL"), reason="needs SIGKILL")
def test_analyse_fails_rather_than_hangs_once_every_engine_died():
    positions = game_positions(game_from("immortal"))
    outcomes = {}

    def ask(name: str, board: chess.Board) -> threading.Thread:
        def run() -> None:
            try:
                outcomes[name] = eng.analyse(board, multipv=eng.settings.multipv)
            except Exception as exc:
                outcomes[name] = exc
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        return thread

    with Engine(EngineSettings(path=ENGINE_PATH, depth=40, max_time=30, workers=2)) as eng:
        eng.prefetch(positions)
        time.sleep(0.3)
        # Someone waits for a search that is still queued behind the two
        # running ones when the processes die.
        waiting = ask("queued", positions[-3])
        time.sleep(0.1)
        for process in eng._processes:
            os.kill(process.transport.get_pid(), signal.SIGKILL)
        assert wait_for(lambda: not any(t.is_alive() for t in eng._threads), timeout=5)
        waiting.join(10)
        later = ask("new", chess.Board(POSITIONS["rook endgame"]))
        later.join(10)
        assert not waiting.is_alive() and not later.is_alive(), "analyse() hung after every engine process died"
        assert isinstance(outcomes["queued"], chess.engine.EngineTerminatedError)
        assert isinstance(outcomes["new"], chess.engine.EngineTerminatedError)


@pytest.mark.engine
@needs_engine
def test_a_failing_autosave_does_not_stop_the_workers(tmp_path, monkeypatch):
    cache = AnalysisCache(tmp_path / "analysis.json")

    def broken_autosave(interval: float = 15.0) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(cache, "autosave", broken_autosave)
    boards = game_positions(game_from("legal"))[:8]
    with Engine(EngineSettings(path=ENGINE_PATH, depth=6, workers=2), cache) as eng:
        done = []
        asker = threading.Thread(target=lambda: done.extend(eng.analyse(b) for b in boards), daemon=True)
        asker.start()
        asker.join(30)
        assert not asker.is_alive(), "analyse() hung after autosave failed"
        assert len(done) == len(boards)
        assert all(t.is_alive() for t in eng._threads)


@pytest.mark.engine
@needs_engine
@pytest.mark.parametrize("source", ["opera", "legal", "scholar", pytest.param(CENTURY_FROM_17, id="century-from-17")])
def test_report_viewer_fields(pool, source):
    report = explain_game(game_from(source), engine=pool)
    for m in report.moves:
        assert 0.0 <= m.win_percent_before <= 100.0, m.ref
        assert 0.0 <= m.win_percent_after <= 100.0, m.ref
        assert (m.eval_before_cp is None) != (m.eval_before_mate is None), m.ref

        assert len(m.best_line_san) == len(m.best_line_uci), m.ref
        assert len(m.line_san) == len(m.line_uci), m.ref
        assert bool(m.best_line_uci) == bool(m.best_move), m.ref
        assert _replay(chess.Board(m.fen_before), m.best_line_uci) == m.best_line_san, m.ref
        assert _replay(chess.Board(m.fen_after), m.line_uci) == m.line_san, m.ref

        if "threat" in m.tags:
            assert 1 <= len(m.threat_uci) == len(m.threat_san) <= 4, m.ref
            passed = chess.Board(m.fen_after)
            passed.push(chess.Move.null())  # the opponent passes
            assert _replay(passed, m.threat_uci) == m.threat_san, m.ref
        else:
            assert m.threat_uci == [] and m.threat_san == [], m.ref
    if source == "opera":
        assert any("threat" in m.tags for m in report.moves)


def _replay(board: chess.Board, uci: list) -> list:
    """SAN of a UCI line played from ``board``; fails if a move is illegal."""
    san = []
    for u in uci:
        move = chess.Move.from_uci(u)
        assert move in board.legal_moves, (board.fen(), u)
        san.append(board.san(move))
        board.push(move)
    return san


def test_fresh_searches_are_cached_apart_from_ordinary_ones():
    from chess_explainer.engine import Engine, EngineSettings
    import chess

    engine = Engine.__new__(Engine)  # only _key is used: no processes
    engine.name, engine.settings = "sf", EngineSettings(depth=12)
    board = chess.Board()
    assert engine._key(board, 1, 12, None, None) != engine._key(board, 1, 12, None, None, fresh=True)
    assert engine._key(board, 1, 12, None, None) == engine._key(board, 1, 12, None, None, fresh=False)
