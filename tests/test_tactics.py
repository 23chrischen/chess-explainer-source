import chess

from types import SimpleNamespace

from chess_explainer.classify import find_sacrifice, forced_loss
from chess_explainer.tactics import analyse_move, line_relations, mate_pattern


def move(board: chess.Board, uci: str) -> chess.Move:
    m = chess.Move.from_uci(uci)
    assert m in board.legal_moves
    return m


def test_knight_fork_king_and_rook():
    board = chess.Board("r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1")
    t = analyse_move(board, move(board, "d5c7"))
    assert t.fork is not None
    assert set(t.fork.targets) == {chess.E8, chess.A8}


def test_absolute_pin():
    board = chess.Board("4k3/8/2n5/8/8/8/8/4KB2 w - - 0 1")
    t = analyse_move(board, move(board, "f1b5"))
    assert len(t.pins) == 1
    pin = t.pins[0]
    assert pin.front == chess.C6 and pin.back == chess.E8 and pin.absolute


def test_relative_pin_to_queen():
    board = chess.Board("3qk3/8/5n2/8/8/8/8/2B1K3 w - - 0 1")
    t = analyse_move(board, move(board, "c1g5"))
    assert t.pins and t.pins[0].front == chess.F6 and not t.pins[0].absolute


def test_skewer_king_and_queen():
    board = chess.Board("8/8/8/8/q2k4/8/8/2K4R w - - 0 1")
    t = analyse_move(board, move(board, "h1h4"))
    assert t.skewers and t.skewers[0].front == chess.D4 and t.skewers[0].back == chess.A4


def test_king_and_pawn_is_not_a_skewer():
    board = chess.Board("8/8/8/8/p2k4/8/8/2K4R w - - 0 1")
    rels = [r for r in line_relations(board, chess.WHITE) if r.kind == "skewer"]
    assert not rels
    t = analyse_move(board, move(board, "h1h4"))
    assert not t.skewers


def test_discovered_attack_on_queen():
    board = chess.Board("4k3/8/8/8/4q3/8/4N3/4R1K1 w - - 0 1")
    t = analyse_move(board, move(board, "e2c3"))
    assert (chess.E1, chess.E4) in t.discovered


def test_discovered_and_double_check():
    board = chess.Board("4k3/8/8/8/8/8/4N3/4R1K1 w - - 0 1")
    t = analyse_move(board, move(board, "e2d4"))
    kinds = {m.kind for m in t.checks}
    assert "discovered_check" in kinds
    board = chess.Board("4k3/8/8/8/8/8/4N3/4R1K1 w - - 0 1")
    t = analyse_move(board, move(board, "e2f4"))  # no knight check from f4
    assert "double_check" not in {m.kind for m in t.checks}


def test_mate_patterns():
    back_rank = chess.Board("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1")
    back_rank.push_uci("a1a8")
    assert mate_pattern(back_rank) == "back-rank mate"
    smothered = chess.Board("6rk/6pp/8/6N1/8/8/8/6K1 w - - 0 1")
    smothered.push_uci("g5f7")
    assert mate_pattern(smothered) == "smothered mate"
    not_mate = chess.Board()
    assert mate_pattern(not_mate) is None


def test_greek_gift_is_a_sacrifice():
    board = chess.Board("r1bq1rk1/pppn1ppp/4p3/3pP3/1b1P4/2NB1N2/PPP2PPP/R1BQK2R w KQ - 0 8")
    sac = find_sacrifice(board, move(board, "d3h7"))
    assert sac is not None and sac.piece_type == chess.BISHOP and sac.net == 2


def test_even_trade_is_not_a_sacrifice():
    board = chess.Board("r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4")
    assert find_sacrifice(board, move(board, "b5c6")) is None


# 19...Qa1+ in a club game: the king has to leave the first rank, and
# whichever way it goes (or if Rb1 blocks) the rook on h1 behind it falls.
SKEWERED = "r1b2rk1/p1p2ppp/8/QR2N3/4P1n1/P2P3N/5PPP/q3K2R w K - 1 20"


def _lines(board: chess.Board, lines: dict[str, str]):
    def line_for(m: chess.Move):
        b = board.copy()
        pv = []
        for uci in lines[m.uci()].split():
            pv.append(b.push_uci(uci))
        return SimpleNamespace(move=m, pv=pv)
    return line_for


def test_rook_lost_to_a_skewer_check_is_no_sacrifice():
    board = chess.Board(SKEWERED)
    ke2 = move(board, "e1e2")
    sac = find_sacrifice(board, ke2)
    assert sac is not None and sac.square == chess.H1  # what the static check sees
    line_for = _lines(board, {"e1d2": "e1d2 a1h1 h3f4", "b5b1": "b5b1 a1b1 e1e2 b1h1"})
    assert forced_loss(board, ke2, sac, line_for, [move(board, "e1d2")]) == [chess.Move.from_uci("e1d2"),
                                                                              chess.Move.from_uci("a1h1")]


def test_sacrifice_stands_when_some_reply_keeps_the_piece():
    board = chess.Board(SKEWERED)
    ke2 = move(board, "e1e2")
    sac = find_sacrifice(board, ke2)
    # Pretend the rook block held: then giving the h1 rook up was a choice.
    line_for = _lines(board, {"e1d2": "e1d2 a1h1", "b5b1": "b5b1 g4e5 h3g5"})
    assert forced_loss(board, ke2, sac, line_for) is None


def test_forced_loss_is_only_asked_in_check():
    board = chess.Board("r1bq1rk1/pppn1ppp/4p3/3pP3/1b1P4/2NB1N2/PPP2PPP/R1BQK2R w KQ - 0 8")
    bxh7 = move(board, "d3h7")
    assert forced_loss(board, bxh7, find_sacrifice(board, bxh7), lambda m: None) is None
