"""Play out engine lines and summarise what they achieve.

The single most useful fact for explaining a move is usually "what happens
next": does the line win material, and how much?  Does it end in mate?
:func:`play_line` answers that, recording the *settled* material balance
after every ply (pending recaptures resolved), so callers can ask whether
material is won quickly and whether it is kept.  Engine lines are long;
material that changes hands ten moves deep is rarely the point of the first
move, and treating it as such produces nonsense like "1...e5 wins a pawn".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Sequence

import chess

from .board_tools import PIECE_NAMES, balance, capture_gain, captured_piece_type, cheapest_capture, see, value

QUICK = 5   # plies within which a material gain must happen to be "the point"
LONG = 10   # plies over which it must be kept


@dataclass
class LineOutcome:
    """Result of playing a line from ``start`` (material from ``pov``'s side)."""

    start: chess.Board
    pov: chess.Color
    moves: list[chess.Move]                 # the legal part of the line
    settled: list[int]                      # settled material change after each ply
    raw: list[int] = field(default_factory=list)  # unsettled material change after each ply
    captures: list[tuple[int, chess.Color, int]] = field(default_factory=list)  # (ply, side, piece)
    promotions: list[tuple[int, chess.Color, int]] = field(default_factory=list)  # (ply, side, piece)
    mate: bool = False                      # the line ends in checkmate
    mated: Optional[chess.Color] = None
    stalemate: bool = False
    horizon: int = LONG

    # -- material -------------------------------------------------------------
    def material_by(self, plies: int) -> int:
        """Settled material change for pov after ``plies`` plies."""
        if not self.settled:
            return 0
        return self.settled[min(plies, len(self.settled)) - 1]

    @property
    def material(self) -> int:
        """Material change over the whole considered line (settled)."""
        return self.material_by(self.horizon)

    def gain(self, quick: int = QUICK, long: int = LONG) -> int:
        """Material won quickly *and* kept.  Positive = pov gains, negative =
        pov loses (also judged quickly and kept)."""
        q, l = self.material_by(quick), self.material_by(long)
        if q > 0:
            return max(0, min(q, l))
        if q < 0:
            return min(0, max(q, l))
        return 0

    def gain_plies(self, target: int) -> int:
        """Shortest prefix that shows a material change of ``target`` (see
        :meth:`decisive`)."""
        return self.decisive(target)[0]

    def decisive(self, target: int) -> tuple[int, bool]:
        """(plies, needs_settling): the shortest prefix where the material
        change ``target`` has actually happened on the board, or failing that
        the first prefix where it is guaranteed once pending recaptures are
        resolved."""
        for i, (raw, settled) in enumerate(zip(self.raw, self.settled)):
            if raw == target and settled == target:
                return i + 1, False
        for i, m in enumerate(self.settled):
            if m == target:
                return i + 1, True
        return len(self.settled), True

    def transaction(self, plies: int, settle_end: bool = True) -> tuple[list[int], list[int]]:
        """Pieces pov gained and lost in the first ``plies`` plies (optionally
        including the pending recaptures on the square of the last move)."""
        gained, lost = [], []
        for ply, side, piece in self.captures:
            if ply < plies:
                (gained if side == self.pov else lost).append(piece)
        if settle_end and 0 < plies <= len(self.moves):
            board = self.board_at(plies)
            for side, piece in pending_exchange(board, self.moves[plies - 1].to_square)[1]:
                (gained if side == self.pov else lost).append(piece)
        # A promotion turns a pawn into a new piece: the promoting side
        # "gains" the piece and "loses" the pawn (so a promoted queen that
        # is captured at once nets out to just a lost pawn).
        for ply, side, piece in self.promotions:
            if ply < plies:
                (gained if side == self.pov else lost).append(piece)
                (lost if side == self.pov else gained).append(chess.PAWN)
        return _net_out(gained, lost)

    def describe(self, plies: int, settle_end: bool = True) -> Optional[str]:
        """"wins a knight", "loses the exchange", ... after ``plies`` plies."""
        gained, lost = self.transaction(plies, settle_end)
        promoted = [p for ply, side, p in self.promotions if ply < plies and side == self.pov]
        return _describe_with_promotion(gained, lost, promoted[-1] if promoted else None)

    def describe_change(self, target: int) -> tuple[int, Optional[str]]:
        """(plies, description) for the decisive prefix reaching ``target``."""
        plies, needs_settle = self.decisive(target)
        return plies, self.describe(plies, needs_settle)

    # -- mates --------------------------------------------------------------------
    @property
    def mate_for_pov(self) -> bool:
        return self.mate and self.mated == (not self.pov)

    @property
    def mate_against_pov(self) -> bool:
        return self.mate and self.mated == self.pov

    # -- text ---------------------------------------------------------------------
    def text(self, skip: int = 0, plies: Optional[int] = None) -> str:
        """The first ``plies`` plies (default: all) in SAN with move numbers,
        optionally skipping the first ``skip`` plies."""
        end = len(self.moves) if plies is None else min(len(self.moves), plies)
        if end <= skip:
            return ""
        board = self.board_at(skip)
        return format_line(board, self.moves[skip:end])

    def board_at(self, plies: int) -> chess.Board:
        board = self.start.copy()
        for move in self.moves[:plies]:
            board.push(move)
        return board


def format_line(board: chess.Board, moves: Sequence[chess.Move]) -> str:
    """SAN with move numbers: ``17...Bxe4 18.Bxe4 Rxe4``."""
    board = board.copy()
    parts = []
    for i, move in enumerate(moves):
        san = board.san(move)
        if board.turn == chess.WHITE:
            parts.append(f"{board.fullmove_number}.{san}")
        elif i == 0:
            parts.append(f"{board.fullmove_number}...{san}")
        else:
            parts.append(san)
        board.push(move)
    return " ".join(parts)


def move_ref(board: chess.Board, move: chess.Move) -> str:
    """A single move with its number: ``12.Nf3`` or ``12...Nf6``."""
    return format_line(board, [move])


def exchange_moves(board: chess.Board, move: chess.Move) -> list[chess.Move]:
    """``move`` followed by the recaptures on its destination square that
    static exchange evaluation expects (each side recaptures with its
    cheapest piece while that is profitable)."""
    sequence = [move]
    b = board.copy(stack=False)
    b.push(move)
    while True:
        reply = cheapest_capture(b, move.to_square)
        if reply is None or see(b, reply) <= 0:
            break
        sequence.append(reply)
        b.push(reply)
    return sequence


@dataclass
class Exchange:
    """The material result of a capture and the recaptures on that square."""

    moves: list[chess.Move]
    gained: list[int]
    lost: list[int]
    net: int

    def describe(self) -> Optional[str]:
        return _describe_with_promotion(self.gained, self.lost, self.moves[0].promotion if self.moves else None)


def exchange(board: chess.Board, move: chess.Move) -> Exchange:
    """Play out the exchange on ``move``'s square (from the mover's side)."""
    me = board.turn
    moves = exchange_moves(board, move)
    b = board.copy(stack=False)
    gained, lost = [], []
    for side, piece in _material_events(b, moves):
        (gained if side == me else lost).append(piece)
    for m in moves:
        b.push(m)
    net = balance(b, me) - balance(board, me)
    return Exchange(moves, *_net_out(gained, lost), net)


def _material_events(board: chess.Board, moves: Sequence[chess.Move]) -> list[tuple[chess.Color, int]]:
    """(side that gains, piece) for each capture in ``moves``; a promotion
    counts as gaining the new piece and giving up the pawn."""
    b = board.copy(stack=False)
    events = []
    for m in moves:
        captured = captured_piece_type(b, m)
        if captured:
            events.append((b.turn, captured))
        if m.promotion:
            events.append((b.turn, m.promotion))
            events.append((not b.turn, chess.PAWN))
        b.push(m)
    return events


def _net_out(gained: list[int], lost: list[int]) -> tuple[list[int], list[int]]:
    """Remove pieces that appear on both sides (a promoted queen that is
    captured at once)."""
    gained, lost = list(gained), list(lost)
    for piece in set(gained) & set(lost):
        while piece in gained and piece in lost:
            gained.remove(piece)
            lost.remove(piece)
    return gained, lost


def pending_exchange(board: chess.Board, square: int) -> tuple[int, list[tuple[chess.Color, int]]]:
    """If the side to move can profitably capture on ``square`` (typically the
    square the last move went to), return the gain and the exchange that
    follows as (capturing side, captured piece) pairs; else (0, [])."""
    gain, first = capture_gain(board, square)
    if first is None or gain <= 0:
        return 0, []
    return gain, _material_events(board, exchange_moves(board, first))


def play_line(
    start: chess.Board,
    moves: Sequence[chess.Move],
    pov: chess.Color,
    max_plies: int = LONG,
) -> LineOutcome:
    """Play up to ``max_plies`` of ``moves`` from ``start`` and record the
    settled material change for ``pov`` after each ply."""
    board = start.copy()
    origin = balance(start, pov)
    outcome = LineOutcome(start=start.copy(), pov=pov, moves=[], settled=[], horizon=max_plies)
    for ply, move in enumerate(list(moves)[:max_plies]):
        if move not in board.legal_moves:
            break
        captured = captured_piece_type(board, move)
        if captured:
            outcome.captures.append((ply, board.turn, captured))
        if move.promotion:
            outcome.promotions.append((ply, board.turn, move.promotion))
        board.push(move)
        outcome.moves.append(move)
        raw = balance(board, pov) - origin
        outcome.raw.append(raw)
        if board.is_checkmate():
            outcome.mate = True
            outcome.mated = board.turn
            outcome.settled.append(raw)
            break
        pending, _ = pending_exchange(board, move.to_square)
        outcome.settled.append(raw + (pending if board.turn == pov else -pending))
        if board.is_game_over(claim_draw=False):
            outcome.stalemate = board.is_stalemate()
            break
    return outcome


def point_plies(outcome: LineOutcome, window: int = 8) -> int:
    """How many plies of a line it takes to make its point: to the end when it
    mates, else until the most material it wins within ``window`` plies (and
    still has after the opponent's next move) has actually been taken.  0 when
    it wins nothing."""
    if outcome.mate:
        return len(outcome.moves)
    settled = outcome.settled[:window]
    held = [k for k, s in enumerate(settled)  # taken (nothing pending) and not straight back
            if s >= 1 and outcome.raw[k] == s and (k + 1 == len(settled) or settled[k + 1] >= s)]
    if not held:
        return 0
    gain = max(settled[k] for k in held)
    point = next(k for k in held if settled[k] == gain) + 1
    # 13...Bxg5+ 14.Nxg5 Qxg5+: the piece is taken back and taken again.  Stopping at the
    # recapture shows an even trade, so run on until the gain is back on the board.
    if point < len(settled) and outcome.raw[point] < gain:
        for k in range(point + 1, len(settled)):
            if settled[k] < gain:
                break
            if outcome.raw[k] >= gain:
                return k + 1
    return point

# ---------------------------------------------------------------------------
# Describing material transactions
# ---------------------------------------------------------------------------

_COUNT_WORDS = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight"}


def _cancel(gained: Sequence[int], lost: Sequence[int]) -> tuple[list[int], list[int]]:
    """Cancel pieces of equal value (a knight for a bishop is an even trade)."""
    g = sorted(gained, key=value, reverse=True)
    l = sorted(lost, key=value, reverse=True)
    for piece in list(g):
        for other in l:
            if value(other) == value(piece):
                g.remove(piece)
                l.remove(other)
                break
    return g, l


def piece_list(pieces: Sequence[int]) -> str:
    """[QUEEN] -> "the queen"; [PAWN, PAWN] -> "two pawns";
    [KNIGHT, PAWN] -> "a knight and a pawn"."""
    counts: dict[int, int] = {}
    for piece in pieces:
        counts[piece] = counts.get(piece, 0) + 1
    parts = []
    for piece in sorted(counts, key=value, reverse=True):
        n = counts[piece]
        noun = PIECE_NAMES[piece]
        if n == 1:
            parts.append(("the " if piece == chess.QUEEN else "a ") + noun)
        else:
            parts.append(f"{_COUNT_WORDS.get(n, str(n))} {noun}s")
    if not parts:
        return "nothing"
    if len(parts) == 1:
        return parts[0]
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def _describe_with_promotion(gained: Sequence[int], lost: Sequence[int], promoted: Optional[int]) -> Optional[str]:
    """Like :func:`describe_transaction`, but a surviving promoted piece is
    described as a promotion ("promotes to a queen") rather than as winning
    a queen for a pawn."""
    gained, lost = list(gained), list(lost)
    if promoted and promoted in gained and chess.PAWN in lost:
        gained.remove(promoted)
        lost.remove(chess.PAWN)
        name = PIECE_NAMES[promoted]
        base = f"promotes to {'an' if name[0] in 'aeiou' else 'a'} {name}"
        rest = describe_transaction(gained, lost)
        # 44.a7 Bxc5 45.a8=Q+: "promotes to a queen and loses a knight" reads as two outcomes (and the
        # second verb stays unconjugated in "threatening to promote ... and loses"). Say what it costs.
        if rest and rest.startswith("loses "):
            return f"{base} for {rest[len('loses '):]}"
        if rest and rest.startswith("gives up "):
            return f"{base}, giving up {rest[len('gives up '):]}"
        return f"{base} and {rest}" if rest else base
    return describe_transaction(gained, lost)


def describe_transaction(gained: Sequence[int], lost: Sequence[int]) -> Optional[str]:
    """Phrase a material swing from the gaining side's view.

    Returns e.g. "wins a knight", "wins the exchange", "wins the queen for a
    rook", "loses a pawn", or None if the material is even.
    """
    gained = [p for p in gained if p != chess.KING]
    lost = [p for p in lost if p != chess.KING]
    g, l = _cancel(gained, lost)
    if not g and not l:
        return None
    net = sum(map(value, g)) - sum(map(value, l))
    if not l:
        return f"wins {piece_list(g)}"
    if not g:
        return f"loses {piece_list(l)}"
    if net > 0:
        if g == [chess.ROOK] and len(l) == 1 and l[0] in (chess.KNIGHT, chess.BISHOP):
            return "wins the exchange"
        if sorted(g, key=value) == [chess.PAWN, chess.ROOK] and len(l) == 1 and l[0] in (chess.KNIGHT, chess.BISHOP):
            return "wins the exchange and a pawn"
        if net <= 1 and len(g) + len(l) > 3:
            return "wins a pawn"
        return f"wins {piece_list(g)} for {piece_list(l)}"
    if net < 0:
        if l == [chess.ROOK] and len(g) == 1 and g[0] in (chess.KNIGHT, chess.BISHOP):
            return "loses the exchange"
        if sorted(l, key=value) == [chess.PAWN, chess.ROOK] and len(g) == 1 and g[0] in (chess.KNIGHT, chess.BISHOP):
            return "loses the exchange and a pawn"
        if net >= -1 and len(g) + len(l) > 3:
            return "loses a pawn"
        return f"gives up {piece_list(l)} for {piece_list(g)}"
    return f"trades {piece_list(l)} for {piece_list(g)}"


# ---------------------------------------------------------------------------
# Pawn runs: a pawn that queens (or reaches the seventh rank) inside a line
# ---------------------------------------------------------------------------

RUN_PLIES = 16  # how far into an engine line to look for a running pawn


@dataclass
class PawnRun:
    plies: int          # plies of the line until the pawn queens / reaches the seventh rank
    origin: int         # the pawn's square at the start of the line
    square: int         # where it got to
    queens: bool        # promoted inside the line
    piece: int = chess.QUEEN  # what it promoted to

    @property
    def name(self) -> str:
        """"the b-pawn" (just "the pawn" when it changed files by capturing)."""
        start, end = chess.square_name(self.origin)[0], chess.square_name(self.square)[0]
        return f"the {start}-pawn" if start == end else "the pawn"


def pawn_run(start: chess.Board, moves: Sequence[chess.Move], side: chess.Color,
             max_plies: int = RUN_PLIES) -> Optional[PawnRun]:
    """The first pawn of ``side`` that promotes within ``max_plies`` plies of
    ``moves`` from ``start`` or, failing that, one that started on its sixth
    rank or lower, reached its seventh, and is still alive at the end of the
    scanned part of the line."""
    board = start.copy(stack=False)
    origin_of = {sq: sq for sq in board.pieces(chess.PAWN, side)}
    seventh: dict[int, int] = {}  # current square -> ply it got there (origin via origin_of)
    for ply, move in enumerate(list(moves)[:max_plies]):
        if move not in board.legal_moves:
            break
        if board.turn != side and move.to_square in origin_of:
            origin_of.pop(move.to_square)  # the pawn is captured
            seventh.pop(move.to_square, None)
        if board.turn == side and move.from_square in origin_of:
            origin = origin_of.pop(move.from_square)
            if move.promotion:
                return PawnRun(ply + 1, origin, move.to_square, True, move.promotion)
            origin_of[move.to_square] = origin
            if (chess.square_rank(move.to_square) == (6 if side == chess.WHITE else 1)
                    and _rel_rank(origin, side) <= 5):
                seventh[move.to_square] = ply + 1
        board.push(move)
    for square, ply in sorted(seventh.items(), key=lambda kv: kv[1]):
        if square in origin_of:
            return PawnRun(ply, origin_of[square], square, False)
    return None


def _rel_rank(square: int, side: chess.Color) -> int:
    rank = chess.square_rank(square)
    return rank if side == chess.WHITE else 7 - rank
