"""Fixes from the scheduled review of random games (2026-12-20): a piece won straight back is no
Brilliant sacrifice, a capture that loses the capturing piece leads over a missed pawn run, no
"outpost" on a square the piece is taken on at once, no early-queen note when the better move is a
queen move too, "It gives check." said once, en passant victims, missed captures that win far more
than the piece taken, and "wins a knight" for a capture that nets a pawn."""

import chess
from chess.engine import Cp

from chess_explainer.board_tools import captured_square
from chess_explainer.classify import Thresholds, _special, find_sacrifice
from chess_explainer.engine import EngineLine
from chess_explainer.explain import Explainer, _MoveExplainer, _drop_repeated_check

from tests.test_quick_wins import StubEngine, line_of, make_ctx


def _build(ctx):
    return _MoveExplainer(Explainer(engine=StubEngine()), ctx).build()


# -- a piece won straight back is no sacrifice ----------------------------------------------------

def test_knight_won_straight_back_is_not_brilliant():
    # 16...Ne5 17.dxe5 Rxd3: the d-file opens and the bishop on d3 goes, so the knight is not given up.
    fen = "3rr3/ppp2k1p/2n3p1/5b2/3PN2P/2PBbPP1/PP2N3/R3K2R b KQ - 0 16"
    ctx = make_ctx(fen, "c6e5")
    ctx.lines_before = [EngineLine((ctx.move,), Cp(0), 18), EngineLine((chess.Move.from_uci("c6e7"),), Cp(239), 18)]
    ctx.best_score = ctx.played_score = Cp(0)
    ctx.lines_after = [line_of(ctx.after, "dxe5 Rxd3 Nf4 Rxd1+", Cp(0))]
    assert find_sacrifice(ctx.board, ctx.move) is not None  # the knight is en prise...
    assert _special(ctx, Thresholds()) == "great"           # ...but only for a moment


def test_knight_left_for_good_is_still_brilliant():
    # Same offer, but the reply takes it and keeps it: still a real sacrifice.
    fen = "3rr3/ppp2k1p/2n3p1/5b2/3PN2P/2PBbPP1/PP2N3/R3K2R b KQ - 0 16"
    ctx = make_ctx(fen, "c6e5")
    ctx.lines_before = [EngineLine((ctx.move,), Cp(0), 18), EngineLine((chess.Move.from_uci("c6e7"),), Cp(239), 18)]
    ctx.best_score = ctx.played_score = Cp(0)
    ctx.lines_after = [line_of(ctx.after, "dxe5 Kg8 Kf1 Kg7", Cp(0))]
    assert _special(ctx, Thresholds()) == "brilliant"


# -- a capture that loses the capturing piece -----------------------------------------------------

def test_bad_capture_leads_over_a_missed_pawn_run():
    # 26...Bxd4?? 27.Bxd4: the bishop goes for a pawn. "Misses 26...Bh6, after which the c-pawn
    # reaches c2" was true but not why the move lost.
    fen = "5k2/4p1bp/1q4p1/1P1b4/1QpPp3/4P3/1B4PP/6K1 b - - 2 26"
    ctx = make_ctx(fen, "g7d4", best=Cp(460), played=Cp(-16))
    ctx.lines_before = [line_of(ctx.board, "Bh6 Bc1 c3 h4 c2", Cp(-460))]
    ctx.classification = "blunder"
    ctx.lines_after = [line_of(ctx.after, "Bxd4 Qd6 Qc3 Ke8", Cp(16))]
    text = _build(ctx)
    assert text.short == "Takes the pawn, but the bishop is lost to 27.Bxd4."


# -- no outpost on a square the piece is taken on --------------------------------------------------

def test_no_outpost_when_the_knight_is_taken_at_once():
    # 19.Ne5+ Nxe5: "plants the knight on a strong outpost" when it is exchanged on the spot.
    fen = "q6r/p2n1k2/4p2p/5pp1/3P4/2P2NP1/PP4PP/4RRK1 w - - 2 19"
    ctx = make_ctx(fen, "f3e5", best=Cp(-370), played=Cp(-373))
    ctx.lines_after = [line_of(ctx.after, "Nxe5 Rxe5 Qb7", Cp(-373))]
    text = _build(ctx)
    assert "outpost" not in text.short + text.long


# -- principle notes the better move breaks too ---------------------------------------------------

_QUEEN_FEN = "r1bqkbnr/2p2ppp/p1Np4/8/4P3/8/PPPP1PPP/RNBQK2R b KQkq - 0 6"


def test_no_early_queen_note_when_the_better_move_is_a_queen_move():
    # 6...Qf6? when 6...Qg5 was better: "Developing the queen before the minor pieces" blames both.
    ctx = make_ctx(_QUEEN_FEN, "d8f6", best=Cp(-95), played=Cp(-268), other_uci="d8g5")
    ctx.classification = "mistake"
    ctx.lines_after = [line_of(ctx.after, "d4 Ne7 Na5", Cp(268))]
    assert "Developing the queen" not in _build(ctx).long


