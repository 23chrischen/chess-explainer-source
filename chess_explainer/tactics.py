"""Tactical pattern detection.

Each detector looks at a single move (``before`` -> ``after``) from the point
of view of the side that made it and reports *geometric* facts: "the knight
on d5 attacks the queen and the rook", "the bishop pins the knight to the
king".  Whether a pattern actually *works* is decided by the explainer using
the engine's line (see :mod:`chess_explainer.lines`), so a fork that can be
met by a counter-attack is not trumpeted as winning material.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import chess

from .board_tools import (
    capture_gain,
    en_prise,
    forced_turn,
    is_defended,
    ray,
    see,
    slider_directions,
    sort_value,
    value,
    with_turn,
)


@dataclass(frozen=True)
class Motif:
    """A tactical pattern created by a move.

    kind: one of "fork", "pin", "skewer", "discovered_attack",
    "discovered_check", "double_check", "attacks_pinned", "trapped",
    "removes_defender", "mate", "x_ray", "battery".
    by: square of the piece performing the tactic (after the move).
    targets: squares of the enemy pieces affected.
    behind: for pins/skewers, the square of the piece behind the front piece.
    detail: extra info (e.g. "absolute" pins, mate pattern names).
    """

    kind: str
    by: Optional[int] = None
    targets: tuple[int, ...] = ()
    behind: Optional[int] = None
    detail: str = ""


# ---------------------------------------------------------------------------
# Target evaluation
# ---------------------------------------------------------------------------

def threat_on(board: chess.Board, attacker_sq: int, target_sq: int) -> int:
    """How much material the piece on ``attacker_sq`` threatens to win by
    capturing ``target_sq`` (0 if the capture would not gain anything).

    Kings count as a "threat" of 100 (a check).  Evaluated as if it were the
    attacker's move.
    """
    attacker = board.piece_at(attacker_sq)
    target = board.piece_at(target_sq)
    if attacker is None or target is None or attacker.color == target.color:
        return 0
    if target.piece_type == chess.KING:
        return 100
    view = with_turn(board, attacker.color)
    if view is not None:
        move = chess.Move(attacker_sq, target_sq)
        if attacker.piece_type == chess.PAWN and chess.square_rank(target_sq) in (0, 7):
            move = chess.Move(attacker_sq, target_sq, promotion=chess.QUEEN)
        if view.is_legal(move):
            return max(0, see(view, move))
        return 0
    # Opponent is in check (we gave it): fall back to a static judgement.
    if value(target.piece_type) > value(attacker.piece_type):
        return value(target.piece_type) - value(attacker.piece_type)
    if not is_defended(board, target_sq):
        return value(target.piece_type)
    return 0


def attacked_targets(board: chess.Board, square: int) -> list[int]:
    """Enemy pieces the piece on ``square`` attacks *with a real threat*:
    the king, anything worth more than the attacker, or anything it could
    capture at a profit."""
    piece = board.piece_at(square)
    if piece is None:
        return []
    targets = []
    for target_sq in board.attacks(square):
        target = board.piece_at(target_sq)
        if target is None or target.color == piece.color:
            continue
        if target.piece_type == chess.KING or threat_on(board, square, target_sq) > 0:
            targets.append(target_sq)
        elif sort_value(target.piece_type) > sort_value(piece.piece_type):
            targets.append(target_sq)
    return targets


# ---------------------------------------------------------------------------
# Detectors
# ---------------------------------------------------------------------------

def find_fork(after: chess.Board, square: int) -> Optional[Motif]:
    """The piece on ``square`` attacks two or more valuable enemy pieces."""
    piece = after.piece_at(square)
    if piece is None:
        return None
    # Hitting a pawn on the side is not much of a fork (a check that also
    # attacks a pawn would qualify otherwise): count only pieces and the king.
    targets = [t for t in attacked_targets(after, square) if after.piece_type_at(t) != chess.PAWN]
    if len(targets) < 2:
        return None
    targets.sort(key=lambda t: sort_value(after.piece_type_at(t)), reverse=True)
    return Motif("fork", by=square, targets=tuple(targets))


@dataclass(frozen=True)
class LineRelation:
    """A slider lined up on two enemy pieces."""

    kind: str          # "pin" or "skewer"
    attacker: int
    front: int
    back: int
    absolute: bool     # pinned to / skewering the king


def line_relations(board: chess.Board, color: chess.Color) -> list[LineRelation]:
    """All pins and skewers ``color``'s bishops, rooks and queens exert."""
    relations = []
    sliders = board.occupied_co[color] & (board.bishops | board.rooks | board.queens)
    for sq in chess.SquareSet(sliders):
        attacker_type = board.piece_type_at(sq)
        for df, dr in slider_directions(attacker_type):
            first = second = None
            for s in ray(sq, df, dr):
                if board.piece_at(s) is not None:
                    if first is None:
                        first = s
                    else:
                        second = s
                        break
            if first is None or second is None:
                continue
            front, back = board.piece_at(first), board.piece_at(second)
            if front.color == color or back.color == color:
                continue
            if sq in board.attacks(first):
                continue  # the front piece can simply take the attacker along the line
            v_attacker = value(attacker_type)
            if back.piece_type == chess.KING:
                relations.append(LineRelation("pin", sq, first, second, True))
            elif front.piece_type == chess.KING:
                # 20.Rxc8+ Rxc8: the checker is simply taken (or the check blocked), so the king need
                # not move and nothing behind it is exposed.
                king_must_move = board.turn != front.color or all(
                    m.from_square == first for m in board.legal_moves)
                if (king_must_move and back.piece_type != chess.PAWN
                        and (value(back.piece_type) > v_attacker or not is_defended(board, second))):
                    relations.append(LineRelation("skewer", sq, first, second, True))
            elif value(back.piece_type) > value(front.piece_type):
                if value(back.piece_type) > v_attacker or not is_defended(board, second):
                    relations.append(LineRelation("pin", sq, first, second, False))
            elif value(front.piece_type) > value(back.piece_type) and back.piece_type != chess.PAWN:
                front_must_move = value(front.piece_type) > v_attacker or not is_defended(board, first)
                back_worth_it = value(back.piece_type) > v_attacker or not is_defended(board, second)
                if front_must_move and back_worth_it:
                    relations.append(LineRelation("skewer", sq, first, second, False))
    return relations


