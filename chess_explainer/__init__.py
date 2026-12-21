"""chess-explainer: instructive, move-by-move explanations of chess games.

Typical use::

    from chess_explainer import explain_pgn
    report = explain_pgn(open("game.pgn").read())
    for move in report.moves:
        print(move.ref, move.label, move.short)

See :func:`explain_pgn` and :func:`explain_game` for options.
"""

from __future__ import annotations

import io
from typing import Callable, Mapping, Optional, TextIO, Union

import chess
import chess.pgn

from .analysis import PlyContext, analyse_game, iter_plies
from .classify import Thresholds
from .engine import AnalysisCache, Engine, EngineNotFoundError, EngineSettings
from .explain import Explainer, Explanation
from .human import HumanModel, MaiaModel, MaiaSet, find_human_model, find_human_models
from .language import Voice
from .openings import OpeningBook
from .ratings import POOLS, model_rating, player_ratings
from .report import GameReport, MoveReport, build_report, move_report

__version__ = "0.1.0"

__all__ = [
    "AnalysisCache",
    "Engine",
    "EngineNotFoundError",
    "EngineSettings",
    "Explainer",
    "HumanModel",
    "MaiaModel",
    "MaiaSet",
    "POOLS",
    "find_human_model",
    "find_human_models",
    "model_rating",
    "Explanation",
    "GameReport",
    "MoveReport",
    "PlyContext",
    "Thresholds",
    "Voice",
    "explain_game",
    "explain_pgn",
    "read_game",
]

Progress = Callable[[str, int, int], None]
OnMove = Callable[[MoveReport], None]


def read_game(pgn: Union[str, TextIO], index: int = 0) -> chess.pgn.Game:
    """Read the ``index``-th game from PGN text or a file object."""
    handle = io.StringIO(pgn) if isinstance(pgn, str) else pgn
    game = None
    for _ in range(index + 1):
        game = chess.pgn.read_game(handle)
        if game is None:
            raise ValueError(f"PGN contains fewer than {index + 1} game(s)")
    if game.errors:
        raise ValueError(f"Could not parse PGN: {game.errors[0]}")
    return game


def explain_game(
    game: chess.pgn.Game,
    settings: Optional[EngineSettings] = None,
    cache: Optional[AnalysisCache] = None,
    perspective: Optional[chess.Color] = None,
    thresholds: Thresholds = Thresholds(),
    progress: Optional[Progress] = None,
    engine: Optional[Engine] = None,
    on_move: Optional[OnMove] = None,
    human: Optional[HumanModel] = None,
    ratings: Optional[Mapping[chess.Color, tuple[int, str]]] = None,
) -> GameReport:
    """Analyse ``game`` with Stockfish and explain every move.

    The game is analysed move by move: ``on_move(move_report)`` is called as
    soon as each move is explained, and ``progress("analysis", done, total)``
    before each move (counting moves).  ``perspective`` makes the explanations
    address one player as "you".  Pass an existing ``engine`` to reuse it
    across games.  With a set of human models (:class:`MaiaSet`) each side's
    moves are judged at that player's rating: ``ratings`` (rating, pool) for
    either side, else the PGN's Elo headers, else the set's default.
    """
    owns_engine = engine is None
    if engine is None:
        engine = Engine(settings or EngineSettings(), cache)
    capped_before = engine.capped_searches  # a reused engine counts across games
    try:
        if human is not None and hasattr(human, "for_players"):
            human = human.for_players(player_ratings(game.headers, ratings, default=human.default_rating))
        explainer = Explainer(engine, Voice(perspective), human)
        contexts: list[PlyContext] = []
        moves: list[MoveReport] = []
        plies = iter_plies(game, engine, OpeningBook.load(), thresholds,
                           progress=(lambda d, t: progress("analysis", d, t)) if progress else None)
        for ctx in plies:
            contexts.append(ctx)
            moves.append(move_report(ctx, explainer.explain(ctx)))
            if on_move:
                on_move(moves[-1])
        report = build_report(game, contexts, explainer, engine_name=engine.name,
                              depth=engine.settings.describe(), moves=moves)
        report.capped_searches = engine.capped_searches - capped_before
        return report
    finally:
        if owns_engine:
            engine.close()
        else:
            engine.cache.save()


def explain_pgn(pgn: Union[str, TextIO], game_index: int = 0, **kwargs) -> GameReport:
    """Like :func:`explain_game` but takes PGN text or a file object."""
    return explain_game(read_game(pgn, game_index), **kwargs)
