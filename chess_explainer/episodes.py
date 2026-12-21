"""Short stories that run through a game, found from the per-move results.

A summary that lists the biggest mistakes says little about how the game went.
These detectors look for patterns across moves that a reader would recognise:
the same chance missed again and again (by one side, or by both when the
other side never stopped it), a run of errors by one side, or a slow slide
with no single bad move.  Each one states only what the analysis showed (the
engine's best move was the same each time and was not played; the moves were
errors; the evaluation fell step by step), nothing more.

``turning_points`` finds the moves after which the game stood differently.
"""

from __future__ import annotations

from typing import Optional, Sequence

import chess

from .classify import NEGATIVE
from .language import Voice
from .scoring import eval_band

MISSED_LOSS = 0.05        # a missed chance counts when it cost at least this much expected score
MISSED_LOSS_PAIR = 0.10   # two in a row need to cost more each
STREAK_LENGTH = 3
SLIDE_LENGTH = 3          # a slide is at least this many own moves in a row
SLIDE_STEP_MIN = 0.02     # each step loses at least this much...
SLIDE_STEP_MAX = 0.10     # ...but never as much as a real mistake
SLIDE_TOTAL = 0.12        # and together they lose at least this much
TURN_RANKS = 3            # a turning point moves the evaluation by this many bands
MAX_EPISODES = 2


def episodes(contexts: Sequence, voice: Voice) -> list[str]:
    """Up to three sentences, most striking first."""
    missed = missed_chances(contexts, voice)
    # A run of errors that is just the same missed chance told again is not a second story.
    covered = [(color, first, last) for _, _, color, first, last in missed]
    streaks = [item for item in error_streaks(contexts, voice)
               if not any(item[2] == c and f <= item[3] and item[4] <= l for c, f, l in covered)]
    # A slide that contains a real turning point is told by that move instead.
    turned = {(contexts[k].color, contexts[k].move_number) for k in turning_points(contexts)}
    slides = [item for item in slow_slides(contexts, voice)
              if not any(item[2] == c and f <= item[3] and item[4] <= l for c, f, l in covered)
              and not any(item[2] == c and item[3] <= n <= item[4] for c, n in turned)]
    found = []
    for group in (missed, streaks, slides):
        for color in (chess.WHITE, chess.BLACK):   # the costliest of each kind for each side
            own = [item for item in group if item[2] == color]
            if own:
                found.append(max(own, key=lambda item: item[0]))
    found.sort(key=lambda item: -item[0])
    return [item[1] for item in found[:MAX_EPISODES]]


def _numbers(moves: list[int]) -> str:
    moves = list(dict.fromkeys(moves))
    if len(moves) == 1:
        return str(moves[0])
    return ", ".join(str(n) for n in moves[:-1]) + f" and {moves[-1]}"


def _also_allowed(contexts: Sequence, run: list, best: chess.Move) -> bool:
    """True when the other side's move after each missed turn left the same move on the board
    (it was the engine's reply to that move and the move cost something)."""
    position = {id(c): k for k, c in enumerate(contexts)}
    for c in run:
        k = position.get(id(c))
        if k is None or k + 1 >= len(contexts):
            return False
        reply = contexts[k + 1]
        line = getattr(reply, "reply_line", None)
        if line is None or line.move != best or reply.loss < MISSED_LOSS:
            return False
    return True


def missed_chances(contexts: Sequence, voice: Voice) -> list[tuple]:
    """The same best move offered on consecutive turns of one side and never played.
    When the other side also kept allowing it, the story is told for both."""
    out: list[tuple] = []
    for color in (chess.WHITE, chess.BLACK):
        own = [c for c in contexts if c.color == color]
        i = 0
        while i < len(own):
            best = own[i].best_move
            j = i
            while (j + 1 < len(own) and best is not None and own[j + 1].best_move == best
                   and own[j + 1].move_number == own[j].move_number + 1):
                j += 1
            run = [c for c in own[i:j + 1] if c.best_move != c.move]
            if best is not None and len(run) == j - i + 1 and _counts(run):
                san = run[0].board.san(best)
                total = sum(c.loss for c in run)
                numbers = [c.move_number for c in run]
                moves_word = f"move{'s' if len(run) > 1 else ''} {_numbers(numbers)}"
                if len(run) >= 2 and _also_allowed(contexts, run, best):
                    text = (f"Both sides missed {san} on {moves_word}: {voice.side(color)} never played it and "
                            f"{voice.side(not color)} never stopped it.")
                    text = text[0].upper() + text[1:]
                else:
                    text = f"{voice.side(color, True)} could have played {san} on {moves_word} and never did."
                out.append((total, text, color, numbers[0], numbers[-1]))
            i = j + 1
    return out


