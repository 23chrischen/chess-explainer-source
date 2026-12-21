"""Fixes from the scheduled review of random games (2026-12-21): "keeps the pawn safe" when the
better move still loses it, promotions that cost a piece, "would have restored the balance", no
Brilliant (or "sacrifice") for a piece given for a pawn about to queen, no "sacrifices the knight to
break through" when the piece comes straight back, no king skewer when the checker can be taken,
no "outpost" against a bare king and pawns, and a move that hits the queen says so before the
threat it ignores."""

import chess
from chess.engine import Cp

from chess_explainer.classify import Thresholds, _special
from chess_explainer.engine import EngineLine
from chess_explainer.explain import Explainer, _MoveExplainer, _purpose_clauses
from chess_explainer.language import Voice
from chess_explainer.lines import _describe_with_promotion
from chess_explainer.tactics import line_relations

from tests.test_quick_wins import StubEngine, _better_ctx, line_of, make_ctx


def _ex(ctx, engine=None):
    return _MoveExplainer(Explainer(engine=engine or StubEngine()), ctx)


# -- "keeps the pawn safe" only when it is safe ---------------------------------------------------

_NC1 = "r4rk1/pp2bppp/2n2n2/3qp1B1/3p4/P2P3P/RPP1NPP1/3QK1NR w K - 1 13"


def test_better_move_that_still_loses_the_pawn_does_not_keep_it_safe():
    # 13.Nc1? Qxg2 traps the rook on h1; after 13.Ra1 Qxg2 14.Ng3 the pawn still goes.
    ctx = _better_ctx(_NC1, "e2c1", "a2a1", "d5g2", played=Cp(-666), best=Cp(-332))
    after_best = ctx.board.copy()
    after_best.push(chess.Move.from_uci("a2a1"))
    still = line_of(after_best, "Qxg2 Ng3", Cp(-332))
    clause = _ex(ctx, StubEngine(forced={"d5g2": still}))._avoids_refutation_clause()
    assert clause == "meets 13...Qxg2 with 14.Ng3"


# -- promotions that cost a piece ------------------------------------------------------------------

def test_promotion_that_costs_a_knight_is_one_phrase():
    # 44.a7 Bxc5 45.a8=Q+: not "promotes to a queen and loses a knight".
    text = _describe_with_promotion([chess.QUEEN], [chess.PAWN, chess.KNIGHT], chess.QUEEN)
    assert text == "promotes to a queen for a knight"


def test_promotion_that_also_wins_is_unchanged():
    assert _describe_with_promotion([chess.QUEEN, chess.ROOK], [chess.PAWN], chess.QUEEN) == \
        "promotes to a queen and wins a rook"


# -- missed recaptures -----------------------------------------------------------------------------

def _recapture_ctx(prev_fen, prev_uci, played_uci, best_uci, best, played):
    prev = make_ctx(prev_fen, prev_uci)
    ctx = make_ctx(prev.after.fen(), played_uci, best=best, played=played, other_uci=best_uci)
    ctx.prev = prev
    ctx.classification = "mistake"
    return ctx


def test_missed_recapture_says_it_wins_the_material_back():
    # 16...Bxg5 17.h4?: 17.Nxg5 takes the bishop back. "Restored the balance" read as "made it equal".
    ctx = _recapture_ctx("r4rk1/pp2bppp/2n5/3np1B1/3p4/PN1P1N1P/RPP2P2/4K2R b K - 2 16", "e7g5",
                         "h3h4", "f3g5", best=Cp(-334), played=Cp(-679))
    reason = _ex(ctx)._missed_recapture_reason()
    assert "balance" not in reason.long
    assert reason.long.endswith("17.Nxg5 would have won the material back.")


def test_missed_recapture_when_ahead_claims_no_balance():
    # 29...Rxg2+ 30.Kf3?: 30.Kxg2 wins a whole rook; nothing is "restored".
    ctx = _recapture_ctx("6k1/2p2p1p/p4Q2/P3P3/1P6/N1P3KP/4r1B1/6b1 b - - 2 29", "e2g2",
                         "g3f3", "g3g2", best=Cp(1900), played=Cp(445))
    reason = _ex(ctx)._missed_recapture_reason()
    assert reason.long.endswith("30.Kf3 doesn't take back.")


# -- a piece for a pawn about to queen -------------------------------------------------------------

_NXF2 = "8/2p5/Pk6/1P1K3p/2P1N2b/7P/5p2/8 w - - 0 52"


