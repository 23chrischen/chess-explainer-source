"""Evaluation helpers: win probability, accuracy, and human-readable scores.

The win-probability model is the logistic curve Lichess fitted to real games:
``E(cp) = 1 / (1 + exp(-0.00368208 * cp))``.  "Expected score" below is that
probability in the range 0..1 (1 = certain win for the side in question).
Move quality is judged by how much expected score a move gives away compared
with the engine's best move, which is also how Chess.com's classifications
work (their "expected points").
"""

from __future__ import annotations

import math
from typing import Optional, Sequence

import chess
import chess.engine

Score = chess.engine.Score

WIN_K = 0.00368208
MATE_CP = 10_000  # centipawn stand-in for "mate" when a number is needed
CP_CAP = 1_000    # cap used for ACPL / accuracy so one blunder can't dominate


def expected_score(score: Score) -> float:
    """Expected score (0..1) for the side ``score`` is relative to."""
    if score.is_mate():
        mate = score.mate()
        if mate > 0:
            return 1.0
        if mate < 0:
            return 0.0
        return 1.0 if score > chess.engine.Cp(0) else 0.0
    return 1.0 / (1.0 + math.exp(-WIN_K * score.score()))


def win_percent(score: Score) -> float:
    return 100.0 * expected_score(score)


def to_cp(score: Score, cap: Optional[int] = None) -> int:
    """Centipawns, mapping mates to +/-MATE_CP (optionally capped)."""
    value = score.score(mate_score=MATE_CP)
    if cap is not None:
        value = max(-cap, min(cap, value))
    return value


def format_score(white_score: Optional[Score]) -> str:
    """Standard notation from White's POV: +0.45, -1.20, #3, #-2."""
    if white_score is None:
        return "?"
    if white_score.is_mate():
        mate = white_score.mate()
        if mate == 0:
            return "1-0" if white_score > chess.engine.Cp(0) else "0-1"
        return f"#{mate}"
    cp = white_score.score()
    if cp == 0:
        return "0.00"
    return f"{cp / 100:+.2f}"


# Thresholds on |centipawns| for describing who is better.
_EVAL_BANDS = (
    (30, "equal"),
    (80, "slight"),
    (170, "clear"),
    (300, "large"),
)


def eval_band(white_score: Score) -> tuple[Optional[chess.Color], str]:
    """Return (favoured side or None, band) where band is one of
    equal / slight / clear / large / winning / mate / mated."""
    if white_score.is_mate():
        mate = white_score.mate()
        if mate == 0:
            winner = chess.WHITE if white_score > chess.engine.Cp(0) else chess.BLACK
            return winner, "checkmate"
        return (chess.WHITE if mate > 0 else chess.BLACK), "mate"
    cp = white_score.score()
    side = chess.WHITE if cp > 0 else chess.BLACK
    for limit, band in _EVAL_BANDS:
        if abs(cp) <= limit:
            return (None if band == "equal" else side), band
    return side, "winning"


# ---------------------------------------------------------------------------
# Accuracy (Lichess formulas)
# ---------------------------------------------------------------------------

def move_accuracy(win_before: float, win_after: float) -> float:
    """Accuracy of a single move from the mover's win% before and after."""
    if win_after >= win_before:
        return 100.0
    diff = win_before - win_after
    raw = 103.1668100711649 * math.exp(-0.04354415386753951 * diff) - 3.166924740191411
    return max(0.0, min(100.0, raw + 1.0))  # +1 uncertainty bonus, as Lichess does


def _stdev(values: Sequence[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    return math.sqrt(sum((v - mean) ** 2 for v in values) / len(values))


def game_accuracy(white_win_percents: Sequence[float], first_mover: chess.Color = chess.WHITE,
                  move_wins: Optional[Sequence[tuple[float, float]]] = None) -> dict:
    """Per-player game accuracy from the sequence of White win% values.

    ``white_win_percents[0]`` is the starting position and element ``i`` is
    the position after ply ``i``.  Mirrors Lichess: the mean of a
    volatility-weighted mean and a harmonic mean of per-move accuracies.

    ``move_wins`` optionally gives, per ply, the mover's win% before and after
    the move as judged by one and the same search (best move vs. move
    played).  Consecutive positions are analysed separately, and their small
    disagreements would otherwise count as accuracy lost by whoever moved.
    """
    n_moves = len(white_win_percents) - 1
    result = {chess.WHITE: None, chess.BLACK: None}
    if n_moves < 1:
        return result
    window = max(2, min(8, n_moves // 10))
    values = list(white_win_percents)
    windows = [values[:window]] * max(0, window - 2)
    windows += [values[i:i + window] for i in range(0, max(1, len(values) - window + 1))]
    weights = [max(0.5, min(12.0, _stdev(w))) for w in windows]

    per_color: dict[chess.Color, list[tuple[float, float]]] = {chess.WHITE: [], chess.BLACK: []}
    color = first_mover
    for i in range(n_moves):
        if move_wins is not None:
            before, after = move_wins[i]
        else:
            before, after = values[i], values[i + 1]
            if color == chess.BLACK:
                before, after = 100 - before, 100 - after
        weight = weights[i] if i < len(weights) else weights[-1]
        per_color[color].append((move_accuracy(before, after), weight))
        color = not color

    for color, items in per_color.items():
        if not items:
            continue
        weighted = sum(a * w for a, w in items) / sum(w for _, w in items)
        harmonic = len(items) / sum(1.0 / max(a, 1.0) for a, _ in items)
        result[color] = (weighted + harmonic) / 2
    return result
