"""Move classification.

Every move is judged by *expected-score loss*: how much of the mover's
winning chances (0..1, see :mod:`chess_explainer.scoring`) it gives away
compared with the engine's best move.  The bands mirror Chess.com's
"expected points" bands.  On top of that come the special labels:

* forced     - the only legal move
* book       - a known opening move that doesn't lose ground
* brilliant  - a sound sacrifice of at least a piece (or the exchange) that is
               the best or nearly the best move, played when the position
               wasn't already trivially won
* great      - an "only move": the best move when every alternative is much
               worse (and it isn't just an obvious recapture)
* miss       - failing to punish the opponent's mistake (the opportunity it
               created is gone after this move)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Optional, Sequence

import chess

from .board_tools import balance, captured_piece_type, en_prise, forced_turn, see, value
from .lines import QUICK, play_line
from .scoring import expected_score

if TYPE_CHECKING:  # pragma: no cover
    from .analysis import PlyContext
    from .engine import EngineLine

ORDER = [
    "brilliant", "great", "best", "excellent", "good", "book", "forced",
    "inaccuracy", "mistake", "miss", "blunder",
]

SYMBOLS = {
    "brilliant": "!!",
    "great": "!",
    "best": "",
    "excellent": "",
    "good": "",
    "book": "",
    "forced": "",
    "inaccuracy": "?!",
    "mistake": "?",
    "miss": "?",
    "blunder": "??",
}

LABELS = {
    "brilliant": "Brilliant",
    "great": "Great move",
    "best": "Best",
    "excellent": "Excellent",
    "good": "Good",
    "book": "Book",
    "forced": "Forced",
    "inaccuracy": "Inaccuracy",
    "mistake": "Mistake",
    "miss": "Miss",
    "blunder": "Blunder",
}

NEGATIVE = {"inaccuracy", "mistake", "miss", "blunder"}


@dataclass(frozen=True)
class Thresholds:
    """Upper bounds on expected-score loss for each band."""

    best: float = 0.002
    excellent: float = 0.02
    good: float = 0.05
    inaccuracy: float = 0.10
    mistake: float = 0.20
    # "Only move" detection: the second-best move must be this much worse.
    only_move_gap: float = 0.15
    # Brilliant sacrifices: don't award when the mover had an easy win anyway.
    trivially_winning: float = 0.95


@dataclass(frozen=True)
class Sacrifice:
    square: int        # where the offered piece stands after the move
    piece_type: int
    gain: int          # what the opponent nets by taking it (SEE)
    net: int           # gain minus whatever the move itself captured


def find_sacrifice(board: chess.Board, move: chess.Move,
                   previous: Optional[chess.Board] = None) -> Optional[Sacrifice]:
    """Does ``move`` offer a piece (not a pawn) that the opponent can take at
    a profit of at least two pawns, giving up material on balance?

    Pieces that were already hanging before the move need care:

    * a piece that was hanging and moves on (a desperado grabbing something
      on its way out) is only charged for the extra material it offers;
    * leaving an attacked piece where it is counts as a sacrifice (17...Be6!!
      in the Game of the Century leaves the queen en prise), unless the move
      creates an equal counterattack, so that taking it merely trades, or
      something at least as valuable was hanging too and needed saving;
    * when the mover is in check, whatever was hanging was lost anyway, so it
      isn't a sacrifice; nor is a trapped piece that had no safe square;
    * ``previous`` (the position right after the mover's previous move, with
      the opponent to move) stops the same piece from being "sacrificed"
      again on every move it stays en prise: if the opponent could already
      have taken it then, the offer isn't new.
    """
    color = board.turn
    after = board.copy(stack=False)
    after.push(move)
    if after.is_checkmate():
        return None
    captured = value(captured_piece_type(board, move))
    if move.promotion:
        captured += value(move.promotion) - 1
    offers_after = en_prise(after, color)
    if not offers_after:
        return None
    in_check = board.is_check()
    # What was already hanging before the move.  When the mover is in check
    # we can't "pass" to ask, so look at the position with the turn flipped.
    offers_before = en_prise(board, color) if not in_check else en_prise(forced_turn(board, not color), color)
    counter = max((value(after.piece_type_at(s)) for s in en_prise(after, not color)), default=0)
    best: Optional[Sacrifice] = None
    for square, (gain, _) in offers_after.items():
        piece_type = after.piece_type_at(square)
        if piece_type == chess.PAWN:
            continue
        moved = square == move.to_square
        origin = move.from_square if moved else square
        if origin in offers_before:
            if in_check:
                continue
            if moved:
                gain -= offers_before[origin][0]
            elif counter >= value(piece_type) or any(
                    value(board.piece_type_at(s)) >= value(piece_type) for s in offers_before if s != origin):
                continue  # a counterattack, or something bigger needed saving first
            elif not _has_safe_move(board, origin):
                continue  # trapped: it was lost anyway
            elif (previous is not None and previous.piece_at(origin) == board.piece_at(origin)
                  and origin in en_prise(previous, color)):
                continue  # already offered on the previous move
        if best is None or gain > best.gain:
            best = Sacrifice(square, piece_type, gain, gain - captured)
    if best is None or best.gain < 2 or best.net < 1:
        return None
    return best


def forced_loss(board: chess.Board, move: chess.Move, sac: Sacrifice,
                line_for: Callable[[chess.Move], Optional["EngineLine"]],
                first: Sequence[chess.Move] = ()) -> Optional[list[chess.Move]]:
    """Was the piece ``sac`` offers lost whatever the mover did?  Only asked
    out of check, where the choice is narrow: 20.Ke2 out of a queen check on
    the first rank leaves the rook on h1 to be taken, but so does every
    other reply (20.Kd2 Qxh1, or the block 20.Rb1 Qxb1+ and Qxh1).  Each other legal
    move is searched (``line_for``, the moves in ``first`` first); the loss is
    forced when in every line the opponent takes the piece, where it stands,
    within a few plies, or wins at least as much some other way (a block
    that saves the rook but drops the queen).  Returns the first line that
    takes the piece, up to the capture ([] when there is none, e.g. the
    move was the only legal one), else None."""
    if not board.is_check() or sac.square == move.to_square:
        return None  # a piece moved into capture was put there by choice
    square = sac.square
    rank = {m: i for i, m in enumerate(first)}
    others = sorted((m for m in board.legal_moves if m != move), key=lambda m: rank.get(m, len(rank)))
    if len(others) > 12 or any(m.from_square == square for m in others):
        return None  # plenty of choice, or the piece itself could act
    witness: Optional[list[chess.Move]] = None
    for alt in others:
        line = line_for(alt)
        pv = list(line.pv)[:QUICK] if line is not None else []
        taken = next((ply for ply, m in enumerate(pv) if ply % 2 and m.to_square == square), None)
        if taken is not None and not any(m.from_square == square for m in pv[:taken]):
            witness = witness or pv[:taken + 1]
        elif not pv or play_line(board, pv, board.turn, max_plies=QUICK).material_by(QUICK) > -(sac.gain - 1):
            return None  # this reply keeps the piece without losing as much otherwise
    return witness or []


def _has_safe_move(board: chess.Board, square: int) -> bool:
    """Can the piece on ``square`` (side to move) step to a square where it
    can't be won?"""
    for move in board.legal_moves:
        if move.from_square != square:
            continue
        b = board.copy(stack=False)
        b.push(move)
        if not any(see(b, m) > 0 for m in b.generate_legal_captures(to_mask=chess.BB_SQUARES[move.to_square])):
            return True
    return False


