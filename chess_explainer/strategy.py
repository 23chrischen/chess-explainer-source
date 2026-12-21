"""Longer-term strategy: evidence for what a side is aiming at.

Static features (an open file, a weak pawn) can only *suggest* a plan; these
probes are what a strategic claim has to rest on (design/long-term-strategy.md):

- :func:`consensus_targets`: which enemy units and squares a side's moves keep
  hitting across the engine lines already computed for a stretch of the game.
  No single line is trusted, so it doesn't matter that deep moves flip with
  depth.  Costs no searches.
- :func:`ban_cost`: what an idea is worth.  Banning a move for one turn is
  useless (the engine just plays it a move later), so the idea is banned for
  the side's next few moves and the eval after them is compared with the free
  eval.
- :func:`agreed`: a probe result is only used when every depth agrees on it.
- :func:`break_values`: the ban probe on pawn breaks, at two depths
  (:func:`probe_depths`), with the rules for naming one (:class:`BreakValue`).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Callable, Optional, Sequence

import chess

from .scoring import to_cp

# How far into each engine line consensus targets look: the moves that are
# still stable from depth to depth.
CONSENSUS_PLIES = 6
# An idea is banned for this many of the side's own moves.
BAN_MOVES = 3
# Evals are capped here, so a mate counts as ten pawns.
MATE_CAP = 1000

Banned = Callable[[chess.Board, chess.Move], bool]


@dataclass
class Targets:
    """What one side's moves hit over a stretch of the game, as counts."""

    side: chess.Color
    hits: Counter       # square -> times an enemy unit on it was attacked by a moved piece
    goes_to: Counter    # square -> times a piece (not a pawn) of ``side`` moved there
    lines: int          # engine lines looked at

    def top(self, n: int = 3, counter: Optional[Counter] = None) -> list[tuple[str, int]]:
        counter = self.hits if counter is None else counter
        return [(chess.square_name(sq), k) for sq, k in counter.most_common(n)]

    def share(self, square: int) -> float:
        """Hits on ``square`` per line looked at."""
        return self.hits[square] / self.lines if self.lines else 0.0


def line_targets(board: chess.Board, pv: Sequence[chess.Move], side: chess.Color,
                 plies: int = CONSENSUS_PLIES) -> tuple[Counter, Counter]:
    """Enemy units hit and squares reached by ``side``'s moves in one line."""
    hits: Counter = Counter()
    goes_to: Counter = Counter()
    b = board.copy(stack=False)
    for move in list(pv)[:plies]:
        if not b.is_legal(move):
            break
        mover = b.turn
        piece = b.piece_type_at(move.from_square)
        b.push(move)
        if mover != side:
            continue
        if piece != chess.PAWN:
            goes_to[move.to_square] += 1
        for sq in b.attacks(move.to_square):
            if b.color_at(sq) == (not side) and b.piece_type_at(sq) != chess.KING:
                hits[sq] += 1
    return hits, goes_to


def consensus_targets(contexts: Sequence, start: int, end: int, side: chess.Color,
                      plies: int = CONSENSUS_PLIES) -> Targets:
    """Targets of ``side`` over the engine lines of ``contexts[start:end]``
    (each ply's MultiPV lines from the position before its move)."""
    hits: Counter = Counter()
    goes_to: Counter = Counter()
    lines = 0
    for ctx in contexts[max(0, start):end]:
        h, g, n = _ply_targets(ctx, side, plies)
        hits += h
        goes_to += g
        lines += n
    return Targets(side, hits, goes_to, lines)


def _ply_targets(ctx, side: chess.Color, plies: int) -> tuple[Counter, Counter, int]:
    """One ply's line_targets summed over its lines, remembered on the context
    (every later ply's windows ask for it again)."""
    memo = ctx.__dict__.setdefault("_strategy_targets", {})
    key = (side, plies)
    if key not in memo:
        hits: Counter = Counter()
        goes_to: Counter = Counter()
        for line in ctx.lines_before:
            h, g = line_targets(ctx.board, line.pv, side, plies)
            hits += h
            goes_to += g
        memo[key] = (hits, goes_to, len(ctx.lines_before))
    return memo[key]


# ---------------------------------------------------------------------------
# Idea-ban probe
# ---------------------------------------------------------------------------

