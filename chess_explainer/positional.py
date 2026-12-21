"""Positional features: development, king safety, pawn structure, files,
outposts, activity.  These supply the "why" for quiet moves where no tactic
is involved."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import chess

from .board_tools import CENTER, non_pawn_material, relative_rank, value

HOME_MINORS = {
    chess.WHITE: {chess.B1: chess.KNIGHT, chess.G1: chess.KNIGHT, chess.C1: chess.BISHOP, chess.F1: chess.BISHOP},
    chess.BLACK: {chess.B8: chess.KNIGHT, chess.G8: chess.KNIGHT, chess.C8: chess.BISHOP, chess.F8: chess.BISHOP},
}

EXTENDED_CENTER = chess.SquareSet(
    chess.BB_C3 | chess.BB_D3 | chess.BB_E3 | chess.BB_F3
    | chess.BB_C4 | chess.BB_D4 | chess.BB_E4 | chess.BB_F4
    | chess.BB_C5 | chess.BB_D5 | chess.BB_E5 | chess.BB_F5
    | chess.BB_C6 | chess.BB_D6 | chess.BB_E6 | chess.BB_F6
)


# ---------------------------------------------------------------------------
# Game phase
# ---------------------------------------------------------------------------

def game_phase(board: chess.Board, in_book: bool = False) -> str:
    """"opening", "middlegame" or "endgame"."""
    pieces = chess.popcount(board.occupied & ~board.pawns & ~board.kings)
    npm = non_pawn_material(board)
    if pieces <= 6 or npm <= 26:
        return "endgame"
    undeveloped = len(undeveloped_minors(board, chess.WHITE)) + len(undeveloped_minors(board, chess.BLACK))
    if in_book or (board.fullmove_number <= 12 and undeveloped >= 3) or board.fullmove_number <= 6:
        return "opening"
    return "middlegame"


# ---------------------------------------------------------------------------
# Development and king safety
# ---------------------------------------------------------------------------

def undeveloped_minors(board: chess.Board, color: chess.Color) -> list[int]:
    return [sq for sq, pt in HOME_MINORS[color].items()
            if board.piece_type_at(sq) == pt and board.color_at(sq) == color]


def is_development(board: chess.Board, move: chess.Move) -> bool:
    """A knight or bishop leaving its starting square for the first time (a
    piece that went back home and comes out again isn't developing)."""
    piece = board.piece_at(move.from_square)
    if not piece or HOME_MINORS[piece.color].get(move.from_square) != piece.piece_type:
        return False
    stack = board.move_stack
    own_moves = stack[len(stack) - 2::-2] if board.turn == piece.color else stack[len(stack) - 1::-2]
    return not any(m.to_square == move.from_square for m in own_moves)


def castled_side(board: chess.Board, color: chess.Color) -> Optional[str]:
    """Infer from the king's position whether it has (effectively) castled."""
    king = board.king(color)
    if king is None:
        return None
    back = 0 if color == chess.WHITE else 7
    if chess.square_rank(king) != back:
        return None
    file = chess.square_file(king)
    if file >= 6:
        return "kingside"
    if file <= 2:
        return "queenside"
    return None


def rooks_connected(board: chess.Board, color: chess.Color) -> bool:
    rooks = list(board.pieces(chess.ROOK, color))
    if len(rooks) != 2:
        return False
    a, b = rooks
    if chess.square_rank(a) != chess.square_rank(b) and chess.square_file(a) != chess.square_file(b):
        return False
    return not (chess.SquareSet(chess.between(a, b)) & chess.SquareSet(board.occupied))


def castling_path_clear(board: chess.Board, color: chess.Color, side: str) -> bool:
    if color == chess.WHITE:
        squares = (chess.F1, chess.G1) if side == "kingside" else (chess.B1, chess.C1, chess.D1)
    else:
        squares = (chess.F8, chess.G8) if side == "kingside" else (chess.B8, chess.C8, chess.D8)
    return all(board.piece_at(s) is None for s in squares)


def has_castling_rights(board: chess.Board, color: chess.Color, side: str) -> bool:
    if side == "kingside":
        return board.has_kingside_castling_rights(color)
    return board.has_queenside_castling_rights(color)


def king_shield_squares(board: chess.Board, color: chess.Color) -> list[int]:
    """The squares directly in front of a castled king (two ranks deep)."""
    king = board.king(color)
    if king is None:
        return []
    direction = 1 if color == chess.WHITE else -1
    squares = []
    for df in (-1, 0, 1):
        f = chess.square_file(king) + df
        if not 0 <= f < 8:
            continue
        for dr in (1, 2):
            r = chess.square_rank(king) + direction * dr
            if 0 <= r < 8:
                squares.append(chess.square(f, r))
    return squares


def is_shield_pawn_move(board: chess.Board, move: chess.Move) -> bool:
    """A pawn in front of the castled king moving forward (weakening)."""
    piece = board.piece_at(move.from_square)
    if not piece or piece.piece_type != chess.PAWN:
        return False
    side = castled_side(board, piece.color)
    if side is None:
        return False
    king_file = chess.square_file(board.king(piece.color))
    return abs(chess.square_file(move.from_square) - king_file) <= 1


def king_zone_attackers(board: chess.Board, color: chess.Color) -> int:
    """Number of enemy pieces attacking squares around ``color``'s king."""
    king = board.king(color)
    if king is None:
        return 0
    zone = chess.SquareSet(chess.BB_KING_ATTACKS[king]) | chess.SquareSet.from_square(king)
    attackers = set()
    for sq in zone:
        attackers |= set(board.attackers(not color, sq))
    return len(attackers)


# ---------------------------------------------------------------------------
# Pawn structure
# ---------------------------------------------------------------------------

@dataclass
class PawnStructure:
    passed: set[int] = field(default_factory=set)
    isolated: set[int] = field(default_factory=set)
    doubled: set[int] = field(default_factory=set)  # every pawn on a file with 2+ pawns
    islands: int = 0


def pawn_structure(board: chess.Board, color: chess.Color) -> PawnStructure:
    pawns = board.pieces(chess.PAWN, color)
    enemy = board.pieces(chess.PAWN, not color)
    files = [0] * 8
    for sq in pawns:
        files[chess.square_file(sq)] += 1
    s = PawnStructure()
    for sq in pawns:
        f = chess.square_file(sq)
        if files[f] > 1:
            s.doubled.add(sq)
        if (f == 0 or files[f - 1] == 0) and (f == 7 or files[f + 1] == 0):
            s.isolated.add(sq)
        if is_passed(sq, color, enemy):
            s.passed.add(sq)
    in_island = False
    for count in files:
        if count and not in_island:
            s.islands += 1
        in_island = bool(count)
    return s


def is_passed(square: int, color: chess.Color, enemy_pawns: chess.SquareSet) -> bool:
    f, r = chess.square_file(square), chess.square_rank(square)
    for e in enemy_pawns:
        ef, er = chess.square_file(e), chess.square_rank(e)
        if abs(ef - f) <= 1 and ((er > r) if color == chess.WHITE else (er < r)):
            return False
    return True


def file_state(board: chess.Board, file_index: int, color: chess.Color) -> str:
    """"open" (no pawns), "semi-open" (no own pawns) or "closed"."""
    mask = chess.BB_FILES[file_index]
    own = board.pieces_mask(chess.PAWN, color) & mask
    theirs = board.pieces_mask(chess.PAWN, not color) & mask
    if not own and not theirs:
        return "open"
    if not own:
        return "semi-open"
    return "closed"


def is_outpost(board: chess.Board, square: int, color: chess.Color) -> bool:
    """A square in the enemy half, defended by a pawn, that no enemy pawn can
    ever attack."""
    rr = relative_rank(square, color)
    if rr < 3 or rr > 6:
        return False
    if chess.square_file(square) in (0, 7):
        return False  # a knight on the rim (24.Na4) is no "ideal outpost"
    defended_by_pawn = any(board.piece_type_at(s) == chess.PAWN and board.color_at(s) == color
                           for s in board.attackers(color, square))
    if not defended_by_pawn:
        return False
    f = chess.square_file(square)
    for e in board.pieces(chess.PAWN, not color):
        ef = chess.square_file(e)
        if abs(ef - f) != 1:
            continue
        # An enemy pawn on an adjacent file that is still "in front" of the
        # square (from the enemy's side) could advance and attack it.
        if relative_rank(e, not color) < relative_rank(square, not color):
            return False
    return True


# ---------------------------------------------------------------------------
# Activity
# ---------------------------------------------------------------------------

def mobility(board: chess.Board, square: int) -> int:
    """Squares the piece on ``square`` attacks that aren't occupied by its own side."""
    piece = board.piece_at(square)
    if piece is None:
        return 0
    return len(board.attacks(square) & ~chess.SquareSet(board.occupied_co[piece.color]))


def center_control(board: chess.Board, color: chess.Color) -> int:
    """Attacks on the four central squares plus occupation of them."""
    total = 0
    for sq in CENTER:
        total += len(board.attackers(color, sq))
        if board.color_at(sq) == color:
            total += 1
    return total


def center_squares_hit(board: chess.Board, square: int) -> list[int]:
    return [s for s in CENTER if s in board.attacks(square)]


def centralization(square: int) -> float:
    """Distance to the centre (0 = one of d4/e4/d5/e5)."""
    f, r = chess.square_file(square), chess.square_rank(square)
    return max(abs(f - 3.5), abs(r - 3.5)) - 0.5


def bishop_pair(board: chess.Board, color: chess.Color) -> bool:
    bishops = board.pieces(chess.BISHOP, color)
    if len(bishops) < 2:
        return False
    colors = {(chess.square_file(b) + chess.square_rank(b)) % 2 for b in bishops}
    return len(colors) == 2


def opposite_colored_bishops(board: chess.Board) -> bool:
    wb = board.pieces(chess.BISHOP, chess.WHITE)
    bb = board.pieces(chess.BISHOP, chess.BLACK)
    if len(wb) != 1 or len(bb) != 1:
        return False
    w, b = next(iter(wb)), next(iter(bb))
    return (chess.square_file(w) + chess.square_rank(w)) % 2 != (chess.square_file(b) + chess.square_rank(b)) % 2


def battery(board: chess.Board, square: int) -> Optional[int]:
    """If the slider on ``square`` lines up behind/in front of a friendly
    slider of a compatible type, return the partner square."""
    piece = board.piece_at(square)
    if piece is None or piece.piece_type not in (chess.QUEEN, chess.ROOK, chess.BISHOP):
        return None
    for partner in board.attacks(square):
        other = board.piece_at(partner)
        if other is None or other.color != piece.color or other.piece_type not in (chess.QUEEN, chess.ROOK, chess.BISHOP):
            continue
        same_line_diag = (chess.square_file(partner) != chess.square_file(square)
                          and chess.square_rank(partner) != chess.square_rank(square))
        types = {piece.piece_type, other.piece_type}
        if same_line_diag and types <= {chess.QUEEN, chess.BISHOP} and types != {chess.BISHOP}:
            return partner
        if not same_line_diag and types <= {chess.QUEEN, chess.ROOK}:
            return partner
    return None


def king_distance_to_center(board: chess.Board, color: chess.Color) -> float:
    king = board.king(color)
    return centralization(king) if king is not None else 0.0


def material_signature(board: chess.Board, color: chess.Color) -> dict[int, int]:
    return {pt: len(board.pieces(pt, color)) for pt in (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)}


def piece_count_value(board: chess.Board, color: chess.Color) -> int:
    return sum(value(pt) * n for pt, n in material_signature(board, color).items())


def basic_mate_winner(board: chess.Board) -> Optional[chess.Color]:
    """The side with a queen or rook against a lone king (a win anyone can force, given the
    technique), or None.  The lone king's side to move must not be able to take a heavy piece
    and leave the rest short of mate (a rook left hanging), and stalemate is no win."""
    for loser in chess.COLORS:
        if board.occupied_co[loser] != board.pieces_mask(chess.KING, loser):
            continue
        winner = not loser
        if not (board.pieces(chess.QUEEN, winner) or board.pieces(chess.ROOK, winner)):
            return None
        if board.is_stalemate():
            return None
        if board.turn == loser:
            for move in board.generate_legal_captures():
                after = board.copy(stack=False)
                after.push(move)
                if not (after.pieces(chess.QUEEN, winner) or after.pieces(chess.ROOK, winner)):
                    return None
        return winner
    return None