def test_early_queen_note_stays_when_the_better_move_develops():
    ctx = make_ctx(_QUEEN_FEN, "d8f6", best=Cp(-95), played=Cp(-268), other_uci="c8b7")
    ctx.classification = "mistake"
    ctx.lines_after = [line_of(ctx.after, "d4 Ne7 Na5", Cp(268))]
    assert "Developing the queen" in _build(ctx).long


# -- "It gives check." once -----------------------------------------------------------------------

def test_repeated_check_sentence_is_dropped():
    text = ("25.Rxa7+ gives check, which only delays 25...Qxc3: the threat is still there once your "
            "opponent has answered. It gives check. The engine slightly prefers 25.Rc5.")
    assert _drop_repeated_check(text) == (
        "25.Rxa7+ gives check, which only delays 25...Qxc3: the threat is still there once your "
        "opponent has answered. The engine slightly prefers 25.Rc5.")
    alone = "21.Re4+ puts the rook on the open file. It gives check."
    assert _drop_repeated_check(alone) == alone


# -- missed captures ------------------------------------------------------------------------------

def test_captured_square_en_passant():
    board = chess.Board("2krb2r/pp5p/2pp2pN/4npP1/4PN2/1B6/PPP3P1/2KR1R2 w - f6 0 25")
    assert captured_square(board, chess.Move.from_uci("g5f6")) == chess.F5
    assert captured_square(board, chess.Move.from_uci("e4f5")) == chess.F5


def test_missed_en_passant_names_the_pawn():
    # 25.Nd3?! "Misses 25.gxf6, winning the f6-square": the pawn taken stands on f5.
    fen = "2krb2r/pp5p/2pp2pN/4npP1/4PN2/1B6/PPP3P1/2KR1R2 w - f6 0 25"
    ctx = make_ctx(fen, "f4d3", best=Cp(618), played=Cp(476))
    ctx.lines_before = [line_of(ctx.board, "gxf6 Bd7 f7 Kb8 Rxd6", Cp(618))]
    ctx.classification = "inaccuracy"
    ctx.lines_after = [line_of(ctx.after, "Nxd3+ cxd3 d5", Cp(476))]
    text = _build(ctx)
    assert "f6-square" not in text.short + text.long
    assert "the pawn on f5 en passant" in text.short


def test_missed_capture_that_wins_a_rook_is_not_told_as_a_pawn():
    # 22.Nh6?! "Misses 22.Nxd6+, winning the pawn on d6": the fork that follows wins a rook.
    fen = "2kr3r/pp1b1p1p/2pp2p1/5NP1/2B1PNn1/8/PPP3P1/2KR3R w - - 0 22"
    ctx = make_ctx(fen, "f5h6", best=Cp(591), played=Cp(395))
    ctx.lines_before = [line_of(ctx.board, "Nxd6+ Kb8 Nxf7 Nf2 Nxh8 Rxh8", Cp(591))]
    ctx.classification = "inaccuracy"
    ctx.lines_after = [line_of(ctx.after, "Ne5 Bb3", Cp(395))]
    text = _build(ctx)
    assert "winning the pawn on d6" not in text.short
    assert "rook" in text.short


def test_capture_that_nets_a_pawn_is_not_told_as_winning_a_knight():
    # 13...Ne4?! 14.Bxe4 dxe4 15.Ne5 ... 16.Nxe4: a pawn up, not a knight.
    fen = "rn1qk2r/pp3p2/4pn1p/3p2p1/3P4/2PB1NP1/PP1N2PP/R4RK1 b kq - 0 13"
    ctx = make_ctx(fen, "f6e4", best=Cp(566), played=Cp(440), other_uci="f6d7")
    ctx.classification = "inaccuracy"
    ctx.lines_after = [line_of(ctx.after, "Bxe4 dxe4 Ne5 f5 Nxe4 Na6", Cp(-440))]
    assert _build(ctx).short == "Allows 14.Bxe4, which wins a pawn."


def test_capture_that_nets_a_pawn_names_the_piece_it_takes():
    # 14.Nxe4 "wins a pawn — it was attacked twice": "it" read as the pawn.
    fen = "rn1qk2r/pp3p2/4p2p/3p2p1/3Pn3/2PB1NP1/PP1N2PP/R4RK1 w kq - 1 14"
    ctx = make_ctx(fen, "d2e4", best=Cp(-440), played=Cp(-449))
    ctx.lines_after = [line_of(ctx.after, "dxe4 Bxe4 Nd7", Cp(-449))]
    text = _build(ctx)
    assert "the knight on e4 was attacked twice" in text.short
