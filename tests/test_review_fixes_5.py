"""Fixes from the first scheduled review of new games (2026-12-19): taking a piece that was left
en prise is no Great move, a piece put where it is taken is the headline, a mate threat is not
"and loses a rook", a move that guards the target does not "ignore" the threat, and
"no of your pawn"."""

import chess
from chess.engine import Cp

from chess_explainer.classify import Thresholds, _special
from chess_explainer.explain import Explainer, ThreatInfo, _MoveExplainer
from chess_explainer.lines import exchange, play_line
from chess_explainer.engine import EngineLine
from chess_explainer.language import Voice

from tests.test_quick_wins import StubEngine, line_of, make_ctx
from tests.test_review_fixes_4 import _chain


def _only_move(fen, uci, other_uci, score, other_score):
    """A context where ``uci`` is far ahead of the next-best ``other_uci`` (mover's view)."""
    ctx = make_ctx(fen, uci)
    sign = 1 if ctx.board.turn == chess.WHITE else -1
    ctx.lines_before = [EngineLine((ctx.move,), Cp(sign * score), 18),
                        EngineLine((chess.Move.from_uci(other_uci),), Cp(sign * other_score), 18)]
    ctx.best_score = ctx.played_score = Cp(score)
    return ctx


# -- no Great for taking what was left en prise ---------------------------------------------------

def test_taking_a_defended_queen_with_a_bishop_is_not_great():
    # 2...Bg4 3.d4?? Bxd1: "The only move that keeps a winning position" for the obvious capture.
    ctx = _only_move("rn1qkbnr/ppp1pppp/8/3P4/3P2b1/8/PPP2PPP/RNBQKBNR b KQkq - 0 3", "g4d1", "g8f6", 551, -78)
    assert _special(ctx, Thresholds()) is None


def test_winning_the_exchange_by_taking_a_defended_rook_is_not_great():
    # 42...Rd8?? 43.Bxd8+: the rook stepped where the bishop takes it.
    ctx = _only_move("3r4/1BB1kppp/p7/1p2KP2/1P6/8/8/8 w - - 3 43", "c7d8", "b7a6", 525, 78)
    assert _special(ctx, Thresholds()) is None


def test_an_only_move_that_takes_nothing_can_still_be_great():
    ctx = _only_move("3r2k1/1b3ppp/p7/1p6/1P1B4/P4P2/3K1R1P/5B2 w - - 4 26", "d2e3", "d4c5", 0, -300)
    assert _special(ctx, Thresholds()) == "great"


# -- a piece put where it is taken ----------------------------------------------------------------

def test_hung_bishop_is_the_headline_not_the_missed_recapture():
    # 1.e4 d5 2.exd5 Bg4?? 3.Qxg4: "Doesn't recapture" hid that the bishop was simply lost.
    *_, ctx = _chain("rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2", "exd5 Bg4")
    ctx.lines_before = [EngineLine((chess.Move.from_uci("d8d5"),), Cp(75), 18)]
    ctx.best_score, ctx.played_score = Cp(-75), Cp(-579)
    ctx.classification = "blunder"
    ctx.lines_after = [line_of(ctx.after, "Qxg4 Nf6 Qb4 Qxd5", Cp(579))]
    text = _MoveExplainer(Explainer(engine=StubEngine()), ctx).build()
    assert text.short == "Hangs the bishop: 3.Qxg4 wins it."
    assert "doesn't take back" in text.long


def test_rook_put_where_a_bishop_takes_it():
    # 42...Rd8?? 43.Bxd8+ Kxd8: "Allows 43.Bxd8+, and your opponent loses the exchange" said nothing
    # about the rook stepping onto a square the bishop covers.
    ctx = make_ctx("8/1BB1kppp/p2r4/1p2KP2/1P6/8/8/8 b - - 2 42", "d6d8", best=Cp(-601), played=Cp(-525),
                   other_uci="d6d7")
    ctx.classification = "blunder"
    ctx.lines_after = [line_of(ctx.after, "Bxd8+ Kxd8 Kd6 h5 Bxa6", Cp(525))]
    text = _MoveExplainer(Explainer(engine=StubEngine()), ctx).build()
    assert text.short == "Puts the rook on d8, where 43.Bxd8+ takes it."
    assert "the bishop on c7 can take it" in text.long


