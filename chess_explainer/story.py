"""What kind of game was it?  A one-sentence headline for the summary.

Games are not all told the same way.  A miniature is about the trap that
ended it; a comeback is about the moment the tide turned; a draw that one
side should have won is about the win that got away; a game lost on time is
about the position on the board when the clock ran out.  :func:`game_story`
reads the evaluation through the game (from the per-move analysis), decides
which of these shapes fits, and writes the headline for it, plus, when the
report is written for one player, the one move that player should take away.

Everything here is computed from numbers the analysis already has (the
evaluation before and after each move, the classification and the result);
nothing is guessed from the position.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

import chess

from .classify import NEGATIVE
from .episodes import level_word, rank
from .language import Voice
from .positional import basic_mate_winner

LEAD = 2            # "clearly better" or more: someone is ahead
WINNING = 4         # "winning": a draw from here let a win slip
COMEBACK = 3        # "much worse" or worse: winning from here is a comeback
MINIATURE_MOVES = 25
EARLY_MOVE = 15


@dataclass
class Story:
    shape: str          # e.g. "miniature", "comeback", "missed-win" (see SHAPES)
    headline: str       # one sentence, leads the summary
    lesson: str = ""    # for the reader, when the report is written for one player


SHAPES = (
    "unfinished", "time", "flagged-win", "early-resignation", "stalemate-escape", "missed-win", "uneasy-draw",
    "balanced-draw", "comeback", "miniature", "seesaw", "reprieve", "one-way", "one-mistake", "squeeze",
    "endgame", "decided",
)


def game_story(contexts: Sequence, moves: Sequence, result: str, termination: str, voice: Voice,
               final: Optional[chess.Board] = None) -> Optional[Story]:
    """The story of the game, or None for an empty one.  ``moves`` are the
    per-move reports (for refs, symbols and short texts) in the same order as
    ``contexts``."""
    if not contexts:
        return None
    t = _Trace(contexts, moves, result, termination.lower(), final)
    story = (_unfinished(t, voice) or _time(t, voice) or _resignation(t, voice) or _draw(t, voice)
             or _decisive(t, voice))
    if story is not None and voice.player is not None:
        story.lesson = _lesson(t, voice)
    return story


class _Trace:
    """The evaluation through the game, from White's side, after each move."""

    def __init__(self, contexts, moves, result, termination, final):
        self.contexts, self.moves, self.result, self.termination = contexts, moves, result, termination
        self.final = final if final is not None else contexts[-1].after
        self.white = [rank(c.eval_after, chess.WHITE) for c in contexts]
        books = [k for k, c in enumerate(contexts) if getattr(c, "in_book", False)]
        self.start = books[-1] + 1 if books else 0       # first move after the opening book
        self.winner: Optional[chess.Color] = {"1-0": chess.WHITE, "0-1": chess.BLACK}.get(result)
        self.last_move = contexts[-1].move_number

    def level(self, k: int, color: chess.Color) -> int:
        return self.white[k] if color == chess.WHITE else -self.white[k]

    def levels(self, color: chess.Color, start: Optional[int] = None) -> list[int]:
        begin = self.start if start is None else start
        return [self.level(k, color) for k in range(begin, len(self.white))]

    def best_level(self, color: chess.Color) -> tuple[int, int]:
        """(highest level ``color`` reached after the opening, the move where it first did)."""
        best, at = -5, -1
        for k in range(self.start, len(self.white)):
            if self.level(k, color) > best:
                best, at = self.level(k, color), k
        return best, at

    def end_level(self, color: chess.Color) -> int:
        return self.level(len(self.white) - 1, color)

    def decisive(self, color: chess.Color) -> Optional[int]:
        """The move after which ``color`` stayed clearly ahead to the end."""
        k = len(self.white) - 1
        if self.level(k, color) < LEAD:
            return None
        while k > 0 and self.level(k - 1, color) >= LEAD:
            k -= 1
        return k

    def lead_changes(self) -> int:
        leader, changes, held = None, 0, 0
        candidate = None
        for k in range(self.start, len(self.white)):
            now = chess.WHITE if self.white[k] >= LEAD else chess.BLACK if self.white[k] <= -LEAD else None
            if now is None:
                candidate, held = None, 0
                continue
            if now == candidate:
                held += 1
            else:
                candidate, held = now, 1
            if held >= 2 and now != leader:   # a lead counts once it survives the reply
                if leader is not None:
                    changes += 1
                leader = now
        return changes

    def ref(self, k: int) -> str:
        m = self.moves[k]
        return f"{m.ref}{m.symbol}"

    def mated(self) -> bool:
        return self.final.is_checkmate()

    def blunders(self, color: chess.Color) -> int:
        return sum(1 for c in self.contexts if c.color == color and c.classification == "blunder")