def won_straight_back(ctx: "PlyContext", square: int) -> bool:
    """Does the engine's reply take the offered piece on ``square``, with the
    mover level again (or better) on its very next move, and staying so?
    Then the piece only went for a moment (16...Ne5 17.dxe5 Rxd3): no
    sacrifice.  Material that comes back later, after more play, still
    counts as one (13.Rxd7!! Rxd7 14.Rd1 in the Opera Game)."""
    reply = ctx.reply_line
    if reply is None or reply.move is None or reply.move.to_square != square or not ctx.after.is_capture(reply.move):
        return False
    me = ctx.board.turn
    outcome = play_line(ctx.after, list(reply.pv), me, max_plies=4)
    start = balance(ctx.board, me)
    return len(outcome.moves) >= 2 and all(balance(outcome.board_at(j), me) >= start
                                           for j in range(2, len(outcome.moves) + 1))


def capture_on(after: chess.Board, square: int) -> Optional[chess.Move]:
    """The cheapest capture of the piece on ``square`` (the way it would be taken)."""
    captures = [m for m in after.legal_moves if m.to_square == square and after.is_capture(m)]
    if not captures:
        return None
    return min(captures, key=lambda m: value(after.piece_type_at(m.from_square)))


def comes_back_plies(board: chess.Board, after: chess.Board, pv: Sequence[chess.Move], max_k: int = 6) -> int:
    """After the move (``board`` -> ``after``) and the line ``pv`` that takes the offered
    piece, the number of plies (2, 4 or 6) after which the mover is level again or better
    than before the move, and stays so to the end of the line; 0 if not.  The fork trick
    (4...Nxe4 5.Nxe4 d5) and 7...Nxb4 8.cxb4 Bxb4+ 9.Bd2 Bxa3 win the piece straight back:
    no sacrifice.  ``max_k`` caps the wait: the Opera Game's 10.Nxb5 cxb5 11.Bxb5+ Nbd7 12.O-O-O
    Rb8 13.Rxd7 only gets the knight back after a quiet move, so its offer still counts (max_k=4)."""
    me = board.turn
    o = play_line(after, list(pv), me, max_plies=6)
    start = balance(board, me)
    for k in (2, 4, 6):
        if k <= max_k and k <= len(o.moves) and all(balance(o.board_at(j), me) >= start
                                                    for j in range(k, len(o.moves) + 1)):
            return k
    return 0