def _counts(run: list) -> bool:
    if len(run) >= STREAK_LENGTH:
        return all(c.loss >= MISSED_LOSS for c in run)
    return len(run) == 2 and all(c.loss >= MISSED_LOSS_PAIR for c in run)


def error_streaks(contexts: Sequence, voice: Voice) -> list[tuple]:
    """Three or more errors in a row by the same side."""
    out: list[tuple] = []
    for color in (chess.WHITE, chess.BLACK):
        own = [c for c in contexts if c.color == color]
        i = 0
        while i < len(own):
            if own[i].classification not in NEGATIVE:
                i += 1
                continue
            j = i
            while j + 1 < len(own) and own[j + 1].classification in NEGATIVE:
                j += 1
            run = own[i:j + 1]
            if len(run) >= STREAK_LENGTH:
                total = sum(c.loss for c in run)
                words = {3: "three", 4: "four", 5: "five"}.get(len(run), str(len(run)))
                first, last = run[0].move_number, run[-1].move_number
                text = (f"{voice.side(color, True)} made {words} errors in a row, from move {first} to move {last}.")
                out.append((total, text, color, first, last))
            i = j + 1
    return out


# ---------------------------------------------------------------------------
# Evaluation levels, slides and turning points
# ---------------------------------------------------------------------------

_RANK = {"equal": 0, "slight": 1, "clear": 2, "large": 3, "winning": 4, "mate": 4, "checkmate": 4}
_WORDS = {4: "winning", 3: "much better", 2: "clearly better", 1: "slightly better", 0: "equal",
          -1: "slightly worse", -2: "clearly worse", -3: "much worse", -4: "losing"}


def rank(white_score, color: chess.Color) -> int:
    """How good the position is for ``color``: -4 (losing) to 4 (winning)."""
    side, band = eval_band(white_score)
    value = _RANK[band]
    if side is None:
        return 0
    return value if side == color else -value


def level_word(level: int) -> str:
    return _WORDS[level]


def slow_slides(contexts: Sequence, voice: Voice) -> list[tuple]:
    """Three or more moves in a row that each gave up a little (none a real mistake) and
    together took the side from one level of the evaluation to a worse one."""
    out: list[tuple] = []
    for color in (chess.WHITE, chess.BLACK):
        own = [c for c in contexts if c.color == color]
        i = 0
        while i < len(own):
            if not _slides(own[i]):
                i += 1
                continue
            j = i
            while j + 1 < len(own) and _slides(own[j + 1]) and own[j + 1].move_number == own[j].move_number + 1:
                j += 1
            run = own[i:j + 1]
            total = sum(c.loss for c in run)
            if len(run) >= SLIDE_LENGTH and total >= SLIDE_TOTAL:
                before, after = rank(run[0].eval_before, color), rank(run[-1].eval_after, color)
                if after < before:
                    first, last = run[0].move_number, run[-1].move_number
                    text = (f"{voice.side(color, True)} slid from {level_word(before)} to {level_word(after)} "
                            f"between move {first} and move {last}: no single move was a blunder, "
                            f"each one just gave up a little.")
                    out.append((total, text, color, first, last))
            i = j + 1
    return out


def _slides(c) -> bool:
    return SLIDE_STEP_MIN <= c.loss < SLIDE_STEP_MAX and c.classification != "blunder"


def turning_points(contexts: Sequence) -> dict[int, tuple[int, int]]:
    """Moves after which the game stood differently: the mover's level fell by at least
    ``TURN_RANKS`` bands and stayed down after the opponent's next move.  Maps the move's
    position in ``contexts`` to (level before, level after) from the mover's side."""
    found: dict[int, tuple[int, int]] = {}
    for k, c in enumerate(contexts):
        before, after = rank(c.eval_before, c.color), rank(c.eval_after, c.color)
        if before - after < TURN_RANKS:
            continue
        if k + 1 < len(contexts):
            later = rank(contexts[k + 1].eval_after, c.color)
            if before - later < TURN_RANKS:
                continue  # the opponent did not take it up
        found[k] = (before, after)
    return found
