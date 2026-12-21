"""End-to-end tests: run Stockfish over famous games and check that the
explanations get the key facts right.

They need a Stockfish binary (found the same way the CLI finds one) and take
a minute or two, so they are skipped when no engine is installed and can be
deselected with ``pytest -m "not engine"``.

Environment variables:

* ``CHESS_EXPLAINER_TEST_DEPTH`` - search depth (default 18; the assertions
  were checked at that depth).
* ``CHESS_EXPLAINER_TEST_CACHE`` - analysis cache file, to make re-runs fast.
"""

from __future__ import annotations

import io
import json
import os
from pathlib import Path

import chess
import chess.pgn
import pytest

from chess_explainer import AnalysisCache, Engine, EngineNotFoundError, EngineSettings, explain_game, read_game
from chess_explainer.engine import find_engine
from chess_explainer.findable import PLACEHOLDER
from chess_explainer.render import render_json, render_markdown, render_pgn, render_text

try:
    ENGINE_PATH = find_engine()
except EngineNotFoundError:
    pytest.skip("Stockfish is not installed", allow_module_level=True)

pytestmark = pytest.mark.engine

GAMES = Path(__file__).parent / "games"
DEPTH = int(os.environ.get("CHESS_EXPLAINER_TEST_DEPTH", "18"))

# The Game of the Century (Byrne-Fischer, 1956) from move 17: Fischer's
# 17...Be6!! leaves the queen en prise.
CENTURY_FROM_17 = """[Event "Third Rosenwald Trophy"]
[White "Donald Byrne"]
[Black "Robert James Fischer"]
[Result "0-1"]
[SetUp "1"]
[FEN "r3r1k1/pp3pbp/1qp3p1/2B5/2BP2b1/Q1n2N2/P4PPP/3RK2R w K - 2 17"]

17. Kf1 Be6 18. Bxb6 Bxc4+ 19. Kg1 Ne2+ 20. Kf1 Nxd4+ 21. Kg1 Ne2+ 22. Kf1 Nc3+ 23. Kg1 axb6 0-1
"""


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    cache_path = os.environ.get("CHESS_EXPLAINER_TEST_CACHE") or tmp_path_factory.mktemp("cache") / "analysis.json"
    eng = Engine(EngineSettings(path=ENGINE_PATH, depth=DEPTH), AnalysisCache(cache_path))
    yield eng
    eng.close()


@pytest.fixture(scope="module")
def explained(engine):
    """explained(name_or_pgn) -> (game, report), computed once per game."""
    done: dict[str, tuple] = {}

    def get(source: str):
        if source not in done:
            pgn = (GAMES / f"{source}.pgn").read_text() if "\n" not in source else source
            game = read_game(pgn)
            done[source] = (game, explain_game(game, engine=engine))
        return done[source]

    return get


def move(report, ref: str):
    for m in report.moves:
        if m.ref == ref:
            return m
    raise KeyError(f"{ref} not in game")


def test_opera_game(explained):
    _, report = explained("opera")

    nxb5 = move(report, "10.Nxb5")
    assert nxb5.classification == "brilliant"
    assert "sacrifice" in nxb5.tags

    blunder = move(report, "15...Nxd7")
    assert blunder.classification in ("mistake", "blunder")
    assert "allows-mate" in blunder.tags
    assert "16.Qb8+ Nxb8 17.Rd8#" in blunder.short

    qb8 = move(report, "16.Qb8+")
    assert qb8.classification == "brilliant"
    assert "deflection" in qb8.long

    assert move(report, "16...Nxb8").classification == "forced"

    mate = move(report, "17.Rd8#")
    assert "checkmate" in mate.tags
    assert mate.short.startswith("Checkmate")

    assert report.white.accuracy > report.black.accuracy
    assert report.ending == "White wins by checkmate."


def test_legal_mate(explained):
    _, report = explained("legal")
    assert move(report, "5.Nxe5").classification == "brilliant"
    blunder = move(report, "5...Bxd1")
    assert blunder.classification == "blunder"
    assert "allows-mate" in blunder.tags
    assert "6.Bxf7+ Ke7 7.Nd5#" in blunder.short
    assert move(report, "6...Ke7").classification == "forced"
    assert "checkmate" in move(report, "7.Nd5#").tags


def test_scholars_mate(explained):
    _, report = explained("scholar")
    blunder = move(report, "3...Nf6")
    assert blunder.classification == "blunder"
    assert "allows-mate" in blunder.tags
    assert "4.Qxf7#" in blunder.short
    assert "checkmate" in move(report, "4.Qxf7#").tags


def test_stalemate_blunder(explained):
    _, report = explained("stalemate")
    last = report.moves[-1]
    assert last.ref == "3.Qf7"
    assert last.classification == "blunder"
    assert "stalemate" in last.tags
    assert "winning" in last.short
    # 2.Qe7 still mates, just a move slower than 2.Qg7#.
    slower = move(report, "2.Qe7")
    assert slower.classification == "excellent"
    assert "slower-mate" in slower.tags


