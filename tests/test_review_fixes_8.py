"""Fixes from the scheduled review of random games (2026-12-22): no Brilliant (or "sacrifice") for a
piece that taking gives straight back, no "luft" for a two-step pawn break, "Leaves the rook hanging"
names the move that takes the rook, and a check that "also hits" a guarded piece only delays a threat."""

import chess
from chess.engine import Cp

from chess_explainer.classify import comes_back_plies
from chess_explainer.explain import Explainer, _MoveExplainer

from tests.test_quick_wins import StubEngine, make_ctx


def _line(board: chess.Board, sans: str) -> list[chess.Move]:
    b, moves = board.copy(), []
    for san in sans.split():
        moves.append(b.parse_san(san))
        b.push(moves[-1])
    return moves


def _after(fen: str, san: str) -> tuple[chess.Board, chess.Board]:
    board = chess.Board(fen)
    after = board.copy()
    after.push_san(san)
    return board, after


# -- a piece that comes straight back is no sacrifice ----------------------------------------------

_NXB4 = "r1bqk2r/pppp1pp1/2n2n1p/b3p3/1PB1P3/N1PPB3/P4PPP/R2QK1NR b KQkq - 0 7"


def test_knight_won_back_with_check_and_a_capture_comes_back():
    # 7...Nxb4 8.cxb4 Bxb4+ 9.Bd2 Bxa3: two pawns and the knight back for the knight.
    board, after = _after(_NXB4, "Nxb4")
    assert comes_back_plies(board, after, _line(after, "cxb4 Bxb4+ Bd2 Bxa3 Qb3 Qe7"), max_k=4) == 4


def test_opera_knight_offer_still_counts_as_a_sacrifice():
    # 10.Nxb5 cxb5 11.Bxb5+ Nbd7 12.O-O-O Rb8 13.Rxd7: back only after a quiet move.
    board, after = _after("rn2kb1r/p3qppp/2p2n2/4p1B1/2B1P3/1QN5/PPP2PPP/R3K2R w KQkq - 0 10", "Nxb5")
    assert comes_back_plies(board, after, _line(after, "cxb5 Bxb5+ Nbd7 O-O-O Rb8 Rxd7"), max_k=4) == 0


# -- luft is a quiet one-step push ------------------------------------------------------------------

_F4 = "1n1qk1nr/r3bp2/ppppb2p/6p1/2P1P3/1P4P1/P3NPBP/RNBQ1RK1 w k - 1 11"


def test_two_step_pawn_break_is_not_luft():
    ctx = make_ctx(_F4, "f2f4", best=Cp(250), played=Cp(250))
    ex = _MoveExplainer(Explainer(engine=StubEngine()), ctx)
    assert not any(r.key == "luft" for r in ex._king_cover_reasons())