def takes_pawn_about_to_queen(board: chess.Board, move: chess.Move) -> bool:
    """The move captures an enemy pawn one step from promoting (on the
    mover's second rank): giving a piece for it stops a new queen."""
    if board.piece_type_at(move.to_square) != chess.PAWN or board.color_at(move.to_square) == board.turn:
        return False
    return chess.square_rank(move.to_square) == (1 if board.turn == chess.WHITE else 6)


def own_previous_board(ctx: "PlyContext") -> Optional[chess.Board]:
    """The position right after the mover's previous move (opponent to move)."""
    if ctx.prev is None or ctx.prev.prev is None:
        return None
    return ctx.prev.board


def is_recapture(ctx: "PlyContext") -> bool:
    prev = ctx.prev
    if prev is None or not prev.board.is_capture(prev.move):
        return False
    return ctx.move.to_square == prev.move.to_square and ctx.board.is_capture(ctx.move)


def _second_best_expected(ctx: "PlyContext") -> Optional[float]:
    others = [line for line in ctx.lines_before if line.move != ctx.lines_before[0].move]
    if not others:
        return None
    return expected_score(others[0].pov(ctx.color))


def classify(ctx: "PlyContext", t: Thresholds = Thresholds()) -> str:
    board, move = ctx.board, ctx.move
    if board.legal_moves.count() == 1:
        return "forced"
    won = getattr(ctx, "book_win", None)
    if won is not None:
        # King and rook (or queen) against a lone king: the lone king has nothing to choose, and
        # a slower route to mate is no "blunder" while the win stays in hand.
        if won != ctx.color:
            return "forced"
        return "best" if ctx.is_best else "excellent"
    loss = ctx.loss

    # A book move stays Book unless it really costs something: 3...d5 in the King's Gambit read Book
    # in one game and Inaccuracy in another on a 0.1 engine difference, and 2.f4 is an opening, not
    # a hung pawn.
    if ctx.in_book and loss < t.inaccuracy:
        return "book"

    if loss < t.excellent:
        special = _special(ctx, t)
        if special:
            return special

    if ctx.is_best or loss <= t.best:
        best, played = ctx.best_score, ctx.played_score
        if (not ctx.is_best and best.is_mate() and played.is_mate()
                and 0 < best.mate() < played.mate()):
            return "excellent"  # still mates, just more slowly than possible
        return "best"
    if loss < t.excellent:
        return _mate_floor(ctx, "excellent")
    if loss < t.good:
        return _mate_floor(ctx, "good")

    if loss >= t.inaccuracy and _is_miss(ctx, t):
        return "miss"
    if loss < t.inaccuracy:
        label = "inaccuracy"
    elif loss < t.mistake:
        label = "mistake"
    else:
        label = "blunder"
    return _mate_floor(ctx, label)


LONG_MATE = 5      # moves: a mate this long is not "the" point of a move in a decided game
DECIDED_CP = 500   # centipawns: the game is decided for one side anyway


