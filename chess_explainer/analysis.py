"""Run the engine over a game and assemble per-move context.

For every position the engine provides the top ``multipv`` lines.  For every
move we additionally run a short "null move" search from the position after
it, which reveals what the move *threatens*.  The threat found after the
opponent's previous move is what the current mover had to deal with.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Iterator, Optional

import chess
import chess.engine
import chess.pgn

from .classify import Thresholds, capture_on, classify, find_sacrifice, forced_loss, own_previous_board
from .engine import Engine, EngineLine
from .openings import Opening, OpeningBook
from .positional import basic_mate_winner
from .scoring import expected_score

Score = chess.engine.Score
ProgressCallback = Callable[[int, int], None]


@dataclass
class PlyContext:
    """Everything known about one move of the game."""

    index: int                         # 0-based ply index
    board: chess.Board                 # position before the move (with history)
    move: chess.Move
    after: chess.Board                 # position after the move (with history)
    san: str
    color: chess.Color
    lines_before: list[EngineLine]     # best lines before the move
    lines_after: list[EngineLine]      # best lines after it (opponent to move)
    threat: Optional[EngineLine]       # what the move threatens (null-move search)
    faced_threat: Optional[EngineLine] # what the opponent threatened before it
    best_score: Score                  # mover's POV
    played_score: Score                # mover's POV
    in_book: bool = False
    opening: Optional[Opening] = None  # named opening reached by this move
    classification: str = ""
    prev: Optional["PlyContext"] = field(default=None, repr=False)
    # A piece the move leaves to be taken that every other move loses too:
    # (its square after the move, the best alternative up to the capture).
    lost_anyway: Optional[tuple[int, list[chess.Move]]] = None
    # When the move seems to offer a piece and the engine's reply declines it: the engine's
    # line for taking it (19...Qxc3 20.Rxe3 Rxe3 21.Qxe3 Qxa1+), to see if the piece comes back.
    take_line: Optional[EngineLine] = None

    @property
    def move_number(self) -> int:
        return self.board.fullmove_number

    @property
    def best_line(self) -> Optional[EngineLine]:
        return self.lines_before[0] if self.lines_before else None

    @property
    def best_move(self) -> Optional[chess.Move]:
        line = self.best_line
        return line.move if line else None

    @property
    def is_best(self) -> bool:
        return self.best_move == self.move

    @property
    def reply_line(self) -> Optional[EngineLine]:
        """The opponent's best response to the move played."""
        return self.lines_after[0] if self.lines_after else None

    @property
    def book_win(self) -> Optional[chess.Color]:
        """The side that has king and queen (or rook) against a lone king both before and
        after this move: a win by technique, whatever number the engine prints (-4.11 for
        a mate it hasn't found at depth 16)."""
        winner = basic_mate_winner(self.board)
        if winner is None or basic_mate_winner(self.after) != winner and not self.after.is_checkmate():
            return None
        return winner

    @property
    def e_best(self) -> float:
        won = self.book_win
        if won is not None:
            return 1.0 if won == self.color else 0.0
        return expected_score(self.best_score)

    @property
    def e_played(self) -> float:
        won = self.book_win
        if won is not None:
            return 1.0 if won == self.color else 0.0
        return expected_score(self.played_score)

    @property
    def loss(self) -> float:
        return max(0.0, self.e_best - self.e_played)

    @property
    def eval_before(self) -> Score:
        """Evaluation before the move, White's POV."""
        return self.best_score if self.color == chess.WHITE else -self.best_score

    @property
    def eval_after(self) -> Score:
        """Evaluation of the position after the move, White's POV.

        ``played_score`` counts a forced mate from before the move (the move
        itself is the first of the N moves); once it has been played, one
        fewer move remains.
        """
        score = self.played_score
        if score.is_mate() and score.mate() > 1:
            score = chess.engine.Mate(score.mate() - 1)
        return score if self.color == chess.WHITE else -score

    def line_for(self, move: chess.Move) -> Optional[EngineLine]:
        for line in self.lines_before:
            if line.move == move:
                return line
        return None


def terminal_score(board: chess.Board) -> Optional[Score]:
    """Score for the side to move in a finished game (None if not finished)."""
    if board.is_checkmate():
        return chess.engine.Mate(-0)
    if board.is_game_over(claim_draw=False):
        return chess.engine.Cp(0)
    return None


def _score_for_side_to_move(board: chess.Board, lines: list[EngineLine]) -> Score:
    terminal = terminal_score(board)
    if terminal is not None:
        return terminal
    if lines:
        return lines[0].pov(board.turn)
    return chess.engine.Cp(0)