@dataclass
class BanResult:
    depth: int
    free_cp: int        # side's POV: the eval when nothing is banned
    banned_cp: int      # side's POV: the eval after the side's moves without the idea
    line: list[chess.Move]  # the moves played while the idea was banned

    @property
    def cost(self) -> float:
        """What the idea is worth to the side, in pawns."""
        return (self.free_cp - self.banned_cp) / 100


class _Walk:
    """One play-out of ``_play``, a search at a time, so that many can run in
    lockstep: each round asks the engine for every walk's next search at once
    (:func:`_walk_all`), and the engine's workers run them side by side."""

    def __init__(self, board: chess.Board, side: chess.Color, banned: Optional[Banned], depth: int,
                 own_moves: int):
        self.board = board.copy(stack=False)
        self.side, self.banned, self.depth, self.own_moves = side, banned, depth, own_moves
        self.turns = 0
        self.played: list[chess.Move] = []
        self.result: Optional[tuple[int, list[chess.Move]]] = None
        self.done = False
        self._root: Optional[list[chess.Move]] = None
        self._advance()

    def _advance(self) -> None:
        """Settle what the next search is, or finish when no search is needed."""
        b = self.board
        self._root = None
        if self.turns < self.own_moves and not b.is_game_over(claim_draw=False):
            self.final = False
            if b.turn == self.side and self.banned is not None:
                self._root = [m for m in b.legal_moves if not self.banned(b, m)]
                if not self._root:  # nothing left but the idea: stop here
                    self.turns = self.own_moves
                    self._advance()
            return
        self.final = True
        if b.is_game_over(claim_draw=False):
            if b.is_checkmate():
                end = -MATE_CAP if b.turn == self.side else MATE_CAP
            else:
                end = 0
            self.result, self.done = (end, self.played), True

    def request(self) -> dict:
        # Fresh (empty hash) searches: otherwise what each engine process searched
        # before moves a probe's value by up to a pawn from run to run.
        return {"board": self.board, "multipv": 1, "depth": self.depth, "root_moves": self._root, "fresh": True}

    def feed(self, lines: list) -> None:
        if self.final:
            if lines:
                self.result = (to_cp(lines[0].pov(self.side), cap=MATE_CAP), self.played)
            self.done = True
            return
        if not lines or not lines[0].pv:
            self.done = True  # a search came back empty: no result
            return
        if self.board.turn == self.side:
            self.turns += 1
        move = lines[0].pv[0]
        self.played.append(move)
        self.board.push(move)
        self._advance()


def _walk_all(engine, walks: Sequence[_Walk]) -> None:
    """Run ``walks`` to the end, one search of each per round."""
    want = getattr(engine, "want", None)
    while True:
        live = [w for w in walks if not w.done]
        if not live:
            return
        if want is not None and len(live) > 1:
            for w in live[1:]:
                want(**w.request())  # queued now, so idle workers start on it
        for w in live:
            w.feed(engine.analyse(**w.request()))


def _play(engine, board: chess.Board, side: chess.Color, banned: Optional[Banned], depth: int,
          own_moves: int) -> Optional[tuple[int, list[chess.Move]]]:
    """Best play from ``board`` for ``own_moves`` of ``side``'s moves (and the
    opponent's answers), ``side`` never making a ``banned`` move; the eval at
    the end, from ``side``'s POV, and the moves."""
    walk = _Walk(board, side, banned, depth, own_moves)
    _walk_all(engine, [walk])
    return walk.result


def ban_costs(engine, probes: Sequence[tuple[chess.Board, chess.Color, Banned, int]],
              own_moves: int = BAN_MOVES) -> list[Optional[BanResult]]:
    """:func:`ban_cost` for each (board, side, banned, depth), their searches
    asked for together so the engine's workers share them out."""
    out: list[Optional[BanResult]] = [None] * len(probes)
    possible = [i for i, (board, side, banned, _) in enumerate(probes)
                if not (board.turn == side and not any(banned(board, m) for m in board.legal_moves))]
    free = {i: _Walk(probes[i][0], probes[i][1], None, probes[i][3], own_moves) for i in possible}
    _walk_all(engine, list(free.values()))
    held = {}
    for i, walk in free.items():
        board, side, banned, depth = probes[i]
        if walk.result is None:
            continue
        if not any(_banned_on_line(board, walk.result[1], side, banned)):
            out[i] = BanResult(depth, walk.result[0], walk.result[0], walk.result[1])  # never played: worth nothing
        else:
            held[i] = _Walk(board, side, banned, depth, own_moves)
    _walk_all(engine, list(held.values()))
    for i, walk in held.items():
        if walk.result is not None:
            out[i] = BanResult(probes[i][3], free[i].result[0], walk.result[0], walk.result[1])
    return out


