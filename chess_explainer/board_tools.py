"""Low-level board helpers: piece values and names, static exchange evaluation
(SEE), hanging pieces, and small geometric utilities.

All material values are in pawns (P=1, N=B=3, R=5, Q=9).
"""

from __future__ import annotations

from typing import Iterator, Optional

import chess

PIECE_VALUES = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 0,
}

PIECE_NAMES = {
    chess.PAWN: "pawn",
    chess.KNIGHT: "knight",
    chess.BISHOP: "bishop",
    chess.ROOK: "rook",
    chess.QUEEN: "queen",
    chess.KING: "king",
}

ROOK_DIRECTIONS = ((0, 1), (0, -1), (1, 0), (-1, 0))
BISHOP_DIRECTIONS = ((1, 1), (1, -1), (-1, 1), (-1, -1))

CENTER = (chess.D4, chess.E4, chess.D5, chess.E5)


def value(piece_type: Optional[int]) -> int:
    return PIECE_VALUES.get(piece_type, 0) if piece_type else 0


def sort_value(piece_type: int) -> int:
    """Like :func:`value` but the king counts as the most valuable piece."""
    return 100 if piece_type == chess.KING else PIECE_VALUES[piece_type]


def name(piece_type: int) -> str:
    return PIECE_NAMES[piece_type]


def material(board: chess.Board, color: chess.Color) -> int:
    return sum(len(board.pieces(pt, color)) * v for pt, v in PIECE_VALUES.items())


def balance(board: chess.Board, color: chess.Color) -> int:
    """Material of ``color`` minus material of the opponent."""
    return material(board, color) - material(board, not color)


def non_pawn_material(board: chess.Board, color: Optional[chess.Color] = None) -> int:
    colors = (chess.WHITE, chess.BLACK) if color is None else (color,)
    return sum(
        len(board.pieces(pt, c)) * PIECE_VALUES[pt]
        for c in colors
        for pt in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
    )


def captured_square(board: chess.Board, move: chess.Move) -> int:
    """The square of the piece ``move`` captures: the target square, except
    en passant, where the pawn taken stands beside it (exf6 takes on f5)."""
    if board.is_en_passant(move):
        return chess.square(chess.square_file(move.to_square), chess.square_rank(move.from_square))
    return move.to_square


def captured_piece_type(board: chess.Board, move: chess.Move) -> Optional[int]:
    """The type of piece ``move`` captures in ``board`` (None if not a capture)."""
    if board.is_en_passant(move):
        return chess.PAWN
    if board.is_castling(move):
        return None
    return board.piece_type_at(move.to_square)


def with_turn(board: chess.Board, color: chess.Color) -> Optional[chess.Board]:
    """A copy of ``board`` with ``color`` to move ("passing" if necessary).

    Returns None when passing is impossible because the side to move is in
    check (the opponent could then capture the king).
    """
    if board.turn == color:
        return board.copy(stack=False)
    if board.is_check():
        return None
    passed = board.copy(stack=False)
    passed.push(chess.Move.null())
    return passed


def forced_turn(board: chess.Board, color: chess.Color) -> chess.Board:
    """Like :func:`with_turn` but always succeeds by flipping the turn even if
    that yields a technically illegal position.  Only use for static,
    single-square questions (e.g. "is this piece defended?")."""
    result = with_turn(board, color)
    if result is not None:
        return result
    flipped = board.copy(stack=False)
    flipped.turn = color
    flipped.ep_square = None
    return flipped


# ---------------------------------------------------------------------------
# Static exchange evaluation
# ---------------------------------------------------------------------------

def _capture_order(board: chess.Board, move: chess.Move) -> tuple[int, int]:
    piece_type = board.piece_type_at(move.from_square)
    promo_rank = 0 if move.promotion in (None, chess.QUEEN) else 1
    return sort_value(piece_type), promo_rank


def cheapest_capture(board: chess.Board, square: int) -> Optional[chess.Move]:
    """The legal capture on ``square`` made with the least valuable piece."""
    moves = list(board.generate_legal_captures(to_mask=chess.BB_SQUARES[square]))
    if not moves:
        return None
    return min(moves, key=lambda m: _capture_order(board, m))


def see(board: chess.Board, move: chess.Move) -> int:
    """Static exchange evaluation of ``move`` for the side to move.

    The net material (in pawns) won by playing ``move`` and then letting both
    sides keep capturing on the destination square with their cheapest
    piece, each side free to stop whenever continuing would lose material.
    Works for quiet moves too: a negative value means the piece is moved to
    a square where it is lost.  Uses legal moves, so pins and checks are
    respected.
    """
    gain = value(captured_piece_type(board, move))
    if move.promotion:
        gain += value(move.promotion) - 1
    after = board.copy(stack=False)
    after.push(move)
    reply = cheapest_capture(after, move.to_square)
    if reply is None:
        return gain
    return gain - max(0, see(after, reply))


def capture_gain(board: chess.Board, square: int) -> tuple[int, Optional[chess.Move]]:
    """Best SEE the side to move can get by capturing on ``square``.

    Returns (gain, move); gain is 0 and move None if no capture wins material.
    """
    best, best_move = 0, None
    for move in board.generate_legal_captures(to_mask=chess.BB_SQUARES[square]):
        gain = see(board, move)
        if gain > best:
            best, best_move = gain, move
    return best, best_move


def en_prise(board: chess.Board, color: chess.Color) -> dict[int, tuple[int, chess.Move]]:
    """Pieces of ``color`` that the opponent could win material by capturing,
    if it were the opponent's move.  Maps square -> (gain, capturing move)."""
    attacker_view = with_turn(board, not color)
    if attacker_view is None:
        return {}
    result = {}
    for square in chess.SquareSet(attacker_view.occupied_co[color]):
        if attacker_view.piece_type_at(square) == chess.KING:
            continue
        gain, move = capture_gain(attacker_view, square)
        if gain > 0:
            result[square] = (gain, move)
    return result


def best_capture(board: chess.Board) -> tuple[int, Optional[chess.Move]]:
    """The side to move's most profitable capture by SEE (0, None if none)."""
    best, best_move = 0, None
    for move in board.generate_legal_captures():
        gain = see(board, move)
        if gain > best:
            best, best_move = gain, move
    return best, best_move


def is_defended(board: chess.Board, square: int) -> bool:
    """Is the piece on ``square`` protected by one of its own pieces?"""
    piece = board.piece_at(square)
    if piece is None:
        return False
    return bool(board.attackers(piece.color, square))


# ---------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------

def ray(square: int, df: int, dr: int) -> Iterator[int]:
    f, r = chess.square_file(square), chess.square_rank(square)
    while True:
        f += df
        r += dr
        if not (0 <= f < 8 and 0 <= r < 8):
            return
        yield chess.square(f, r)


def slider_directions(piece_type: int) -> tuple[tuple[int, int], ...]:
    if piece_type == chess.ROOK:
        return ROOK_DIRECTIONS
    if piece_type == chess.BISHOP:
        return BISHOP_DIRECTIONS
    if piece_type == chess.QUEEN:
        return ROOK_DIRECTIONS + BISHOP_DIRECTIONS
    return ()


def relative_rank(square: int, color: chess.Color) -> int:
    """Rank index from ``color``'s side: 0 = own back rank, 7 = promotion rank."""
    rank = chess.square_rank(square)
    return rank if color == chess.WHITE else 7 - rank


def square_name(square: int) -> str:
    return chess.square_name(square)


def file_name(square_or_file: int, is_file: bool = False) -> str:
    file_index = square_or_file if is_file else chess.square_file(square_or_file)
    return chess.FILE_NAMES[file_index]