def analyse_game(
    game: chess.pgn.Game,
    engine: Engine,
    book: Optional[OpeningBook] = None,
    thresholds: Thresholds = Thresholds(),
    progress: Optional[ProgressCallback] = None,
) -> list[PlyContext]:
    """Analyse every move of ``game`` and return one context per ply."""
    return list(iter_plies(game, engine, book, thresholds, progress))


def iter_plies(
    game: chess.pgn.Game,
    engine: Engine,
    book: Optional[OpeningBook] = None,
    thresholds: Thresholds = Thresholds(),
    progress: Optional[ProgressCallback] = None,
) -> Iterator[PlyContext]:
    """Analyse the game move by move, yielding each move's context as soon
    as it is complete (so callers can show results while the analysis runs).

    ``progress(done, total)`` is called before each move is analysed and
    once at the end, counting moves (plies).
    """
    book = book or OpeningBook.load()
    moves = list(game.mainline_moves())
    total = len(moves)
    board = game.board()
    if progress and total:
        progress(0, total)
    prefetch = getattr(engine, "prefetch", None)
    if prefetch:
        # Let idle engine processes work ahead on the positions to come.
        positions = [board]
        for move in moves:
            positions.append(positions[-1].copy())
            positions[-1].push(move)
        prefetch(positions)
    lines_before = engine.analyse(board, multipv=engine.settings.multipv)
    faced_threat: Optional[EngineLine] = None
    prev: Optional[PlyContext] = None
    still_in_book = True
    for i, move in enumerate(moves):
        if progress and i:
            progress(i, total)
        after = board.copy()
        after.push(move)
        lines_after = engine.analyse(after, multipv=engine.settings.multipv)
        threat = engine.threat(after)
        color = board.turn
        in_book = still_in_book and book.is_book(after)
        still_in_book = in_book
        ctx = PlyContext(
            index=i,
            board=board,
            move=move,
            after=after,
            san=board.san(move),
            color=color,
            lines_before=lines_before,
            lines_after=lines_after,
            threat=threat,
            faced_threat=faced_threat,
            best_score=_score_for_side_to_move(board, lines_before),
            played_score=_played_score(board, move, after, lines_before, lines_after),
            in_book=in_book,
            opening=book.name_for(after),
            prev=prev,
        )
        # Engine noise: the best move can't be worse than itself.
        if ctx.is_best and ctx.loss > 0:
            ctx.played_score = ctx.best_score
        ctx.lost_anyway = _lost_anyway(engine, ctx)
        ctx.take_line = _take_line(ctx)
        ctx.classification = classify(ctx, thresholds)
        yield ctx
        board, lines_before, faced_threat, prev = after, lines_after, threat, ctx
    if progress:
        progress(total, total)


def _take_line(ctx: PlyContext) -> Optional[EngineLine]:
    """The engine's line for taking a piece the move offers (from the reply's multi-PV lines)."""
    if ctx.lost_anyway is not None or ctx.after.is_game_over():
        return None
    sac = find_sacrifice(ctx.board, ctx.move, own_previous_board(ctx))
    if sac is None:
        return None
    take = capture_on(ctx.after, sac.square)
    if take is None:
        return None
    # Only from the lines already searched: an extra search here would break prefetching.
    return next((line for line in ctx.lines_after if line.move == take), None)


def _lost_anyway(engine: Engine, ctx: PlyContext) -> Optional[tuple[int, list[chess.Move]]]:
    """Out of check, is the piece the move seems to sacrifice lost whatever
    the mover does?  (See :func:`classify.forced_loss`.)"""
    if not ctx.board.is_check():
        return None
    sac = find_sacrifice(ctx.board, ctx.move, own_previous_board(ctx))
    if sac is None:
        return None

    def line_for(move: chess.Move) -> Optional[EngineLine]:
        known = ctx.line_for(move)
        if known is not None:
            return known
        lines = engine.analyse(ctx.board, multipv=1, root_moves=[move])
        return lines[0] if lines else None

    alt = forced_loss(ctx.board, ctx.move, sac, line_for, [line.move for line in ctx.lines_before])
    return None if alt is None else (sac.square, alt)


def _played_score(board, move, after, lines_before, lines_after) -> Score:
    color = board.turn
    terminal = terminal_score(after)
    if terminal is not None:
        return -terminal  # from the mover's side
    for line in lines_before:
        if line.move == move:
            return line.pov(color)
    if lines_after:
        score = lines_after[0].pov(color)
        if score.is_mate() and score.mate() > 0:
            # Count the mate from before the move, like the lines above.
            score = chess.engine.Mate(score.mate() + 1)
        return score
    return chess.engine.Cp(0)