def ban_cost(engine, board: chess.Board, side: chess.Color, banned: Banned, depth: int,
             own_moves: int = BAN_MOVES) -> Optional[BanResult]:
    """Play on from ``board`` with ``side`` never making a ``banned`` move for
    its next ``own_moves`` moves (the opponent answers freely), and compare
    the eval then with the eval after the same number of free moves (so the
    drift of the eval along a line doesn't count).  None when the idea isn't
    possible at all or a search came back empty."""
    return ban_costs(engine, [(board, side, banned, depth)], own_moves)[0]


def _banned_on_line(board: chess.Board, line: Sequence[chess.Move], side: chess.Color, banned: Banned):
    b = board.copy(stack=False)
    for move in line:
        yield b.turn == side and banned(b, move)
        b.push(move)


def agreed(results: Sequence[Optional[BanResult]], at_least: float) -> bool:
    """True when every depth's probe ran and found the idea worth ``at_least`` pawns."""
    return bool(results) and all(r is not None and r.cost >= at_least for r in results)


# ---------------------------------------------------------------------------
# Ideas to ban
# ---------------------------------------------------------------------------

def pawn_to(square: int) -> Banned:
    """Any pawn move onto ``square``."""
    return lambda b, m: m.to_square == square and b.piece_type_at(m.from_square) == chess.PAWN


def pawn_breaks(board: chess.Board, side: chess.Color) -> list[int]:
    """Squares where a pawn of ``side`` could step next move to attack an enemy
    pawn (a lever), whether or not it is ``side``'s turn now."""
    b = board.copy(stack=False)
    if b.turn != side:
        if b.is_check():
            return []
        b.push(chess.Move.null())
    out = []
    for move in b.legal_moves:
        if b.piece_type_at(move.from_square) != chess.PAWN or b.is_capture(move):
            continue
        attacked = chess.BB_PAWN_ATTACKS[side][move.to_square]
        if any(b.piece_type_at(s) == chess.PAWN and b.color_at(s) == (not side) for s in chess.SquareSet(attacked)):
            if move.to_square not in out:
                out.append(move.to_square)
    return out


# ---------------------------------------------------------------------------
# What a pawn break is worth (stage 3)
# ---------------------------------------------------------------------------

BREAK_MIN = 0.5         # pawns a break must be worth, at every probe depth, to be named
BREAK_GAP = 0.2         # how much more it must be worth after the played move than after the better one
BREAK_FAR_GAP = 0.4     # ... to say it is worth less after the better move
BREAK_TACTIC = 3.0      # a probe worth this much is a tactic (or a mate), not a pawn break
BREAK_DECIDED = 300     # centipawns: past this, the game is decided and breaks aren't the story
PROBE_DEPTHS = (12, 14)


def probe_depths(engine) -> tuple[int, ...]:
    """The two depths probes run at: 12, and the analysis depth up to 14
    (16 doubled the extra analysis time for little change).
    None when the analysis itself is too shallow for two depths to differ."""
    settings = getattr(engine, "settings", None)
    depth = getattr(settings, "depth", None) or PROBE_DEPTHS[1]
    if getattr(settings, "movetime", None):
        depth = PROBE_DEPTHS[1]
    deep = min(PROBE_DEPTHS[1], depth)
    return (PROBE_DEPTHS[0], deep) if deep >= PROBE_DEPTHS[0] + 2 else ()


