"""Advice a player can actually find: choosing the "Better was ..." move.

The engine's top move is often one almost nobody at the reader's level
would see.  For each error the explainer collects the good alternatives (the
engine's lines and the moves people actually play), and for each one:

- its value (the mover's expected score),
- how likely players at each rating band are to play it, and
- its *puzzle steps*: the moves it still needs after the opponent's best
  defence, while each of them is the only good move (missing it would cost
  as much as a mistake).  A move is only as findable as the hardest step on
  that route.

:func:`pick` is "the ladder": keep the engine's move when players at the
level find it often enough; otherwise, among the moves almost as good, take
the one they find most often; when none is findable enough either, keep the
engine's move, say it is hard, and offer a simpler move that still keeps
most of the advantage.  A style's Z decides when to look past the engine's
move; any move at least :data:`ENOUGH` find will do once we look, so "Moves
I'd find" never falls back to the engine's move where "Balanced" found an
easier one.  :func:`compose` writes the
sentences.  The browser repeats both (web/src/lib/findable.ts) so the reader
can change the rating or the style without a new analysis;
tests/data/findable_cases.json keeps the two in step.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Optional

from .human import percent

# style -> (how much value may be given up for an easier move, how findable it must be)
STYLES = {"easy": (0.10, 0.20), "balanced": (0.05, 0.10), "engine": (0.0, 0.0)}
DEFAULT_STYLE = "easy"  # "Moves I'd find"
MIN_GAIN = 0.05     # a "better" move must gain at least this much over the move played
ONLY_GAP = 0.10     # a puzzle step: the second-best move is at least this much worse
ENOUGH = 0.10       # an easier move is worth recommending once this share find it
NAME_STEP_BELOW = 0.25  # name a later step when fewer than this share would find it


@dataclass
class Step:
    """One more move the plan needs: ``ref`` after the opponent's ``after``."""

    ref: str                 # "19...Bxg1"
    after: str               # the defence before it, "19.Ke2"
    uci: str
    p: dict                  # level -> share of players at that level who play it
    text: str = ""           # sentence with {pct} and {players} placeholders


@dataclass
class Option:
    uci: str
    ref: str                 # "18...Qxa1+"
    value: float             # the mover's expected score after it
    engine: bool             # the engine's top move
    p: dict                  # level -> share of players at that level who play it
    san: str = ""            # "Qxa1+"
    score: str = ""          # the evaluation after it, White's view ("+1.20", "#3")
    steps: list = field(default_factory=list)  # [Step]
    line_uci: list = field(default_factory=list)  # its line, from the position before the move
    line: str = ""
    text: str = ""           # "Better was ..., which ... (+1.2)."
    simpler: str = ""        # "If you don't see it, ... (+0.8)."

    def findability(self, level: int) -> tuple[float, Optional[int]]:
        """The share of players at ``level`` who would find the whole plan (its
        hardest move), and which step that is (None: the first move)."""
        worst, where = self.p.get(level, 0.0), None
        for i, step in enumerate(self.steps):
            p = step.p.get(level, 0.0)
            if p < worst:
                worst, where = p, i
        return worst, where


@dataclass
class Better:
    """What the report carries for one error: everything the browser needs to
    choose again."""

    played_value: float
    level: int               # the band the default text was written for
    style: str
    text: str                # the sentences as they appear in the explanation
    options: list            # [Option], best value first
    engine_hard: str = ""    # "The engine's top move is X, but only {pct} ... would find it."
    hard: str = ""           # "It is hard to find: only {pct} of {players} would play it."
    players: str = ""        # who the default text's shares are about: "players at your level"

    def to_dict(self) -> dict:
        return asdict(self)


def nearest(levels, rating: int) -> int:
    return min(levels, key=lambda level: abs(level - rating))


def pick(options: list[Option], played_value: float, level: int, style: str = DEFAULT_STYLE
         ) -> tuple[Option, bool, Optional[Option]]:
    """(the move to recommend, whether it is hard to find, a simpler move that
    still keeps most of the advantage when it is)."""
    best = max(options, key=lambda o: o.value)
    if style == "engine" or best.value < played_value + MIN_GAIN:
        return best, False, None
    tol, z = STYLES[style]
    if best.findability(level)[0] >= z:
        return best, False, None
    good = [o for o in options if o.value >= best.value - tol and o.value >= played_value + MIN_GAIN]
    top = max(good, key=lambda o: (o.findability(level)[0], o.value))
    enough = min(z, ENOUGH)
    if top.findability(level)[0] >= enough:
        return top, False, None
    simpler = [o for o in options if o is not best and o.findability(level)[0] >= enough
               and o.value >= played_value + max(MIN_GAIN, 0.5 * (best.value - played_value))]
    return best, True, (max(simpler, key=lambda o: o.value) if simpler else None)


# A template slot such as {pct}; filled text never contains one.
PLACEHOLDER = re.compile(r"\{(\w+)\}")


def fill(template: str, p: float, level: int, players: Optional[str] = None) -> str:
    """``{players}`` is who the share is about; ``{level}`` (older reports)
    is the bare band."""
    values = {"pct": percent(p), "players": players or f"players around {level}", "level": str(level)}
    return PLACEHOLDER.sub(lambda m: values.get(m.group(1), m.group(0)), template)


def compose(better: Better, level: int, style: str, players: Optional[str] = None) -> str:
    """The "Better was ..." sentences for the reader's level and style;
    ``players`` names the players at ``level`` ("players at your level")."""
    options = better.options
    chosen, hard, simpler = pick(options, better.played_value, level, style)
    if style == "engine":
        return chosen.text
    best = max(options, key=lambda o: o.value)
    parts = [chosen.text]
    f, where = chosen.findability(level)
    if where is not None and (hard or f < NAME_STEP_BELOW):
        parts.append(fill(chosen.steps[where].text, f, level, players))  # the hard part comes later
    elif hard:
        parts.append(fill(better.hard, f, level, players))
    if chosen is not best:  # only when the engine's move is too hard to find
        parts.append(fill(better.engine_hard, best.findability(level)[0], level, players))
    if simpler is not None:
        parts.append(simpler.simpler)
    return " ".join(t for t in parts if t)