# ---------------------------------------------------------------------------
# Shapes
# ---------------------------------------------------------------------------

def _unfinished(t: _Trace, voice: Voice) -> Optional[Story]:
    if t.result in ("1-0", "0-1", "1/2-1/2"):
        return None
    level = t.end_level(chess.WHITE)
    if abs(level) < 1:
        return Story("unfinished", "The game is unfinished, and the position is level.")
    side = chess.WHITE if level > 0 else chess.BLACK
    return Story("unfinished", f"The game is unfinished; {voice.says(side, 'is', 'are')} "
                               f"{level_word(abs(level))}.")


def _time(t: _Trace, voice: Voice) -> Optional[Story]:
    if "time" not in t.termination or t.winner is None:
        return None
    loser = not t.winner
    level = t.end_level(loser)
    who = voice.side(loser, True)
    if level >= LEAD:
        return Story("time", f"{who} lost on time while {_being(voice, loser, level)}: the clock, not the board, "
                             f"decided this one.")
    if level <= -LEAD:
        return Story("time", f"{who} lost on time, but the position was already {level_word(level)} for "
                             f"{voice.obj(loser)}.")
    return Story("time", f"{who} lost on time in a position that was still {level_word(level)}.")


def _being(voice: Voice, color: chess.Color, level: int) -> str:
    return level_word(level)


def _resignation(t: _Trace, voice: Voice) -> Optional[Story]:
    if t.winner is None or t.mated() or "abandon" in t.termination:
        return None
    loser = not t.winner
    level = t.end_level(loser)
    if level > -LEAD:
        return Story("early-resignation", f"{voice.side(loser, True)} resigned in a position that was "
                                          f"{level_word(level)}, so there was still a game to play.")
    return None