@dataclass
class BreakValue:
    """What ``side``'s pawn break onto ``square`` is worth, per probe depth."""

    side: chess.Color
    square: int
    possible: bool                           # a pawn of ``side`` can step there next move
    results: list[Optional[BanResult]]       # one per depth; empty when not possible

    @property
    def costs(self) -> list[float]:
        return [0.0 if r is None else r.cost for r in self.results] if self.possible else [0.0]

    @property
    def complete(self) -> bool:
        return not self.possible or (bool(self.results) and all(r is not None for r in self.results))

    def worth(self, at_least: float = BREAK_MIN) -> bool:
        """Worth ``at_least`` pawns at every depth, and not so much that it is really a tactic."""
        return (self.possible and self.complete and min(self.costs) >= at_least
                and max(self.costs) < BREAK_TACTIC)

    def beats(self, other: "BreakValue", gap: float = BREAK_GAP) -> bool:
        """Worth ``gap`` pawns more than ``other`` at every depth (``other`` not possible counts as 0)."""
        if not (self.complete and other.complete):
            return False
        mine = self.costs
        theirs = other.costs if other.possible else [0.0] * len(mine)
        return len(mine) == len(theirs) and all(a - b >= gap for a, b in zip(mine, theirs))


def break_values(engine, jobs: Sequence[tuple[chess.Board, chess.Color, int]],
                 depths: Sequence[int]) -> list[BreakValue]:
    """:class:`BreakValue` for each (board, side, square), the searches of all
    of them spread over the engine's workers when it has several."""
    out = [BreakValue(side, sq, sq in pawn_breaks(board, side), []) for board, side, sq in jobs]
    tasks = [(i, d) for i, v in enumerate(out) if v.possible for d in depths]
    results = ban_costs(engine, [(jobs[i][0], jobs[i][1], pawn_to(jobs[i][2]), d) for i, d in tasks])
    for (i, _), r in zip(tasks, results):
        out[i].results.append(r)
    return out


def line_breaks(board: chess.Board, pv: Sequence[chess.Move], side: chess.Color,
                own_moves: int = BAN_MOVES) -> list[int]:
    """The pawn breaks ``side`` has now that ``pv`` plays within ``side``'s
    next ``own_moves`` moves, in the order played."""
    now = pawn_breaks(board, side)
    return [sq for sq in pawn_pushes(board, pv, side, own_moves) if sq in now]


def pawn_pushes(board: chess.Board, pv: Sequence[chess.Move], side: chess.Color,
                own_moves: int = BAN_MOVES) -> list[int]:
    """Squares ``side``'s pawns step to (not captures) in its next ``own_moves`` moves of ``pv``."""
    b = board.copy(stack=False)
    out: list[int] = []
    turns = 0
    for move in pv:
        if move not in b.legal_moves:
            break
        if b.turn == side:
            turns += 1
            if turns > own_moves:
                break
            if b.piece_type_at(move.from_square) == chess.PAWN and not b.is_capture(move) and move.to_square not in out:
                out.append(move.to_square)
        b.push(move)
    return out


def break_targets(board: chess.Board, side: chess.Color, square: int) -> list[int]:
    """The enemy pawns a pawn of ``side`` on ``square`` would attack."""
    return [s for s in chess.SquareSet(chess.BB_PAWN_ATTACKS[side][square])
            if board.piece_type_at(s) == chess.PAWN and board.color_at(s) == (not side)]


def break_origin(board: chess.Board, side: chess.Color, square: int) -> Optional[int]:
    """Where the pawn that can step to ``square`` stands."""
    step = -8 if side == chess.WHITE else 8
    for origin in (square + step, square + 2 * step):
        if 0 <= origin < 64 and board.piece_at(origin) == chess.Piece(chess.PAWN, side):
            return origin
        if not (0 <= origin < 64) or board.piece_at(origin) is not None:
            return None
    return None


# ---------------------------------------------------------------------------
# Live targets (stage 2): a pawn a side's play keeps aiming at
# ---------------------------------------------------------------------------

TARGET_WINDOW = 8       # plies per window
TARGET_SHARE = 0.6      # hits per engine line the target needs, in both windows
TARGET_LOOKBACK = 40    # plies searched back for where the aim began
OPENING_MOVES = 5       # an aim whose evidence starts this early is told as "since the opening"


@dataclass
class LiveTarget:
    square: int
    side: chess.Color       # whose play aims at it (the pawn is the other side's)
    since_move: int         # move number where the earliest window that agrees begins