def new_line_relations(before: chess.Board, after: chess.Board, color: chess.Color) -> list[LineRelation]:
    """Pins/skewers that exist after the move but not before."""
    old = {(r.kind, r.front, r.back) for r in line_relations(before, color)}
    return [r for r in line_relations(after, color) if (r.kind, r.front, r.back) not in old]


def discovered_attacks(before: chess.Board, move: chess.Move, after: chess.Board) -> list[tuple[int, int]]:
    """(slider square, target square) pairs for lines opened by ``move``."""
    color = before.turn
    if before.is_castling(move):
        return []
    found = []
    sliders = after.occupied_co[color] & (after.bishops | after.rooks | after.queens)
    for sq in chess.SquareSet(sliders):
        if sq == move.to_square:
            continue
        for target_sq in after.attacks(sq):
            target = after.piece_at(target_sq)
            if target is None or target.color == color:
                continue
            if move.from_square in chess.SquareSet(chess.between(sq, target_sq)) and target_sq not in before.attacks(sq):
                found.append((sq, target_sq))
    return found


def checks(before: chess.Board, move: chess.Move, after: chess.Board) -> list[Motif]:
    if not after.is_check():
        return []
    checkers = list(after.checkers())
    motifs = []
    if len(checkers) >= 2:
        motifs.append(Motif("double_check", targets=tuple(checkers)))
    for sq in checkers:
        if sq != move.to_square and not before.is_castling(move):
            motifs.append(Motif("discovered_check", by=sq, targets=(after.king(after.turn),)))
    return motifs


def trapped_pieces(board: chess.Board, color: chess.Color) -> list[int]:
    """Pieces of ``color`` (worth 3+) that are attacked at a loss and have
    no safe square to go to.  ``color`` should be the side to move."""
    if board.turn != color or board.is_check():
        return []
    threatened = en_prise(board, color)
    trapped = []
    for sq, (gain, _) in threatened.items():
        piece_type = board.piece_type_at(sq)
        if piece_type in (chess.PAWN, chess.KING) or gain < 2:
            continue
        if board.is_pinned(color, sq):
            continue  # 16.Bf4 Qd6, 31...Bd4 Rf2: pinned to the king, which is a pin, not a trap
        escapes = [m for m in board.legal_moves if m.from_square == sq]
        if all(see(board, m) < 0 for m in escapes):
            trapped.append(sq)
    return trapped


def removed_defenders(before: chess.Board, move: chess.Move, after: chess.Board) -> list[tuple[int, int]]:
    """Captures that eliminate a defender: returns (captured square, square
    of the enemy piece that is now insufficiently protected)."""
    if not before.is_capture(move):
        return []
    color = before.turn
    view_after = with_turn(after, color)
    if view_after is None:
        return []
    found = []
    for sq in chess.SquareSet(before.occupied_co[not color]):
        if sq == move.to_square or before.piece_type_at(sq) in (chess.KING, None):
            continue
        # Was the captured piece defending this one?
        if move.to_square not in before.attackers(not color, sq):
            continue
        # The attack must come from pieces that were already aiming at it,
        # not from the capturing piece's new post.
        old_attackers = before.attackers(color, sq) - chess.SquareSet.from_square(move.from_square)
        if not old_attackers:
            continue
        was = capture_gain(before, sq)[0]
        now = capture_gain(view_after, sq)[0]
        if now > was and now >= 2:
            found.append((move.to_square, sq))
    return found


