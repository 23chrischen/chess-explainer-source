"""Putting a player's rating on the human model's scale.

The Maia networks are trained on Lichess games, mostly blitz, so a rating
from another pool (chess.com rapid, FIDE, USCF, ...) has to be converted
before it can pick the model's level.  The conversion goes through
chess.com blitz, the pool every public comparison table is anchored on, and
then to Lichess blitz.

The anchors come from ChessGoals' rating comparison
(https://chessgoals.com/rating-comparison/, rank-matched players with
accounts in both pools); chess.com bullet from the linear fit in
https://github.com/paul2t/chess-rating-converter; ECF through the ECF's own
FIDE formula.  A converted rating is good to about +-100-150 points, so it
is shown to the reader, who can correct it.  FIDE below about 1600 is
unreliable since FIDE raised its low ratings in 2024.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Mapping, Optional

import chess

MIN_RATING, MAX_RATING = 600, 2600  # the range the human models were trained on
DEFAULT_RATING = 1500

# chess.com blitz -> rating in the pool, at the same strength.
_CC_BLITZ = (800, 1000, 1200, 1500, 1800, 2000, 2200)
_ANCHORS: dict[str, tuple[tuple[int, ...], tuple[int, ...]]] = {
    "lichess_blitz": (_CC_BLITZ, (1290, 1425, 1555, 1755, 1950, 2080, 2210)),
    "lichess_rapid": (_CC_BLITZ, (1490, 1615, 1740, 1905, 2065, 2165, 2260)),
    "lichess_bullet": (_CC_BLITZ, (1240, 1375, 1515, 1735, 1970, 2135, 2300)),
    "lichess_classical": (_CC_BLITZ, (1610, 1690, 1770, 1900, 2035, 2120, 2205)),
    "chesscom_rapid": ((800, 1200, 1500, 2000, 2200), (1085, 1420, 1655, 1995, 2110)),
    "uscf": ((800, 1200, 1500, 2000, 2200), (1150, 1415, 1600, 1890, 2010)),
    "fide": ((1200, 1500, 2000, 2200), (1670, 1740, 1965, 2075)),
}

POOLS: dict[str, str] = {
    "chesscom_rapid": "chess.com rapid",
    "chesscom_blitz": "chess.com blitz",
    "chesscom_bullet": "chess.com bullet",
    "chesscom_daily": "chess.com daily",
    "lichess_rapid": "Lichess rapid",
    "lichess_blitz": "Lichess blitz",
    "lichess_bullet": "Lichess bullet",
    "lichess_classical": "Lichess classical",
    "fide": "FIDE",
    "uscf": "USCF",
    "ecf": "ECF",
    "other": "other (used as is)",
}


def _interp(x: float, xs: tuple[int, ...], ys: tuple[int, ...]) -> float:
    """Piecewise-linear through the anchors, extended along the end segments."""
    i = 1
    while i < len(xs) - 1 and x > xs[i]:
        i += 1
    x0, x1, y0, y1 = xs[i - 1], xs[i], ys[i - 1], ys[i]
    return y0 + (x - x0) * (y1 - y0) / (x1 - x0)


def _to_chesscom_blitz(rating: float, pool: str) -> float:
    if pool == "chesscom_blitz":
        return rating
    if pool == "chesscom_bullet":
        return (rating + 112.45) / 1.0365
    if pool == "chesscom_daily":  # no published comparison: treat it like rapid
        pool = "chesscom_rapid"
    if pool == "ecf":  # ECF's recommended conversion (March 2024)
        rating, pool = (0.6 * rating + 700 if rating <= 1750 else rating), "fide"
    xs, ys = _ANCHORS[pool]
    if pool == "fide" and rating < ys[0]:
        # No data below FIDE ~1670, where the 2024 raise squeezed ratings
        # together: follow it point for point rather than extend the steep
        # end segment.
        return xs[0] - (ys[0] - rating)
    return _interp(rating, ys, xs)


def model_rating(rating: float, pool: str) -> int:
    """``rating`` in ``pool`` as a Lichess blitz rating, the human model's
    scale, clamped to the range the models know."""
    if pool not in POOLS:
        raise ValueError(f"unknown rating pool {pool!r}; use one of {', '.join(POOLS)}")
    if pool in ("other", "lichess_blitz"):
        value = float(rating)
    else:
        value = _interp(_to_chesscom_blitz(float(rating), pool), *_ANCHORS["lichess_blitz"])
    return int(round(min(MAX_RATING, max(MIN_RATING, value))))


# ---------------------------------------------------------------------------
# Reading the PGN
# ---------------------------------------------------------------------------

def _estimated_seconds(time_control: str) -> Optional[float]:
    """Lichess and chess.com both sort games by base + 40 x increment."""
    m = re.fullmatch(r"\s*(\d+)(?:\+(\d+(?:\.\d+)?))?\s*", time_control or "")
    if not m:
        return None
    return int(m.group(1)) + 40 * float(m.group(2) or 0)


def pool_from_headers(headers: Mapping[str, str]) -> Optional[str]:
    """The rating pool a game was played in, from its Site and TimeControl
    headers, when it was played on chess.com or Lichess."""
    site = " ".join(headers.get(k, "") for k in ("Site", "Link")).lower()
    tc = headers.get("TimeControl", "")
    site_name = "lichess" if "lichess" in site else "chesscom" if "chess.com" in site else None
    if site_name is None:
        return None
    if site_name == "chesscom" and "/" in tc:  # "1/86400": a day per move
        return "chesscom_daily"
    seconds = _estimated_seconds(tc)
    if seconds is None:
        return None
    if site_name == "lichess":
        return ("lichess_bullet" if seconds < 179 else "lichess_blitz" if seconds < 479
                else "lichess_rapid" if seconds < 1499 else "lichess_classical")
    return "chesscom_bullet" if seconds < 180 else "chesscom_blitz" if seconds < 600 else "chesscom_rapid"


@dataclass
class PlayerRating:
    rating: Optional[int]   # as given (None: unknown, the default is used)
    pool: Optional[str]
    model: int              # on the human model's scale
    source: str             # "request", "pgn" or "default"

    def to_dict(self) -> dict:
        return asdict(self)


def player_ratings(headers: Mapping[str, str],
                   overrides: Optional[Mapping[chess.Color, tuple[int, str]]] = None,
                   default: int = DEFAULT_RATING) -> dict[chess.Color, PlayerRating]:
    """Each side's rating on the model's scale: from ``overrides`` (what the
    reader typed), else the PGN's Elo headers when the pool is known, else
    ``default``."""
    overrides = overrides or {}
    pool = pool_from_headers(headers)
    out = {}
    for color, key in ((chess.WHITE, "WhiteElo"), (chess.BLACK, "BlackElo")):
        if color in overrides:
            rating, given_pool = overrides[color]
            out[color] = PlayerRating(int(rating), given_pool, model_rating(rating, given_pool), "request")
            continue
        elo = headers.get(key, "")
        if pool is not None and elo.isdigit() and int(elo) > 0:
            out[color] = PlayerRating(int(elo), pool, model_rating(int(elo), pool), "pgn")
        else:
            out[color] = PlayerRating(None, None, default, "default")
    return out