def _history(ctx, plies: int) -> list:
    """``ctx`` and up to ``plies - 1`` plies before it, oldest first."""
    out = []
    c = ctx
    while c is not None and len(out) < plies:
        out.append(c)
        c = c.prev
    return out[::-1]


def _window_target(contexts: Sequence, end: int, side: chess.Color) -> Optional[int]:
    """The top hit of ``side`` over the window of plies ending at ``end``
    (exclusive) when it is an enemy pawn at >= TARGET_SHARE hits per line."""
    start = end - TARGET_WINDOW
    if start < 0:
        return None
    t = consensus_targets(contexts, start, end, side)
    if not t.lines or not t.hits:
        return None
    square, _ = t.hits.most_common(1)[0]
    board = contexts[end - 1].board
    if (board.piece_type_at(square) != chess.PAWN or board.color_at(square) == side
            or t.share(square) < TARGET_SHARE):
        return None
    return square


def live_target(ctx, side: chess.Color) -> Optional[LiveTarget]:
    """The enemy pawn ``side``'s play has been aiming at up to ``ctx`` (the
    position before ``ctx``'s move): the top hit across the engine lines of
    the last 8 plies and of the 8 plies ending 4 earlier, at >= 0.6 hits per
    line in both, and not simply taken by the best move now (that is a
    tactic, not a plan).  None when there is no such pawn."""
    contexts = _history(ctx, TARGET_LOOKBACK + TARGET_WINDOW)
    n = len(contexts)
    square = _window_target(contexts, n, side)
    if square is None or _window_target(contexts, n - TARGET_WINDOW // 2, side) != square:
        return None
    best = ctx.best_move
    if best is not None and best.to_square == square and ctx.board.is_capture(best):
        return None
    end = n - TARGET_WINDOW // 2
    while end - 2 >= TARGET_WINDOW and _window_target(contexts, end - 2, side) == square:
        end -= 2
    return LiveTarget(square, side, contexts[end - TARGET_WINDOW].board.fullmove_number)


@dataclass
class Aim:
    """One stretch of the game where ``side``'s play kept aiming at one enemy pawn."""

    side: chess.Color
    square: int
    first: int              # 0-based ply index where the aim was first seen (with the history behind it)
    last: int               # last such ply
    since_move: int         # move number where the evidence for it begins
    outcome: str            # "taken" | "moved" | "standing"
    outcome_ply: Optional[int] = None   # the ply that took or moved the pawn
    moved_to: Optional[int] = None


AIM_MIN_PLIES = 6       # an aim must be seen on this many plies (gaps of one ply allowed)


def aims(contexts: Sequence) -> list[Aim]:
    """Every pawn a side's play aimed at for a stretch of the game, in game
    order, with what became of it: taken by that side, moved on, or still
    standing when the aim faded.  Outcomes are only things that happened on
    the board, never an eval (design/long-term-strategy.md, rule C)."""
    found: list[Aim] = []
    for side in (chess.WHITE, chess.BLACK):
        run: Optional[Aim] = None
        for i, ctx in enumerate(contexts):
            t = live_target(ctx, side)
            if t is not None and run is not None and t.square == run.square and i - run.last <= 2:
                run.last = i
                continue
            if run is not None:
                found.append(run)
                run = None
            if t is not None:
                run = Aim(side, t.square, i, i, t.since_move, "standing")
        if run is not None:
            found.append(run)
    kept = [a for a in found if a.last - a.first + 1 >= AIM_MIN_PLIES]
    for a in kept:
        _settle(a, contexts)
    return sorted(kept, key=lambda a: a.first)


def _settle(aim: Aim, contexts: Sequence) -> None:
    """What happened to the pawn from the start of the aim until two moves after it faded."""
    pawn = contexts[aim.first].board.piece_at(aim.square)
    for j in range(aim.first, min(len(contexts), aim.last + 5)):
        ctx = contexts[j]
        if ctx.after.piece_at(aim.square) == pawn:
            continue
        if ctx.move.from_square == aim.square:
            aim.outcome, aim.moved_to = "moved", ctx.move.to_square
        else:
            aim.outcome = "taken"  # only the aiming side can take it (en passant included)
        aim.outcome_ply = j
        return