# -- a mate threat is the headline, the rook given to stop it is not ------------------------------

def test_allowed_mate_threat_headline_leaves_out_the_material():
    # 30.Be3?? Bc6 threatens 31...Ra1+ 32.Bc1 Rxc1#; 31.Rh8+ Kxh8 gives up the rook to stop it.
    fen = "R7/P4ppk/7p/1bp5/5B2/6P1/r4P1P/6K1 w - - 1 30"
    ctx = make_ctx(fen, "f4e3", best=Cp(2), played=Cp(-508), other_uci="a8c8")
    ctx.classification = "blunder"
    ctx.lines_after = [line_of(ctx.after, "Bc6 Rh8+ Kxh8 Kf1 Bxa8", Cp(-508))]
    after_reply = ctx.after.copy()
    after_reply.push_san("Bc6")
    null = after_reply.copy()
    null.push(chess.Move.null())
    threat = line_of(null, "Ra1+ Bc1 Rxc1#", chess.engine.Mate(-3))  # White-POV score: Black mates
    text = _MoveExplainer(Explainer(engine=StubEngine(threat_line=threat)), ctx).build()
    assert text.short == "Allows 30...Bc6, which threatens a forced mate: 31...Ra1+ 32.Bc1 Rxc1#."
    assert "Stopping it costs material: after 30...Bc6 31.Rh8+ Kxh8" in text.long


# -- guarding the target is not "ignoring" the threat ---------------------------------------------

def test_guarding_the_target_is_not_ignoring_the_threat():
    # 26.Ke3 guards the bishop on d4 that 26...Ne6 aims at.
    fen = "3r2k1/1b3ppp/p7/1p6/1P1B1n2/P4P2/3K1R1P/5B2 w - - 4 26"
    ctx = make_ctx(fen, "d2e3")
    threat_board = ctx.board.copy()
    threat_board.push(chess.Move.null())
    tline = line_of(threat_board, "Ne6 Kc3 Nxd4", Cp(-300))
    ex = _MoveExplainer(Explainer(engine=StubEngine()), ctx)
    t = ThreatInfo(chess.BLACK, threat_board, tline, play_line(threat_board, list(tline.pv), chess.BLACK),
                   exchange(threat_board, tline.move), 0.2)
    assert ex._newly_guarded_victim(t) == "the bishop on d4"


def test_a_move_elsewhere_guards_nothing():
    fen = "3r2k1/1b3ppp/p7/1p6/1P1B1n2/P4P2/3K1R1P/5B2 w - - 4 26"
    ctx = make_ctx(fen, "h2h4")
    threat_board = ctx.board.copy()
    threat_board.push(chess.Move.null())
    tline = line_of(threat_board, "Ne6 Kc3 Nxd4", Cp(-300))
    ex = _MoveExplainer(Explainer(engine=StubEngine()), ctx)
    t = ThreatInfo(chess.BLACK, threat_board, tline, play_line(threat_board, list(tline.pv), chess.BLACK),
                   exchange(threat_board, tline.move), 0.2)
    assert ex._newly_guarded_victim(t) == ""


# -- "no of your pawn" ----------------------------------------------------------------------------

def test_no_pawn_wording_for_you_and_for_a_colour():
    ctx = make_ctx(chess.STARTING_FEN, "g2g3")
    ex = _MoveExplainer(Explainer(engine=StubEngine(), voice=Voice(chess.WHITE)), ctx)
    assert ex._no_pawn_of(chess.WHITE) == "none of your pawns"
    assert ex._no_pawn_of(chess.BLACK) == "no black pawn"
