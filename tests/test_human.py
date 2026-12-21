"""The human-move model (Maia) and the explanations that use it.

The parser, the interface and everything the explainer does with a model are
tested with a stub model; one test runs the real thing when lc0 and the Maia
weights are installed (CHESS_EXPLAINER_LC0 / CHESS_EXPLAINER_MAIA_DIR).
"""

import chess
import chess.engine
import pytest

from chess_explainer.engine import EngineLine
from chess_explainer.explain import Explainer, _MoveExplainer
from chess_explainer.human import (LEVELS, find_human_model, find_lc0, nearest_level, parse_move_stats,
                                   percent, probability_of, weights_file)
from chess_explainer.report import move_report

from test_quick_wins import IMMORTAL_11, StubEngine, line_of, make_ctx

Cp = chess.engine.Cp

LC0_OUTPUT = """\
info string e7e5  (276 ) N:       0 (+ 0) (P: 79.50%) (WL:  -.-----) (D: -.---) (M:  -.-) (Q: -0.10295)
info string g8f6  (161 ) N:       0 (+ 0) (P: 19.50%) (WL:  -.-----) (D: -.---) (M:  -.-) (Q: -0.10295)
info string a7a5  (34  ) N:       0 (+ 0) (P:  1.00%) (WL:  -.-----) (D: -.---) (M:  -.-) (Q: -0.10295)
info string d1h5  (999 ) N:       0 (+ 0) (P: 50.00%) (WL:  -.-----)
bestmove e7e5
"""


class StubHuman:
    """A human model that answers from a table (FEN prefix -> [(uci, p)])."""

    def __init__(self, table=None, level=1500):
        self.level, self.table = level, table or {}

    def predict(self, board):
        rows = self.table.get(board.epd(), [])
        return [(chess.Move.from_uci(u), p) for u, p in rows]

    def close(self):
        pass


def explainer_with(human, fen, uci, reply=None, engine=None, best=Cp(0), played=Cp(0), other_uci="", cls="best"):
    ctx = make_ctx(fen, uci, best=best, played=played, other_uci=other_uci)
    ctx.classification = cls
    if reply is not None:
        ctx.lines_after = [reply]
    return _MoveExplainer(Explainer(engine=engine, human=human), ctx)


# -- parsing and small helpers -------------------------------------------------------------

def test_parse_move_stats_keeps_legal_moves_and_renormalises():
    board = chess.Board("rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1")
    moves = parse_move_stats(LC0_OUTPUT, board)
    # d1h5 is not a legal move for Black here: dropped; the rest sum to 1.
    assert [m.uci() for m, _ in moves] == ["e7e5", "g8f6", "a7a5"]
    assert sum(p for _, p in moves) == pytest.approx(1.0)
    assert moves[0][1] > moves[1][1] > moves[2][1]


def test_parse_move_stats_empty_output():
    assert parse_move_stats("bestmove e2e4\n", chess.Board()) == []


