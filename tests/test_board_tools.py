import chess

from chess_explainer.board_tools import balance, capture_gain, en_prise, see, with_turn
from chess_explainer.lines import describe_transaction, exchange, piece_list, play_line


def test_see_pawn_takes_defended_knight():
    board = chess.Board("4k3/8/2n5/1n1P4/8/8/8/4K3 w - - 0 1")
    assert see(board, chess.Move.from_uci("d5c6")) == 3


def test_see_bishop_takes_pawn_defended_by_pawn():
    board = chess.Board("4k3/8/2p5/3p4/8/5B2/8/4K3 w - - 0 1")
    assert see(board, chess.Move.from_uci("f3d5")) == -2


def test_see_respects_pins():
    # The knight on e2 "defends" d4 but is pinned to the king by the rook on e8,
    # so Bxd4 simply wins a pawn.
    board = chess.Board("4r1k1/8/1b6/8/3P4/8/4N3/4K3 b - - 0 1")
    assert see(board, chess.Move.from_uci("b6d4")) == 1


def test_quiet_move_into_attack_has_negative_see():
    board = chess.Board("4k3/8/8/3p4/8/8/8/2B1K3 w - - 0 1")
    # Bishop to e3 is safe, bishop to c4?? (attacked by d5 pawn) loses the bishop.
    assert see(board, chess.Move.from_uci("c1e3")) == 0
    board2 = chess.Board("4k3/8/8/3p4/8/8/8/4KB2 w - - 0 1")
    assert see(board2, chess.Move.from_uci("f1c4")) == -3


def test_en_prise_and_capture_gain():
    board = chess.Board("4k3/8/8/3n4/8/8/8/3QK3 w - - 0 1")
    gain, move = capture_gain(board, chess.D5)
    assert gain == 3 and move == chess.Move.from_uci("d1d5")
    assert chess.D5 in en_prise(board, chess.BLACK)
    assert en_prise(board, chess.WHITE) == {}


def test_with_turn_refuses_when_in_check():
    board = chess.Board("4k3/8/8/8/8/8/4r3/4K3 w - - 0 1")
    assert board.is_check()
    assert with_turn(board, chess.BLACK) is None
    assert with_turn(board, chess.WHITE) is not None


def test_exchange_sequence_and_description():
    # Rook takes knight on d5, pawn recaptures: the exchange is lost.
    board = chess.Board("4k3/8/4p3/3n4/8/8/8/3RK3 w - - 0 1")
    ex = exchange(board, chess.Move.from_uci("d1d5"))
    assert ex.net == -2
    assert ex.describe() == "loses the exchange"


def test_describe_transaction_phrases():
    assert describe_transaction([chess.QUEEN], [chess.ROOK]) == "wins the queen for a rook"
    assert describe_transaction([chess.ROOK], [chess.BISHOP]) == "wins the exchange"
    assert describe_transaction([chess.KNIGHT], []) == "wins a knight"
    assert describe_transaction([chess.PAWN, chess.PAWN], []) == "wins two pawns"
    assert describe_transaction([chess.KNIGHT], [chess.BISHOP]) is None
    assert describe_transaction([], [chess.KNIGHT]) == "loses a knight"
    assert piece_list([chess.KNIGHT, chess.PAWN]) == "a knight and a pawn"


def test_play_line_tracks_material_and_mate():
    board = chess.Board()
    for san in "e4 e5 Nf3 d6 Bc4 Bg4 Nc3 g6".split():
        board.push_san(san)
    moves = []
    b = board.copy()
    for san in "Nxe5 Bxd1 Bxf7+ Ke7 Nd5#".split():
        m = b.parse_san(san)
        moves.append(m)
        b.push(m)
    outcome = play_line(board, moves, chess.WHITE)
    assert outcome.mate and outcome.mate_for_pov
    assert outcome.text() == "5.Nxe5 Bxd1 6.Bxf7+ Ke7 7.Nd5#"
    assert outcome.raw[0] == 1  # Nxe5 wins a pawn first


def test_play_line_settles_pending_recapture():
    # White grabs a defended pawn with the queen; the line stops right there.
    board = chess.Board("4k3/2p5/3p4/8/8/8/8/3QK3 w - - 0 1")
    outcome = play_line(board, [chess.Move.from_uci("d1d6")], chess.WHITE)
    assert outcome.raw == [1]
    assert outcome.settled == [1 - 9]  # c7xd6 is coming


def test_balance():
    assert balance(chess.Board(), chess.WHITE) == 0
    board = chess.Board("4k3/8/8/8/8/8/8/3QK3 w - - 0 1")
    assert balance(board, chess.WHITE) == 9
