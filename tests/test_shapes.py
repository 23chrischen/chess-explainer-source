"""Board shapes come with the sentences that show (engine-free)."""

import chess

from chess_explainer.explain import Explainer, Reason
from chess_explainer.shapes import MAX_SHAPES, arrow, board_shapes, circle, file_run, square

from test_quick_wins import make_ctx


def explain(fen: str, uci: str):
    return Explainer().explain(make_ctx(fen, uci))


def test_pin_draws_the_pinning_line_and_circles_the_pinned_piece():
    ex = explain("4k3/8/2n5/8/8/8/8/4KB2 w - - 0 1", "f1b5")
    assert "pin" in ex.tags
    assert arrow(chess.B5, chess.E8) in ex.shapes
    assert circle(chess.C6) in ex.shapes


def test_rook_on_the_open_file_gets_an_arrow_up_the_file():
    ex = explain("1n4k1/pp3ppp/8/8/8/8/PP3PPP/1NR3K1 w - - 0 1", "c1e1")  # minors on: not a rook ending
    assert "open-file" in ex.tags
    assert ex.shapes == [arrow(chess.E1, chess.E8)]


def test_seventh_rank_circles_the_pawns_the_rook_hits():
    ex = explain("r5k1/pp3ppp/8/3p4/8/8/PP3PPP/4R1K1 w - - 0 1", "e1e7")
    assert circle(chess.B7) in ex.shapes and circle(chess.F7) in ex.shapes


def test_passed_pawn_points_at_its_queening_square():
    ex = explain("6k1/5ppp/8/1P6/8/8/5PPP/6K1 w - - 0 1", "b5b6")
    assert ex.shapes == [arrow(chess.B6, chess.B8)]


def test_a_quiet_move_without_such_a_sentence_draws_nothing():
    ex = explain("r1bqk2r/ppp2ppp/2n5/3pP3/3P4/2P5/P4PPP/R1BQKB1R w KQkq - 0 1", "f1d3")
    assert ex.shapes == []


def test_board_shapes_dedupes_and_caps():
    a = Reason("a", 1, "", "", [circle(chess.E4), circle(chess.D4)])
    b = Reason("b", 1, "", "", [circle(chess.E4), square(chess.C5), arrow(chess.A1, chess.A8), circle(chess.H7)])
    shapes = board_shapes([a, b])
    assert len(shapes) == MAX_SHAPES
    assert shapes[:3] == [circle(chess.E4), circle(chess.D4), square(chess.C5)]


def test_file_run_stops_at_the_first_piece():
    board = chess.Board("4k3/4p3/8/8/8/8/8/4R1K1 w - - 0 1")
    assert file_run(board, chess.E1, chess.WHITE) == chess.E7
    assert file_run(chess.Board("4k3/8/8/8/8/8/8/4K2r b - - 0 1"), chess.H1, chess.BLACK) is None