def _draw(t: _Trace, voice: Voice) -> Optional[Story]:
    if t.result != "1/2-1/2":
        return None
    white_best, white_at = t.best_level(chess.WHITE)
    black_best, black_at = t.best_level(chess.BLACK)
    side, best, at = ((chess.WHITE, white_best, white_at) if white_best >= black_best
                      else (chess.BLACK, black_best, black_at))
    who = voice.side(side, True)
    end = t.end_level(chess.WHITE)
    if abs(end) >= LEAD and "agree" in t.termination:
        ahead = chess.WHITE if end > 0 else chess.BLACK
        return Story("uneasy-draw", f"The players agreed a draw although {voice.says(ahead, 'was', 'were')} "
                                    f"{level_word(abs(end))}.")
    if "time" in t.termination and abs(end) >= WINNING:
        # Drawn on time from a winning position (a flag fall against a lone king): the clock, not
        # the last swing, is the story.
        ahead = chess.WHITE if end > 0 else chess.BLACK
        since = _basic_mate_since(t, ahead)
        who_a = voice.side(ahead, True)
        if since is not None:
            piece = "queen" if t.contexts[since].after.pieces(chess.QUEEN, ahead) else "rook"
            spent = (len(t.contexts) - since) // 2
            return Story("flagged-win", f"{who_a} {voice.verb(ahead, 'was', 'were')} winning to the end: from move "
                                        f"{t.contexts[since].move_number} it was king and {piece} against king, but "
                                        f"the mate didn't come in {spent} moves and the clock ran out, so the game "
                                        f"was drawn.")
        return Story("flagged-win", f"{who_a} {voice.verb(ahead, 'was', 'were')} {level_word(abs(end))} when the "
                                    f"clock ran out, and the game was drawn on time.")
    if t.final.is_stalemate() and best >= WINNING:
        return Story("stalemate-escape", f"{who} had a win after {t.ref(at)} but let the game end in stalemate.")
    if best >= WINNING:
        slip = _costliest(t, side, at)
        how = f" with {t.ref(slip)}" if slip is not None else ""
        return Story("missed-win", f"{who} {voice.verb(side, 'was', 'were')} {level_word(best)} after {t.ref(at)} "
                                   f"but let the win slip{how}, and the game was drawn.")
    if max(white_best, black_best) <= 1:
        return Story("balanced-draw", "A balanced game: neither side was ever more than slightly better, "
                                      "and it ended in a draw.")
    return Story("balanced-draw", f"Both sides had chances ({who} {voice.verb(side, 'was', 'were')} "
                                  f"{level_word(best)} after {t.ref(at)}), and it ended in a draw.")


def _basic_mate_since(t: _Trace, color: chess.Color) -> Optional[int]:
    """The move from which ``color`` had king and rook (or queen) against king to the end."""
    since = None
    for k, c in enumerate(t.contexts):
        if basic_mate_winner(c.after) == color:
            if since is None:
                since = k
        else:
            since = None
    return since