def attacks_on_pinned(after: chess.Board, square: int) -> list[int]:
    """Enemy pieces that are pinned (to the king or to a bigger piece) and
    attacked by the piece on ``square``."""
    piece = after.piece_at(square)
    if piece is None:
        return []
    pinned = {r.front for r in line_relations(after, piece.color) if r.kind == "pin"}
    return [t for t in after.attacks(square) if t in pinned and after.piece_type_at(t) != chess.PAWN]


# ---------------------------------------------------------------------------
# Checkmate patterns
# ---------------------------------------------------------------------------

def mate_pattern(board: chess.Board) -> Optional[str]:
    """Name the checkmate pattern on a mated ``board`` (side to move is mated)."""
    if not board.is_checkmate():
        return None
    mated = board.turn
    king_sq = board.king(mated)
    checkers = list(board.checkers())
    neighbours = chess.SquareSet(chess.BB_KING_ATTACKS[king_sq])
    if len(checkers) >= 2:
        return "double-check mate"
    checker_sq = checkers[0]
    checker = board.piece_type_at(checker_sq)

    own_blockers = [s for s in neighbours if board.color_at(s) == mated]
    if checker == chess.KNIGHT and len(own_blockers) == len(neighbours):
        return "smothered mate"

    back_rank = 0 if mated == chess.WHITE else 7
    if (chess.square_rank(king_sq) == back_rank and checker in (chess.ROOK, chess.QUEEN)
            and chess.square_rank(checker_sq) == back_rank):
        forward = [s for s in neighbours if chess.square_rank(s) != back_rank]
        if forward and all(board.color_at(s) == mated for s in forward):
            return "back-rank mate"

    if checker == chess.QUEEN and chess.square_distance(king_sq, checker_sq) == 1:
        if board.attackers(not mated, checker_sq):
            return "supported queen mate"

    if checker == chess.ROOK and chess.square_distance(king_sq, checker_sq) == 1:
        supporters = board.attackers(not mated, checker_sq)
        if any(board.piece_type_at(s) == chess.KNIGHT for s in supporters):
            on_edge = chess.square_file(king_sq) in (0, 7) or chess.square_rank(king_sq) in (0, 7)
            if on_edge:
                return "Arabian mate"

    if checker == chess.BISHOP:
        bishops = [s for s in board.pieces(chess.BISHOP, not mated)]
        if len(bishops) >= 2 and all(board.attacks(b) & chess.BB_KING_ATTACKS[king_sq] for b in bishops):
            return "Boden's mate"
    return None


def mating_net(board: chess.Board) -> dict[int, list[int]]:
    """For a mated position: which attacking pieces cover each escape square
    of the king.  Maps attacker square -> list of covered squares."""
    mated = board.turn
    king_sq = board.king(mated)
    coverage: dict[int, list[int]] = {}
    for s in chess.SquareSet(chess.BB_KING_ATTACKS[king_sq]):
        if board.color_at(s) == mated:
            continue
        for attacker in board.attackers(not mated, s):
            coverage.setdefault(attacker, []).append(s)
    return coverage


# ---------------------------------------------------------------------------
# Convenience: all motifs for one move
# ---------------------------------------------------------------------------

@dataclass
class MoveTactics:
    checks: list[Motif] = field(default_factory=list)
    fork: Optional[Motif] = None
    pins: list[LineRelation] = field(default_factory=list)
    skewers: list[LineRelation] = field(default_factory=list)
    discovered: list[tuple[int, int]] = field(default_factory=list)
    attacks_pinned: list[int] = field(default_factory=list)
    trapped: list[int] = field(default_factory=list)
    removed_defenders: list[tuple[int, int]] = field(default_factory=list)
    threats: list[int] = field(default_factory=list)  # valuable enemy pieces the moved piece attacks
    mate: Optional[str] = None  # mate pattern name if the move mates ("" if unnamed)

    @property
    def is_check(self) -> bool:
        return bool(self.checks) or False


def analyse_move(before: chess.Board, move: chess.Move) -> MoveTactics:
    """Run every detector for ``move`` played in ``before``."""
    color = before.turn
    after = before.copy(stack=False)
    after.push(move)
    result = MoveTactics()
    if after.is_checkmate():
        result.mate = mate_pattern(after) or ""
    result.checks = checks(before, move, after)
    result.fork = find_fork(after, move.to_square)
    relations = new_line_relations(before, after, color)
    result.pins = [r for r in relations if r.kind == "pin"]
    result.skewers = [r for r in relations if r.kind == "skewer"]
    result.discovered = [
        (s, t) for s, t in discovered_attacks(before, move, after)
        if after.piece_type_at(t) == chess.KING or threat_on(after, s, t) > 0
        or value(after.piece_type_at(t)) > value(after.piece_type_at(s))
    ]
    result.attacks_pinned = attacks_on_pinned(after, move.to_square)
    result.trapped = [sq for sq in trapped_pieces(after, not color)]
    result.removed_defenders = removed_defenders(before, move, after)
    result.threats = attacked_targets(after, move.to_square)
    return result