def test_parse_move_stats_castling_written_as_king_takes_rook():
    board = chess.Board("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
    out = "info string e1h1  (1 ) N: 0 (+ 0) (P: 60.00%)\ninfo string a1a2  (2 ) N: 0 (+ 0) (P: 40.00%)\n"
    moves = parse_move_stats(out, board)
    assert chess.Move.from_uci("e1g1") in [m for m, _ in moves]


def test_nearest_level_and_percent():
    assert nearest_level(1480) == 1500 and nearest_level(900) == LEVELS[0] and nearest_level(2500) == LEVELS[-1]
    assert percent(0.982) == "98%" and percent(0.004) == "<1%" and percent(0.999) == ">99%"


def test_probability_of():
    rows = [(chess.Move.from_uci("e2e4"), 0.6), (chess.Move.from_uci("d2d4"), 0.4)]
    assert probability_of(rows, chess.Move.from_uci("d2d4")) == 0.4
    assert probability_of(rows, chess.Move.from_uci("a2a3")) == 0.0


def test_model_is_optional_when_nothing_is_installed(tmp_path, monkeypatch):
    monkeypatch.delenv("CHESS_EXPLAINER_LC0", raising=False)
    assert weights_file(1500, tmp_path) is None
    assert find_human_model(1500, lc0="/nonexistent/lc0", weights_dir=tmp_path) is None
    assert find_lc0("/nonexistent/lc0") is None


def test_weights_file_picks_the_nearest_band(tmp_path):
    (tmp_path / "maia-1500.pb.gz").write_bytes(b"x")
    assert weights_file(1530, tmp_path) == tmp_path / "maia-1500.pb.gz"
    assert weights_file(1100, tmp_path) is None


# -- the real model, when installed ---------------------------------------------------------

def test_real_maia_prefers_e4_at_move_one():
    model = find_human_model(1500)
    if model is None:
        pytest.skip("lc0 / Maia weights not installed")
    try:
        moves = model.predict(chess.Board())
        assert moves[0][0] == chess.Move.from_uci("e2e4")
        assert sum(p for _, p in moves) == pytest.approx(1.0, abs=0.01)
        assert model.predict(chess.Board()) is moves  # second call is cached
        assert model.predict(chess.Board("7k/8/8/8/8/8/8/K1Q5 w - - 0 1")) != []
        assert model.predict(chess.Board("k7/8/1K6/8/8/8/8/7Q w - - 0 1").copy()) is not None
    finally:
        model.close()


# -- the level lens ---------------------------------------------------------------------------

AFTER_E4 = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq -"


def test_common_slip_is_called_out():
    human = StubHuman({chess.Board(IMMORTAL_11).epd(): [("c6b5", 0.50), ("h7h5", 0.10)]})
    ex = explainer_with(human, IMMORTAL_11, "c6b5", best=Cp(21), played=Cp(-145), other_uci="h7h5", cls="mistake")
    assert ex._played_probability() == 0.5
    assert ex._level_lens_text() == "50% of players around 1500 would play 11...cxb5 here, so this is a common slip."


def test_rare_find_is_called_out():
    human = StubHuman({chess.Board().epd(): [("e2e4", 0.5), ("d2d4", 0.04)]})
    ex = explainer_with(human, chess.STARTING_FEN, "d2d4", cls="brilliant")
    assert ex._level_lens_text() == "Only 4% of players around 1500 would find 1.d4."


def test_no_lens_for_ordinary_moves_book_or_without_a_model():
    human = StubHuman({chess.Board().epd(): [("e2e4", 0.5), ("d2d4", 0.3)]})
    assert explainer_with(human, chess.STARTING_FEN, "d2d4", cls="best")._level_lens_text() == ""
    assert explainer_with(human, chess.STARTING_FEN, "d2d4", cls="book")._level_lens_text() == ""
    assert explainer_with(None, chess.STARTING_FEN, "d2d4", cls="brilliant")._level_lens_text() == ""
    assert explainer_with(None, chess.STARTING_FEN, "d2d4", cls="brilliant")._played_probability() is None


# -- the line a human would play -----------------------------------------------------------------

def _line_setup(likely_score, p=0.62, cls="mistake"):
    """1...cxb5? 2.h4 then ...: the model prefers a different defence from the engine's."""
    board = chess.Board(IMMORTAL_11)
    board.push_san("cxb5")
    reply = line_of(board, "h4 Qg6 Nd4", Cp(145))
    first = {board.epd(): [("h2h4", 0.9)]}
    board.push_san("h4")
    likely = board.parse_san("Qxg4")
    human = StubHuman({**first, board.epd(): [(likely.uci(), p), ("g5g6", 0.2)]})
    forced = line_of(board, "Qxg4 Bd2", likely_score)
    engine = StubEngine(forced={likely.uci(): forced})
    ex = explainer_with(human, IMMORTAL_11, "c6b5", reply=reply, engine=engine, best=Cp(21), played=Cp(-145),
                        other_uci="h7h5", cls=cls)
    return ex


def test_human_line_shown_when_nearly_as_good():
    ex = _line_setup(Cp(150))  # White's view: within 0.05 of the engine's +1.45
    line, ucis, note = ex._human_line()
    assert line.startswith("12.h4 Qxg4") and ucis[:2] == ["h2h4", "g5g4"]
    assert note == ("62% of players around 1500 would play 12...Qxg4; the engine's toughest defence is 12...Qg6.")
    assert "human-line" in ex.tags


def test_human_line_not_shown_when_the_likely_move_is_clearly_worse():
    ex = _line_setup(Cp(900))
    assert ex._human_line() == ("", [], "")


def test_human_line_labels_the_engine_move_for_the_side_that_is_not_defending():
    # Good move: the opponent is the defender, so a deviation by *us* is "strongest continuation".
    board = chess.Board(IMMORTAL_11)
    board.push_san("h5")
    reply = line_of(board, "h3 Qg6 Ba4", Cp(21))
    first = {board.epd(): [("h2h3", 0.9)]}
    board.push_san("h3")
    likely = board.parse_san("Qxg4")
    human = StubHuman({**first, board.epd(): [(likely.uci(), 0.6)]})
    engine = StubEngine(forced={likely.uci(): line_of(board, "Qxg4 Bd2", Cp(25))})
    ex = explainer_with(human, IMMORTAL_11, "h7h5", reply=reply, engine=engine, best=Cp(21), cls="best")
    assert "strongest continuation" in ex._human_line()[2]


def test_human_line_needs_a_model_and_an_engine():
    ex = _line_setup(Cp(150))
    ex.parent.human = None
    assert ex._human_line() == ("", [], "")


def test_human_line_ignores_unlikely_moves():
    ex = _line_setup(Cp(150), p=0.25)  # below the 40% bar
    assert ex._human_line() == ("", [], "")


# -- obvious reply with a model -------------------------------------------------------------------

def test_obvious_reply_uses_the_moves_people_play():
    board = chess.Board()
    for san in "e4 e5 Nf3 d6 d4 Bg4 dxe5 Bxf3 Qxf3 dxe5 Bc4 Nf6 Qb3 Qe7 Nc3 c6 Bg5".split():
        board.push_san(san)
    fen = board.fen()
    board.push_san("b5")
    reply = line_of(board, "Nxb5 Qb4+ Qxb4", Cp(300))
    board.push_san("Nxb5")
    popular = line_of(board, "cxb5 Bxb5+ Nbd7 O-O-O", Cp(514))
    # A move that is not a rule-based "natural" reply but very popular:
    human = StubHuman({board.epd(): [("c6b5", 0.57), ("e7b4", 0.2)]})
    engine = StubEngine(forced={"c6b5": popular})
    ex = explainer_with(human, fen, "b7b5", reply=reply, engine=engine, played=Cp(-300), cls="inaccuracy")
    text = ex._obvious_reply_text()
    assert text.startswith("57% of players around 1500 would answer 10...cxb5, but it fails: 10...cxb5 11.Bxb5+")
    assert ex.side_lines and ex.side_lines[0][2][0] == "c6b5"


def _recapture_setup(rows):
    """10...cxb5 is the rule-based natural reply (taking back) and it loses."""
    board = chess.Board()
    for san in "e4 e5 Nf3 d6 d4 Bg4 dxe5 Bxf3 Qxf3 dxe5 Bc4 Nf6 Qb3 Qe7 Nc3 c6 Bg5".split():
        board.push_san(san)
    fen = board.fen()
    board.push_san("b5")
    reply = line_of(board, "Nxb5 Qb4+ Qxb4", Cp(300))
    board.push_san("Nxb5")
    losing = line_of(board, "cxb5 Bxb5+ Nbd7 O-O-O", Cp(514))
    engine = StubEngine(forced={u: losing for u, _ in rows})
    human = StubHuman({board.epd(): rows})
    return explainer_with(human, fen, "b7b5", reply=reply, engine=engine, played=Cp(-300), cls="inaccuracy")


def test_obvious_reply_needs_people_to_play_it():
    # Taking back is the rule's natural reply, but under 1% of players would: no note.
    ex = _recapture_setup([("e7b4", 0.74), ("f6d5", 0.2), ("c6b5", 0.004)])
    assert ex._obvious_reply_text() == "" and not ex.side_lines


def test_obvious_reply_below_a_quarter_only_when_it_is_the_top_choice():
    assert _recapture_setup([("e7b4", 0.30), ("c6b5", 0.20)])._obvious_reply_text() == ""
    text = _recapture_setup([("c6b5", 0.20), ("e7b4", 0.18)])._obvious_reply_text()
    assert text.startswith("20% of players around 1500 would answer 10...cxb5, but it fails")
    text = _recapture_setup([("e7b4", 0.45), ("c6b5", 0.25)])._obvious_reply_text()
    assert text.startswith("25% of players around 1500 would answer 10...cxb5")


# -- report plumbing -----------------------------------------------------------------------------

def test_report_carries_the_human_fields():
    human = StubHuman({chess.Board().epd(): [("e2e4", 0.5), ("d2d4", 0.04)]}, level=1500)
    ctx = make_ctx(chess.STARTING_FEN, "d2d4", played=Cp(10))
    ctx.classification = "brilliant"
    after_d4 = chess.Board(chess.STARTING_FEN)
    after_d4.push_san("d4")
    ctx.lines_after = [line_of(after_d4, "d5 c4", Cp(10))]
    exp = Explainer(engine=StubEngine(), human=human).explain(ctx)
    assert exp.played_probability == 0.04
    assert "Only 4% of players around 1500 would find 1.d4." in exp.long
    report = move_report(ctx, exp)
    assert report.played_probability == 0.04 and report.human_line == exp.human_line


def test_explainer_without_a_model_has_no_human_fields():
    ctx = make_ctx(chess.STARTING_FEN, "d2d4", played=Cp(10))
    ctx.classification = "best"
    exp = Explainer(engine=StubEngine()).explain(ctx)
    assert exp.played_probability is None and exp.human_line == "" and exp.human_note == ""


# -- hard finds: good moves few players at the level would play ---------------------------------

STALEMATE_TRAP = "4Q3/7k/8/2p3Q1/2P3Pp/2P4P/Pp3P2/2K5 w - - 0 36"  # 36.Kxb2?? stalemates


def hard_find_explainer(common_p=0.72, played_p=0.01, common_score=Cp(0)):
    board = chess.Board(STALEMATE_TRAP)
    human = StubHuman({board.epd(): [("c1b2", common_p), ("c1d2", played_p)]})
    engine = StubEngine(forced={"c1b2": EngineLine((chess.Move.from_uci("c1b2"),), common_score, 18)})
    return explainer_with(human, STALEMATE_TRAP, "c1d2", engine=engine, best=chess.engine.Mate(3),
                          played=chess.engine.Mate(3))


def test_a_rare_move_where_the_usual_one_throws_the_win_away_is_a_hard_find():
    ex = hard_find_explainer()
    find = ex._hard_find()
    assert find is not None and "hard-find" in ex.tags
    assert ex._hard_find_text(find) == ("Only 1% of players around 1500 would find 36.Kd2. Most would play 36.Kxb2, "
                                        "after which White would be equal instead of winning.")


def test_no_hard_find_when_the_move_is_common_or_the_usual_move_is_nearly_as_good():
    assert hard_find_explainer(played_p=0.20)._hard_find() is None
    assert hard_find_explainer(common_score=chess.engine.Mate(4))._hard_find() is None
    assert explainer_with(None, STALEMATE_TRAP, "c1d2", engine=StubEngine())._hard_find() is None


def test_hard_finds_join_the_key_moments_and_the_summary():
    ex = hard_find_explainer()
    exp = ex._finish([], negative=False)
    assert "hard-find" in exp.tags
    assert exp.short.endswith("Few players around 1500 would find it.")
    assert "Most would play 36.Kxb2" in exp.long
    from chess_explainer.report import _key_moments
    report = move_report(ex.ctx, exp)
    assert _key_moments([ex.ctx], [report]) == [0]
    assert _key_moments([ex.ctx], [move_report(ex.ctx, Explainer().explain(ex.ctx))]) == []
