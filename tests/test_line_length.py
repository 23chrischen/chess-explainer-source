"""Lines end like a puzzle: once the point is made and the side with the idea
no longer has a single good move."""

import chess
from chess.engine import Cp

from chess_explainer.engine import EngineLine
from chess_explainer.lines import play_line, point_plies

from test_quick_wins import StubEngine, explainer_for, line_of

QUIET = "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"
ROOK = "4k3/8/8/7r/8/8/8/3QK3 w - - 0 1"  # the rook on h5 hangs to the queen


def moves(fen, sans):
    return list(line_of(chess.Board(fen), sans, Cp(0)).pv)


def test_point_is_where_the_material_is_taken():
    o = play_line(chess.Board(ROOK), moves(ROOK, "Kf1 Kf8 Qxh5 Kg7 Kg2 Kf6"), chess.WHITE)
    assert point_plies(o) == 3


def test_a_quiet_line_makes_no_material_point():
    o = play_line(chess.Board(QUIET), moves(QUIET, "Bb5 a6 Ba4 Nf6 O-O Be7"), chess.WHITE)
    assert point_plies(o) == 0


def test_a_mate_is_its_own_point():
    start = chess.Board().fen()
    o = play_line(chess.Board(), moves(start, "e4 e5 Bc4 Nc6 Qh5 Nf6 Qxf7#"), chess.WHITE)
    assert point_plies(o) == 7


def _explainer(engine=None):
    board = chess.Board(QUIET)
    board.push_san("Bb5")
    reply = line_of(board, "a6", Cp(0))
    return explainer_for(QUIET, "f1b5", reply, engine)


def test_quiet_line_stops_after_the_move_and_its_reply():
    ex = _explainer()
    assert ex._shown_plies(chess.Board(QUIET), moves(QUIET, "Bb5 a6 Ba4 Nf6 O-O Be7 Re1 b5"), chess.WHITE) == 2


def test_line_goes_on_through_the_material_won():
    ex = _explainer()
    assert ex._shown_plies(chess.Board(ROOK), moves(ROOK, "Kf1 Kf8 Qxh5 Kg7 Kg2 Kf6"), chess.WHITE) == 4


def test_line_goes_on_while_there_is_only_one_good_move():
    pv = moves(QUIET, "Bb5 a6 Ba4 Nf6 O-O Be7 Re1 b5")
    board = chess.Board(QUIET)
    for m in pv[:2]:
        board.push(m)
    alt = board.parse_san("Bxc6")
    top = {board.epd(): [EngineLine((pv[2],), Cp(300), 14), EngineLine((alt,), Cp(0), 14)]}
    ex = _explainer(StubEngine(top=top))
    assert ex._shown_plies(chess.Board(QUIET), pv, chess.WHITE) == 4  # Ba4 forced, then O-O is not


def test_line_stops_when_the_engine_now_prefers_another_move():
    pv = moves(QUIET, "Bb5 a6 Ba4 Nf6 O-O Be7")
    board = chess.Board(QUIET)
    for m in pv[:2]:
        board.push(m)
    other = board.parse_san("Bxc6")
    top = {board.epd(): [EngineLine((other,), Cp(300), 14), EngineLine((pv[2],), Cp(0), 14)]}
    ex = _explainer(StubEngine(top=top))
    assert ex._shown_plies(chess.Board(QUIET), pv, chess.WHITE) == 2




def test_point_is_the_most_material_won_even_if_some_goes_back_later():
    # The Immortal after 18.Bd6: 18...Qxa1+ 19.Ke2 Bxg1 wins two rooks; the line then gives one back.
    start = "rnb1k1nr/p2p1ppp/3B4/1pbN1N1P/4P1P1/3P1Q2/PqP5/R4KR1 b kq - 1 18"
    pv = moves(start, "Qxa1+ Ke2 Bxg1 Nc7+ Kd8 Nxa8 Na6 Qg3 Qc3 Qxg1")
    assert point_plies(play_line(chess.Board(start), pv, chess.BLACK)) == 3


def test_material_only_pending_at_the_end_is_no_point():
    # The Immortal after 8.Nh4: the line's last move leaves something to take, but nothing is taken.
    start = "rnb1kb1r/p1pp1ppp/7q/1B5n/4Pp1N/3P4/PPP3PP/RNBQ1K1R b kq - 2 8"
    board = chess.Board(start)
    pv = moves(start, "g6 Qe1 Be7 Nc3 c6 Bc4 d6 Nd5")
    o = play_line(board, pv, chess.BLACK)
    assert o.settled[-1] > 0 and o.raw[-1] == 0
    assert point_plies(o) == 0