def test_underpromotion_avoids_stalemate(explained):
    # The Saavedra position: 6.c8=Q? Rc4+ 7.Qxc4 is stalemate, 6.c8=R! wins.
    _, report = explained("underpromotion")
    rook = move(report, "6.c8=R")
    assert rook.classification in ("best", "great", "brilliant")
    assert "promotion" in rook.tags
    assert rook.short.startswith("White underpromotes to a rook")
    assert "6.c8=Q?" in rook.long and "stalemate" in rook.long


def test_queen_left_en_prise_is_brilliant(explained):
    _, report = explained(CENTURY_FROM_17)
    # A king move out of check that abandons an attacked rook is no sacrifice.
    assert "sacrifice" not in move(report, "17.Kf1").tags
    be6 = move(report, "17...Be6")
    assert be6.classification == "brilliant"
    assert "sacrifice" in be6.tags
    assert "queen" in be6.short
    assert move(report, "18.Bxb6").classification in ("inaccuracy", "mistake", "blunder")


# A club chess.com game (Bishop's Opening), from 19...Qa1+: the check
# skewers king and rook, so 20.Ke2 loses the rook on h1 but doesn't
# sacrifice it -- 20.Kd2 Qxh1 loses it just the same.
SKEWER_FROM_19 = """[White "Alice"]
[Black "Bob"]
[Result "0-1"]
[SetUp "1"]
[FEN "r1b2rk1/p1p2ppp/8/QR2N3/3qP1n1/P2P3N/5PPP/4K2R b K - 0 19"]

19... Qa1+ 20. Ke2 Qxh1 21. Nxg4 Bxg4+ 22. f3 Qxg2+ 0-1
"""


def test_rook_lost_to_a_check_is_no_sacrifice(explained):
    _, report = explained(SKEWER_FROM_19)
    ke2 = move(report, "20.Ke2")
    assert "sacrifice" not in ke2.tags and ke2.classification != "brilliant"
    assert "escapes-check" in ke2.tags
    assert "falls either way" in ke2.short
    assert "no saving the rook on h1" in ke2.long and "loses it too" in ke2.long


def test_every_move_is_explained(explained):
    for name in ("opera", "legal"):
        _, report = explained(name)
        for m in report.moves:
            assert m.short.strip(), m.ref
            assert m.long.strip(), m.ref
            assert m.long[0].isupper() or m.long[0].isdigit(), (m.ref, m.long)
            # Never a template slot such as {players} in what the reader sees.
            assert not PLACEHOLDER.search(m.short + m.long), (m.ref, m.long)
        assert not PLACEHOLDER.search(render_text(report, color=False))


def test_moves_stream_in_order(engine):
    game = read_game((GAMES / "scholar.pgn").read_text())
    streamed = []
    report = explain_game(game, engine=engine, on_move=streamed.append)
    assert [m.ref for m in streamed] == [m.ref for m in report.moves]
    assert streamed[-1].ref == "4.Qxf7#"


def test_perspective(engine):
    game = read_game((GAMES / "scholar.pgn").read_text())
    report = explain_game(game, engine=engine, perspective=chess.BLACK)
    blunder = move(report, "3...Nf6")
    assert "you" in blunder.long.lower()


def test_output_formats(explained):
    game, report = explained("opera")

    text = render_text(report, color=False)
    assert "17.Rd8#" in text and "Brilliant" in text

    markdown = render_markdown(report)
    assert "17.Rd8#" in markdown

    data = json.loads(render_json(report))
    assert len(data["moves"]) == 33
    assert data["moves"][-1]["classification"] == "best"

    annotated = chess.pgn.read_game(io.StringIO(render_pgn(report, game)))
    assert [m.uci() for m in annotated.mainline_moves()] == [m.uci() for m in game.mainline_moves()]
    assert "[%eval" in annotated.next().comment


def test_obvious_reply_is_searched_and_clickable(explained):
    """9...b5?! allows 10.Nxb5; taking back with 10...cxb5 looks natural but fails."""
    _, report = explained("opera")
    m = move(report, "9...b5")
    assert "obvious-reply" in m.tags
    assert "looks natural but fails" in m.long
    side = m.side_lines[0]
    assert side["ply"] == m.ply + 2
    assert side["uci"][0] == "c6b5"


def _white_score(text: str):
    import chess.engine
    if text.startswith("#"):
        return chess.engine.Mate(int(text[1:]))
    return chess.engine.Cp(round(float(text) * 100))


def test_eval_closer_only_when_the_verdict_changes(explained):
    """The "Now X is ..." closer used to end nearly every text."""
    from chess_explainer.scoring import eval_band
    _, report = explained("opera")
    moves = [m for m in report.moves if m.classification not in ("book", "forced")]
    closers = [m for m in moves if " Now " in m.long]
    assert len(closers) < len(moves) * 0.4
    for m in closers:
        before, after = _white_score(m.eval_before), _white_score(m.eval_after)
        assert eval_band(before) != eval_band(after), m.ref


def test_a_check_that_only_delays_the_threat_says_so(explained):
    _, report = explained("century")
    m = move(report, "16...Rfe8+")
    assert "delays 17.Bxb6" in m.short
    assert "stopping" not in m.short