def _nxf2_ctx():
    ctx = make_ctx(_NXF2, "e4f2", best=Cp(0), played=Cp(0))
    ctx.lines_before = [EngineLine((ctx.move,), Cp(0), 18), EngineLine((chess.Move.from_uci("e4d2"),), Cp(-6), 18)]
    ctx.lines_after = [line_of(ctx.after, "Bxf2 Ke6 Ka5 Kd7", Cp(0))]
    return ctx


def test_knight_for_a_pawn_about_to_queen_is_not_brilliant():
    assert _special(_nxf2_ctx(), Thresholds()) != "brilliant"


def test_knight_for_a_pawn_about_to_queen_says_why():
    text = _ex(_nxf2_ctx()).build()
    assert text.short == "White gives up the knight for the f-pawn, which was about to queen."
    assert "sacrifice" not in text.long


# -- no "sacrifice to break through" when the piece comes straight back ---------------------------

_H3 = "rnbqk2r/ppppbppp/5n2/4p3/2B1P3/2N5/PPPP1PPP/R1BQK1NR w KQkq - 4 4"


def test_fork_trick_is_not_a_sacrifice_to_break_through():
    # 4.h3?! Nxe4 5.Bxf7+ Kxf7 6.Nxe4 d5: the knight is won straight back.
    ctx = make_ctx(_H3, "h2h3", best=Cp(39), played=Cp(-58))
    ctx.lines_after = [line_of(ctx.after, "Nxe4 Bxf7+ Kxf7 Nxe4 d5 Ng3", Cp(-58))]
    r = chess.Move.from_uci("f6e4")
    assert not any("sacrifices" in c for c in _ex(ctx)._refutation_clauses(r))


def test_piece_left_for_good_is_still_a_sacrifice():
    ctx = make_ctx(_H3, "h2h3", best=Cp(39), played=Cp(-58))
    ctx.lines_after = [line_of(ctx.after, "Nxe4 Nxe4 O-O d3 d6 Nf3", Cp(-58))]
    r = chess.Move.from_uci("f6e4")
    assert any("sacrifices the knight" in c for c in _ex(ctx)._refutation_clauses(r))


# -- king skewers -----------------------------------------------------------------------------------

def test_no_skewer_when_the_checking_rook_can_be_taken():
    # 20.Rxc8+ Rxc8: the king never has to move, so the rook on h8 is not exposed.
    board = chess.Board("r1R1k2r/1p4pp/p2q1n2/3pp3/P7/4PN2/2QN1PPP/R5K1 b kq - 0 20")
    assert not [r for r in line_relations(board, chess.WHITE) if r.kind == "skewer"]


def test_skewer_when_the_king_must_move():
    board = chess.Board("2R1k2r/8/8/8/8/8/8/4K3 b k - 1 1")
    assert [r for r in line_relations(board, chess.WHITE) if r.kind == "skewer"]


# -- outposts need enemy pieces ---------------------------------------------------------------------

def test_no_outpost_against_king_and_pawns():
    # 57...Bd4 with White down to king and pawns: "plants the bishop on an outpost" means nothing.
    board = chess.Board("8/8/Pk6/1PpK4/7p/7P/5b2/8 b - - 1 57")
    clauses = _purpose_clauses(board, chess.Move.from_uci("f2d4"), Voice())
    assert not any("outpost" in c for c in clauses)


def test_outpost_still_named_against_pieces():
    board = chess.Board("8/8/Pk6/1PpK4/7p/7P/5b2/6N1 b - - 1 57")
    clauses = _purpose_clauses(board, chess.Move.from_uci("f2d4"), Voice())
    assert any("outpost" in c for c in clauses)


# -- a move that hits the queen says so first ----------------------------------------------------

def test_ignored_threat_lead_names_the_attacked_queen():
    # 21...e4 hits the queen on d3 and lets 22.Nxc7 be: the queen comes first in the headline.
    fen = "5rk1/2p3bp/2np2p1/1N2p2n/8/1qPQ3P/3PNPP1/2B2RK1 b - - 1 21"
    ctx = make_ctx(fen, "e5e4", best=Cp(243), played=Cp(243))
    passed = ctx.board.copy()
    passed.turn = chess.WHITE
    ctx.faced_threat = line_of(passed, "Nxc7 Qb8 Nb5", Cp(100))
    ctx.lines_after = [line_of(ctx.after, "Ned4 Bxd4 Nxd4 exd3 Nxb3", Cp(-243))]
    backfires = line_of(ctx.after, "Nxc7 exd3 Nd4 Nxd4 cxd4", Cp(-815))
    ex = _ex(ctx, StubEngine(forced={"b5c7": backfires}))
    reasons = ex._ignored_threat_reasons()
    assert reasons and reasons[0].short.startswith("Black attacks the queen on d3 and ignores the attack on")