def _decisive(t: _Trace, voice: Voice) -> Optional[Story]:
    if t.winner is None:
        return None
    winner, loser = t.winner, not t.winner
    W, L = voice.side(winner, True), voice.side(loser)
    k = t.decisive(winner)
    if k is None:   # e.g. a mate out of nowhere, or the result does not match the board
        return Story("decided", f"{W} won in the end.")
    by, ref = t.contexts[k].color, t.ref(k)
    # 15...bxc6 only took back a piece: the lead came from an earlier error, not from the recapture.
    earlier = [(t.contexts[j].loss, j) for j in range(t.start, k)
               if t.contexts[j].color == loser and t.contexts[j].classification in NEGATIVE
               and t.contexts[j].loss >= 0.10]
    if by == loser and not earlier and t.contexts[k].classification not in NEGATIVE:
        # 9...Qd7 was a good move: the lead came from small slips before it (7...Be7?!).
        earlier = [(t.contexts[j].loss, j) for j in range(t.start, k)
                   if t.contexts[j].color == loser and t.contexts[j].classification in NEGATIVE]
    if by == loser and t.contexts[k].classification in NEGATIVE:
        turn = f"{L} went wrong with {ref}"
    elif by == loser and earlier:
        # 20.Ng5+ was not an error: the lead came from 16.Nxd7?? earlier.
        turn = f"{L} went wrong with {t.ref(max(earlier)[1])}"
    elif by == winner and _is_recapture(t.moves[k]) and earlier:
        turn = f"{L} went wrong with {t.ref(max(earlier)[1])}"
    elif by == winner and _is_recapture(t.moves[k]):
        turn = f"{_lower(W)} pulled ahead after {ref}"
    elif by == winner:
        turn = f"{_lower(W)} took over with {ref}"
    else:
        turn = f"{_lower(W)} pulled ahead after {ref}"

    if t.last_move <= MINIATURE_MOVES and t.contexts[k].move_number <= EARLY_MOVE:
        return Story("miniature", f"A short game: {turn}, and {L} never recovered.")
    changes = t.lead_changes()
    if changes >= 2:
        return Story("seesaw", f"A see-saw game: the lead changed hands {_times(changes)} before {turn}.")
    # A comeback: the winner was clearly losing (and it stood after the reply) before turning it round.
    dips = [j for j in range(t.start, k) if t.level(j, winner) <= -COMEBACK
            and j + 1 < len(t.white) and t.level(j + 1, winner) <= -COMEBACK]
    if dips:
        low = min(dips, key=lambda j: t.level(j, winner))
        return Story("comeback", f"{W} came back from a {level_word(t.level(low, winner))} position after "
                                 f"{t.ref(low)}; the game turned when {turn}.")
    # A reprieve: the winner blundered earlier and the loser did not take it.
    slips = [j for j in range(t.start, k - 1) if t.contexts[j].color == winner and t.level(j, winner) <= -LEAD
             and t.contexts[j].classification in NEGATIVE and t.contexts[j].loss >= 0.10
             and t.level(j + 1, winner) > -LEAD and t.contexts[j + 1].classification in NEGATIVE]
    if slips:
        j = slips[0]
        miss = t.contexts[j + 1]
        missed = ""
        if getattr(miss, "best_move", None) is not None:
            number = f"{miss.move_number}." if miss.color == chess.WHITE else f"{miss.move_number}..."
            missed = f" ({t.ref(j + 1)} missed {number}{miss.board.san(miss.best_move)})"
        return Story("reprieve", f"{voice.side(loser, True)} let {voice.obj(winner)} off the hook after "
                                 f"{t.ref(j)}{missed}, and then {turn}.")
    if t.contexts[k].move_number <= EARLY_MOVE:
        return Story("one-way", f"{W} {voice.verb(winner, 'was', 'were')} in control from early on: "
                                f"{turn}, and the lead never slipped.")
    before = t.levels(winner)[: max(0, k - t.start)]
    level_until = before and max(abs(v) for v in before) <= 1
    big = [c for c in t.contexts[t.start:k + 1] if c.color == loser and c.loss >= 0.15]
    if level_until and by == loser and t.contexts[k].classification in NEGATIVE:
        return Story("one-mistake", f"The game was level until {ref}, which decided it.")
    if not big:
        return Story("squeeze", f"{W} won without any one big mistake from {L}: "
                                f"{_possessive(voice, winner)} edge grew a little at a time until {ref}.")
    if _phase(t.contexts[k]) == "endgame":
        return Story("endgame", f"The game was decided in the endgame: {turn}.")
    return Story("decided", f"The game was decided when {turn}.")


def _is_recapture(move) -> bool:
    return "recapture" in getattr(move, "tags", ())


def _costliest(t: _Trace, color: chess.Color, after: int) -> Optional[int]:
    """``color``'s most expensive move after ``after`` (at least 0.10 expected score), if any."""
    own = [(t.contexts[j].loss, j) for j in range(after + 1, len(t.contexts))
           if t.contexts[j].color == color and t.contexts[j].loss >= 0.10]
    return max(own)[1] if own else None


def _phase(ctx) -> str:
    from .positional import game_phase
    board = getattr(ctx, "board", None)
    return game_phase(board, getattr(ctx, "in_book", False)) if board is not None else ""


def _lesson(t: _Trace, voice: Voice) -> str:
    """The one move the reader should take away: their costliest error, or their best move."""
    me = voice.player
    since = _basic_mate_since(t, me) if "time" in t.termination and t.result == "1/2-1/2" else None
    if since is not None:
        piece = "queen" if t.contexts[since].after.pieces(chess.QUEEN, me) else "rook"
        most = 10 if piece == "queen" else 16
        return (f"The thing to learn from this game is the king and {piece} mate: it never takes more than "
                f"{most} moves from any position, and not knowing it turned this win into a draw.")
    mine = [(c.loss, k) for k, c in enumerate(t.contexts)
            if c.color == me and c.classification in NEGATIVE and c.loss >= 0.10]
    if mine:
        _, k = max(mine)
        m = t.moves[k]
        return f"The move to learn from is {m.ref}{m.symbol}: {_lower_first(m.short).rstrip('.')}."
    good = [k for k, c in enumerate(t.contexts) if c.color == me and c.classification in ("brilliant", "great")
            and not _is_recapture(t.moves[k])]  # 17.Bxd8! only took back the queen
    if good:
        m = t.moves[good[0]]
        return f"Your best moment was {m.ref}{m.symbol}: {_lower_first(m.short).rstrip('.')}."
    return ""