def _mate_floor(ctx: "PlyContext", label: str) -> str:
    """Allowing a forced mate, or letting one slip, is judged at least as
    harshly as Lichess does, even when the expected-score loss is small
    because the position was already lopsided."""
    best, played = ctx.best_score, ctx.played_score
    severity = ORDER.index
    floor = None
    allows_mate = played.is_mate() and played.mate() < 0 and not (best.is_mate() and best.mate() < 0)
    loses_mate = best.is_mate() and best.mate() > 0 and not (played.is_mate() and played.mate() > 0)
    # A long mate (five moves or more) in a position that is decided anyway is no error to learn
    # from: at -13 "38.Kc3?! allows mate in 7" and "38...Ned5+?! misses mate in 7" filled a game with
    # ten such cards. Short mates still count.
    if allows_mate:
        cp = best.score(mate_score=10_000)
        if -played.mate() >= LONG_MATE and cp <= -DECIDED_CP:
            return label
        floor = "blunder" if cp > -700 else "mistake" if cp > -1000 else "inaccuracy"
    elif loses_mate:
        cp = played.score(mate_score=10_000)
        if best.mate() >= LONG_MATE and cp >= DECIDED_CP:
            return label
        floor = "inaccuracy" if cp > 999 else "mistake" if cp > 700 else "blunder"
    if floor and severity(floor) > severity(label):
        return floor
    return label


def _special(ctx: "PlyContext", t: Thresholds) -> Optional[str]:
    """Brilliant / great checks for a (nearly) best move."""
    board, move = ctx.board, ctx.move
    if ctx.after.is_checkmate():
        # Mate itself is "best"; a sacrifice leading to it is judged on the
        # move that sacrifices.
        return None
    second = _second_best_expected(ctx)

    sac = find_sacrifice(board, move, own_previous_board(ctx)) if ctx.lost_anyway is None else None
    if sac is not None and won_straight_back(ctx, sac.square):
        sac = None  # 16...Ne5 17.dxe5 Rxd3: the knight is won straight back, no sacrifice
    take = ctx.take_line
    if sac is not None and take is not None and comes_back_plies(board, ctx.after, take.pv, max_k=4):
        sac = None  # 7...Nxb4 8.cxb4 Bxb4+ 9.Bd2 Bxa3: declined by the engine, but taking it gives it straight back
    if sac is not None and takes_pawn_about_to_queen(board, move):
        sac = None  # 52.Nxf2 Bxf2: the knight goes for a pawn that was about to queen, no sacrifice
    if (sac is not None and ctx.e_played >= 0.45 and not is_recapture(ctx)
            and (second is None or second < t.trivially_winning)):
        return "brilliant"

    if second is None or board.legal_moves.count() <= 2:
        return None
    gap = ctx.e_best - second
    if gap < t.only_move_gap or ctx.e_played < 0.25:
        return None
    if is_recapture(ctx):
        return None
    if board.is_capture(move):
        captured = captured_piece_type(board, move)
        if captured and see(board, move) >= value(captured) >= 3:
            return None  # simply taking a free piece
        if captured and value(captured) >= 3 and see(board, move) >= 2:
            # 3...Bxd1 (the queen for a bishop), 11.dxc6 (a knight for a pawn), 43.Bxd8+ (the exchange):
            # taking a piece the opponent left en prise is no find, even when it is defended.
            return None
        prev = ctx.prev
        if (captured and prev is not None and prev.board.is_capture(prev.move) and see(board, move) >= 0
                and value(captured) >= value(captured_piece_type(prev.board, prev.move) or chess.PAWN)):
            return None  # 12.Bxd8 Nxd1, 49...Rxc6 50.Rxa2: winning back what was just taken
        if captured == chess.PAWN and see(board, move) >= 1:
            rank = chess.square_rank(move.to_square)
            if (rank >= 5) if board.color_at(move.to_square) == chess.WHITE else (rank <= 2):
                return None  # 56...Rxa7: stopping a pawn about to queen is no find
    own_last = ctx.prev.prev if ctx.prev is not None else None
    if own_last is not None and own_last.classification == "great":
        return None  # 52...Kf4! 53...Kg3! 54...Kxh3! ...: one find, then the moves that follow from it
    return "great"


def _is_miss(ctx: "PlyContext", t: Thresholds) -> bool:
    prev = ctx.prev
    if prev is None or prev.loss < t.inaccuracy:
        return False
    played = ctx.played_score
    if played.is_mate() and played.mate() < 0:
        return False  # 16...axb5 allows Qa8#: graded as allowing mate, not as a missed chance
    # The mover's winning chances before the opponent's error...
    before_error = 1.0 - prev.e_best
    # ...and after this move: a miss means we merely failed to cash in,
    # not that we made things worse than they were before the error.
    return ctx.e_played >= before_error - 0.05
