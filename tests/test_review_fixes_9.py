"""Fixes from the review of five more random games (2026-12-22, second run): a punishing line runs on
past a recapture until the piece is really won, a piece pinned to its king is "pinned", not
"trapped", a recapture that also wins the queen says so, and a sacrifice that trades queens leads to
a winning endgame, not "a decisive attack"."""

import chess
from chess.engine import Cp

from chess_explainer.explain import Explainer, motif_phrase
from chess_explainer.lines import play_line, point_plies
from chess_explainer.tactics import trapped_pieces

from tests.test_quick_wins import line_of, make_ctx


def _line(board: chess.Board, sans: str) -> list[chess.Move]:
    b, moves = board.copy(), []
    for san in sans.split():
        moves.append(b.parse_san(san))
        b.push(moves[-1])
    return moves


def test_line_runs_past_the_recapture_to_the_retake():
    # 13...Bxg5+ 14.Nxg5 Qxg5+: stopping at 14.Nxg5 shows an even trade.
    board = chess.Board("rn1qr1k1/pp2bppp/8/6B1/2PPp1b1/2Q2N2/P1P2PPP/2KR1B1R b - - 1 13")
    outcome = play_line(board, _line(board, "Bxg5+ Nxg5 Qxg5+ Kb1"), chess.BLACK)
    assert point_plies(outcome) == 3


def test_plain_capture_point_is_unchanged():
    board = chess.Board("4k3/8/8/3p4/8/8/8/3QK3 w - - 0 1")
    outcome = play_line(board, _line(board, "Qxd5 Kf8 Qd8+"), chess.WHITE)
    assert point_plies(outcome) == 1


_BF4 = "1k1r1b1r/pp3ppp/3q4/8/3nQB2/5P2/PP2BP1P/R4RK1 w - - 1 17"


def test_queen_pinned_to_the_king_is_not_trapped():
    # 16.Bf4 pins the queen on d6 to the king on b8: 17.Qxd4 wins the knight because the queen
    # can't take back, not because it is "trapped".
    board = chess.Board(_BF4)
    after = board.copy()
    after.push_san("Qxd4")
    assert chess.D6 not in trapped_pieces(after, chess.BLACK)
    assert "trapping" not in motif_phrase(board, board.parse_san("Qxd4"))


_BXC5 = "2rq1rk1/p2Qbppp/2n5/1pN4b/4PP2/2P5/PPBN2PP/R1B2RK1 b - - 0 20"


def test_recapture_with_check_that_also_wins_the_queen():
    # 20.Qxd7 Bxc5+ 21.Kh1 Qxd7: the knight comes back, and the queen falls too.
    prev = make_ctx("2rq1rk1/p2nbppp/2nQ4/1pN4b/4PP2/2P5/PPBN2PP/R1B2RK1 w - - 1 20", "d6d7")
    prev2 = make_ctx("2rq1rk1/p2n1ppp/2nQ4/1pN4b/4PP1b/2P5/PPBN2PP/R1B2RK1 b - - 0 19", "h4e7")
    prev3 = make_ctx("2rq1rk1/p2n1ppp/2nQ4/1pp4b/4PP1b/1NP5/PPBN2PP/R1B2RK1 w - - 1 19", "b3c5")
    prev.prev, prev2.prev = prev2, prev3
    ctx = make_ctx(_BXC5, "e7c5", best=Cp(-640), played=Cp(-640))
    ctx.prev = prev
    ctx.classification = "best"
    ctx.lines_after = [line_of(ctx.after, "Kh1 Qxd7 Nf3", Cp(-640))]
    ex = Explainer().explain(ctx)
    assert "then 21...Qxd7 takes the queen" in ex.short


def test_sacrifice_into_a_queenless_ending_is_not_an_attack():
    board = chess.Board("5Q2/5Rbk/6p1/8/P7/2q3PP/7K/8 w - - 7 37")
    ctx = make_ctx(board.fen(), "f7g7", best=Cp(700), played=Cp(700))
    from chess_explainer.explain import _MoveExplainer
    ex = _MoveExplainer(Explainer(), ctx)
    text = ex._acceptance_consequence(line_of(ctx.after, "Qxg7 Qxg7+ Kxg7 a5 Kf6 a6", Cp(700)))
    assert "winning endgame" in text and "attack" not in text


def test_checking_capture_by_the_same_piece_counts_the_whole_haul():
    from chess_explainer.explain import _checking_capture_goes_on
    board = chess.Board()
    for san in "e4 e5 f4 c5 f5".split():
        board.push_san(san)
    queen_run = play_line(board, _line(board, "Qh4+ Ke2 Qxe4+ Kf2 Qxf5+ Ke1"), chess.BLACK)
    assert _checking_capture_goes_on(queen_run)
    other_piece = play_line(board, _line(board, "Qh4+ Ke2 Qxe4+ Kf2 d5"), chess.BLACK)
    assert not _checking_capture_goes_on(other_piece)