def _lower_first(text: str) -> str:
    """Lower-case the first letter mid-sentence, except for the side names."""
    if text.startswith(("White ", "Black ", "White'", "Black'")):
        return text
    return text[:1].lower() + text[1:]


def _possessive(voice: Voice, color: chess.Color) -> str:
    return voice.poss(color)


def _times(n: int) -> str:
    return {1: "once", 2: "twice", 3: "three times", 4: "four times"}.get(n, f"{n} times")


def _lower(text: str) -> str:
    """"You ..." / "Your opponent ..." mid-sentence; side names keep their capital."""
    if text.startswith(("You", "Your")):
        return text[0].lower() + text[1:]
    return text


# ---------------------------------------------------------------------------
# The clock
# ---------------------------------------------------------------------------

LOW_TIME_SHARE = 0.10   # under a tenth of the starting time...
LOW_TIME_FLOOR = 30.0   # ...or under 30 seconds, whichever is more


def clock_note(contexts: Sequence, clocks: Sequence[Optional[float]], voice: Voice,
               base: Optional[float] = None, key: Sequence[int] = (), refs: Sequence[str] = ()) -> str:
    """One sentence when the clock explains the errors: most of one side's errors (at least two)
    came with little time left, or key moments (indices ``key``, named by ``refs``) were played
    with little time left.  ``clocks`` are the seconds left after each move (from the PGN's
    [%clk] comments), aligned with ``contexts``; None where unknown."""
    if not clocks or all(c is None for c in clocks):
        return ""
    if base is None:
        base = max(c for c in clocks if c is not None)
    low = max(LOW_TIME_FLOOR, LOW_TIME_SHARE * base)
    notes = []
    for color in (chess.WHITE, chess.BLACK):
        errors = [k for k, c in enumerate(contexts) if c.color == color and c.classification in NEGATIVE
                  and k < len(clocks)]
        # The clock after the move shows what was left when it was played (give or take the increment).
        rushed = [k for k in errors if clocks[k] is not None and clocks[k] < low]
        if len(rushed) >= 2 and 2 * len(rushed) >= len(errors):
            notes.append((len(rushed), f"{len(rushed)} of {voice.poss(color)} {len(errors)} errors came with "
                                       f"under {_duration(low)} on the clock"))
    hurried = [refs[i] for i in key if i < len(clocks) and i < len(refs) and clocks[i] is not None
               and clocks[i] < low]
    if hurried and not notes:
        verb = "was" if len(hurried) == 1 else "were"
        return f"Time trouble: {_and(hurried)} {verb} played with under {_duration(low)} left."
    if not notes:
        return ""
    text = " and ".join(t for _, t in notes)
    return "Time trouble: " + text + "."


def _and(items: Sequence[str]) -> str:
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _duration(seconds: float) -> str:
    if seconds >= 120:
        return f"{round(seconds / 60)} minutes"
    if seconds >= 60:
        return "a minute" if round(seconds) < 90 else f"{round(seconds)} seconds"
    return f"{round(seconds)} seconds"


def base_time(time_control: str) -> Optional[float]:
    """Starting time in seconds from a PGN TimeControl header ("600+5", "300"), if it says."""
    head = (time_control or "").split(":")[0].split("+")[0]
    try:
        value = float(head)
    except ValueError:
        return None
    return value if value > 0 else None
