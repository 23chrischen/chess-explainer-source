"""Turn engine analysis into instructive explanations.

For every move we gather *verified* facts -- what the move captures, which
tactics it creates, what the engine's continuation actually wins (quickly,
and for keeps), what the move threatens (from a null-move search), whether
it dealt with the opponent's threat, how it changes the structure -- and turn
them into ranked :class:`Reason` objects.  The top reason becomes the
one-sentence summary; the long explanation weaves the top reasons together
with the better alternative (for errors), the concrete refutation, and the
resulting evaluation.

Claims about material are never made from static patterns alone: a fork is
only said to *win* something when the engine's line confirms it.
"""

from __future__ import annotations

import re

from dataclasses import dataclass, field
from functools import cached_property
from typing import Iterable, Optional

import chess
import chess.engine

from .analysis import PlyContext
from .board_tools import (
    PIECE_NAMES,
    balance,
    capture_gain,
    captured_piece_type,
    captured_square,
    en_prise,
    is_defended,
    relative_rank,
    see,
    sort_value,
    value,
    with_turn,
)
from .classify import LABELS, NEGATIVE, capture_on, classify, comes_back_plies, find_sacrifice, is_recapture, own_previous_board, takes_pawn_about_to_queen
from .engine import Engine, EngineLine, position_key
from .episodes import level_word, rank
from .language import Voice, a_or_an, capitalize, describe_eval, join_list, piece_at, sentence, short_piece_at
from .findable import DEFAULT_STYLE, MIN_GAIN, ONLY_GAP, STYLES, Better, Option, Step, compose
from .human import HumanModel, level_of, levels_of, percent, predict_grid, probability_of
from .lines import (LONG, QUICK, Exchange, LineOutcome, PawnRun, exchange, format_line, move_ref, pawn_run, piece_list, play_line,
                    point_plies)
from .shapes import arrow, board_shapes, circle, file_run, square
from .strategy import (BREAK_DECIDED, BREAK_FAR_GAP, OPENING_MOVES, BreakValue, break_origin, break_targets, break_values, line_breaks,
                       live_target, pawn_breaks, pawn_pushes, probe_depths)
from .positional import (
    basic_mate_winner,
    castled_side,
    castling_path_clear,
    center_squares_hit,
    centralization,
    file_state,
    game_phase,
    has_castling_rights,
    is_development,
    is_outpost,
    is_passed,
    is_shield_pawn_move,
    mobility,
    pawn_structure,
    rooks_connected,
    undeveloped_minors,
)
from .scoring import eval_band, expected_score, format_score
from .tactics import analyse_move, line_relations, mate_pattern

Score = chess.engine.Score

# Reason priorities (higher is more important).
P_MATE = 100
P_CRITICAL = 90      # allows mate / misses mate / loses material
P_TACTIC = 80        # wins material
P_MATERIAL = 70      # recaptures, trades
P_DEFENSE = 65       # parries a threat
P_THREAT = 60        # creates a threat
P_SPECIAL = 55       # only move / punishes a mistake
P_PLAN = 40          # strong positional point
P_MINOR = 25         # minor positional point
P_INFO = 10          # context

THREAT_MATE_MAX = 3  # describe mate threats up to this length
# A pin goes unmentioned when taking the pinner beats every other reply by
# this much win chance (the pin is gone before it matters).
PIN_CLEAR_GAP = 0.10
SAC_LOST_BELOW = 0.25  # mover's expected score below which a piece left hanging isn't a "sacrifice"
RUN_SHOWN = 12       # longest line (plies) quoted for a pawn run
RUN_DECISIVE = 0.80  # a pawn run is the story only when it decides the game
SAC_FAVORS = 0.55      # expected score for "still favors" / "and it works"

# Positional reasons worth mentioning as "on the plus side" of an error.
_PLUS_KEYS = {"development", "castling", "center", "passed-pawn", "open-file", "outpost",
              "connects-rooks", "fianchetto", "king-activity", "seventh-rank"}
# General-principle warnings.
_WARNING_KEYS = {"early-queen", "same-piece-twice", "rim-knight", "king-weakening", "isolani",
                 "loses-castling", "castles-into-danger", "slow-pawn"}
# Refutation clauses that explain little on their own.
_STATIC_REFUTATION = ("castles", "develops", "protects", "gives check", "grabs space", "takes the open",
                      "takes the semi-open", "plants", "offers a queen trade")
_BIG_THREATS = ("threatens to win the queen", "threatens to win a rook", "threatens mate", "threatens a forced mate",
                "forks", "traps", "trapping")
_STATIC_BETTER = ("gives check", "takes the open", "takes the semi-open")
_WEAK_CLAUSES = ("develops", "grabs space", "castles", "takes the", "gives check", "activates", "takes ")
# While a forced mate is on the board, only these are worth saying.
_MATE_KEYS = {"forced", "forced-mate", "checkmate", "promotion", "escapes-check", "only-move"}


@dataclass
class Reason:
    key: str
    priority: int
    short: str
    long: str
    # What the sentence points at, for the board (see shapes.py); drawn only
    # when the sentence is in the text.
    shapes: list = field(default_factory=list)


@dataclass
class Explanation:
    short: str
    long: str
    tags: list[str] = field(default_factory=list)
    line: str = ""         # expected continuation after the move played
    best: str = ""         # engine's preferred move (SAN), when different
    best_line: str = ""    # line starting with the preferred move
    opening: str = ""      # opening name, when this move reaches a named line
    side_lines: list = field(default_factory=list)  # [(fen, 1-based ply of its first move, [uci...])] quoted in the text
    human_line: str = ""                  # the line a human would more likely play, when it is nearly as good
    human_line_uci: list = field(default_factory=list)  # that line from the position after the move
    human_note: str = ""                  # "Around 1500, 98% play 5...Kxf7; the toughest defence is 5...Kf8."
    played_probability: Optional[float] = None  # how likely a player of the model's level is to play this move
    better: Optional[Better] = None       # the findable alternatives behind "Better was ..." (with a human model)
    line_plies: int = 0                   # how much of the reply line to show (see _shown_plies)
    best_line_plies: int = 0              # the same for the best line
    shapes: list = field(default_factory=list)  # board shapes of the sentences shown (shapes.py)


@dataclass
class History:
    """What a move description needs to know about the recent past."""

    last_capture_square: Optional[int] = None       # where the opponent just captured
    recent_balances: list[int] = field(default_factory=list)  # mover's balance, most recent first
    last_captured: Optional[chess.PieceType] = None  # what the opponent just took
    before_capture: Optional[int] = None             # mover's balance before that capture
    answered_mine: bool = False                      # that capture took back the mover's own capture


# ---------------------------------------------------------------------------
# Threats
# ---------------------------------------------------------------------------

@dataclass
class ThreatInfo:
    """What ``by`` would play if allowed to move (again) in ``board``."""

    by: chess.Color
    board: chess.Board
    line: EngineLine
    outcome: LineOutcome     # the engine's threat line
    immediate: Exchange      # the threat move and the recaptures on its square
    strength: float          # expected-score gain if the threat were allowed

    @property
    def move(self) -> chess.Move:
        return self.line.move

    @property
    def mate_in(self) -> Optional[int]:
        score = self.line.pov(self.by)
        if score.is_mate() and score.mate() > 0:
            return score.mate()
        return None

    @cached_property
    def motif(self) -> str:
        return motif_phrase(self.board, self.move)

    @property
    def gain(self) -> int:
        """Material the threat wins: immediately, or within three plies when
        the threat move sets up a concrete tactic."""
        if self.immediate.net >= 1:
            return self.immediate.net
        quick = self.outcome.gain(quick=3, long=6)
        if quick < 1:
            return 0
        if self.motif:
            return quick
        # The piece that made the threat move collects the material itself.
        moves = self.outcome.moves
        if len(moves) >= 3 and moves[2].from_square == self.move.to_square:
            return quick
        return 0

    @property
    def real(self) -> bool:
        """The threat achieves something concrete."""
        if self.mate_in is not None:
            return self.mate_in <= THREAT_MATE_MAX
        return self.gain >= 1 and not _mutual_trade(self)

    @property
    def significant(self) -> bool:
        """Real, and it matters to the evaluation."""
        if self.mate_in is not None:
            return self.mate_in <= THREAT_MATE_MAX
        return self.real and (self.strength >= 0.02 or self.gain >= 2)

    def ref(self) -> str:
        return move_ref(self.board, self.move)

    @cached_property
    def follow_up(self) -> str:
        """For a quiet threat move whose piece collects the material on its
        next move ("7...Nf6 and then 8...Nxe4"), the follow-up capture."""
        moves = self.outcome.moves
        if self.immediate.net >= 1 or self.mate_in is not None or len(moves) < 3:
            return ""
        board = self.outcome.board_at(2)
        follow = moves[2]
        if follow.from_square != self.move.to_square or not board.is_capture(follow):
            return ""
        return move_ref(board, follow)

    def plan_ref(self) -> str:
        """"7...Nf6 and 8...Nxe4" / "3.Nxe5"."""
        return f"{self.ref()} and {self.follow_up}" if self.follow_up else self.ref()

    def what_verb(self) -> str:
        """"wins a pawn" / "wins the queen for a knight"."""
        if self.immediate.net >= 1:
            text = self.immediate.describe()
        else:
            text = self.outcome.describe_change(self.outcome.material_by(3))[1]
        return text or "wins material"

    def what(self) -> str:
        """"winning a pawn" / "winning the queen for a knight"."""
        return _participle(self.what_verb())

    def describe(self) -> str:
        """"3.Nxe5, winning a pawn" / "mate with 7.Qxf7#" /
        "a forced mate: 8.Bxf7+ Ke7 9.Qe6#"."""
        ref = self.ref()
        if self.mate_in is not None:
            if self.mate_in == 1:
                return f"mate with {ref}"
            if self.outcome.mate:
                return f"a forced mate: {self.outcome.text()}"
            return f"a forced mate in {self.mate_in} starting with {ref}"
        if self.motif == "with a discovered check":
            return f"{ref}, a discovered check {self.what()}"
        if self.motif and not (self.immediate.net >= 1 and self.immediate.net >= self.outcome.material_by(3)):
            if self.immediate.net >= 1:
                return f"{ref}, {self.what()} and {self.motif}"
            return f"{ref}, {self.motif} and {self.what()}"
        if self.follow_up:
            return f"{ref} followed by {self.follow_up}, {self.what()}"
        return f"{ref}, {self.what()}"

    def threat(self) -> str:
        """What follows "threatens": "to win a knight with 7...Bxe5" /
        "mate with 7.Qxf7#". Leads with the gain so it can't read as if
        making the threat is what wins."""
        if self.mate_in is not None:
            return self.describe()
        ref = self.ref()
        win = _base(self.what_verb())
        if self.motif == "with a discovered check":
            return f"to {win} with {ref}, a discovered check"
        if self.motif and not (self.immediate.net >= 1 and self.immediate.net >= self.outcome.material_by(3)):
            return f"to {win} with {ref}, {self.motif}"
        if self.follow_up:
            return f"to {win} with {ref} followed by {self.follow_up}"
        return f"to {win} with {ref}"

    def threat_noun(self) -> str:
        """"the threat to win a knight with 7...Bxe5" without "the"."""
        return f"threat of {self.describe()}" if self.mate_in is not None else f"threat {self.threat()}"

    def noun(self) -> str:
        """For lists of threats: "mate with 8.Bxf7+ Ke7 9.Qe6#" / "3.Nxe5"."""
        if self.mate_in is not None:
            return f"mate with {self.outcome.text()}" if self.outcome.mate else f"mate starting with {self.ref()}"
        return self.ref()

    def short(self) -> str:
        """Compact form for one-line summaries."""
        if self.mate_in is not None:
            return f"mate with {self.ref()}" if self.mate_in == 1 else f"the mating attack starting with {self.ref()}"
        return self.ref()


def make_threat(board: chess.Board, line: Optional[EngineLine], by: chess.Color,
                baseline: float) -> Optional[ThreatInfo]:
    """Build a :class:`ThreatInfo` from a null-move search result.

    ``board`` is the position where ``by`` is *not* to move; ``baseline`` is
    ``by``'s expected score in that position with normal play.
    """
    if line is None or not line.pv:
        return None
    passed = with_turn(board, by)
    if passed is None or line.move not in passed.legal_moves:
        return None
    outcome = play_line(passed, list(line.pv), by, max_plies=8)
    strength = expected_score(line.pov(by)) - baseline
    return ThreatInfo(by, passed, line, outcome, exchange(passed, line.move), strength)


class Explainer:
    """Builds :class:`Explanation` objects for analysed moves.

    ``engine`` is optional; with it, a few targeted extra searches make the
    explanations of mistakes richer (what the refutation threatens, what the
    better move threatens, how a sacrifice works if accepted).
    """

    def __init__(self, engine: Optional[Engine] = None, voice: Optional[Voice] = None,
                 human: Optional[HumanModel] = None):
        self.engine = engine
        self.voice = voice or Voice()
        self.human = human  # what people of a given rating would play (optional)
        # Pawn-break probes (strategy.break_values) cost ~14 searches a depth, so a game gets a few.
        self.break_probes_left = self.MAX_BREAK_PROBES
        self._breaks: dict = {}

    MAX_BREAK_PROBES = 6     # pawn-break values probed per game (cached ones are free): about +10-30% time

    def break_values(self, jobs: list[tuple[chess.Board, chess.Color, int]]) -> Optional[list[BreakValue]]:
        """What each (board, side, square) pawn break is worth, or None without
        an engine, when the analysis is too shallow, or when the game's
        probes are spent."""
        depths = probe_depths(self.engine) if self.engine is not None else ()
        if not depths:
            return None
        keys = [(position_key(b), side, sq) for b, side, sq in jobs]
        todo = [(k, j) for k, j in zip(keys, jobs) if k not in self._breaks]
        todo = list(dict(todo).items())
        if len(todo) > self.break_probes_left:
            return None
        self.break_probes_left -= len(todo)
        for (key, _), value in zip(todo, break_values(self.engine, [j for _, j in todo], depths)):
            self._breaks[key] = value
        return [self._breaks[k] for k in keys]

    def players_at(self, color: chess.Color) -> str:
        """Who a human-model share is about: "players at your level" when the
        player's rating is known (the reader typed it, or the PGN has it), so
        the sentence never shows a number on a scale other than the one the
        reader knows; the page says once which rating that was.  A model band
        is named only when the rating is unknown or outside the model's range."""
        human = self.human
        level = level_of(human, color)
        rating = (getattr(human, "ratings", None) or {}).get(color)
        if rating is None or rating.source == "default":
            return f"players around {level}"
        if rating.model < min(levels_of(human)) - 50:
            return f"players around {level} (the lowest level modelled)"
        if rating.model > max(levels_of(human)) + 50:
            return f"players around {level} (the highest level modelled)"
        return f"players at {self.voice.poss(color)} level"

    def explain(self, ctx: PlyContext) -> Explanation:
        if ctx.classification == "brilliant" and ctx.take_line is None:
            # 19...Qxc3!!: the engine declines the knight, and taking it (20.Rxe3 Rxe3 21.Qxe3 Qxa1+)
            # gives it straight back. The analysis only had the reply's lines; search the capture here
            # (the analysis must not search more than was prefetched) and judge the move again.
            ctx.take_line = self._take_line(ctx)
            if ctx.take_line is not None:
                ctx.classification = classify(ctx)
        return _MoveExplainer(self, ctx).build()

    def _take_line(self, ctx: PlyContext) -> Optional[EngineLine]:
        sac = find_sacrifice(ctx.board, ctx.move, own_previous_board(ctx))
        take = capture_on(ctx.after, sac.square) if sac is not None else None
        return self.line_for(ctx.after, take) if take is not None else None

    def threat_after(self, board: chess.Board, move: chess.Move) -> Optional[EngineLine]:
        """Null-move search after ``move``: what does it threaten?"""
        if self.engine is None:
            return None
        after = board.copy()
        after.push(move)
        return self.engine.threat(after)

    def line_for(self, board: chess.Board, move: chess.Move) -> Optional[EngineLine]:
        """The engine's line when ``move`` is forced as the first move."""
        if self.engine is None or move not in board.legal_moves:
            return None
        lines = self.engine.analyse(board, multipv=1, root_moves=[move])
        return lines[0] if lines else None


# ---------------------------------------------------------------------------
# Per-move explainer
# ---------------------------------------------------------------------------

class _MoveExplainer:
    def __init__(self, parent: Explainer, ctx: PlyContext):
        self.parent = parent
        self.ctx = ctx
        self.v = parent.voice
        self.me = ctx.color
        self.opp = not ctx.color
        self.board = ctx.board
        self.after = ctx.after
        self.move = ctx.move
        self.piece_type = ctx.board.piece_type_at(ctx.move.from_square)
        self.captured = captured_piece_type(ctx.board, ctx.move)
        self.see_value = see(ctx.board, ctx.move)
        self.tactics = analyse_move(ctx.board, ctx.move)
        self.phase = game_phase(ctx.board, ctx.in_book)
        reply = ctx.reply_line
        self.outcome = play_line(ctx.board, [ctx.move] + (list(reply.pv) if reply else []), self.me, max_plies=LONG + 2)
        best = ctx.best_line
        self.best_outcome = play_line(ctx.board, list(best.pv), self.me, max_plies=LONG + 2) if best else None
        self.threat = make_threat(self.after, ctx.threat, self.me, expected_score(ctx.played_score))
        self.faced = make_threat(self.board, ctx.faced_threat, self.opp, 1.0 - ctx.e_best)
        self.sacrifice = find_sacrifice(ctx.board, ctx.move, own_previous_board(ctx))
        self.lost_anyway = ctx.lost_anyway  # a "sacrifice" that was no choice
        if self.lost_anyway is not None or takes_pawn_about_to_queen(ctx.board, ctx.move):
            self.sacrifice = None  # 52.Nxf2 Bxf2: a piece for a pawn that was about to queen is no sacrifice
        played = ctx.played_score
        self.mating = played.is_mate() and played.mate() > 0
        self.being_mated = played.is_mate() and played.mate() < 0
        self.history = self._history()
        self._trade_rival: Optional[int] = None
        self._quiet_win_capture: Optional[chess.Move] = None
        self._aim_square: Optional[int] = None  # set by _target_reasons
        self.tags: list[str] = []
        self.side_lines: list = []   # (fen, ply index of the first move, uci moves) for the viewer
        self.better: Optional[Better] = None  # set by _better_block when a human model is used

    # -- language helpers ---------------------------------------------------------
    def say(self, verb: str, rest: str = "", color: Optional[chess.Color] = None, capital: bool = True) -> str:
        """"White develops ..." / "You develop ..."."""
        color = self.me if color is None else color
        # Conjugate the whole phrase so later verbs agree too ("you occupy ... and open ...").
        return self.v.says(color, f"{verb} {rest}".strip(), capital=capital)

    def side(self, color: chess.Color, capital: bool = False) -> str:
        return self.v.side(color, capital)

    def verb(self, color: chess.Color, third: str, base: Optional[str] = None) -> str:
        return self.v.verb(color, third, base)

    @property
    def ref(self) -> str:
        return move_ref(self.board, self.move)

    def ref_after(self, move: chess.Move) -> str:
        return move_ref(self.after, move)

    def tag(self, *tags: str) -> None:
        for t in tags:
            if t not in self.tags:
                self.tags.append(t)

    @property
    def piece_word(self) -> str:
        return PIECE_NAMES[self.piece_type]

    def _history(self) -> History:
        """Balances at the start of the mover's last few turns (positions where
        any exchange started by the opponent has already been answered)."""
        prev = self.ctx.prev
        last = prev.move.to_square if prev is not None and prev.board.is_capture(prev.move) else None
        balances = []
        p = prev.prev if prev is not None else None
        for _ in range(3):
            if p is None:
                break
            balances.append(balance(p.board, self.me))
            p = p.prev.prev if p.prev is not None else None
        if last is None:
            return History(last, balances)
        mine = prev.prev
        answered = mine is not None and mine.board.is_capture(mine.move) and mine.move.to_square == last
        return History(last, balances, captured_piece_type(prev.board, prev.move), balance(prev.board, self.me),
                       answered)

    def _reply_history(self) -> History:
        """History from the opponent's side, for describing their reply."""
        last = self.move.to_square if self.captured else None
        balances = []
        p = self.ctx.prev
        for _ in range(3):
            if p is None:
                break
            balances.append(balance(p.board, self.opp))
            p = p.prev.prev if p.prev is not None else None
        if last is None:
            return History(last, balances)
        prev = self.ctx.prev
        answered = prev is not None and prev.board.is_capture(prev.move) and prev.move.to_square == last
        return History(last, balances, self.captured, balance(self.board, self.opp), answered)

    # -- threat helpers -----------------------------------------------------------
    def threat_persists(self, t: ThreatInfo) -> bool:
        """Does the opponent's threat ``t`` still work after our move?"""
        return _threat_still_works(self.after, t)

    def threat_is_new(self, t: ThreatInfo) -> bool:
        """False if the same threat was already there before the move (or the
        mover was in check, so the move merely restores old possibilities)."""
        before = self.board
        if before.is_check():
            return False
        if t.move not in before.legal_moves or before.piece_at(t.move.from_square) != t.board.piece_at(t.move.from_square):
            return True
        if t.mate_in is not None:
            replay = play_line(before, t.outcome.moves, t.by, max_plies=len(t.outcome.moves))
            return not (replay.mate_for_pov and len(replay.moves) == len(t.outcome.moves))
        if t.immediate.net >= 1:
            return exchange(before, t.move).net < t.immediate.net
        n = min(3, len(t.outcome.moves))
        replay = play_line(before, t.outcome.moves[:n], t.by, max_plies=n)
        return not (len(replay.moves) == n and replay.material_by(n) >= t.gain)

    # =========================================================================
    # Build
    # =========================================================================
    def build(self) -> Explanation:
        if self.after.is_checkmate():
            return self._finish(self._checkmate_reasons(), negative=False)
        if self.after.is_stalemate():
            return self._finish(self._stalemate_reasons(), negative=False)
        if self.ctx.classification in NEGATIVE:
            return self._finish(self._bad_reasons(), negative=True)
        return self._finish(self._good_reasons(), negative=False)

    # =========================================================================
    # Checkmate / stalemate
    # =========================================================================
    def _checkmate_reasons(self) -> list[Reason]:
        self.tag("checkmate")
        board = self.after
        pattern = mate_pattern(board)
        if pattern:
            self.tag(pattern.replace(" ", "-").replace("'", "").lower())
        king = board.king(board.turn)
        checkers = list(board.checkers())
        checker = checkers[0]
        if pattern == "smothered mate":
            first = (f"{self.ref} is a smothered mate: the knight checks a king that is completely "
                     f"surrounded by its own pieces")
        elif pattern == "back-rank mate":
            first = (f"{self.ref} is a back-rank mate: {piece_at(board, checker)} checks along the back rank, "
                     f"and the king is walled in by its own pieces")
        elif len(checkers) > 1:
            first = f"{self.ref} is checkmate by double check — the king can't escape both attackers"
        else:
            first = f"{self.ref} is checkmate: {piece_at(board, checker)} gives check and the king has no way out"
        net = self._mating_net(board, king, checkers)
        short = f"Checkmate{' — ' + a_or_an(pattern) if pattern else ''}."
        return [Reason("checkmate", P_MATE, short, " ".join(s for s in (sentence(first), net) if s))]

    def _mating_net(self, board: chess.Board, king: int, checkers: list[int]) -> str:
        mated = board.turn
        attacker = not mated
        sentences, details = [], []
        if len(checkers) == 1:
            checker = checkers[0]
            guards = list(board.attackers(attacker, checker))
            if chess.square_distance(checker, king) == 1 and guards:
                sentences.append(sentence(f"The {PIECE_NAMES[board.piece_type_at(checker)]} can't be captured because "
                                          f"{piece_at(board, guards[0])} protects it"))
        covered: dict[int, list[int]] = {}
        blocked = []
        for s in chess.SquareSet(chess.BB_KING_ATTACKS[king]):
            if s in checkers:
                continue
            if board.color_at(s) == mated:
                blocked.append(s)
                continue
            guards = list(board.attackers(attacker, s))
            if guards:
                guard = min(guards, key=lambda g: sort_value(board.piece_type_at(g)))
                covered.setdefault(guard, []).append(s)
        details += [f"{piece_at(board, g)} covers {join_list([chess.square_name(s) for s in sorted(sq)])}"
                    for g, sq in covered.items()]
        if blocked:
            details.append(f"{self.v.poss(mated)} own pieces block {join_list([chess.square_name(s) for s in sorted(blocked)])}")
        if details:
            sentences.append(sentence(("Meanwhile, " if sentences else "") + join_list(details)))
        return " ".join(sentences)

    def _stalemate_reasons(self) -> list[Reason]:
        self.tag("stalemate")
        best = self.ctx.best_score
        was_winning = (best.is_mate() and best.mate() > 0) or (not best.is_mate() and best.score() > 200)
        if was_winning:
            short = "Stalemate — this throws away a winning position."
            long = (f"{self.ref} leaves {self.side(self.opp)} with no legal move while not in check: stalemate, "
                    f"so the game is drawn. {self.say('was', color=self.me)} winning; when far ahead, always make "
                    f"sure the opponent still has a legal move.")
        else:
            short = "Stalemate — the game is drawn."
            long = (f"{self.ref} leaves {self.side(self.opp)} without a legal move while not in check, "
                    f"so the game ends in stalemate (a draw).")
        return [Reason("stalemate", P_MATE, short, long)]

    # =========================================================================
    # Good moves
    # =========================================================================
    def _good_reasons(self) -> list[Reason]:
        reasons: list[Reason] = []
        won = self.ctx.book_win
        if won is not None and won != self.me and not self.after.is_game_over():
            return [self._lone_king_reason(won)]
        reasons += self._basic_mate_reasons()
        if self.ctx.classification == "forced":
            reasons.append(self._forced_reason())
        else:
            lost = self._lost_cause_reason()
            if lost is not None:
                return [lost]
        reasons += self._mating_attack_reasons()
        reasons += self._sacrifice_reasons()
        reasons += self._stops_promotion_reasons()
        reasons += self._pawn_run_good_reasons()
        reasons += self._material_reasons()
        reasons += self._defense_reasons()
        reasons += self._ignored_threat_reasons()
        reasons += self._threat_reasons()
        reasons += self._tactic_reasons()
        reasons += self._only_move_reasons()
        reasons += self._punish_reasons()
        reasons += self._positional_reasons()
        reasons += self._opening_reasons()
        key_break = self._key_break_reasons()
        if key_break:
            reasons = [r for r in reasons if r.key != "pawn-break"] + key_break
        if any(r.key == "punish-wins" for r in reasons) and any(
                r.key != "punish-wins" and r.priority >= P_TACTIC - 10 and " win" in f" {r.short} {r.long}"
                for r in reasons):
            reasons = [r for r in reasons if r.key != "punish-wins"]  # the haul is already told
        for r in reasons:
            if r.key in _WARNING_KEYS:
                r.priority = P_INFO  # a footnote, not the headline, for a good move
        if self.mating:
            reasons = [r for r in reasons if r.key in _MATE_KEYS or r.key == "sacrifice"]
        elif self.being_mated:
            reasons = [r for r in reasons if r.key not in ("threat", "defense", "double-attack", "tempo",
                                                           "queen-trade-offer", "attacks-pinned", "sacrifice",
                                                           "pressure", "trade-offer")]
        if not any(r.priority >= P_MINOR for r in reasons):
            reasons += self._fallback_reasons()
        return reasons

    def _heavy_piece(self, color: chess.Color, board: Optional[chess.Board] = None) -> str:
        board = board or self.after
        return "queen" if board.pieces(chess.QUEEN, color) else "rook"

    def _lone_king_reason(self, winner: chess.Color) -> Reason:
        piece = self._heavy_piece(winner)
        self.tag("basic-mate")
        return Reason("basic-mate", P_MATE,
                      sentence(f"Only the king is left: {self.side(winner)} can force mate with the {piece}"),
                      sentence(f"With a lone king there is nothing to choose: {self.side(winner)} "
                               f"{self.verb(winner, 'wins', 'win')} with the right technique, and the king "
                               f"can only make it take longer by staying away from the edge"))

    def _basic_mate_reasons(self) -> list[Reason]:
        """The move that reaches king and rook (or queen) against king: say it is a won
        ending and how the mate is done (game 1 took 45 moves and ran out of clock)."""
        winner = basic_mate_winner(self.after)
        if winner is None or basic_mate_winner(self.board) is not None or self.after.is_game_over():
            return []
        piece = self._heavy_piece(winner)
        self.tag("basic-mate")
        if piece == "rook":
            how = ("cut the king off with the rook along a rank or file, bring your own king up, and give "
                   "check when the kings stand opposite each other; each such check pushes the king one row "
                   "nearer the edge, where it is mated")
        else:
            how = ("keep the queen a knight's move from the king to shrink its box, never leaving it without a "
                   "move (stalemate), then bring your own king up and mate on the edge")
        return [Reason("basic-mate", P_CRITICAL + 5,
                       sentence(f"King and {piece} against king: {self.side(winner)} can force mate"),
                       sentence(f"That leaves king and {piece} against a lone king, a win {self.side(winner)} can force. "
                                f"The method: {how}. There are 50 moves to do it before the game can be "
                                f"claimed as a draw"))]

    def _forced_reason(self) -> Reason:
        self.tag("forced")
        follow = f", and {self.outcome.text(skip=1)} follows" if self.being_mated and self.outcome.mate else ""
        if self.board.is_check():
            how = self._check_escape_phrase()
            return Reason("forced", P_MATE + 1 if follow else P_SPECIAL + 15,
                          sentence(f"Forced: {how}{follow}"),
                          sentence(f"{self.ref} is the only legal move — {how}{follow}"))
        return Reason("forced", P_SPECIAL + 15, sentence(f"The only legal move{follow}"),
                      sentence(f"{self.ref} is the only legal move{follow}"))

    def _lost_cause_reason(self) -> Optional[Reason]:
        """Every move runs into mate: say so instead of praising the move."""
        best, played = self.ctx.best_score, self.ctx.played_score
        if not (self.being_mated and best.is_mate() and best.mate() < 0):
            return None
        self.tag("no-defense")
        n = -played.mate()
        follow = self.outcome.text(skip=1) if self.outcome.mate else ""
        if self.captured:
            what = f"takes the {PIECE_NAMES[self.captured]}"
        elif self.board.is_check() and self.piece_type == chess.KING:
            what = f"steps the king to {chess.square_name(self.move.to_square)}"
        elif self.board.is_check():
            what = f"blocks the check with the {self.piece_word}"
        else:
            what = ""
        longest = n > 1 and -best.mate() == n
        if n == 1 and follow:
            tail = f"nothing can stop {follow}"
        elif follow:
            tail = f"the mate can't be stopped: {follow}"
        else:
            tail = f"there is no way out of the mate in {n}"
        short = f"{self.say(*_split_verb(what))}, but {tail}" if what else tail
        long = f"{self.say('is', 'lost', capital=True)}: every move runs into mate."
        if what and longest:
            long += " " + sentence(f"{self.ref} {what}, which holds out the longest")
        elif what:
            long += " " + sentence(f"{self.ref} {what}")
        elif longest:
            long += " " + sentence(f"{self.ref} holds out the longest")
        if follow:
            long += " " + sentence(f"{'Next comes' if n == 1 else 'The finish is'} {follow}")
        return Reason("no-defense", P_MATE, sentence(short), long)

    def _check_escape_phrase(self) -> str:
        board, move = self.board, self.move
        checkers = list(board.checkers())
        if checkers and move.to_square in checkers:
            return f"the checking {PIECE_NAMES[board.piece_type_at(move.to_square)]} has to be captured"
        if self.piece_type == chess.KING:
            return f"the king must step to {chess.square_name(move.to_square)}"
        return f"the check has to be blocked with the {self.piece_word}"

    # -- mates ------------------------------------------------------------------
    def _mating_attack_reasons(self) -> list[Reason]:
        if not self.mating:
            return []
        n = self.ctx.played_score.mate()
        self.tag("forced-mate")
        reply = self.ctx.reply_line
        full = play_line(self.board, [self.move] + (list(reply.pv) if reply else []), self.me, max_plies=2 * n + 1)
        line = full.text() if full.mate else ""
        prev = self.ctx.prev
        continuing = (prev is not None and prev.prev is not None and prev.prev.played_score.is_mate()
                      and prev.prev.played_score.mate() > 0)
        sac = self.sacrifice
        if sac is not None:
            self.tag("sacrifice")
            short = f"{self.say('sacrifices', _sac_name(sac))} to force mate"
            short += f": {full.text(skip=1)}." if line and n <= 3 else f" in {n}."
        elif n == 2 and not self.after.is_check():
            short = "Sets up an unstoppable mate next move" + (f": {full.text(skip=1)}." if line else ".")
        elif continuing:
            short = f"Keeps the mating attack going — mate in {n}."
        else:
            short = f"Starts a forced mate in {n}" + (f": {line}." if line and n <= 3 else ".")
        long = f"{self.ref} {'continues' if continuing else 'starts'} a forced mate in {n}"
        if line and n <= 5:
            long += f": {line}"
        long = sentence(long)
        if sac is not None:
            note = self._deflection_note(full)
            long += " " + sentence(note or f"The {PIECE_NAMES[sac.piece_type]} can be taken, but that only speeds up the end")
        best = self.ctx.best_score
        if not self.ctx.is_best and best.is_mate() and 0 < best.mate() < n and self.ctx.best_move is not None:
            self.tag("slower-mate")
            best_ref = move_ref(self.board, self.ctx.best_move)
            long += " " + (f"Even faster was {best_ref}, which is mate on the spot." if best.mate() == 1
                           else f"Even faster was {best_ref}, mating in {best.mate()}.")
        return [Reason("forced-mate", P_MATE - 5, short, long)]

    def _deflection_note(self, o: LineOutcome) -> str:
        """Explain *why* a mating sacrifice works when the capture drags a
        defender away from a key square or line."""
        if not o.mate or len(o.moves) < 3:
            return ""
        capture = o.moves[1]
        if capture.to_square != self.move.to_square:
            return ""
        board1 = o.board_at(1)
        defender_from = capture.from_square
        defender = PIECE_NAMES[board1.piece_type_at(defender_from)]
        mate_move = o.moves[-1]
        mate_board = o.board_at(len(o.moves) - 1)
        target = mate_move.to_square
        sac_sq = chess.square_name(capture.to_square)
        if target in board1.attacks(defender_from) and defender_from != target:
            return (f"The point is deflection: taking on {sac_sq} lures the {defender} away from "
                    f"{chess.square_name(defender_from)}, where it guarded {chess.square_name(target)}")
        mover_type = mate_board.piece_type_at(mate_move.from_square)
        if mover_type in (chess.BISHOP, chess.ROOK, chess.QUEEN) and \
                defender_from in chess.SquareSet(chess.between(mate_move.from_square, target)):
            return (f"The point is deflection: taking on {sac_sq} pulls the {defender} off "
                    f"{chess.square_name(defender_from)}, opening the line for the {PIECE_NAMES[mover_type]} "
                    f"to reach {chess.square_name(target)}")
        return ""

    # -- sacrifices ---------------------------------------------------------------
    def _sacrifice_reasons(self) -> list[Reason]:
        sac = self.sacrifice
        if sac is None and self.ctx.loss < 0.05 and not (self.mating or self.being_mated):
            return self._still_taboo_reasons()
        if sac is None or self.ctx.loss >= 0.05 or self.mating or self.being_mated:
            return []
        if expected_score(self.ctx.played_score) < SAC_LOST_BELOW:
            # The mover is lost whatever happens to the piece: calling it a
            # sacrifice that "works" would say the opposite of the eval.
            return []
        take = self._capture_of(sac.square)
        verdict = self._sacrifice_verdict(take)
        if verdict is None:
            return []
        self.tag("sacrifice")
        offered = _sac_name(sac)
        where = chess.square_name(sac.square)
        left = sac.square != self.move.to_square
        back = self._piece_comes_back(take)
        if back:
            # The fork trick (4...Nxe4 5.Nxe4 d5): not a sacrifice, the piece is won straight back.
            return [Reason("sacrifice", P_SPECIAL + 20,
                           sentence(f"{self.say('gives', f'up {offered} for a moment')}: after {back}, it comes back"),
                           sentence(f"{self.ref} gives up {offered} only for a moment: if "
                                    f"{self.side(self.opp)} {self.verb(self.opp, 'takes', 'take')} it, {back} wins it back"))]
        kind = "an exchange sacrifice" if offered == "the exchange" else "a deliberate sacrifice"
        parts = [f"{self.ref} leaves {piece_at(self.after, sac.square)} to be taken — {kind}" if left
                 else f"{self.ref} sacrifices {offered} on {where}"]
        if take is not None:
            reply = self.ctx.reply_line
            if reply and reply.move == take:
                parts.append(f"If {self.side(self.opp)} {self.verb(self.opp, 'takes', 'take')} it, "
                             f"{format_line(self.after, list(reply.pv)[:6])} {self._acceptance_consequence(reply)}")
            else:
                forced = self.parent.line_for(self.after, take)
                if forced is not None:
                    parts.append(f"Taking it with {format_line(self.after, list(forced.pv)[:6])} "
                                 f"{self._acceptance_consequence(forced)}")
                if reply is not None and reply.move is not None:
                    parts.append(f"{self.v.poss(self.opp, True)} best is to decline it with {self.ref_after(reply.move)}")
        king_note = self._exposed_king_note()
        if king_note:
            parts.append(king_note)
        it = "the rook" if offered == "the exchange" else "it"
        short = (f"{self.say('sacrifices', offered)}, leaving {it} en prise on {where}{verdict}."
                 if left else f"{self.say('sacrifices', offered)} on {where}{verdict}.")
        return [Reason("sacrifice", P_SPECIAL + 20, short, " ".join(sentence(p) for p in parts))]

    def _piece_comes_back(self, take: Optional[chess.Move]) -> str:
        """The acceptance line, when the mover has the material back within three of
        its own moves (4...Nxe4 5.Nxe4 d5 6.Bd3 dxe4): "" otherwise.  The engine's
        reply if it takes, else its line for taking (7...Nxb4 8.cxb4 Bxb4+ 9.Bd2 Bxa3)."""
        if take is None:
            return ""
        reply = self.ctx.reply_line
        line = reply if reply is not None and reply.move == take else (
            self.ctx.take_line if self.ctx.take_line is not None else self.parent.line_for(self.after, take))
        if line is None or line.move != take:
            return ""
        k = comes_back_plies(self.board, self.after, line.pv, max_k=6 if line is reply else 4)
        return format_line(self.after, list(line.pv)[:k]) if k else ""

    def _still_taboo_reasons(self) -> list[Reason]:
        """A piece offered on an earlier move is still en prise and still
        can't be taken: say so (once offered, it's no longer a new sacrifice)."""
        sac = find_sacrifice(self.board, self.move)
        if sac is None or sac.square == self.move.to_square:
            return []
        take = self._capture_of(sac.square)
        reply = self.ctx.reply_line
        if take is None or reply is None or reply.move is None or reply.move.to_square == sac.square:
            return []
        forced = self.parent.line_for(self.after, take)
        if forced is None or expected_score(forced.pov(self.me)) < 0.5:
            return []
        self.tag("taboo")
        name = piece_at(self.after, sac.square)
        return [Reason("taboo", P_SPECIAL, sentence(f"{capitalize(name)} is still taboo"),
                       sentence(f"{capitalize(name)} is still taboo: taking it with "
                                f"{format_line(self.after, list(forced.pv)[:6])} {self._acceptance_consequence(forced)}"))]

    def _capture_of(self, square: int) -> Optional[chess.Move]:
        captures = [m for m in self.after.legal_moves if m.to_square == square and self.after.is_capture(m)]
        if not captures:
            return None
        return min(captures, key=lambda m: sort_value(self.after.piece_type_at(m.from_square)))

    def _acceptance_consequence(self, line: EngineLine) -> str:
        score = line.pov(self.me)
        if score.is_mate() and score.mate() > 0:
            return f"leads to a forced mate in {score.mate()}"
        if score.is_mate():
            return f"is no better for {self.side(self.opp)} ({format_score(line.score)})"
        e = expected_score(score)
        if e >= 0.75:
            end = self.after.copy(stack=False)
            for m in list(line.pv)[:6]:
                if m not in end.legal_moves:
                    break
                end.push(m)
            if not end.pieces(chess.QUEEN, chess.WHITE) and not end.pieces(chess.QUEEN, chess.BLACK):
                # 37.Rxg7+ Qxg7 38.Qxg7+ Kxg7 39.a5: the queens are gone, there is no attack left
                return f"leaves {self.side(self.me)} with a winning endgame ({format_score(line.score)})"
            return f"leaves {self.side(self.me)} with a decisive attack ({format_score(line.score)})"
        if e >= SAC_FAVORS:
            return f"still favors {self.side(self.me)} ({format_score(line.score)})"
        if e >= 1.0 - SAC_FAVORS:
            return f"keeps the game level ({format_score(line.score)})"
        return f"still leaves {self.side(self.opp)} better ({format_score(line.score)})"

    def _stops_promotion_reasons(self) -> list[Reason]:
        """52.Nxf2 Bxf2: the piece goes for a pawn one step from queening.
        That is the point of the move, not a sacrifice or a quiet move."""
        if not takes_pawn_about_to_queen(self.board, self.move) or see(self.board, self.move) >= 0:
            return []
        self.tag("defense")  # the existing "Defense" chip: it stops a new queen
        file = chess.FILE_NAMES[chess.square_file(self.move.to_square)]
        piece = PIECE_NAMES[self.piece_type]
        return [Reason("stops-promotion", P_DEFENSE + 2,
                       sentence(self.say("gives up", f"the {piece} for the {file}-pawn, which was about to queen")),
                       sentence(f"{self.ref} gives up the {piece} for the pawn on "
                                f"{chess.square_name(self.move.to_square)}: it was one step from queening"))]

    def _sacrifice_verdict(self, take: Optional[chess.Move]) -> Optional[str]:
        """" — and it works" only when taking the piece is no good for the taker."""
        if take is None:
            return " — and it works"
        reply = self.ctx.reply_line
        line = reply if reply is not None and reply.move == take else self.parent.line_for(self.after, take)
        if line is None:
            return ""
        e = expected_score(line.pov(self.me))
        if line.pov(self.me).is_mate() and line.pov(self.me).mate() > 0:
            return " — and it works"
        if e >= 1.0 - SAC_FAVORS:
            return " — and it works"
        return None  # taking it is good for the taker: the piece just hangs

    def _exposed_king_note(self) -> str:
        king = self.after.king(self.opp)
        if king is None or castled_side(self.after, self.opp) is not None:
            return ""
        # Early on nobody has castled yet: a king on e1 at move 4 is not "stuck".
        if self.after.fullmove_number <= 10 and has_castling_rights(self.after, self.opp, "kingside"):
            return ""
        if chess.square_file(king) in (3, 4):
            if any(file_state(self.after, f, self.opp) != "closed" for f in (3, 4)):
                return f"{self.v.poss(self.opp, True)} king is still stuck in the center, where open lines expose it"
        return ""

    # -- material ---------------------------------------------------------------
    def _material_reasons(self) -> list[Reason]:
        reasons: list[Reason] = []
        move = self.move
        if self.captured and not (self.ctx.classification == "forced" and self.being_mated):
            reasons += self._capture_reasons()
        elif not self.captured:
            reasons += self._quiet_win_reasons()
        if move.promotion:
            self.tag("promotion")
            promo = PIECE_NAMES[move.promotion]
            if move.promotion == chess.QUEEN:
                short = f"{self.say('promotes')} the pawn to a queen."
                long = f"{self.ref} promotes the pawn to a new queen."
            else:
                why = " with check" if self.after.is_check() else ""
                queen_note = self._why_not_queen()
                short = f"{self.say('underpromotes')} to {a_or_an(promo)}{why}" + (f": {queen_note[0]}." if queen_note else ".")
                long = f"{self.ref} underpromotes to {a_or_an(promo)}{why} — here that is stronger than a queen."
                if queen_note:
                    long += " " + sentence(queen_note[1])
            # A well-founded underpromotion is the point of the move, even in a mating line.
            prio = P_MATE - 4 if move.promotion != chess.QUEEN and queen_note else P_TACTIC + 2
            reasons.append(Reason("promotion", prio, short, long))
        return reasons

    def _why_not_queen(self) -> Optional[tuple[str, str]]:
        """For an underpromotion: what promoting to a queen would have run
        into, as (short clause, long sentence)."""
        move = self.move
        queen = chess.Move(move.from_square, move.to_square, promotion=chess.QUEEN)
        if queen not in self.board.legal_moves:
            return None
        q_ref = move_ref(self.board, queen)
        after_q = self.board.copy(stack=False)
        after_q.push(queen)
        if after_q.is_stalemate():
            return f"{q_ref}? would be stalemate", f"{q_ref}? would stalemate {self.side(self.opp)} on the spot"
        line = self.parent.line_for(self.board, queen)
        if line is None:
            return None
        o = play_line(self.board, list(line.pv), self.me, max_plies=8)
        if o.stalemate:
            return (f"{q_ref}? allows a stalemate trick",
                    f"{q_ref}? would allow {o.text(skip=1)}, and the game ends in stalemate")
        score = line.pov(self.me)
        if expected_score(score) < expected_score(self.ctx.played_score) - 0.15:
            return (f"{q_ref}? would only be worth {format_score(line.score)}",
                    f"After {q_ref}? {o.text(skip=1, plies=5)} the advantage would be gone ({format_score(line.score)})")
        return None

    def _delayed_recapture(self) -> str:
        """The opponent's piece on the target square got there by capturing two
        moves ago, and the moves in between were a trade elsewhere or a check:
        taking it now completes the exchange. Returns the reference of that capture."""
        prev = self.ctx.prev
        mine = prev.prev if prev is not None else None
        theirs = mine.prev if mine is not None else None
        if theirs is None or not theirs.board.is_capture(theirs.move):
            return ""
        sq = self.move.to_square
        if theirs.move.to_square != sq or prev.move.from_square == sq or mine.move.to_square == sq:
            return ""
        if self.board.piece_at(sq) != theirs.after.piece_at(sq):
            return ""
        before = theirs.prev
        if before is not None and before.board.is_capture(before.move) and before.move.to_square == sq:
            return ""  # 40...hxg4 41.hxg4 Kf4 42.b5 Kxg4: their capture was itself a recapture
        if see(self.board, self.move) < value(self.captured):
            return ""  # 27.Rxa4 ... 28...Rxa4 29.bxa4 is a rook trade, not a recapture
        if not any(m.to_square == sq and see(mine.board, m) >= 0 for m in mine.board.legal_moves):
            return ""  # 10.Bxa7 was safe until 11.Na4 dropped its guard: that is the story, not a recapture
        return move_ref(theirs.board, theirs.move)

    def _capture_reasons(self) -> list[Reason]:
        board, move, outcome = self.board, self.move, self.outcome
        ex = exchange(board, move)
        victim_word = PIECE_NAMES[self.captured]
        prev = self.ctx.prev
        same_square = self.history.last_capture_square == move.to_square
        regained = self._regains_material() and self.sacrifice is None
        trade_back = "" if same_square or regained else _trade_back_clause(board, move, self.history, outcome)
        if trade_back:
            # 16.Bxe7 Nxe5 17.Bxd8: queens traded on different squares, not "wins the queen for a bishop".
            self.tag("recapture")
            note = self._balance_note()
            sq = chess.square_name(move.to_square)
            if trade_back.startswith("wins back"):
                long = (f"{self.ref} takes the {victim_word} on {sq}, winning back the {victim_word} "
                        f"{self.side(self.opp)} just took{note}.")
            else:
                level = outcome.text(skip=1, plies=3)
                where = "level again" if self.history.before_capture == 0 else "back where it was"
                long = (f"{self.ref} takes the {victim_word} on {sq}"
                        + (f", and after {level} the material is {where}." if level else f"{note}."))
            return [Reason("recapture", P_MATERIAL, f"{self.say(*_split_verb(trade_back))}{note}.", long)]
        delayed = self._delayed_recapture()
        if delayed and not (same_square or regained) and self.sacrifice is None:
            # 27.Nxf8 Rxe5 28.Rxe5 Kxf8: the king takes back the knight, it doesn't "win" it.
            self.tag("recapture")
            note = self._balance_note()
            sq = chess.square_name(move.to_square)
            return [Reason("recapture", P_MATERIAL,
                           f"{self.say('recaptures')} on {sq}{note}.",
                           f"{self.ref} takes the {victim_word} that captured on {sq} with "
                           f"{delayed}{note}.")]
        if same_square or regained:
            self.tag("recapture")
            note = self._balance_note()
            if same_square:
                lost = PIECE_NAMES[captured_piece_type(prev.board, prev.move)]
                return [Reason("recapture", P_MATERIAL,
                               f"{self.say('recaptures')} on {chess.square_name(move.to_square)}{note}.",
                               f"{self.ref} takes back the {victim_word} that captured {self.v.poss(self.me)} {lost}{note}.")]
            more = self._win_after_regain()
            if more:
                # 20...Bxc5+ 21.Kh1 Qxd7: the knight comes back with check, and the queen falls too.
                self.tag("wins-material")
                return [Reason("wins-material", P_TACTIC,
                               f"{self.say('wins', f'back the {victim_word}')}, and {more}.",
                               f"{self.ref} wins back the {victim_word} on {chess.square_name(move.to_square)}, "
                               f"and {more}: {outcome.text(skip=1, plies=self._regain_plies)}.")]
            return [Reason("recapture", P_MATERIAL,
                           f"{self.say('wins', f'back the {victim_word}')}{note}.",
                           f"{self.ref} wins back the material by taking the {victim_word} on "
                           f"{chess.square_name(move.to_square)}{note}.")]
        if self.sacrifice is not None:
            return []
        if ex.net > 0:
            fork = self._capture_tactic_reason(ex.net)
            if fork is not None:
                return [fork]
            what = ex.describe() or f"wins {a_or_an(victim_word)}"
            why = self._why_capture_wins()
            if why.startswith(" — it was attacked") and victim_word not in what:
                # 14.Nxe4 "wins a pawn — it was attacked twice": "it" is the knight, not the pawn.
                why = why.replace(" — it was", f" — {piece_at(self.board, move.to_square)} was", 1)
            self.tag("wins-material")
            kept = outcome.material_by(LONG) >= min(1, ex.net) and outcome.material_by(LONG) >= ex.net - 2
            regain, after_regain = self._first_opponent_capture()
            why_long = "" if "though" in why else why  # avoid "even though ..., although ..."
            if not kept and regain and after_regain <= 1:
                short = sentence(f"{self.say('grabs', a_or_an(victim_word))}{why}")
                long = sentence(f"{self.ref} grabs {a_or_an(victim_word)}{why_long}, although {self.side(self.opp)} "
                                f"{self.verb(self.opp, 'wins', 'win')} material back with {regain}")
            elif kept or expected_score(self.ctx.played_score) >= 0.6:
                short = sentence(f"{self.say(*_split_verb(what))}{why}")
                long = sentence(f"{self.ref} {what}{why}")
            else:
                short = sentence(f"{self.say('grabs', a_or_an(victim_word))}{why}")
                long = sentence(f"{self.ref} grabs {a_or_an(victim_word)}{why_long}, although {self.side(self.opp)} "
                                f"{self.verb(self.opp, 'gets', 'get')} play for it ({outcome.text(skip=1, plies=5)})")
            return [Reason("wins-material", P_TACTIC, short, long)]
        if ex.net == 0:
            self.tag("trade")
            return [self._trade_reason(ex)]
        return []

    _regain_plies = 0

    def _win_after_regain(self) -> str:
        """A capture that wins material back and then more at once: "then 21...Qxd7 takes the
        queen".  The extra piece (a knight or more) must be taken on the mover's next move and
        mostly kept."""
        outcome = self.outcome
        base = value(self.captured)
        for ply, side, piece in outcome.captures:
            if ply != 2 or side != self.me or value(piece) < 3:
                continue
            if outcome.material_by(min(ply + 2, len(outcome.settled))) < base + value(piece) - 1:
                continue
            if outcome.material_by(LONG) < base + value(piece) - 3:
                continue  # most of it must stick (a minor piece for pawns deep in the line is noise)
            self._regain_plies = ply + 1
            ref = move_ref(outcome.board_at(ply), outcome.moves[ply])
            return f"then {ref} takes the {PIECE_NAMES[piece]}"
        return ""

    def _capture_tactic_reason(self, net: int) -> Optional[Reason]:
        """A capture that is also a fork (or trap) and wins far more than it takes:
        9...Nxc2+ forks king, queen and rook, so "wins a pawn" undersells it."""
        o = self.outcome
        motif = motif_phrase(self.board, self.move)
        if not motif.startswith(("forking", "trapping", "skewering")) or o.mate or self.mating:
            return None
        won = o.material_by(LONG + 2)
        if won < net + 2 or o.material_by(LONG) < net + 2:
            return None
        plies, what = o.describe_change(_early_haul(o, won))
        if not what or plies <= 1:
            return None
        kind = {"forking": "double-attack", "trapping": "trapped"}.get(motif.split(" ", 1)[0], "skewer")
        self.tag("wins-material", kind)
        line = o.text(plies=max(plies, 2))
        phrase = f"{_motif_to_clause(motif)} and {what}"
        return Reason("wins-material", P_TACTIC + 2,
                      sentence(f"{self.say(*_split_verb(phrase))}: {line}"),
                      sentence(f"{self.ref} {phrase}: {line}"))

    def _quiet_win_reasons(self) -> list[Reason]:
        """A quiet move that wins material by force within three plies."""
        outcome = self.outcome
        if outcome.mate or self.ctx.loss >= 0.05 or self.mating:
            return []
        if outcome.gain(quick=3) < 1:
            return []
        target = outcome.material_by(3)
        if _checking_capture_goes_on(outcome) and outcome.gain(quick=5) > target:
            # 3...Qh4+ 4.Ke2 Qxe4+ 5.Kf2 Qxf5+: the capture checks and the haul goes on.
            longer = self._quiet_win_for(outcome.gain(quick=5))
            if longer:
                return longer
        return self._quiet_win_for(target)

    def _quiet_win_for(self, target: int) -> list[Reason]:
        outcome = self.outcome
        plies, needs_settle = outcome.decisive(target)
        gained, lost = outcome.transaction(plies, needs_settle)
        what = outcome.describe(plies, needs_settle)
        motif = motif_phrase(self.board, self.move)
        if not what or (lost and not motif):
            return []  # keep claims to clean, simple wins (or named tactics)
        # The material has to stick: no handing it back later in the line.
        window = outcome.settled[plies - 1:LONG]
        if window and min(window) < max(1, target - 1):
            return []
        t = self.threat
        # The decisive capture is ours: the last of our moves (even plies)
        # up to the decisive point that captures something.
        capture = None
        line_plies = 0  # the shown line still runs through a skipped recapture
        for i in range(min(plies, len(outcome.moves)) - 1, 0, -1):
            if i % 2 == 0 and outcome.board_at(i).is_capture(outcome.moves[i]):
                prev_move = outcome.moves[i - 1]
                if (prev_move.to_square == outcome.moves[i].to_square and outcome.board_at(i - 1).is_capture(prev_move)
                        and any(j % 2 == 0 and outcome.board_at(j).is_capture(outcome.moves[j]) for j in range(2, i))):
                    line_plies = max(line_plies, i + 1)
                    continue  # 27.Nxf8 Rxe5 28.Rxe5: the recapture is not the threat, 27.Nxf8 is
                capture, plies = outcome.moves[i], i + 1
                break
        line_plies = max(line_plies, plies)
        if capture is not None and self._was_already_hanging(capture, plies):
            return []  # e.g. a recapture that was merely postponed
        reply = outcome.moves[1] if len(outcome.moves) > 1 else None
        if (t is not None and t.significant and capture is not None and t.move != capture and reply is not None
                and reply.from_square == t.move.to_square and capture.to_square == reply.to_square
                and self.threat_is_new(t)):
            # One threat, and the target runs but is caught anyway.
            self.tag("wins-material", "unstoppable-threat")
            target_name = piece_at(self.after, t.move.to_square)
            capture_ref = move_ref(outcome.board_at(plies - 1), capture)
            short = sentence(self.say("wins", f"{target_name} by force"))
            long = (f"{self.ref} threatens {t.threat()}, and {target_name} can't escape: after "
                    f"{self.ref_after(reply)}, {capture_ref} takes it anyway.")
            cut = self._cut_defender(t.move.to_square)
            if cut is not None:
                long += " " + sentence(f"{self.ref} shuts out {piece_at(self.board, cut)}, which was defending it")
            return [Reason("wins-material", P_TACTIC, short, long)]
        if t is not None and t.significant and capture is not None and t.move != capture:
            self.tag("double-threat", "wins-material")
            capture_ref = move_ref(outcome.board_at(plies - 1), capture)
            short = sentence(f"{self.say('creates', 'two threats at once')} — {t.short()} and {capture_ref}")
            long = (f"{self.ref} creates two threats at once: {t.noun()}, and {capture_ref}. "
                    f"{self.side(self.opp, True)} can't meet both: after {outcome.text(skip=1, plies=line_plies)}, "
                    f"{self.side(self.me)} {_conj(self.v, self.me, what)}.")
            return [Reason("double-threat", P_TACTIC, short, long)]
        self.tag("wins-material")
        self._quiet_win_capture = capture
        follow = outcome.text(skip=1, plies=line_plies)
        if (t is not None and t.significant and capture is not None and t.move == capture and follow
                and not motif and self.threat_is_new(t)):
            if not self._no_reply_stops(t.move):
                return []  # a threat the opponent can parry (37.Ra1): the threat reason says it
            # The material comes from a threat the opponent can't parry.
            self.tag("unstoppable-threat")
            short = f"{self.say(*_split_verb(what))} by force: {t.ref()} can't be stopped"
            long = (f"{self.ref} threatens {t.ref()}, and {self.side(self.opp)} {self.verb(self.opp, 'has', 'have')} "
                    f"no way to stop it: after {follow}, {self.side(self.me)} {_conj(self.v, self.me, what)}")
            return [Reason("wins-material", P_TACTIC, sentence(short), sentence(long))]
        # Down material before the move and level after the win: it wins the piece back (5...d5 after
        # 4...Nxe4 5.Nxe4), not "wins a knight for a pawn".
        before = balance(self.board, self.me)
        if before < 0 and before + target <= 1 and gained:
            what = f"wins back the {PIECE_NAMES[max(gained)]}"
        lead = f"{self.ref}{', ' + motif + ',' if motif else ''} {what}"
        return [Reason("wins-material", P_TACTIC, sentence(lead), sentence(lead + (f": {follow}" if follow else "")))]

    def _no_reply_stops(self, threat: chess.Move) -> bool:
        """Every reply leaves ``threat`` on and winning: 36...Ra3 "37...Rxa2 can't be stopped" was
        wrong, 37.Ra1 stops it."""
        for reply in self.after.legal_moves:
            board = self.after.copy(stack=False)
            board.push(reply)
            if threat not in board.legal_moves or see(board, threat) < 1:
                return False
        return True

    def _cut_defender(self, square: int) -> Optional[int]:
        """An enemy line piece that defended ``square`` until the moved piece
        stepped in between (interference)."""
        to = self.move.to_square
        for d in self.board.attackers(self.opp, square):
            if self.board.piece_type_at(d) not in (chess.BISHOP, chess.ROOK, chess.QUEEN):
                continue
            if to in chess.SquareSet(chess.between(d, square)) and d not in self.after.attackers(self.opp, square):
                return d
        return None

    def _was_already_hanging(self, capture: chess.Move, plies: int) -> bool:
        """Was the piece that ``capture`` (ply ``plies`` of the line) takes
        already available for profit before this move?"""
        board = self.outcome.board_at(plies - 1)
        if not board.is_capture(capture) or board.turn != self.me:
            return False
        square = capture.to_square
        victim = board.piece_at(square)
        if victim is None or self.board.piece_at(square) != victim:
            return False
        # The victim must not have moved in the meantime.
        if any(m.to_square == square or m.from_square == square for m in self.outcome.moves[:plies - 1]):
            return False
        return square in en_prise(self.board, self.opp)

    def _first_opponent_capture(self) -> tuple[str, int]:
        """The first capture the opponent makes in the expected line, and the
        mover's material balance (relative to before the move) right after it."""
        board = self.after.copy(stack=False)
        origin = balance(self.board, self.me)
        last_capture = None
        for move in self.outcome.moves[1:4]:
            if move not in board.legal_moves:
                break
            mover = board.turn
            ref = move_ref(board, move)
            capture = board.is_capture(move)
            board.push(move)
            # 10...Nxf3+ 11.gxf3 is a trade the mover started, not material won back.
            if mover == self.opp and capture and move.to_square != last_capture:
                return ref, balance(board, self.me) - origin
            last_capture = move.to_square if capture and mover == self.me else None
        return "", 0

    def _regains_material(self) -> bool:
        """Does this capture bring the material balance back to where it was
        a few plies ago (winning back what the opponent took)?"""
        now, then = balance(self.board, self.me), balance(self.after, self.me)
        return then > now and any(b == then and now < b for b in self.history.recent_balances)

    def _balance_note(self) -> str:
        reply = self.ctx.reply_line
        if reply is not None and reply.move is not None and self.after.is_capture(reply.move):
            return ""  # more captures are coming; don't comment on the count yet
        b = balance(self.after, self.me)
        if b == 0:
            if expected_score(self.ctx.played_score) < 1.0 - RUN_DECISIVE:
                return ""  # level material means little when the position is lost (a pawn is about to queen)
            return ", restoring material equality"
        if b > 0:
            return f", leaving {self.side(self.me)} ahead in material"
        return ""

    def _why_capture_wins(self) -> str:
        board, move = self.board, self.move
        prev = self.ctx.prev
        victim_sq = move.to_square
        if board.is_en_passant(move) or not is_defended(board, victim_sq):
            if prev is not None and prev.classification in NEGATIVE:
                pb = prev.board
                moved_there = prev.move.to_square == victim_sq
                was_defended = pb.piece_at(victim_sq) == board.piece_at(victim_sq) and is_defended(pb, victim_sq)
                if moved_there or was_defended or board.is_en_passant(move):
                    return f" — {self.v.poss(self.opp)} last move left it unprotected"
            return " — it was unprotected"
        if value(self.piece_type) < value(self.captured):
            return (f" — even though it is defended, the {self.piece_word} is worth less than the "
                    f"{PIECE_NAMES[self.captured]}")
        attackers = len(board.attackers(self.me, victim_sq))
        defenders = len(board.attackers(self.opp, victim_sq))
        if attackers > defenders:
            return f" — it was attacked {_times(attackers)} and defended only {_times(defenders)}"
        return ""

    def _trade_reason(self, ex: Exchange) -> Reason:
        sq = chess.square_name(self.move.to_square)
        if len(ex.moves) <= 2:
            mover, victim = self.piece_word, PIECE_NAMES[self.captured]
            what = f"trades {mover}s" if mover == victim else f"trades {a_or_an(mover)} for {a_or_an(victim)}"
        elif not ex.lost and not ex.gained:
            # 10...Nxe4 11.Nxe4 dxe4 12.Bxe4: everything comes back ("trades nothing for nothing").
            what = f"starts an even trade on {sq}"
        else:
            what = f"trades {piece_list(ex.lost)} for {piece_list(ex.gained)} on {sq}"
        extras = []
        removed = self._removed_defender_follow_up()
        if removed:
            extras.append(removed)
        if balance(self.board, self.me) >= 2 and self.captured != chess.PAWN:
            extras.append(f"trading pieces when ahead in material makes {self.v.poss(self.me)} extra material count for more")
        if chess.QUEEN in ex.gained and chess.QUEEN in ex.lost:
            extras.append("with the queens off the board, the game heads toward an endgame")
        if (self.captured == chess.BISHOP and len(self.board.pieces(chess.BISHOP, self.opp)) == 2
                and self.piece_type != chess.BISHOP):
            extras.append(f"it also takes away {self.v.poss(self.opp)} bishop pair")
        if self.piece_type == chess.BISHOP and self.captured == chess.KNIGHT and len(self.board.pieces(chess.BISHOP, self.me)) == 2:
            extras.append(f"{self.say('gives', 'up the bishop pair to do it', capital=False)}")
        structure = self._structure_after_recapture()
        if structure:
            extras.append(structure)
        short = sentence(self.say(*_split_verb(what)))
        long = f"{self.ref} {what}" + ("; " + "; ".join(extras) if extras else "")
        return Reason("trade", P_MATERIAL - 10, short, sentence(long))

    def _removed_defender_follow_up(self) -> str:
        """After the trade, the next capture in the engine line takes a unit
        that the traded-off piece used to defend."""
        o = self.outcome
        if len(o.moves) < 3:
            return ""
        board2, nxt = o.board_at(2), o.moves[2]
        target = nxt.to_square
        if not board2.is_capture(nxt) or target == self.move.to_square or board2.turn != self.me:
            return ""
        if self.move.to_square not in self.board.attackers(self.opp, target) or see(board2, nxt) < 1:
            return ""
        return (f"the point is that the {PIECE_NAMES[self.captured]} was defending "
                f"{piece_at(self.board, target)}, which {move_ref(board2, nxt)} now wins")

    def _structure_after_recapture(self) -> str:
        reply = self.ctx.reply_line
        if not reply or not reply.move:
            return ""
        r = reply.move
        if r.to_square != self.move.to_square or self.after.piece_type_at(r.from_square) != chess.PAWN:
            return ""
        board = self.after.copy(stack=False)
        before = pawn_structure(board, self.opp)
        board.push(r)
        after = pawn_structure(board, self.opp)
        if len(after.doubled) > len(before.doubled):
            return f"after the recapture {self.ref_after(r)}, {self.v.poss(self.opp)} pawns are doubled"
        if len(after.isolated) > len(before.isolated):
            return f"the recapture {self.ref_after(r)} leaves {self.side(self.opp)} with an isolated pawn"
        return ""

    # -- defense ------------------------------------------------------------------
    def _defense_reasons(self) -> list[Reason]:
        reasons = []
        if (self.board.is_check() and self.ctx.classification != "forced"
                and not (self.captured and self.move.to_square in self.board.checkers()
                         and {"recapture", "wins-material", "trade"} & set(self.tags))):
            self.tag("escapes-check")
            reasons.append(self._check_escape_reason())
        t = self.faced
        if t is None or not t.significant or self.board.is_check():
            return reasons
        if self.captured and self.move.to_square == t.move.from_square:
            return reasons  # capturing the attacker already says it all
        if self.captured and self.move.from_square == t.move.to_square:
            return reasons  # the attacked piece escapes by capturing something
        if self.threat_persists(t):
            return reasons
        how_short, how_long = self._how_parried(t)
        self.tag("defense")
        if "mate threat" in how_short:
            short = sentence(f"{self.say(*_split_verb(how_short))} ({t.noun()})")
        elif how_short == "neutralizes the threat" and t.follow_up:
            short = sentence(self.say("neutralizes", f"the threat of {t.plan_ref()}"))
        elif t.ref() in how_short:
            short = sentence(self.say(*_split_verb(how_short)))
        elif how_short.startswith("delays"):
            short = sentence(self.say("delays", f"{t.short()} with a check"))
        elif how_short == "counterattacks":
            short = sentence(self.say("ignores", f"the threat of {t.plan_ref()} and "
                                                  f"{self.verb(self.me, 'counterattacks', 'counterattack')}"))
        else:
            short = sentence(f"{self.say(*_split_verb(how_short))}, stopping {t.short()}")
        long = (f"{self.side(self.opp, True)} {self.verb(self.opp, 'was', 'were')} threatening {t.threat()}. "
                f"{self.ref} {how_long}.")
        reasons.append(Reason("defense", P_DEFENSE, short, long))
        return reasons

    def _ignored_threat_reasons(self) -> list[Reason]:
        """A good move that leaves the opponent's threat on: show (with the
        engine) why carrying it out doesn't work -- or no longer works."""
        t = self.faced
        if (t is None or not t.significant or t.mate_in is not None or self.board.is_check()
                or {"defense", "counterattack", "sacrifice", "taboo"} & set(self.tags) or not self.threat_persists(t)):
            return []
        reply = self.ctx.reply_line
        if reply is None or reply.move is None or reply.move == t.move:
            return []
        threatened = t.board.piece_type_at(t.move.to_square)
        if self.captured and threatened and value(self.captured) >= value(threatened):
            return []  # 11...Qxe3 takes the queen first: that is the point, not "ignores the attack on c6"
        line = self.parent.line_for(self.after, t.move)
        if line is None:
            return []
        score = line.pov(self.me)
        e_line, e_played = expected_score(score), expected_score(self.ctx.played_score)
        moves = list(line.pv)[:8]
        o = play_line(self.after, moves, self.opp, max_plies=len(moves))
        if score.is_mate() and score.mate() > 0:
            what = "walks into a mating attack: " + o.text(skip=1)
        elif e_line >= e_played + 0.03 and e_line >= 0.55:
            what = f"backfires: {o.text(skip=1, plies=6)} ({format_score(line.score)})"
        elif e_line >= e_played + 0.03:
            what = f"isn't worth it: {o.text(skip=1, plies=6)} ({format_score(line.score)})"
        else:
            return []  # taking is fine for the opponent; nothing to boast about
        self.tag("counterattack")
        target = piece_at(t.board, t.move.to_square) if t.board.piece_at(t.move.to_square) else ""
        lead = f"ignores the attack on {target}" if target else f"ignores the threat of {t.ref()}"
        # 21...e4 hits the queen on d3: that is the point, the ignored 22.Nxc7 comes second.
        queens = [q for q in self.after.pieces(chess.QUEEN, self.opp)
                  if q in self.after.attacks(self.move.to_square) and q not in self.board.attackers(self.me, q)]
        if queens and threatened != chess.QUEEN and self.piece_type != chess.QUEEN:
            second = self.verb(self.me, "ignores", "ignore") + lead[len("ignores"):]
            lead = f"attacks {piece_at(self.after, queens[0])} and {second}"
        verdict = "would backfire" if what.startswith(("walks", "backfires")) else "doesn't pay"
        guarded = self._newly_guarded_victim(t)
        if guarded:
            # 26.Ke3 guards the bishop on d4 that 26...Ne6 aimed at: that is no "ignoring" the threat.
            now = "would backfire" if verdict == "would backfire" else "no longer pays"
            return [Reason("ignores-threat-ok", P_DEFENSE,
                           sentence(f"{self.say('defends', guarded)}, so {t.ref()} {now}"),
                           sentence(f"{self.side(self.opp, True)} {self.verb(self.opp, 'was', 'were')} threatening "
                                    f"{t.threat()}, and {self.ref} defends {guarded}: {t.ref()} now {what}"))]
        return [Reason("ignores-threat-ok", P_DEFENSE,
                       sentence(f"{self.say(*_split_verb(lead))} — carrying it out {verdict}"),
                       sentence(f"{self.side(self.opp, True)} {self.verb(self.opp, 'was', 'were')} threatening "
                                f"{t.threat()}, and {self.ref} lets it be: {t.ref()} now {what}"))]

    def _newly_guarded_victim(self, t: ThreatInfo) -> str:
        """The piece the threat line goes on to win ("the bishop on d4"), when
        the moved piece now guards it and did not before; else ""."""
        b = t.board.copy(stack=False)
        for m in t.outcome.moves[:4]:
            if m not in b.legal_moves:
                return ""
            if b.turn == t.by and b.is_capture(m) and b.color_at(m.to_square) == self.me:
                sq = m.to_square
                if (sq != self.move.to_square and self.after.color_at(sq) == self.me
                        and self.after.piece_type_at(sq) != chess.PAWN
                        and self.move.to_square in self.after.attackers(self.me, sq)
                        and self.move.from_square not in self.board.attackers(self.me, sq)):
                    return piece_at(self.after, sq)
                return ""
            b.push(m)
        return ""

    def _pinner_clearly_taken(self, pinner: int) -> bool:
        """The opponent's clearly best reply captures the pinning piece, so
        the pin is gone before it matters (5.Qxd8+ "pinning" Bc8 to Ra8 when
        Black just takes the queen back). A pin stays if any reasonable reply
        leaves the pinner on the board."""
        after = self.after
        replies = list(after.legal_moves)
        if not replies:
            return False
        takes = [m for m in replies if m.to_square == pinner]
        if not takes:
            return False
        if len(takes) == len(replies):
            return True
        lines = [line for line in self.ctx.lines_after if line.move is not None]
        if not lines or lines[0].move.to_square != pinner:
            return False
        best = expected_score(lines[0].pov(self.opp))
        others = [line for line in lines if line.move.to_square != pinner]
        if not others:
            # Every line the engine looked at takes the pinner.
            return len(lines) >= min(3, len(replies))
        return best - expected_score(others[0].pov(self.opp)) >= PIN_CLEAR_GAP

    def _check_escape_reason(self) -> Reason:
        board, move = self.board, self.move
        checkers = list(board.checkers())
        checker_name = PIECE_NAMES[board.piece_type_at(checkers[0])] if checkers else "piece"
        if checkers and move.to_square in checkers:
            how = f"captures the checking {checker_name}"
        elif self.piece_type == chess.KING:
            how = f"steps the king to {chess.square_name(move.to_square)}"
        else:
            how = f"blocks the check with the {self.piece_word}"
        pinned = any(r.front == move.to_square and r.kind == "pin" for r in line_relations(self.after, self.opp))
        note = f"; the {self.piece_word} is now pinned, though" if pinned and self.piece_type != chess.KING else ""
        prio = P_DEFENSE - 15 if not self.captured else P_MINOR
        lost = self._lost_anyway_note()
        if lost:
            had_to = "the king had to step out of check" if self.piece_type == chess.KING else "the check had to be answered"
            return Reason("escapes-check", prio, sentence(f"{self.say(*_split_verb(how))}{note} — {lost[0]} falls either way"),
                          sentence(f"{self.ref} answers the {checker_name} check: it {how}{note}. "
                                   f"There was no saving {lost[0]}: {had_to}{lost[1]}"))
        return Reason("escapes-check", prio, sentence(f"{self.say(*_split_verb(how))}{note}"),
                      sentence(f"{self.ref} answers the {checker_name} check: it {how}{note}"))

    def _lost_anyway_note(self) -> Optional[tuple[str, str]]:
        """("the rook on h1", ", and 20.Kd2 Qxh1 loses it too") for material
        the move leaves to be taken that was lost whatever the mover did."""
        if self.lost_anyway is None:
            return None
        square, alt = self.lost_anyway
        tail = f", and {format_line(self.board, alt)} loses it too" if alt else ""
        return piece_at(self.after, square), tail

    def _how_parried(self, t: ThreatInfo) -> tuple[str, str]:
        """(short, long) verb phrases describing how ``t`` is stopped."""
        board, move, after = self.board, self.move, self.after
        threat_move = t.move
        target = threat_move.to_square
        target_piece = t.board.piece_at(target)
        if after.is_check() and threat_move not in after.legal_moves:
            reply = self.ctx.reply_line
            hits = threat_move.from_square in after.attacks(move.to_square)
            if hits and after.attackers(self.opp, threat_move.from_square):
                # 29.Qc3+ "also hits" the rook on e1, which the queen on f2 guards: taking it would cost
                # the queen, so the check hits nothing.
                hits = value(after.piece_type_at(threat_move.from_square) or chess.PAWN) > value(self.piece_type)
            if hits and after.piece_type_at(threat_move.from_square) not in (None, chess.KING):
                # 16.Nf6+ also forks the rook on g8 that threatened 16...Rxg3: not a mere delay.
                return ("answers with a check", f"answers with a check that also hits "
                        f"{piece_at(after, threat_move.from_square)}")
            if reply is not None and reply.move is not None and reply.move in after.legal_moves:
                later = after.copy(stack=False)
                later.push(reply.move)
                if not later.is_check():
                    later.push(chess.Move.null())  # it is our move; let the threat come round again
                if _threat_still_works(later, t):  # the check only postpones it
                    return ("delays the threat with a check",
                            f"gives check, which only delays {t.ref()}: the threat is still there once "
                            f"{self.side(self.opp)} {self.verb(self.opp, 'has', 'have')} answered")
            return ("answers with a check", f"answers with a check, so {self.side(self.opp)} "
                    f"{self.verb(self.opp, 'has', 'have')} no time for {t.ref()}")
        escaping = (target_piece is not None and target_piece.color == self.me and move.from_square == target
                    and target_piece.piece_type != chess.KING)
        own = self.threat
        if (own is not None and own.significant and t.mate_in is None and not escaping
                and (own.mate_in is not None or own.gain > t.gain)):
            self.tag("counterattack")
            return ("counterattacks", f"ignores the threat and creates a bigger one: {own.describe()}")
        if t.mate_in is not None:
            if t.board.is_capture(threat_move) and target in after.attacks(move.to_square):
                sq = chess.square_name(target)
                return f"defends {sq}", f"defends {sq}, so the mating attack no longer works"
            mating_sq = t.outcome.moves[-1].to_square if t.outcome.mate and t.outcome.moves else target
            if self.piece_type != chess.KING and mating_sq in after.attacks(move.to_square):
                sq = chess.square_name(mating_sq)
                return f"covers {sq}", f"covers {sq}, the key square of the mating pattern"
            if self.piece_type == chess.KING:
                return "moves the king out of danger", "moves the king out of the mating net"
            return "stops the mate threat", "stops the mate threat"
        if target_piece is not None and target_piece.color == self.me:
            name = PIECE_NAMES[target_piece.piece_type]
            sq = chess.square_name(target)
            if move.from_square == target:
                if target_piece.piece_type == chess.KING:
                    return "moves the king to safety", "moves the king to safety"
                return f"moves the {name} to safety", f"moves the attacked {name} to {chess.square_name(move.to_square)}"
            if move.to_square == threat_move.from_square:
                attacker = PIECE_NAMES[board.piece_type_at(threat_move.from_square)]
                return f"captures the attacking {attacker}", f"eliminates the attacker by capturing the {attacker}"
            if move.to_square in chess.SquareSet(chess.between(threat_move.from_square, target)):
                return f"blocks the attack on the {name}", f"blocks the attack on the {name} on {sq}"
            if target in after.attacks(move.to_square):
                return f"defends the {name} on {sq}", f"defends the {name} on {sq}"
            for defender in after.attackers(self.me, target):
                if after.piece_type_at(defender) in (chess.BISHOP, chess.ROOK, chess.QUEEN) and \
                        move.from_square in chess.SquareSet(chess.between(defender, target)):
                    dname = PIECE_NAMES[after.piece_type_at(defender)]
                    return (f"lets the {dname} defend the {name}",
                            f"clears the line so that the {dname} on {chess.square_name(defender)} now protects the {name} on {sq}")
            if threat_move not in after.legal_moves:
                return f"rules out {t.ref()}", f"makes {t.ref()} impossible"
            return f"takes the sting out of {t.ref()}", f"makes {t.ref()} unplayable"
        if move.to_square == threat_move.from_square:
            attacker = PIECE_NAMES[board.piece_type_at(threat_move.from_square)]
            return f"captures the {attacker}", f"captures the {attacker} before it can strike"
        if threat_move.to_square in after.attacks(move.to_square):
            sq = chess.square_name(threat_move.to_square)
            return f"takes control of {sq}", f"takes control of {sq}"
        return "neutralizes the threat", "neutralizes the threat"

    # -- threats ------------------------------------------------------------------
    def _threat_reasons(self) -> list[Reason]:
        t = self.threat
        if (t is None or not t.significant or self.after.is_check()
                or {"double-threat", "unstoppable-threat"} & set(self.tags)):
            return []
        if "counterattack" in self.tags or (self._quiet_win_capture is not None and t.move == self._quiet_win_capture):
            return []
        reply = self.ctx.reply_line
        if self.captured and reply and reply.move and reply.move.to_square == self.move.to_square:
            return []  # a capture awaiting recapture "threatens" to keep the material
        if not self.threat_is_new(t):
            return []
        if self.ctx.classification in NEGATIVE and t.move == self.ctx.best_move:
            return []  # 4...d5? "threatens 5...Bb4", the very move it missed
        self.tag("threat")
        if t.mate_in is not None:
            self.tag("mate-threat")
        prio = P_THREAT + (12 if t.mate_in is not None else 0)
        short = sentence(f"{self.say('threatens')} {t.threat()}")
        long = f"{self.ref} threatens {t.threat()}."
        cut = self._cut_defender(t.move.to_square) if t.mate_in is None and self.after.piece_at(t.move.to_square) else None
        if cut is not None:
            long += (f" The point is that it shuts out {piece_at(self.board, cut)}, which was defending "
                     f"{piece_at(self.after, t.move.to_square)}.")
        if reply and reply.move and reply.move != t.move and "sacrifice" not in self.tags:
            long += f" {self.v.poss(self.opp, True)} best answer is {self.ref_after(reply.move)}."
        return [Reason("threat", prio, short, long)]

    def _tactic_reasons(self) -> list[Reason]:
        """Forks, pins, skewers and discovered attacks worth pointing out even
        when they don't (yet) win material."""
        reasons = []
        tac = self.tactics
        after = self.after
        if tac.trapped and "wins-material" not in self.tags and _piece_safe(after, self.move.to_square):
            victim = piece_at(after, tac.trapped[0])
            self.tag("trapped")
            reasons.append(Reason("trapped", P_THREAT, sentence(self.say("traps", victim)),
                                  sentence(f"{self.ref} traps {victim}: it is attacked and has no safe square"),
                                  [circle(tac.trapped[0])]))
        if (tac.fork and "wins-material" not in self.tags and "trapped" not in self.tags
                and _piece_safe(after, self.move.to_square)):
            names = [_target_name(after, t) for t in tac.fork.targets[:3]]
            self.tag("double-attack")
            long = f"{self.ref} attacks {join_list(names)} at once"
            reply = self.ctx.reply_line
            if reply and reply.move and "threat" not in self.tags:  # the threat text names the answer already
                long += f"; {self.side(self.opp)} {self.verb(self.opp, 'has', 'have')} to find {self.ref_after(reply.move)}"
            reasons.append(Reason("double-attack", P_THREAT - 2,
                                  sentence(f"{self.say('attacks')} {join_list(names)} at the same time"), sentence(long),
                                  [circle(t) for t in tac.fork.targets[:3]]))
        for pin in tac.pins:
            if after.piece_type_at(pin.front) == chess.PAWN or self._pinner_clearly_taken(pin.attacker):
                continue
            self.tag("pin")
            front, back = piece_at(after, pin.front), _target_name(after, pin.back)
            consequence = "it is not allowed to move" if pin.absolute else f"it can't move without exposing {back}"
            long = f"{self.ref} pins {front} to {back}: {consequence}."
            if len(after.attackers(self.me, pin.front)) > len(after.attackers(self.opp, pin.front)):
                long += " The pinned piece is also attacked more times than it is defended."
            reasons.append(Reason("pin", P_THREAT - 6, sentence(f"{self.say('pins')} {front} to {back}"), long,
                                  [arrow(pin.attacker, pin.back), circle(pin.front)]))
            break
        if tac.attacks_pinned and not tac.pins:
            target = tac.attacks_pinned[0]
            self.tag("attacks-pinned")
            attackers = len(after.attackers(self.me, target))
            defenders = len(after.attackers(self.opp, target))
            extra = (f" It is now attacked {_times(attackers)} and defended only {_times(defenders)}."
                     if attackers > defenders else "")
            reasons.append(Reason(
                "attacks-pinned", P_THREAT - 4,
                sentence(f"{self.say('piles', 'up on')} the pinned {PIECE_NAMES[after.piece_type_at(target)]}"),
                f"{self.ref} adds another attacker against {piece_at(after, target)}, which is pinned and can't step away.{extra}",
                [circle(target)]))
        for sk in tac.skewers[:1]:
            self.tag("skewer")
            front, back = _target_name(after, sk.front), _target_name(after, sk.back)
            reasons.append(Reason("skewer", P_THREAT - 3, sentence(f"{self.say('skewers')} {front} and {back}"),
                                  f"{self.ref} is a skewer: {front} must move, exposing {back} behind it.",
                                  [arrow(sk.attacker, sk.back), circle(sk.front)]))
        king_disc = [s for s, t in tac.discovered if after.piece_type_at(t) == chess.KING]
        if king_disc:
            self.tag("discovered-check")
            reasons.append(Reason(
                "discovered-check", P_THREAT - 1,
                f"A discovered check: the {self.piece_word} steps aside and {piece_at(after, king_disc[0])} gives check.",
                f"{self.ref} is a discovered check — moving the {self.piece_word} unmasks {piece_at(after, king_disc[0])}."))
        elif tac.discovered and self.ctx.loss < 0.05 and not self.board.is_check():
            slider, target = tac.discovered[0]
            self.tag("discovered-attack")
            reasons.append(Reason(
                "discovered-attack", P_THREAT - 4,
                sentence(f"{self.say('uncovers')} an attack on {_target_name(after, target)} by {piece_at(after, slider)}"),
                f"{self.ref} is a discovered attack: moving the {self.piece_word} opens the line for "
                f"{piece_at(after, slider)} to hit {_target_name(after, target)}."))
        if after.is_check() and not king_disc and not tac.fork and not is_development(self.board, self.move):
            reasons.append(self._check_reason())
        return reasons

    def _check_reason(self) -> Reason:
        self.tag("check")
        replies = list(self.after.legal_moves)
        king_moves = [m for m in replies if self.after.piece_type_at(m.from_square) == chess.KING]
        can_castle = has_castling_rights(self.after, self.opp, "kingside") or has_castling_rights(self.after, self.opp, "queenside")
        if len(replies) == 1:
            detail = f"{self.side(self.opp)} {self.verb(self.opp, 'has', 'have')} only one legal reply"
        elif can_castle and len(king_moves) == len(replies):
            detail = f"the king must move, so {self.side(self.opp)} can no longer castle"
        else:
            detail = ""
        short = sentence(f"{self.say('gives', 'check')}{', and ' + detail if detail else ''}")
        long = sentence(f"{self.ref} gives check{', and ' + detail if detail else ''}")
        return Reason("check", P_MINOR + 5, short, long)

    # -- special labels -----------------------------------------------------------
    def _only_move_reasons(self) -> list[Reason]:
        if self.ctx.classification != "great":
            return []
        others = [line for line in self.ctx.lines_before if line.move != self.move]
        if not others:
            return []
        alt = others[0]
        alt_outcome = play_line(self.board, list(alt.pv), self.me)
        held = self._what_it_holds()
        alt_ref = move_ref(self.board, alt.move)
        # 13.Rd1! "traps the queen on d8 and takes the open d-file": the file is not the point.
        # The same line as the long text (move + reply): 3...Qh4+ 4.g3 Qxe4+ 5.Qe2 Qxh1 "wins a rook and a
        # pawn", not "wins a pawn" from a shorter multipv line.
        ideas = [c for c in _purpose_clauses(self.board, self.move, self.v, line=self.ctx.best_line,
                                             outcome=self.outcome, history=self.history)
                 if not c.startswith(("forces mate", "captures") + _STATIC_BETTER)]
        short = f"The only move that {held}" + (f": it {join_list(ideas[:2])}." if ideas else ".")
        long = f"{self.ref} is the only move that {held}: the next-best try, {alt_ref}, {self._alt_consequence(alt, alt_outcome)}."
        return [Reason("only-move", P_TACTIC + 1, short, long)]

    def _what_it_holds(self) -> str:
        score = self.ctx.played_score
        e = expected_score(score)
        if score.is_mate() and score.mate() > 0:
            return "keeps the forced mate"
        if e >= 0.75:
            return "keeps a winning position"
        if e >= 0.6:
            return "keeps the advantage"
        if e >= 0.42:
            return "holds the balance"
        return "keeps the game alive"

    def _alt_consequence(self, alt: EngineLine, outcome: LineOutcome) -> str:
        score = alt.pov(self.me)
        if score.is_mate() and score.mate() < 0:
            return f"would allow mate ({outcome.text(skip=1)})" if outcome.mate else "would allow a forced mate"
        if outcome.gain() < 0:
            plies, text = outcome.describe_change(outcome.material_by(QUICK))
            if text:
                return f"would {_base(text)} after {outcome.text(skip=1, plies=plies)} ({format_score(alt.score)})"
        e_alt = expected_score(score)
        if e_alt < 0.25 and expected_score(self.ctx.played_score) >= 0.5:
            return f"would even lose ({format_score(alt.score)})"
        if e_alt < 0.42 <= expected_score(self.ctx.played_score):
            return f"would leave {self.side(self.me)} worse ({format_score(alt.score)})"
        return f"would only be worth {format_score(alt.score)}"

    def _punish_reasons(self) -> list[Reason]:
        prev = self.ctx.prev
        if prev is None or prev.classification not in ("mistake", "blunder", "miss") or not self.ctx.is_best:
            return []
        self.tag("punishes-mistake")
        reasons = [Reason("punishes", P_SPECIAL - 15, sentence(f"{self.say('punishes')} {self.v.poss(self.opp)} mistake"),
                          f"This is the way to exploit {move_ref(prev.board, prev.move)}.")]
        # A punishing move that wins material a few moves later: lead with the haul,
        # not with what it parries or delays (10...Qh4+ "delays 11.fxe4").
        o = self.outcome
        won = o.material_by(LONG + 2)
        if (won >= 2 and o.material_by(LONG) >= 2 and not self.mating and not self.captured
                and not o.mate):
            plies, what = o.describe_change(_early_haul(o, won))
            if what and plies > 1:
                self.tag("punish-wins")
                line = o.text(plies=max(plies, 2))
                reasons.append(Reason("punish-wins", P_TACTIC - 2,
                                      sentence(f"{self.say(*_split_verb(what))}: {line}"),
                                      sentence(f"{self.ref} {_split_verb(what)[0]} {_split_verb(what)[1]}: {line}")))
        return reasons

    # -- positional ---------------------------------------------------------------
    def _positional_reasons(self) -> list[Reason]:
        board, move, after, me = self.board, self.move, self.after, self.me
        reasons: list[Reason] = []
        pt = self.piece_type
        if board.is_castling(move):
            reasons.append(self._castling_reason())
        elif is_development(board, move) and (self.phase == "opening"
                                              or (self.phase != "endgame" and board.fullmove_number <= 25)):
            reasons.append(self._development_reason())
        if pt == chess.PAWN:
            reasons += self._pawn_reasons()
        if pt == chess.ROOK and not board.is_castling(move) and not self.captured:
            reasons += self._rook_reasons()
        # 19.Ne5+ Nxe5 / 16...Nc4 17.Bxc4: a square the piece is taken on at once is no outpost.
        taken_at_once = len(self.outcome.moves) > 1 and self.outcome.moves[1].to_square == move.to_square
        if (pt in (chess.KNIGHT, chess.BISHOP) and self.phase != "opening" and is_outpost(after, move.to_square, me)
                and not taken_at_once and _has_pieces(after, self.opp)):
            self.tag("outpost")
            sq = chess.square_name(move.to_square)
            reasons.append(Reason(
                "outpost", P_PLAN, sentence(f"{self.say('plants')} the {self.piece_word} on a strong outpost on {sq}"),
                f"On {sq} the {self.piece_word} is protected by a pawn and can never be chased away by "
                f"{self.v.poss(self.opp)} pawns — an ideal outpost.", [square(move.to_square)]))
        if pt == chess.BISHOP and self._is_fianchetto():
            self.tag("fianchetto")
            shields = self._fianchetto_shields_king()
            reasons.append(Reason("fianchetto", P_PLAN, sentence(f"{self.say('fianchettoes')} the bishop"),
                                  "From the fianchetto the bishop sweeps the long diagonal through the center"
                                  + (" and shields the king." if shields else ".")))
        if pt == chess.QUEEN:
            reasons += self._queen_reasons()
        if pt == chess.KING and not board.is_castling(move):
            reasons += self._king_reasons()
        if not board.is_castling(move) and pt != chess.KING:
            if not rooks_connected(board, me) and rooks_connected(after, me) and self.phase != "endgame":
                self.tag("connects-rooks")
                reasons.append(Reason("connects-rooks", P_MINOR, sentence(self.say("connects", "the rooks")),
                                      "With the back rank cleared, the rooks now protect each other and can come to the central files."))
            if (has_castling_rights(after, me, "kingside") and castling_path_clear(after, me, "kingside")
                    and not castling_path_clear(board, me, "kingside")):
                self.tag("prepares-castling")
                reasons.append(Reason("prepares-castling", P_MINOR, sentence(self.say("clears", "the way to castle")),
                                      f"It also clears the way for {self.side(me)} to castle kingside."))
        reasons += self._prophylaxis_reasons()
        reasons += self._tempo_reasons()
        reasons += self._defends_piece_reasons()
        reasons += self._unpin_reasons()
        reasons += self._supports_pinned_reasons()
        reasons += self._reinforces_reasons()
        reasons += self._trade_offer_reasons()
        reasons += self._target_reasons()
        reasons += self._pressure_reasons()
        reasons += self._unblocks_reasons()
        reasons += self._blockade_reasons()
        reasons += self._centralize_reasons()
        reasons += self._plan_reasons(reasons)
        reasons += self._principle_warnings()
        return reasons

    def _target_reasons(self) -> list[Reason]:
        """A move that adds an attacker on the pawn the mover's play has been
        aiming at for a while, or a defender of the pawn the opponent's play
        has (strategy.live_target).  Said once per run: not when one of the
        side's last three moves already did the same."""
        if self.piece_type == chess.KING or self.captured or self.phase == "opening":
            return []  # in the opening, pressure on the centre pawns is just the opening
        for side, verb in ((self.me, "attack"), (self.opp, "defend")):
            aim = live_target(self.ctx, side)
            if aim is None or self.after.piece_type_at(aim.square) != chess.PAWN:
                continue
            if not _adds_unit(self.board, self.move, aim.square):
                continue
            if _did_lately(self.ctx, aim.square):
                continue
            pawn = piece_at(self.after, aim.square)
            since = "since the opening" if aim.since_move <= OPENING_MOVES else f"since move {aim.since_move}"
            self.tag("target")
            self._aim_square = aim.square
            if verb == "attack":
                return [Reason(
                    "target", P_PLAN - 5, sentence(self.say("adds", f"to the pressure on {pawn}")),
                    sentence(f"{self.ref} adds another attacker on {pawn}, which {self.v.poss(side)} play has "
                             f"been aiming at {since}"),
                    [circle(aim.square)])]
            return [Reason(
                "target", P_PLAN - 5, sentence(self.say("defends", pawn)),
                sentence(f"{self.ref} adds a defender to {pawn}, which {self.v.poss(side)} play has "
                         f"been aiming at {since}"),
                [circle(aim.square)])]
        return []

    # -- pawn breaks (strategy stage 3) ---------------------------------------------------
    def _break_name(self, side: chess.Color, square: int) -> str:
        return f"{'...' if side == chess.BLACK else ''}{chess.square_name(square)}"

    def _break_shapes(self, board: chess.Board, side: chess.Color, square: int) -> list:
        origin = break_origin(board, side, square)
        shapes = [arrow(origin, square)] if origin is not None else []
        return shapes + [circle(t) for t in break_targets(board, side, square)]

    def _break_challenge(self, board: chess.Board, side: chess.Color, square: int) -> str:
        return join_list([piece_at(board, t) for t in break_targets(board, side, square)])

    def _decided(self) -> bool:
        """Mate on the board, or one side far ahead: pawn breaks aren't the story then."""
        best = self.ctx.best_score
        return (self.mating or self.being_mated or best.is_mate()
                or abs(best.score()) >= BREAK_DECIDED)

    def _key_break_reasons(self) -> list[Reason]:
        """A pawn break the probe proves is worth something: holding it back
        for three moves costs the mover at least BREAK_MIN pawns at both depths."""
        ctx, board, move = self.ctx, self.board, self.move
        if (ctx.in_book or self.piece_type != chess.PAWN or self.captured or board.is_capture(move)
                or self._decided() or move.to_square not in pawn_breaks(board, self.me)
                or self.outcome.gain(quick=QUICK) >= 1):  # it wins material: the tactic is the story
            return []
        values = self.parent.break_values([(board, self.me, move.to_square)])
        if not values or not values[0].worth():
            return []
        value = values[0]
        name = self._break_name(self.me, move.to_square)
        self.tag("key-break")
        return [Reason(
            "key-break", P_PLAN + 2, sentence(self.say("plays", f"the key {name} break")),
            sentence(f"{self.ref} is {self.v.poss(self.me)} key pawn break here: it challenges "
                     f"{self._break_challenge(board, self.me, move.to_square)}, and holding it back would cost "
                     f"{self.side(self.me)} {_pawns_worth(value.costs)}"),
            self._break_shapes(board, self.me, move.to_square))]

    def _break_note(self, told: str = "") -> Optional[Reason]:
        """For an inaccuracy or a mistake, at most one of: the opponent's pawn
        break the move lets in (worth BREAK_MIN at both depths, and BREAK_GAP
        more than after the better move), or the mover's own break the better
        move was (when the engine's reply line doesn't play it later anyway).
        ``told`` is the text so far, so "would have ruled it out" isn't said twice."""
        ctx = self.ctx
        if (ctx.classification not in ("inaccuracy", "mistake") or ctx.in_book or ctx.best_move is None
                or ctx.best_move == self.move or self._decided()):
            return None
        reply = list(ctx.reply_line.pv) if ctx.reply_line else []
        allowed = line_breaks(self.after, reply, self.opp)[:1]
        if allowed:
            sq = allowed[0]
            alt = self.board.copy(stack=False)
            alt.push(ctx.best_move)
            values = self.parent.break_values([(self.after, self.opp, sq), (alt, self.opp, sq)])
            if values and values[0].worth() and values[0].beats(values[1]):
                played, better = values
                best_ref = move_ref(self.board, ctx.best_move)
                if not better.possible:
                    tail = "" if f"{best_ref}, which rules out" in told else f"; {best_ref} would have ruled it out"
                elif played.beats(better, BREAK_FAR_GAP):
                    tail = f"; after {best_ref} it would be worth " + ("far less" if max(better.costs) < 0.25 else "less")
                else:
                    tail = ""  # worth less after the better move, but not by enough at every depth to say so
                self.tag("allows-break")
                return Reason(
                    "allows-break", P_PLAN, "",
                    sentence(f"After {self.ref}, {self.v.poss(self.opp)} {self._break_name(self.opp, sq)} break "
                             f"challenges {self._break_challenge(self.after, self.opp, sq)} and is worth "
                             f"{_pawns_worth(played.costs)} to {self.side(self.opp)}{tail}"),
                    self._break_shapes(self.after, self.opp, sq))
        best = ctx.best_move
        if (self.board.piece_type_at(best.from_square) == chess.PAWN and not self.board.is_capture(best)
                and not (self.best_outcome is not None and self.best_outcome.gain(quick=QUICK) >= 1)
                and best.to_square in pawn_breaks(self.board, self.me)
                and best.to_square not in pawn_pushes(self.after, reply, self.me)):
            values = self.parent.break_values([(self.board, self.me, best.to_square)])
            if values and values[0].worth():
                self.tag("missed-break")
                return Reason(
                    "missed-break", P_PLAN, "",
                    sentence(f"{move_ref(self.board, best)} was the key pawn break: it challenges "
                             f"{self._break_challenge(self.board, self.me, best.to_square)}, and holding it back "
                             f"costs {self.side(self.me)} {_pawns_worth(values[0].costs)}"),
                    self._break_shapes(self.board, self.me, best.to_square))
        return None

    def _unblocks_reasons(self) -> list[Reason]:
        """A piece move that opens a line for a friendly bishop, rook or queen."""
        if self.piece_type in (chess.PAWN, chess.KING) or self.board.is_castling(self.move):
            return []
        board, after = self.board, self.after
        best_gain, best_sq = 0, None
        for sq in chess.SquareSet(board.occupied_co[self.me] & (board.bishops | board.rooks | board.queens)):
            if sq == self.move.from_square:
                continue
            gain = mobility(after, sq) - mobility(board, sq)
            if gain > best_gain and self.move.from_square in after.attacks(sq):
                best_gain, best_sq = gain, sq
        if best_sq is None or best_gain < 3:
            return []
        if best_sq in {slider for slider, _ in self.tactics.discovered}:
            return []  # the discovered attack already says the line opened
        self.tag("unblocks")
        slider = piece_at(after, best_sq)
        return [Reason("unblocks", P_MINOR + 1, sentence(self.say("unblocks", slider)),
                       sentence(f"It also unblocks {slider}"))]

    def _centralize_reasons(self) -> list[Reason]:
        if self.piece_type not in (chess.KNIGHT, chess.BISHOP) or self.captured or is_development(self.board, self.move):
            return []
        to, frm = self.move.to_square, self.move.from_square
        if centralization(to) > 1 or centralization(to) >= centralization(frm):
            return []
        if not _piece_safe(self.after, to):
            return []
        sq = chess.square_name(to)
        before_m, after_m = mobility(self.board, frm), mobility(self.after, to)
        if after_m <= before_m:
            return []
        self.tag("centralizes")
        long = (f"On {sq} the {self.piece_word} controls {after_m} squares instead of {before_m} "
                f"on {chess.square_name(frm)}")
        return [Reason("centralizes", P_MINOR + 1, sentence(self.say("centralizes", f"the {self.piece_word} on {sq}")),
                       sentence(long))]

    def _blockade_reasons(self) -> list[Reason]:
        """Occupying the square in front of an enemy pawn."""
        if self.captured or self.piece_type == chess.KING:
            return []
        step = -8 if self.me == chess.WHITE else 8   # the enemy pawn advances toward us
        front = self.move.to_square - step
        if not 0 <= front < 64:
            return []
        if self.after.piece_type_at(front) != chess.PAWN or self.after.color_at(front) != self.opp:
            return []
        structure = pawn_structure(self.after, self.opp)
        passed = front in structure.passed
        if not passed:
            return []
        self.tag("blockade")
        name = short_piece(self.after, front)
        if passed:
            return [Reason("blockade", P_PLAN, sentence(self.say("blockades", f"the passed {name}")),
                           sentence(f"{self.ref} blockades the passed {name}: a piece directly in front of a passed pawn is the best way to stop it"),
                           [circle(front)])]
        return [Reason("blockade", P_MINOR, sentence(self.say("stops", f"the {name} in its tracks")),
                       sentence(f"{self.ref} stops the {name} from advancing any further"), [circle(front)])]

    def _reinforces_reasons(self) -> list[Reason]:
        """The moved piece adds a defender to an attacked friendly unit."""
        if self.board.is_check() or self.captured or {"defense", "defends-piece", "supports-pinned"} & set(self.tags):
            return []
        after, board = self.after, self.board
        candidates = []
        for sq in after.attacks(self.move.to_square):
            if after.color_at(sq) != self.me or after.piece_type_at(sq) == chess.KING:
                continue
            if sq in board.attacks(self.move.from_square) and self.move.from_square != sq:
                continue  # it was already defending it
            attackers = after.attackers(self.opp, sq)
            if not attackers:
                continue
            # Only a unit that needed the help: no more defenders than
            # attackers, and attacked by something it would be worth taking for.
            defenders_before = len(board.attackers(self.me, sq))
            cheapest = min(value(after.piece_type_at(a)) for a in attackers)
            if defenders_before <= len(attackers) and cheapest <= value(after.piece_type_at(sq)):
                candidates.append(sq)
        if not candidates:
            return []
        target = max(candidates, key=lambda s: (len(after.attackers(self.opp, s)), value(after.piece_type_at(s))))
        self.tag("reinforces")
        name = piece_at(after, target)
        return [Reason("reinforces", P_MINOR + 2, sentence(self.say("reinforces", name)),
                       sentence(f"{self.ref} adds a defender to {name}, which {self.side(self.opp)} "
                                f"{self.verb(self.opp, 'is', 'are')} attacking"))]

    def _trade_offer_reasons(self) -> list[Reason]:
        """A bishop or rook confronting its enemy counterpart."""
        if self.piece_type not in (chess.BISHOP, chess.ROOK) or self.captured or self.board.is_castling(self.move):
            return []
        after, to = self.after, self.move.to_square
        rivals = [s for s in after.attacks(to) if after.color_at(s) == self.opp
                  and after.piece_type_at(s) == self.piece_type and to in after.attacks(s)]
        if not rivals:
            return []
        self.tag("trade-offer")
        self._trade_rival = rivals[0]
        rival = piece_at(after, rivals[0])
        why = ""
        if balance(self.board, self.me) >= 2:
            why = " — trades favor the side with more material"
        return [Reason("trade-offer", P_MINOR + 6, sentence(self.say("challenges", f"{rival}, offering a trade")),
                       sentence(f"{self.ref} challenges {rival}, offering to trade {self.piece_word}s{why}"))]

    def _pressure_reasons(self) -> list[Reason]:
        """The moved piece adds pressure on a weak enemy unit (not yet a
        winning threat)."""
        if self.piece_type == chess.KING or self.captured or {"threat", "tempo", "counterattack"} & set(self.tags):
            return []
        after, board = self.after, self.board
        weak = []
        for sq in after.attacks(self.move.to_square):
            if after.color_at(sq) != self.opp or after.piece_type_at(sq) in (None, chess.KING):
                continue
            if sq == self._trade_rival or (after.piece_type_at(sq) == chess.QUEEN and "queen-trade-offer" in self.tags):
                continue  # already described as a trade offer
            if sq in board.attacks(self.move.from_square):
                continue
            if "attacks-pinned" in self.tags and any(rel.kind == "pin" and rel.front == sq
                                                     for rel in line_relations(after, self.me)):
                continue  # 20...c6: the pile-up on the pinned knight already gave the count
            attackers, defenders = len(after.attackers(self.me, sq)), len(after.attackers(self.opp, sq))
            if attackers > defenders or defenders == 0:
                weak.append(sq)
        if not weak:
            return []
        target = max(weak, key=lambda s: value(after.piece_type_at(s)))
        if target == self._aim_square:
            return []  # told as the pawn the play has been aiming at
        self.tag("pressure")
        name = piece_at(after, target)
        attackers, defenders = len(after.attackers(self.me, target)), len(after.attackers(self.opp, target))
        count = (f": it is now attacked {_times(attackers)} and defended only {_times(defenders)}" if defenders
                 else ", which has no defender")
        return [Reason("pressure", P_MINOR + 4, sentence(self.say("puts", f"pressure on {name}")),
                       sentence(f"{self.ref} increases the pressure on {name}{count}"), [circle(target)])]

    def _plan_reasons(self, existing: list[Reason]) -> list[Reason]:
        """Explain a quiet move by what it prepares in the engine's line."""
        reply = self.ctx.reply_line
        if not reply or len(reply.pv) < 2 or self.captured or self.board.is_check() or self.move.promotion:
            return []  # 87.b8=Q: "the pawn is on its way to d6" is nonsense for a new queen
        board = self.after.copy(stack=False)
        if reply.pv[0] not in board.legal_moves:
            return []
        board.push(reply.pv[0])
        nxt = reply.pv[1]
        if nxt not in board.legal_moves:
            return []
        if nxt.from_square == self.move.to_square and nxt.to_square == self.move.from_square:
            return []  # the piece just goes back: no plan to speak of
        dest_name = chess.square_name(nxt.to_square)
        if any(dest_name in r.long for r in existing):
            return []  # already covered by another reason
        nxt_ref = move_ref(board, nxt)
        piece = self.piece_word
        # The follow-up only counts as a plan if the reply didn't force it.
        new_pins = len(line_relations(board, self.opp)) > len(line_relations(self.after, self.opp))
        hits_piece = self.move.to_square in board.attacks(reply.pv[0].to_square)
        reply_quiet = not (self.after.is_capture(reply.pv[0]) or board.is_check() or new_pins or hits_piece)
        if (nxt.from_square == self.move.to_square and not board.is_capture(nxt) and reply_quiet
                and nxt.to_square != self.move.from_square):
            dest = chess.square_name(nxt.to_square)
            return [Reason("plan", P_MINOR - 2, sentence(self.say("reroutes", f"the {piece} toward {dest}")),
                           sentence(f"The {piece} is on its way to {dest}: the engine follows up with {nxt_ref}"))]
        if not reply_quiet:
            return []
        if nxt.from_square != self.move.to_square and (self.move.from_square == nxt.to_square or (
                board.piece_type_at(nxt.from_square) in (chess.BISHOP, chess.ROOK, chess.QUEEN)
                and self.move.from_square in chess.SquareSet(chess.between(nxt.from_square, nxt.to_square)))):
            return [Reason("plan", P_MINOR - 2, sentence(self.say("makes", f"room for {nxt_ref}")),
                           sentence(f"It clears the way for {nxt_ref}"))]
        if (nxt.to_square in self.after.attacks(self.move.to_square) and nxt.from_square != self.move.to_square
                and board.is_attacked_by(self.opp, nxt.to_square) and not board.is_capture(nxt)):
            return [Reason("plan", P_MINOR - 2, sentence(self.say("prepares", nxt_ref)),
                           sentence(f"It prepares {nxt_ref} by adding support to {chess.square_name(nxt.to_square)}"))]
        return []

    def _castling_reason(self) -> Reason:
        side = "kingside" if chess.square_file(self.move.to_square) == 6 else "queenside"
        self.tag("castling")
        rook_sq = _castled_rook_square(self.board, self.move)
        bits = [f"the king leaves the center for a safer home on the {side}"]
        if rooks_connected(self.after, self.me):
            bits.append("the rooks are connected")
        state = file_state(self.after, chess.square_file(rook_sq), self.me)
        if side == "queenside":
            bits.append(f"the rook lands on the d-file{self._file_target(rook_sq)}")
        elif state in ("open", "semi-open"):
            bits.append(f"the rook lands on the {state} f-file")
        long = f"{self.ref} castles {side}: {join_list(bits)}."
        enemy_side = castled_side(self.after, self.opp)
        if enemy_side and enemy_side != side:
            long += " With the kings on opposite wings, both sides can throw their pawns at the enemy king."
        return Reason("castling", P_PLAN + 5, sentence(self.say("castles", f"{side}, bringing the king to safety")), long)

    def _file_target(self, rook_sq: int) -> str:
        """", where it eyes the knight on d7" — first enemy piece up the file."""
        step = 8 if self.me == chess.WHITE else -8
        sq = rook_sq + step
        while 0 <= sq < 64:
            piece = self.after.piece_at(sq)
            if piece:
                if piece.color == self.opp and piece.piece_type not in (chess.PAWN, chess.KING):
                    return f", where it eyes {piece_at(self.after, sq)}"
                return ""
            sq += step
        return ""

    def _development_reason(self) -> Reason:
        after, move, me = self.after, self.move, self.me
        self.tag("development")
        sq = chess.square_name(move.to_square)
        remaining = len(undeveloped_minors(after, me))
        centre = center_squares_hit(after, move.to_square)
        bits = []
        if centre:
            bits.append(f"controls {join_list([chess.square_name(s) for s in centre])}")
        weak = self._eyes_weak_f_pawn()
        threat_target = self.threat.move.to_square if self.threat and self.threat.significant else None
        targets = [t for t in after.attacks(move.to_square)
                   if after.color_at(t) == self.opp and after.piece_type_at(t) not in (None, chess.KING)
                   and t != threat_target and not (weak and t in (chess.F7, chess.F2))
                   and (not is_defended(after, t) or value(after.piece_type_at(t)) > value(self.piece_type)
                        or len(after.attackers(me, t)) > len(after.attackers(self.opp, t)))]
        if targets:
            if targets[0] in centre and bits:
                rest = [s for s in centre if s != targets[0]]
                bits[0] = f"controls {join_list([chess.square_name(s) for s in rest])}" if rest else ""
                bits = [b for b in bits if b]
            bits.append(f"attacks {piece_at(after, targets[0])}")
        if weak:
            bits.append(weak)
        if not bits:
            named = {p.front for p in self.tactics.pins} | set(self.tactics.fork.targets if self.tactics.fork else ())
            eyed = [t for t in after.attacks(move.to_square)
                    if after.color_at(t) == self.opp and after.piece_type_at(t) not in (None, chess.PAWN, chess.KING)
                    and t != threat_target and t not in named
                    # a like piece that looks back is a trade offer, described separately
                    and not (after.piece_type_at(t) == self.piece_type and move.to_square in after.attacks(t))]
            if eyed:
                bits.append(f"eyes {piece_at(after, max(eyed, key=lambda t: value(after.piece_type_at(t))))}")
        check = " with check" if after.is_check() else ""
        short = f"{self.say('develops')} the {self.piece_word} to {sq}{check}" + (f", where it {bits[0]}" if bits else "")
        long = sentence(f"{self.ref} develops the {self.piece_word}{check}" + (f": from {sq} it {join_list(bits)}" if bits else ""))
        if remaining == 0 and self.phase == "opening":
            long += f" That completes {self.v.poss(me)} minor-piece development."
        prio = P_PLAN if self.phase == "opening" else P_MINOR + 5
        return Reason("development", prio, sentence(short), long)

    def _eyes_weak_f_pawn(self) -> str:
        if self.piece_type != chess.BISHOP:
            return ""
        f_sq = chess.F7 if self.me == chess.WHITE else chess.F2
        if f_sq in self.after.attacks(self.move.to_square) and self.after.piece_type_at(f_sq) == chess.PAWN:
            defenders = list(self.after.attackers(self.opp, f_sq))
            if len(defenders) == 1 and self.after.piece_type_at(defenders[0]) == chess.KING:
                return f"aims at {chess.square_name(f_sq)}, which only the king defends"
        return ""

    def _is_fianchetto(self) -> bool:
        targets = {chess.WHITE: {chess.G2: chess.G3, chess.B2: chess.B3},
                   chess.BLACK: {chess.G7: chess.G6, chess.B7: chess.B6}}[self.me]
        pawn_sq = targets.get(self.move.to_square)
        return (pawn_sq is not None and self.after.piece_type_at(pawn_sq) == chess.PAWN
                and self.after.color_at(pawn_sq) == self.me)

    def _fianchetto_shields_king(self) -> bool:
        king = self.after.king(self.me)
        if king is None:
            return False
        if chess.square_file(self.move.to_square) == 6:
            return chess.square_file(king) >= 5 or has_castling_rights(self.after, self.me, "kingside")
        return chess.square_file(king) <= 2

    def _pawn_reasons(self) -> list[Reason]:
        board, move, after, me = self.board, self.move, self.after, self.me
        reasons = []
        to = move.to_square
        sq = chess.square_name(to)
        before_struct = pawn_structure(board, me)
        after_struct = pawn_structure(after, me)
        if to in after_struct.passed:
            rr = relative_rank(to, me)
            if move.from_square in before_struct.passed:
                if rr >= 4:
                    self.tag("passed-pawn")
                    reasons.append(Reason(
                        "passed-pawn", P_PLAN + 5 + rr,
                        sentence(f"{self.say('pushes')} the passed pawn to {sq}, one step closer to promotion"),
                        f"{self.ref} advances the passed pawn to the {_ordinal(rr + 1)} rank; "
                        f"{self.side(self.opp)} must keep a piece back to stop it.", [arrow(to, _promotion_square(to, me))]))
            else:
                self.tag("passed-pawn")
                promo = f"{chess.FILE_NAMES[chess.square_file(to)]}{8 if me == chess.WHITE else 1}"
                reasons.append(Reason(
                    "passed-pawn", P_PLAN + 3, sentence(f"{self.say('creates')} a passed pawn on {sq}"),
                    f"{self.ref} creates a passed pawn: no enemy pawn can stop it on its way to {promo}.",
                    [arrow(to, _promotion_square(to, me))]))
        opened = self._lines_opened()
        if self.phase != "endgame" and not board.is_capture(move):
            centre = center_squares_hit(after, to)
            enemy_pawns = [t for t in after.attacks(to)
                           if after.piece_type_at(t) == chess.PAWN and after.color_at(t) == self.opp]
            fianchetto_square = self._prepares_fianchetto()
            if to in (chess.D4, chess.E4, chess.D5, chess.E5):
                self.tag("center")
                long = f"{self.ref} stakes a claim in the center"
                if centre:
                    long += f" and controls {join_list([chess.square_name(s) for s in centre])}"
                if opened:
                    long += f"; it also opens lines for {opened}"
                if opened and self.phase == "opening":
                    short = sentence(self.say("occupies", f"the center and opens lines for {opened}"))
                else:
                    short = sentence(self.say("takes", f"space in the center with the pawn on {sq}"))
                reasons.append(Reason("center", P_PLAN - 3, short, sentence(long)))
            elif enemy_pawns:
                self.tag("pawn-break")
                target = piece_at(after, enemy_pawns[0])
                reasons.append(Reason(
                    "pawn-break", P_MINOR + 8, sentence(f"{self.say('challenges')} {target}"),
                    sentence(f"{self.ref} challenges {target}, creating tension in the pawn structure"
                             + (" and fighting for the center" if centre else ""))))
            elif fianchetto_square:
                self.tag("prepares-fianchetto")
                reasons.append(Reason(
                    "prepares-fianchetto", P_MINOR + 6,
                    sentence(self.say("prepares", f"to fianchetto the bishop on {fianchetto_square}")),
                    f"{self.ref} makes room for the bishop on {fianchetto_square}, where it will rake the long diagonal."))
            elif "bishop" in opened:
                self.tag("opens-bishop")
                reasons.append(Reason("opens-bishop", P_MINOR + 2, sentence(self.say("opens", "a diagonal for the bishop")),
                                      f"{self.ref} opens a diagonal for the bishop."))
            elif centre and "defense" not in self.tags:
                self.tag("center")
                names = join_list([chess.square_name(s) for s in centre])
                reasons.append(Reason(
                    "center", P_MINOR + 5, sentence(self.say("fights", f"for the center, controlling {names}")),
                    sentence(f"{self.ref} fights for the center by controlling {names}")))
            on_wing = chess.square_file(to) in (0, 1, 2, 5, 6, 7)
            king = board.king(me)
            near_own_king = castled_side(board, me) is not None and abs(chess.square_file(to) - chess.square_file(king)) <= 2
            if on_wing and relative_rank(to, me) >= 3 and not centre and not enemy_pawns and not near_own_king:
                wing = "queenside" if chess.square_file(to) <= 2 else "kingside"
                self.tag("space")
                reasons.append(Reason("space", P_MINOR + 1, sentence(self.say("gains", f"space on the {wing}")),
                                      sentence(f"{self.ref} grabs space on the {wing}")))
        # Only a pawn taking a pawn says anything about the centre; when a piece is won or a
        # piece is taken back, that is the story and the centre is not.
        if (board.is_capture(move) and self.phase != "endgame" and not board.is_en_passant(move)
                and board.piece_type_at(to) == chess.PAWN and "recapture" not in self.tags):
            if abs(3.5 - chess.square_file(to)) < abs(3.5 - chess.square_file(move.from_square)):
                self.tag("capture-toward-center")
                reasons.append(Reason("capture-toward-center", P_MINOR - 5,
                                      sentence(self.say("captures", "toward the center")),
                                      "Capturing toward the center strengthens control of the central squares."))
        if self.phase != "endgame":
            reasons += self._king_cover_reasons()
        # 9...dxc4?? walks into a fork: the isolated pawn left behind is not the story.
        tactical_loss = (self.ctx.classification in ("blunder", "miss") or self.outcome.material_by(LONG) < 0
                         or bool({"ignores-threat", "allows-tactic", "loses-material"} & set(self.tags)))
        # 5.cxd4?! Qxd4: the "isolated pawn" is taken at once, so it will never be a long-term target.
        reply = self.ctx.reply_line
        new_isolani = set(after_struct.isolated) - set(before_struct.isolated)
        taken_now = (reply is not None and reply.move is not None and self.after.is_capture(reply.move)
                     and reply.move.to_square in new_isolani)
        if (len(after_struct.isolated) > len(before_struct.isolated) and self.ctx.loss >= 0.02
                and not tactical_loss and not taken_now):
            reasons.append(Reason("isolani", P_MINOR - 5, "This leaves an isolated pawn.",
                                  "It leaves an isolated pawn, which can become a long-term target."))
        return reasons

    def _prepares_fianchetto(self) -> str:
        targets = {chess.WHITE: {chess.G3: (chess.F1, "g2"), chess.B3: (chess.C1, "b2")},
                   chess.BLACK: {chess.G6: (chess.F8, "g7"), chess.B6: (chess.C8, "b7")}}[self.me]
        entry = targets.get(self.move.to_square)
        if entry and self.after.piece_type_at(entry[0]) == chess.BISHOP and self.after.color_at(entry[0]) == self.me:
            return entry[1]
        return ""

    def _king_cover_reasons(self) -> list[Reason]:
        """Luft, or weakening the king's pawn cover."""
        board, move = self.board, self.move
        king = board.king(self.me)
        if king is None or chess.square_distance(king, move.from_square) > 1:
            return []
        if castled_side(board, self.me) is None and self.phase == "opening":
            return []
        # A recapture toward the king (18...hxg6) opens a file at it: not the luft a quiet pawn step gives.
        # Luft is the quiet one-step push (h3, g3); a two-step push (11.f4, 11.h4) is a pawn break or a
        # lunge at an enemy pawn, and calling it luft hides what it is for.
        single_step = abs(chess.square_rank(move.to_square) - chess.square_rank(move.from_square)) == 1
        if (self._back_rank_was_weak() and castled_side(board, self.me) is not None and not self.captured
                and single_step):
            self.tag("luft")
            return [Reason("luft", P_PLAN - 5, sentence(self.say("gives", "the king an escape square (luft)")),
                           sentence(f"{self.ref} creates luft, an escape square for the king, so back-rank mates are no longer a worry"))]
        if is_shield_pawn_move(board, move) and self.ctx.loss >= 0.02:
            self.tag("king-weakening")
            return [Reason("king-weakening", P_MINOR, "This loosens the pawn cover in front of the king.",
                           "Pushing a pawn in front of the castled king creates holes the opponent's pieces may use.")]
        return []

    def _lines_opened(self) -> str:
        board, after, me = self.board, self.after, self.me
        names = set()
        for pt in (chess.BISHOP, chess.QUEEN):
            for sq in board.pieces(pt, me):
                if mobility(after, sq) > mobility(board, sq):
                    names.add(PIECE_NAMES[pt])
        return join_list([f"the {n}" for n in sorted(names, key=lambda n: n != "bishop")])

    def _back_rank_was_weak(self) -> bool:
        king = self.board.king(self.me)
        if king is None:
            return False
        back = 0 if self.me == chess.WHITE else 7
        if chess.square_rank(king) != back:
            return False
        escapes = [s for s in chess.SquareSet(chess.BB_KING_ATTACKS[king])
                   if chess.square_rank(s) != back and self.board.piece_at(s) is None]
        enemy_heavy = bool(self.board.pieces(chess.ROOK, self.opp) or self.board.pieces(chess.QUEEN, self.opp))
        return not escapes and enemy_heavy

    def _rook_reasons(self) -> list[Reason]:
        to = self.move.to_square
        after, me = self.after, self.me
        reasons = []
        f = chess.square_file(to)
        state = file_state(after, f, me)
        # "Rooks belong on open files" is a middlegame idea: in a rook endgame every file is open and
        # every rook move would get it (21 times in one game).
        rook_ending = not any(after.pieces(pt, c) for pt in (chess.QUEEN, chess.BISHOP, chess.KNIGHT)
                              for c in chess.COLORS)
        if chess.square_file(self.move.from_square) != f and state in ("open", "semi-open") and not rook_ending:
            self.tag("open-file")
            fname = chess.FILE_NAMES[f]
            target = self._file_target(to)
            long = f"Rooks belong on open files: on the {state} {fname}-file the rook puts pressure on {self.v.poss(self.opp)} position."
            rival_rook = any(after.piece_type_at(s) == chess.ROOK and after.color_at(s) == self.opp
                             and to in after.attacks(s) for s in after.attacks(to))
            if target and not self.tactics.attacks_pinned and not rival_rook and "threat" not in self.tags:
                long += f" It eyes {target.split('eyes ', 1)[1]}."
            reasons.append(Reason("open-file", P_PLAN, sentence(self.say("puts", f"the rook on the {state} {fname}-file")), long,
                                  _file_arrow(after, to, me)))
        if relative_rank(to, me) == 6 and relative_rank(self.move.from_square, me) != 6:
            self.tag("seventh-rank")
            reasons.append(Reason("seventh-rank", P_PLAN + 2, sentence(self.say("invades", "the seventh rank")),
                                  "A rook on the seventh rank attacks pawns from behind and hems in the enemy king.",
                                  [circle(s) for s in after.attacks(to)
                                   if after.piece_type_at(s) == chess.PAWN and after.color_at(s) == self.opp
                                   and chess.square_rank(s) == chess.square_rank(to)][:3]))
        partners = [s for s in after.attacks(to) if after.color_at(s) == me
                    and after.piece_type_at(s) in (chess.ROOK, chess.QUEEN) and chess.square_file(s) == f]
        if partners:
            self.tag("doubled-rooks")
            reasons.append(Reason("doubled-rooks", P_MINOR + 5,
                                  sentence(self.say("doubles", f"on the {chess.FILE_NAMES[f]}-file")),
                                  f"Doubling heavy pieces on the {chess.FILE_NAMES[f]}-file multiplies the pressure along it.",
                                  _file_arrow(after, to, me)))
        return reasons

    def _queen_reasons(self) -> list[Reason]:
        after, to = self.after, self.move.to_square
        reasons = []
        home = chess.D1 if self.me == chess.WHITE else chess.D8
        home_minors = len(undeveloped_minors(self.board, self.me))
        # Minors that are out, not just gone: after trades "most minor pieces are out" can be false (7.Qe2
        # with one knight out and the rest traded off).
        out_minors = sum(1 for pt in (chess.KNIGHT, chess.BISHOP) for _ in self.board.pieces(pt, self.me)) - home_minors
        if (self.move.from_square == home and not self.captured and self.phase != "endgame" and home_minors <= 1
                and out_minors >= 2 and self.board.fullmove_number <= 15):
            self.tag("queen-development")
            when = "now that the minor pieces are out" if home_minors == 0 else "now that most minor pieces are out"
            reasons.append(Reason("queen-development", P_MINOR, sentence(self.say("brings", "the queen into play")),
                                  sentence(f"{self.ref} develops the queen {when}")))
        enemy_queens = [s for s in after.attacks(to)
                        if after.piece_type_at(s) == chess.QUEEN and after.color_at(s) == self.opp]
        if enemy_queens:
            self.tag("queen-trade-offer")
            if balance(self.board, self.me) >= 0 and expected_score(self.ctx.played_score) < 0.4:
                # Only for the side under attack that isn't behind: down material, a trade just helps the opponent.
                why = " — trading queens would take the sting out of the opponent's attack"
            elif balance(self.board, self.me) >= 2:
                why = " — trading queens would make the extra material easier to convert"
            else:
                why = ""
            reasons.append(Reason("queen-trade-offer", P_MINOR + 10, sentence(self.say("offers", "a queen trade")),
                                  sentence(f"{self.ref} confronts the enemy queen, offering a trade{why}")))
        partners = [s for s in after.attacks(to) if after.color_at(s) == self.me
                    and after.piece_type_at(s) == chess.ROOK and chess.square_file(s) == chess.square_file(to)]
        if partners and file_state(after, chess.square_file(to), self.me) != "closed":
            fname = chess.FILE_NAMES[chess.square_file(to)]
            self.tag("battery")
            reasons.append(Reason("battery", P_MINOR + 6,
                                  sentence(self.say("lines", f"up the queen and rook on the {fname}-file")),
                                  f"{self.ref} forms a battery with the rook on the {fname}-file, doubling the pressure down it.",
                                  _file_arrow(after, to, self.me)))
        return reasons

    @property
    def _walks_into_mate(self) -> bool:
        played = self.ctx.played_score
        return played.is_mate() and played.mate() < 0

    def _king_reasons(self) -> list[Reason]:
        board, move = self.board, self.move
        if self.phase == "endgame" and not board.pieces(chess.QUEEN, self.opp):
            if self._walks_into_mate:
                return []  # 38.Kc3 "activates the king" into a mate in 7
            if centralization(move.to_square) < centralization(move.from_square):
                self.tag("king-activity")
                return [Reason("king-activity", P_PLAN, sentence(self.say("activates", "the king")),
                               "In the endgame the king is a fighting piece: bringing it toward the center (or the pawns) is often the most important plan.")]
            return []
        corner = {chess.C1: chess.B1, chess.G1: chess.H1, chess.C8: chess.B8, chess.G8: chess.H8}
        if corner.get(move.from_square) == move.to_square and not board.is_check():
            self.tag("king-safety")
            return [Reason("king-safety", P_MINOR + 2, sentence(self.say("tucks", "the king into the corner")),
                           f"{self.ref} steps the king into the corner, a little further from the center and the open lines.")]
        if not board.is_check() and (board.has_kingside_castling_rights(self.me) or board.has_queenside_castling_rights(self.me)):
            self.tag("loses-castling")
            return [Reason("loses-castling", P_MINOR + 5, "This gives up the right to castle.",
                           "Moving the king forfeits castling, so the king may stay exposed in the center.")]
        return []

    def _prophylaxis_reasons(self) -> list[Reason]:
        """Pawn moves that take squares away from enemy pieces."""
        if self.piece_type != chess.PAWN or self.board.is_capture(self.move) or self.phase == "endgame":
            return []
        centre = set(center_squares_hit(self.after, self.move.to_square))
        denied = [(s, u) for s, u in _denied_squares(self.board, self.after, self.move) if s not in centre]
        if not denied:
            return []
        self.tag("prophylaxis")
        squares = join_list([chess.square_name(s) for s, _ in denied])
        user = denied[0][1]
        verb = "jump in there" if self.board.piece_type_at(user) == chess.KNIGHT else "use that square"
        return [Reason("prophylaxis", P_MINOR + 3,
                       sentence(self.say("takes", f"{squares} away from {self.v.poss(self.opp)} {PIECE_NAMES[self.board.piece_type_at(user)]}")),
                       sentence(f"It also takes {squares} away from {piece_at(self.board, user)}, which could otherwise {verb}"))]

    def _tempo_reasons(self) -> list[Reason]:
        board, move, after = self.board, self.move, self.after
        pt = self.piece_type
        if pt in (chess.KING, chess.QUEEN) or self.tactics.fork or {"threat", "counterattack"} & set(self.tags):
            return []
        if not _piece_safe(after, move.to_square):
            return []  # it's about to be captured, so it gains no time
        hits = [t for t in after.attacks(move.to_square)
                if after.color_at(t) == self.opp and after.piece_type_at(t) not in (None, chess.PAWN, chess.KING)
                and value(after.piece_type_at(t)) > value(pt) and t not in board.attacks(move.from_square)
                and not after.is_pinned(self.opp, t)
                and not any(rel.kind == "pin" and rel.front == t for rel in line_relations(after, self.me))]
        if not hits:  # a pinned piece can't "have to move" (20...c6 against the pinned knight on d5)
            return []
        target = max(hits, key=lambda s: value(after.piece_type_at(s)))
        self.tag("tempo")
        return [Reason("tempo", P_MINOR + 8, sentence(self.say("attacks", f"{piece_at(after, target)}, gaining time")),
                       f"It also attacks {piece_at(after, target)}, which will have to move.")]

    def _defends_piece_reasons(self) -> list[Reason]:
        """The moved piece protects a friendly piece that was in danger."""
        if self.board.is_check() or self.captured or "defense" in self.tags:
            return []
        before = en_prise(self.board, self.me)
        after = en_prise(self.after, self.me)
        saved = [s for s in before if s != self.move.from_square and s not in after
                 and s in self.after.attacks(self.move.to_square)]
        if not saved:
            return []
        target = max(saved, key=lambda s: value(self.board.piece_type_at(s)))
        self.tag("defends-piece")
        return [Reason("defends-piece", P_DEFENSE - 5, sentence(self.say("defends", piece_at(self.board, target))),
                       sentence(f"{self.ref} protects {piece_at(self.board, target)}, which was hanging"))]

    def _unpin_reasons(self) -> list[Reason]:
        """The move breaks a pin on one of our pieces (without capturing the
        pinning piece, which other reasons describe)."""
        if self.captured:
            return []
        board, after = self.board, self.after
        pinned_after = {r.front for r in line_relations(after, self.opp) if r.kind == "pin"}
        for rel in line_relations(board, self.opp):
            sq = rel.front
            if (rel.kind != "pin" or board.color_at(sq) != self.me or sq == self.move.from_square
                    or sq in pinned_after or after.piece_at(sq) != board.piece_at(sq)
                    or board.piece_type_at(sq) == chess.PAWN):
                continue
            name = piece_at(board, sq)
            if self.move.from_square == rel.back:
                how = f"steps off the line, so {name} is no longer pinned"
            elif self.move.to_square in chess.SquareSet(chess.between(rel.attacker, sq)):
                how = f"blocks the line, freeing {name} from the pin"
            else:
                how = f"breaks the pin on {name}"
            self.tag("unpins")
            return [Reason("unpins", P_DEFENSE - 12, sentence(self.say("unpins", name)),
                           sentence(f"{self.ref} {how}"))]
        return []

    def _supports_pinned_reasons(self) -> list[Reason]:
        """The moved piece adds a defender to a friendly piece that is pinned
        and under attack."""
        if self.board.is_check() or "defense" in self.tags or "defends-piece" in self.tags:
            return []
        after, board = self.after, self.board
        for rel in line_relations(after, self.opp):
            sq = rel.front
            if rel.kind != "pin" or sq == self.move.to_square or after.color_at(sq) != self.me:
                continue
            if sq not in after.attacks(self.move.to_square) or sq in board.attacks(self.move.from_square):
                continue
            if not after.attackers(self.opp, sq):
                continue
            # Only worth mentioning if the pinned piece was actually in danger.
            passed = with_turn(board, self.opp)
            if passed is None or capture_gain(passed, sq)[0] < 1:
                continue
            name = PIECE_NAMES[after.piece_type_at(sq)]
            self.tag("supports-pinned")
            defenders, attackers = len(after.attackers(self.me, sq)), len(after.attackers(self.opp, sq))
            note = (f" — it now has {_count(defenders, 'defender')} against {_count(attackers, 'attacker')}"
                    if defenders >= attackers else "")
            return [Reason("supports-pinned", P_DEFENSE - 8,
                           sentence(self.say("adds", f"a defender to the pinned {name} on {chess.square_name(sq)}")),
                           sentence(f"{self.ref} reinforces the pinned {name} on {chess.square_name(sq)}{note}"))]
        return []

    def _principle_warnings(self) -> list[Reason]:
        """General-principle notes for imprecise opening moves."""
        if self.phase != "opening" or self.ctx.loss < 0.02:
            return []
        # 7.Nh4?? hangs the queen and 6...Qd7? misses a piece: "every tempo counts" is beside the point.
        if self.ctx.classification in ("blunder", "miss") or self.outcome.material_by(LONG) < 0:
            return []
        board, move = self.board, self.move
        reasons = []
        undeveloped = len(undeveloped_minors(board, self.me))
        # 6...Qf6? when 6...Qg5 was better: the note would blame what the better move does too.
        best = self.ctx.best_move
        best_type = board.piece_type_at(best.from_square) if best is not None else None
        if self.piece_type == chess.QUEEN and undeveloped >= 2 and not board.is_capture(move) and best_type != chess.QUEEN:
            reasons.append(Reason("early-queen", P_MINOR, "Bringing the queen out early can cost time.",
                                  "Developing the queen before the minor pieces lets the opponent gain time by attacking it."))
        escaping = self.faced is not None and self.faced.move.to_square == move.from_square
        best_moves_again = (best is not None and best_type in (chess.KNIGHT, chess.BISHOP)
                            and not is_development(board, best) and not board.is_capture(best))
        if (self.piece_type in (chess.KNIGHT, chess.BISHOP) and not is_development(board, move)
                and undeveloped >= 2 and not board.is_capture(move) and not escaping and not board.is_check()
                and not best_moves_again):
            reasons.append(Reason("same-piece-twice", P_MINOR, "Moving the same piece twice in the opening costs time.",
                                  "In the opening every tempo counts: moving a developed piece again while others are still at home slows development."))
        best_on_rim = best is not None and best_type == chess.KNIGHT and chess.square_file(best.to_square) in (0, 7)
        if self.piece_type == chess.KNIGHT and chess.square_file(move.to_square) in (0, 7) and not best_on_rim:
            reasons.append(Reason("rim-knight", P_MINOR, "A knight on the rim is dim.",
                                  "On the edge of the board the knight controls far fewer squares than in the center."))
        purposeful = bool({"prophylaxis", "pawn-break", "prepares-fianchetto", "threat", "luft"} & set(self.tags))
        purposeful = purposeful or any(self.after.color_at(t) == self.opp and self.after.piece_type_at(t) != chess.PAWN
                                       for t in self.after.attacks(move.to_square))
        if (self.piece_type == chess.PAWN and chess.square_file(move.from_square) in (0, 1, 6, 7)
                and undeveloped >= 2 and not board.is_capture(move) and not self._prepares_fianchetto()
                and not purposeful and self.ctx.loss >= 0.03):
            reasons.append(Reason("slow-pawn", P_MINOR, "This flank pawn move does nothing for development.",
                                  "In the opening, edge pawn moves like this don't develop a piece or fight for the center, "
                                  "so they hand the opponent time."))
        return reasons

    # -- opening ------------------------------------------------------------------
    def _opening_reasons(self) -> list[Reason]:
        ctx = self.ctx
        if not ctx.opening or self._previous_opening_name() == ctx.opening.name:
            return []
        self.tag("opening")
        if ctx.in_book:
            long = f"This is the {ctx.opening.name} ({ctx.opening.eco})."
        else:
            long = f"The game has transposed into the {ctx.opening.name} ({ctx.opening.eco})."
        return [Reason("opening", P_INFO, f"{ctx.opening.name}.", long)]

    def _previous_opening_name(self) -> Optional[str]:
        prev = self.ctx.prev
        while prev is not None:
            if prev.opening:
                return prev.opening.name
            prev = prev.prev
        return None

    def _fallback_reasons(self) -> list[Reason]:
        board, move, after = self.board, self.move, self.after
        pt = self.piece_type
        king = after.king(self.opp)
        if pt in (chess.BISHOP, chess.ROOK, chess.QUEEN) and not board.is_capture(move) and king is not None:
            zone = chess.SquareSet(chess.BB_KING_ATTACKS[king])
            new_hits = [s for s in after.attacks(move.to_square) & zone if s not in board.attacks(move.from_square)]
            if new_hits:
                target = max(new_hits, key=lambda s: after.color_at(s) == self.opp)
                self.tag("eyes-king")
                sq, ts = chess.square_name(move.to_square), chess.square_name(target)
                return [Reason("eyes-king", P_MINOR - 2,
                               sentence(self.say("aims", f"the {self.piece_word} at {self.v.poss(self.opp)} king")),
                               sentence(f"From {sq} the {self.piece_word} aims at {ts}, right next to "
                                        f"{self.v.poss(self.opp)} king"),
                               [arrow(move.to_square, target)])]
        if (pt in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN) and not board.is_castling(move)
                and not board.is_capture(move)):
            before_m, after_m = mobility(board, move.from_square), mobility(after, move.to_square)
            if after_m - before_m >= 3:
                self.tag("activity")
                return [Reason("activity", P_MINOR - 3, sentence(self.say("improves", f"the {self.piece_word}")),
                               f"On {chess.square_name(move.to_square)} the {self.piece_word} controls {after_m} squares "
                               f"instead of {before_m} on {chess.square_name(move.from_square)}.")]
        before_hanging = en_prise(board, self.me) if not board.is_check() else {}
        if (move.from_square in before_hanging and move.to_square not in en_prise(after, self.me)
                and not board.is_capture(move)):
            self.tag("saves-piece")
            name = piece_at(board, move.from_square)
            return [Reason("saves-piece", P_MINOR - 2, sentence(self.say("moves", f"{name} out of danger")),
                           sentence(f"{name[0].upper() + name[1:]} was attacked and not defended enough; "
                                    f"on {chess.square_name(move.to_square)} it is safe"))]
        follow = self.outcome.text(skip=1, plies=5)
        e = expected_score(self.ctx.played_score)
        if e < 0.15:
            short = ("The position is lost, and nothing better is available." if self.ctx.loss < 0.02
                     else "The position is lost anyway.")
        elif e > 0.85 and self.ctx.classification in ("best", "excellent", "great"):
            short = "A calm move that keeps the winning position under control."
        elif self.ctx.classification in ("best", "excellent", "great", "book"):
            short = "A useful quiet move that keeps everything under control."
        else:
            short = "A playable move."
        if self.ctx.is_best and follow:
            long = f"There is no immediate tactic here; the engine's main line continues {follow}."
        else:
            long = f"The game might continue {follow}." if follow else ""
        return [Reason("quiet", P_MINOR - 10, short, long)]

    # =========================================================================
    # Bad moves
    # =========================================================================
    def _bad_reasons(self) -> list[Reason]:
        reasons: list[Reason] = []
        reasons += self._allows_mate_reasons()
        reasons += self._misses_mate_reasons()
        run = self._pawn_run_error_reasons()
        reasons += run
        if not run:  # the run is the story; the material count at the end of the line isn't
            reasons += self._material_error_reasons()
        # Direct checks for errors that comparing line outcomes can miss
        # (e.g. when the engine's best line later gives material back for
        # an attack).
        for check in (self._missed_recapture_check, self._self_trap_check, self._left_hanging_check, self._unsound_sacrifice_reason):
            if any(r.priority >= P_CRITICAL - 10 for r in reasons):
                break
            found = check()
            if found is not None:
                reasons.append(found)
        if not any(r.priority >= P_CRITICAL - 10 for r in reasons):
            if self.ctx.classification == "miss":
                reasons += self._missed_chance_reasons()
            else:
                reasons += self._positional_error_reasons()
        if ("missed-win" in self.tags and "missed-recapture" not in self.tags
                and self.ctx.classification in ("mistake", "blunder")
                and self.outcome.gain(quick=QUICK + 1) > -1):
            refutation = self.ctx.reply_line
            if refutation is not None and refutation.move is not None:
                # "Worse, it allows 61...Rb2, which takes the open b-file" says nothing: static clauses go.
                clauses = [c for c in self._refutation_clauses(refutation.move) if not c.startswith(_STATIC_REFUTATION)]
                if clauses:
                    r_ref = self.ref_after(refutation.move)
                    big = [c for c in clauses if c.startswith(_BIG_THREATS)]
                    small_miss = self.best_outcome is not None and self.best_outcome.material_by(QUICK) <= 1
                    # 18.c3?? missed only a pawn (18.Qg3) but dropped three pawns' worth: 18...Nxd5 is the point.
                    swing = _pawns(self.ctx.best_score) - _pawns(self.ctx.played_score)
                    if small_miss and not big and swing >= 2.5:
                        big = clauses
                    if big and small_miss:
                        # 10.Qxg7? missed only a pawn (10.Nc3); the point is that 10...Bf6 hits the queen.
                        reasons.append(Reason("allows-also", P_CRITICAL + 4, sentence(f"Allows {r_ref}, which {big[0]}"),
                                              f"It allows {r_ref}, which {join_list(clauses[:2])}."))
                    else:
                        reasons.append(Reason("allows-also", P_CRITICAL - 24, "",
                                              f"Worse, it allows {r_ref}, which {join_list(clauses[:2])}."))
        reasons += self._castling_danger_reasons()
        positional = self._positional_reasons()
        good = [r for r in positional if r.key in _PLUS_KEYS]
        warnings = [r for r in positional if r.key in _WARNING_KEYS]
        for r in good + warnings:
            r.priority = min(r.priority, P_INFO + 5)
        reasons += good + warnings
        return reasons

    def _missed_recapture_reason(self) -> Reason:
        best_ref = move_ref(self.board, self.ctx.best_move)
        sq = self.ctx.best_move.to_square
        if self.move.to_square == sq and self.captured:
            return self._wrong_recapture_reason(best_ref)
        self.tag("missed-recapture")
        short = (f"Recapturing with {best_ref} was better." if self.ctx.classification == "inaccuracy"
                 else f"Doesn't recapture — {best_ref} was necessary.")
        # "would have restored the balance" read as "made the game equal": say what the recapture does,
        # and only when it wins the material back (30.Kxg2 with a queen up anyway just adds to the lead).
        prev = self.ctx.prev
        after_best = self.board.copy(stack=False)
        after_best.push(self.ctx.best_move)
        restores = prev is not None and balance(after_best, self.me) <= balance(prev.board, self.me) + 1
        tail = f" {best_ref} would have won the material back." if restores else ""
        return Reason("missed-recapture", P_CRITICAL, short,
                      f"{self.side(self.opp, True)} just captured on {chess.square_name(sq)}, "
                      f"and {self.ref} doesn't take back.{tail}")

    def _wrong_recapture_reason(self, best_ref: str) -> Reason:
        """The move takes back, but with a different piece than the engine's
        (5...Nxd8 instead of 5...Kxd8). The reason, when there is one, comes
        from the punishing reply: the piece that moved was guarding what the
        reply wins."""
        self.tag("wrong-recapture")
        short = (f"Recapturing with {best_ref} was better." if self.ctx.classification == "inaccuracy"
                 else f"Takes back with the wrong piece — {best_ref} was better.")
        long = f"{best_ref} was the better way to take back"
        reply = self.ctx.reply_line
        r = reply.move if reply is not None else None
        origin = self.move.from_square
        if (r is not None and r in self.after.legal_moves and self.after.is_capture(r)
                and self.board.color_at(r.to_square) == self.me and r.to_square in self.board.attacks(origin)
                and r.to_square not in self.after.attacks(self.move.to_square)
                and see(self.after, r) >= 1):
            victim = PIECE_NAMES[self.after.piece_type_at(r.to_square)]
            long += (f": {piece_at(self.board, origin)} was guarding {chess.square_name(r.to_square)}, "
                     f"and {self.ref_after(r)} wins {a_or_an(victim)}")
        elif r is not None and r in self.after.legal_moves and self.ctx.classification in ("mistake", "blunder"):
            # 12.Nxf4?? Bf6: "the wrong piece" alone gives no reason; the punishing reply's threat does.
            threat = self._refutation_threat(r)
            if threat:
                r_ref = self.ref_after(r)
                short = f"Takes back with the wrong piece: it allows {r_ref}, which {threat}."
                long += f". {self.ref} allows {r_ref}, which {threat}"
        return Reason("missed-recapture", P_CRITICAL, short, sentence(long))

    def _missed_recapture_check(self) -> Optional[Reason]:
        """The opponent just captured, the best move takes back, and the move
        played doesn't."""
        best_move, sq = self.ctx.best_move, self.history.last_capture_square
        if best_move is None or sq is None or best_move.to_square != sq or not self.board.is_capture(best_move):
            return None
        if self.move.to_square == sq and self.captured:
            return None
        if see(self.board, best_move) < 1:
            return None
        return self._missed_recapture_reason()

    def _self_trap_check(self) -> Optional[Reason]:
        """The move takes the last safe square of one of the mover's own pieces."""
        after, board, to = self.after, self.board, self.move.to_square
        if self.captured or board.is_check():
            return None
        attacked_before = en_prise(board, self.me)
        for sq, (gain, capture) in en_prise(after, self.me).items():
            ptype = after.piece_type_at(sq)
            if sq == to or ptype in (chess.PAWN, chess.KING) or gain < 2:
                continue
            if sq != self.move.from_square and sq not in attacked_before:
                continue  # the move created the attack (e.g. uncovered it); it didn't take away an escape
            mine = with_turn(after, self.me)
            if mine is None or any(m.from_square == sq and see(mine, m) >= 0 for m in mine.legal_moves):
                continue  # it can still get out (or defend itself by moving)
            if not any(m.from_square == sq and m.to_square == to and see(board, m) >= 0 for m in board.legal_moves):
                continue  # the moved piece didn't take one of its squares
            piece = piece_at(after, sq)
            self.tag("self-trap", "trapped")
            return Reason("self-trap", P_CRITICAL + 2,
                          sentence(f"Takes away the last safe square of {self.v.poss(self.me)} own {PIECE_NAMES[ptype]}"),
                          sentence(f"{self.ref} takes the last safe square of {piece}, so "
                                   f"{self.ref_after(capture)} wins it"))
        return None

    def _left_hanging_check(self) -> Optional[Reason]:
        """A piece was already under attack, the move ignores it, and the
        opponent's best reply takes it (while the best move would have saved it)."""
        reply, best_move = self.ctx.reply_line, self.ctx.best_move
        if reply is None or reply.move is None or best_move is None or self.board.is_check():
            return None
        r = reply.move
        sq = r.to_square
        if not self.after.is_capture(r) or self.after.color_at(sq) != self.me or sq == self.move.to_square:
            return None
        if sq not in en_prise(self.board, self.me) or exchange(self.after, r).net < 1:
            return None
        if self.captured and value(self.captured) >= value(self.after.piece_type_at(sq)):
            return None  # 16.Nxd7 Bxb3 trades queens: the queen on b3 wasn't simply left hanging
        after_best = self.board.copy(stack=False)
        after_best.push(best_move)
        if best_move.from_square != sq and sq in en_prise(after_best, self.me):
            return None  # the best move doesn't save it either
        self.tag("ignores-threat")
        victim = piece_at(self.board, sq)
        r_ref = self.ref_after(r)
        return Reason("ignores-threat", P_CRITICAL, f"Leaves {victim} hanging; {r_ref} takes it.",
                      f"{capitalize(victim)} was under attack, and {self.ref} does nothing about it: {r_ref} wins it.")

    def _unsound_sacrifice_reason(self) -> Optional[Reason]:
        """A sacrifice the opponent accepts, for too little in return."""
        sac, reply = self.sacrifice, self.ctx.reply_line
        if (sac is None or reply is None or reply.move is None or reply.move.to_square != sac.square
                or sac.square != self.move.to_square):
            return None
        if comes_back_plies(self.board, self.after, reply.pv, max_k=4):
            return None  # 10.Bxf7+ Kxf7 11.Qb3+ d5 12.Qxa3: the bishop comes straight back
        outcome = self.outcome
        target = outcome.material_by(3)
        if target > -1:
            return None
        plies, settle = outcome.decisive(target)
        gained, lost = outcome.transaction(plies, settle)
        if not lost:
            return None
        self.tag("unsound-sacrifice")
        gives = f"gives up {piece_list(lost)}" + (f" for {piece_list(gained)}" if gained else "")
        line = outcome.text(skip=1, plies=plies)
        if expected_score(self.ctx.played_score) >= 0.55:
            short = f"{self.say(*_split_verb(gives))}, throwing away most of the advantage"
            tail = (f"{self.side(self.me)} {self.verb(self.me, 'keeps', 'keep')} some pressure for the material, "
                    f"but the big advantage is gone")
        else:
            short = f"An unsound sacrifice: {self.side(self.me)} {self.verb(self.me, 'gets', 'get')} too little for it"
            tail = "what comes back is not enough for the material"
        long = f"{self.ref} {gives}" + (f": after {line}, {tail}." if line else f"; {tail}.")
        return Reason("unsound-sacrifice", P_CRITICAL - 5, sentence(short), long)

    @property
    def _allows_mate(self) -> bool:
        played = self.ctx.played_score
        return played.is_mate() and played.mate() < 0

    @property
    def _early_enough_to_develop(self) -> bool:
        """"Develops the knight" means something in the opening, not at move 25."""
        return self.phase == "opening" or self.board.fullmove_number <= 15

    def _intent(self) -> str:
        """What the move was presumably trying to do (for framing errors)."""
        if self.captured and self.history.last_capture_square == self.move.to_square:
            return f"recaptures with the {self.piece_word}"
        if self.captured:
            return f"takes {piece_at(self.board, self.move.to_square)}"
        t = self.threat
        if (t is not None and t.significant and not self.after.is_check() and not self.board.is_check()
                and self.threat_is_new(t) and t.move != self.ctx.best_move):  # 4...d5 "threatens" 4...Bb4, the miss
            return f"threatens {t.threat() if t.mate_in is None else t.short()}"
        if self.board.is_castling(self.move):
            return "castles"
        if is_development(self.board, self.move) and self._early_enough_to_develop and not self._allows_mate:
            return f"develops the {self.piece_word}"
        hits = [s for s in self.after.attacks(self.move.to_square)
                if self.after.color_at(s) == self.opp and self.after.piece_type_at(s) not in (None, chess.PAWN, chess.KING)
                and value(self.after.piece_type_at(s)) > value(self.piece_type)]
        if hits:
            return f"attacks {piece_at(self.after, hits[0])}"
        if self.after.is_check():
            return "gives check"
        return ""

    def _allows_mate_reasons(self) -> list[Reason]:
        played, best = self.ctx.played_score, self.ctx.best_score
        if not (played.is_mate() and played.mate() < 0) or (best.is_mate() and best.mate() < 0):
            return []
        n = -played.mate()
        self.tag("allows-mate")
        reply = self.ctx.reply_line
        full = play_line(self.board, [self.move] + (list(reply.pv) if reply else []), self.me, max_plies=2 * n + 1)
        line = full.text(skip=1) if full.mate else ""
        first = self.ref_after(reply.move) if reply and reply.move else ""
        short = f"Allows mate in {n}: {line}." if n <= 3 and line else f"Allows a forced mate in {n}, starting with {first}."
        long = f"{self.ref} allows a forced mate in {n}" + (f": {line}." if line and n <= 5 else f", starting with {first}.")
        blocked = self._own_flight_square_taken(full.moves[1:]) if full.mate else None
        if n > 3 and blocked is None and reply is not None and reply.move is not None:
            # Nobody sees mate in 10; the first move's own threat is what to look at (19...Re7?? 20.Qh4
            # threatens 21.Qh7+ Kf8 22.Qh8#, and the rook on e7 is why Ke7 is no escape).
            threat = self._mate_threat_after(reply.move)
            if threat is not None:
                moves, text = threat
                blocked = self._own_flight_square_taken([reply.move, chess.Move.null()] + moves, any_check=True)
                short = f"Allows {first}, which threatens {text}."
                long = f"{self.ref} allows a forced mate in {n}: {first} threatens {text}, and it can't be stopped."
                if blocked is not None:
                    self.tag("self-block")
                    sq = chess.square_name(blocked)
                    short = f"Takes {sq} away from {self.v.poss(self.me)} own king: {first} threatens {text}."
                    long += (f" The {self.piece_word} on {sq} takes away the square {self.v.poss(self.me)} "
                             f"king needed to escape.")
                return [Reason("allows-mate", P_CRITICAL + 5, short, long)]
        if blocked is not None:
            # 19.Qh1?? takes h1 from the king, so 19...Qg3+ 20.Kf1 Qf2# works.
            self.tag("self-block")
            sq = chess.square_name(blocked)
            short = (f"Takes {sq} away from {self.v.poss(self.me)} own king: {line}." if n <= 3 and line
                     else short)
            return [Reason("allows-mate", P_CRITICAL + 5, short,
                           long + f" The {self.piece_word} on {sq} takes away the square {self.v.poss(self.me)} "
                                  f"king needed to escape.")]
        faced = self.faced
        if faced and faced.mate_in is not None:
            if self.threat_persists(faced):
                if reply and reply.move == faced.move:
                    long += (f" {self.side(self.opp, True)} {self.verb(self.opp, 'was', 'were')} already threatening it, "
                                 f"and the move does nothing about it.")
            elif faced.outcome.mate:
                long += (f" {self.ref} does stop the threatened {faced.outcome.text()}, but "
                         f"{self.side(self.opp)} {self.v.verb(self.opp, 'has')} another way to mate.")
        return [Reason("allows-mate", P_CRITICAL + 5, short, long)]

    def _mate_threat_after(self, r: chess.Move) -> Optional[tuple[list[chess.Move], str]]:
        """After the punishing move ``r``, the opponent's own threat when it is a mate in at most
        3 (a null-move search): its moves and its text, or None."""
        engine = self.parent.engine
        if engine is None or r not in self.after.legal_moves:
            return None
        board = self.after.copy(stack=False)
        board.push(r)
        if board.is_check() or board.is_game_over():
            return None
        line = engine.threat(board)
        if line is None or not line.pv:
            return None
        score = line.pov(self.opp)
        if not (score.is_mate() and 0 < score.mate() <= 3):
            return None
        passed = board.copy(stack=False)
        passed.push(chess.Move.null())
        moves = list(line.pv)[:2 * score.mate() - 1]
        check = passed.copy(stack=False)
        for m in moves:
            if m not in check.legal_moves:
                return None
            check.push(m)
        if not check.is_checkmate():
            return None
        return moves, format_line(passed, moves)

    def _own_flight_square_taken(self, moves: list[chess.Move], any_check: bool = False) -> Optional[int]:
        """The moved piece sits on a square next to its own king that the king
        could have fled to when the mating line (``moves``, from the position after
        the move; a null move is a pass) checks it (the piece is still there, and
        nothing of the opponent's covers the square)."""
        sq = self.move.to_square
        if self.piece_type == chess.KING:
            return None
        board = self.after.copy(stack=False)
        for i, m in enumerate(moves):
            board.push(m)
            if board.turn != self.me or not board.is_check():
                continue
            king = board.king(self.me)
            if king is None or board.piece_at(sq) != self.after.piece_at(sq):
                return None
            # ``any_check``: a later check of the line counts too (19...Re7: the mate is on h8 with the
            # king on f8, and e7 would have been its square).
            if sq not in chess.SquareSet(chess.BB_KING_ATTACKS[king]):
                if any_check:
                    continue
                return None
            empty = board.copy(stack=False)
            empty.remove_piece_at(sq)
            empty.remove_piece_at(king)
            if empty.is_attacked_by(self.opp, sq):
                if any_check:
                    continue
                return None
            return sq
        return None

    def _misses_mate_reasons(self) -> list[Reason]:
        best, played = self.ctx.best_score, self.ctx.played_score
        if not (best.is_mate() and best.mate() > 0) or (played.is_mate() and played.mate() > 0):
            return []
        n = best.mate()
        self.tag("missed-mate")
        full = play_line(self.board, list(self.ctx.best_line.pv), self.me, max_plies=2 * n + 1)
        line = full.text() if full.mate else ""
        best_ref = move_ref(self.board, self.ctx.best_move)
        short = f"Misses mate in {n}: {line}." if line and n <= 3 else f"Misses a forced mate in {n} starting with {best_ref}."
        if n > 5:
            # Nobody calculates mate in 11; say what the move does instead, and what the played move costs.
            short = f"Misses a winning attack starting with {best_ref} (the engine finds mate in {n})."
            reply = self.ctx.reply_line
            r = reply.move if reply is not None else None
            if (r is not None and self.after.is_capture(r) and r.to_square == self.move.to_square
                    and see(self.after, r) >= 1):
                drop = f" Instead {self.ref} drops the {self.piece_word} to {self.ref_after(r)}."
                short = f"Misses a winning attack starting with {best_ref}, and drops the {self.piece_word} to {self.ref_after(r)}."
                long_extra = drop
            else:
                long_extra = ""
        else:
            long_extra = ""
        long = f"{self.say('had', 'a forced mate')} in {n}" + (f": {line}." if line and n <= 5 else f", starting with {best_ref}.")
        return [Reason("missed-mate", P_CRITICAL + 3, short, long + long_extra)]

    def _material_error_reasons(self) -> list[Reason]:
        played, best = self.outcome, self.best_outcome
        if best is None or self.ctx.played_score.is_mate() or self.ctx.best_score.is_mate():
            return []
        played_gain, best_gain = played.gain(quick=QUICK + 1), best.gain(quick=QUICK)
        if best_gain - played_gain >= 1:
            reasons = []
            # 18...Rxe3 19.Re1?? Rxe1+: the first thing wrong is that 19.fxe3 never came.
            missed = self._missed_recapture_check() if self.ctx.classification in ("mistake", "blunder") else None
            if missed is not None:
                missed.priority = P_CRITICAL + 3
                reasons.append(missed)
            if played_gain <= -1:
                # The loss that is kept: 12.Bd2 Bd6 13.Nxe5 fxe5 14.Rxe5+ Bxe5 "gives up a rook for a pawn"
                # only until 15.Qh5+ and 16.Qxe5 win the bishop back.
                quick = played.material_by(QUICK + 1)
                lose = self._loses_material_reason(played_gain if played_gain >= quick + 3 else quick)
                if lose:
                    retaken = captured_piece_type(self.board, self.ctx.best_move) if missed is not None else None
                    if (missed is not None and lose.key == "hangs-piece" and retaken is not None
                            and value(self.piece_type) > value(retaken)):
                        # 2.exd5 Bg4?? 3.Qxg4: the bishop left hanging is the headline, the pawn never
                        # taken back comes second. (A rook not taken back still leads: 19.Re1?? Rxe1+.)
                        missed.priority = P_CRITICAL - 6
                    reasons.append(lose)
            bigger_miss = best_gain >= -played_gain + 2  # e.g. loses a pawn but misses a free rook
            if best_gain >= 1 and (played_gain > -1 or self.ctx.classification == "miss" or bigger_miss):
                miss = self._misses_material_reason()
                if miss and missed is not None and miss.key == missed.key:
                    miss = None  # already said
                if miss:
                    if reasons:
                        miss.priority = (P_CRITICAL + 1 if self.ctx.classification == "miss" or bigger_miss
                                         else P_CRITICAL - 6)
                    reasons.append(miss)
            return reasons
        # Material that goes a little deeper (a blunder whose point comes later).
        if self.ctx.classification in ("mistake", "blunder"):
            played_long, best_long = played.material_by(LONG + 2), best.material_by(LONG + 2)
            if played_long <= -2 and best_long - played_long >= 2:
                reason = self._loses_material_reason(played_long, deep=True)
                return [reason] if reason else []
        return []

    # -- pawn runs: the point of an endgame line is often a pawn queening ----------
    def _run_phrase(self, run: PawnRun) -> str:
        where = chess.square_name(run.square)
        if run.queens:
            return f"queens on {where}" if run.piece == chess.QUEEN else f"promotes on {where}"
        return f"reaches {where}, one step from queening"

    @staticmethod
    def _decisive(score) -> bool:
        """Is ``score`` (from one side's point of view) winning for that side?"""
        return expected_score(score) >= RUN_DECISIVE

    def _pawn_run_error_reasons(self) -> list[Reason]:
        """An error whose punishment (or whose missed win) is a pawn running
        through: say that, not the material count at the end of the line."""
        if self.ctx.classification not in ("mistake", "blunder", "miss"):
            return []
        reply, best = self.ctx.reply_line, self.ctx.best_line
        played = self.ctx.played_score
        if played.is_mate() or self.ctx.best_score.is_mate():
            return []
        if reply is not None and reply.move is not None and self._decisive(-played):
            freed = None
            run = pawn_run(self.after, reply.pv, self.opp, max_plies=RUN_SHOWN)
            if run is None and self.outcome.material_by(LONG + 2) >= -1:
                # The line wins only a pawn, yet the game is decided: often because a
                # pawn has just become passed and will cost a piece (43...Ra2 44.Rh1).
                freed = _new_passer(self.after, list(reply.pv)[:8], self.opp)
            if freed is not None and (best is None or _new_passer(self.board, list(best.pv)[:9], self.opp) is None):
                plies, square = freed
                full = play_line(self.board, [self.move] + list(reply.pv), self.me, max_plies=plies + 1)
                r_ref = self.ref_after(reply.move)
                pawn = f"{self.v.poss(self.opp)} {chess.square_name(square)[0]}-pawn"
                goal = chess.square_name(chess.square(chess.square_file(square), 7 if self.opp == chess.WHITE else 0))
                self.tag("allows-pawn-run")
                return [Reason("allows-pawn-run", P_CRITICAL + 2,
                               f"Allows {r_ref}, and {pawn} gets a free run to {goal}.",
                               f"{self.ref} allows {r_ref}: after {full.text(skip=1)}, nothing in front of "
                               f"{pawn} can stop it any more, and it heads for {goal}.")]
            if (run is not None and not run.queens
                    and min(self.outcome.material_by(QUICK), self.outcome.material_by(LONG)) <= -2):
                run = None  # 13.dxc6 wins the knight: say that, not "your pawn reaches b7" later
            if run is not None and (best is None or pawn_run(self.board, best.pv, self.opp) is None):
                full = play_line(self.board, [self.move] + list(reply.pv), self.me, max_plies=run.plies + 1)
                line = full.text(skip=1)
                r_ref = self.ref_after(reply.move)
                pawn = f"{self.v.poss(self.opp)} {run.name[4:]}"
                self.tag("allows-pawn-run")
                if run.plies == 1 and run.queens:  # the reply is the promotion itself
                    lets = f"Lets {pawn} {'queen' if run.piece == chess.QUEEN else 'promote'}: {r_ref}."
                    return [Reason("allows-pawn-run", P_CRITICAL + 2, lets,
                                   f"{self.ref} lets {pawn} through: {r_ref}.")]
                return [Reason("allows-pawn-run", P_CRITICAL + 2,
                               f"Allows {r_ref}, and {pawn} {self._run_phrase(run)}.",
                               f"{self.ref} allows {r_ref}: after {line}, {pawn} {self._run_phrase(run)}.")]
        if best is not None and best.move is not None and self._decisive(self.ctx.best_score):
            run = pawn_run(self.board, best.pv, self.me, max_plies=RUN_SHOWN)
            mine_anyway = reply is not None and pawn_run(self.after, reply.pv, self.me) is not None
            if (run is not None and not run.queens and self.best_outcome is not None
                    and max(self.best_outcome.material_by(QUICK), self.best_outcome.material_by(LONG)) >= 2):
                run = None  # the missed move wins a piece first
            # 26...Bxd4?? gives the bishop for a pawn: say that, not "misses 26...Bh6, after which the c-pawn runs".
            loses_piece = min(self.outcome.material_by(QUICK), self.outcome.material_by(LONG)) <= -2
            if run is not None and not mine_anyway and not loses_piece:
                full = play_line(self.board, list(best.pv), self.me, max_plies=run.plies)
                best_ref = move_ref(self.board, best.move)
                pawn = f"{self.v.poss(self.me)} {run.name[4:]}"
                self.tag("misses-pawn-run")
                return [Reason("misses-pawn-run", P_CRITICAL + 2,
                               f"Misses {best_ref}, after which {pawn} {self._run_phrase(run)}.",
                               f"{self.say('could', 'have played')} {best_ref}: after {full.text()}, "
                               f"{pawn} {self._run_phrase(run)}.")]
        return []

    def _pawn_run_good_reasons(self) -> list[Reason]:
        """A good move that sets a pawn running (often a trade that removes
        the only piece that could stop it)."""
        reply = self.ctx.reply_line
        if reply is None or self.ctx.played_score.is_mate() or not self._decisive(self.ctx.played_score):
            return []
        # Only news when the move punishes an error or is the only good move.
        prev = self.ctx.prev
        if not (self.ctx.classification in ("great", "brilliant")
                or (prev is not None and prev.classification in NEGATIVE)):
            return []
        run = pawn_run(self.board, [self.move] + list(reply.pv), self.me, max_plies=RUN_SHOWN)
        if run is None:
            return []
        if not run.queens and (run.plies > 7 or self.see_value >= 1):
            # 24.Bxh6 wins a pawn; "after 24.Bxh6 Qc3 ... 29.fxg7, your pawn reaches g7" eleven plies
            # later is not why it was played.
            return []
        full = play_line(self.board, [self.move] + list(reply.pv), self.me, max_plies=run.plies)
        pawn = f"{self.v.poss(self.me)} {run.name[4:]}"
        self.tag("pawn-run")
        return [Reason("pawn-run", P_TACTIC + 5,
                       sentence(f"After {full.text()}, {pawn} {self._run_phrase(run)}"),
                       sentence(f"After {full.text()}, {pawn} {self._run_phrase(run)}"))]

    def _biggest_loss(self, plies: int) -> Optional[tuple[int, chess.Move, int, int]]:
        """(ply, move, square, piece type) of the most valuable piece the
        opponent captures in the first ``plies`` plies of the refutation."""
        board = self.board.copy()
        found = None
        for i, move in enumerate(self.outcome.moves[:plies]):
            if board.turn == self.opp:
                captured = captured_piece_type(board, move)
                if captured and (found is None or value(captured) > value(found[3])):
                    found = (i, move, move.to_square, captured)
            board.push(move)
        return found

    def _loses_material_reason(self, target: int, deep: bool = False) -> Optional[Reason]:
        outcome = self.outcome
        refutation = self.ctx.reply_line
        if refutation is None or refutation.move is None:
            return None
        plies, loss_text = outcome.describe_change(target)
        plies = max(2, plies)
        loss_text = loss_text or "loses material"
        r = refutation.move
        r_ref = self.ref_after(r)
        line = outcome.text(skip=1, plies=plies)
        first = self._biggest_loss(plies)
        before_threats = en_prise(self.board, self.me)
        victim_sq = first[2] if first else None
        victim_type = first[3] if first else None
        result = f"{self.side(self.me)} {_conj(self.v, self.me, loss_text)}"
        if any(side == self.opp and ply < plies for ply, side, _ in outcome.promotions) and "queen" in loss_text:
            # 25...Qh5 26.d8=Q is a pawn queening, not "your opponent gives up the queen for a pawn".
            promoted = [p for ply, side, p in outcome.promotions if side == self.opp and ply < plies][-1]
            result = f"{self.v.poss(self.opp)} pawn {'queens' if promoted == chess.QUEEN else 'promotes'}"
        self.tag("loses-material")
        # "Hangs the bishop" only when the bishop is really lost: 10...Be6 11.Nxe6 fxe6 12.Qxe6+ trades
        # it and loses a pawn, so the headline must not say the bishop goes.
        whole = victim_type is not None and -target >= value(victim_type) - 1

        if not deep:
            if self.captured and self.see_value < 0 and victim_sq == self.move.to_square:
                self.tag("bad-capture")
                grabbed = PIECE_NAMES[self.captured]
                return Reason("bad-capture", P_CRITICAL,
                              f"Takes the {grabbed}, but the {self.piece_word} is lost to {r_ref}.",
                              f"{self.ref} grabs the {grabbed}, but {chess.square_name(self.move.to_square)} is guarded: "
                              f"after {line}, {result}.")
            if (victim_sq == self.move.to_square and not self.captured and victim_type == self.piece_type
                    and first is not None and first[0] == 1 and exchange(self.after, first[1]).net > 0 and whole):
                self.tag("hangs-piece")
                guards = [piece_at(self.after, s) for s in self.after.attackers(self.opp, victim_sq)]
                guard_text = f", where {join_list(guards[:2])} can take it" if guards else ""
                return Reason("hangs-piece", P_CRITICAL, f"Hangs the {self.piece_word}: {r_ref} wins it.",
                              f"{self.ref} puts the {self.piece_word} on {chess.square_name(victim_sq)}{guard_text}. "
                              f"After {line}, {result}.")
            if (victim_sq == self.move.to_square and not self.captured and victim_type == self.piece_type
                    and first is not None and first[0] == 1 and self.after.is_capture(r) and r.to_square == victim_sq
                    and see(self.after, r) >= 2):
                # 42...Rd8?? 43.Bxd8+: the rook stepped where the bishop takes it, which "Allows 43.Bxd8+"
                # never said. Taken back, so not "hangs", but the reason a reader needs.
                taker = piece_at(self.after, r.from_square)
                self.tag("hangs-piece")
                return Reason("hangs-piece", P_CRITICAL,
                              f"Puts the {self.piece_word} on {chess.square_name(victim_sq)}, where {r_ref} takes it.",
                              f"{self.ref} puts the {self.piece_word} on {chess.square_name(victim_sq)}, where {taker} "
                              f"can take it. After {line}, {result}.")
        motif = motif_phrase(self.after, r)
        if motif and not (victim_sq == r.to_square and self.after.is_capture(r) and "fork" not in motif):
            self.tag("allows-tactic")
            return Reason("allows-tactic", P_CRITICAL, f"Allows {r_ref}, {motif}.",
                          f"{self.ref} allows {r_ref}, {motif}. After {line}, {result}.")
        if (not deep and victim_sq is not None and victim_sq in before_threats and victim_sq != self.move.from_square
                and whole):
            self.tag("ignores-threat")
            victim = piece_at(self.board, victim_sq)
            # 14...Be6 15.Bxg5 Qxg5 16.Nxh8: the first move takes something else; name the whole line.
            taker = r_ref if r.to_square == victim_sq else self._capture_ref_in_reply(victim_sq) or r_ref
            return Reason("ignores-threat", P_CRITICAL, f"Leaves {victim} hanging; {taker} takes it.",
                          f"{capitalize(victim)} was under attack, and {self.ref} does nothing about it. "
                          f"After {line}, {result}.")
        if (not deep and victim_sq is not None and self.board.piece_at(victim_sq) is not None
                and self.board.color_at(victim_sq) == self.me):
            victim = piece_at(self.board, victim_sq)
            if victim_sq in self.board.attacks(self.move.from_square) and victim_sq not in self.after.attacks(self.move.to_square):
                self.tag("removes-defender")
                return Reason("removes-defender", P_CRITICAL, f"Abandons the defense of {victim}; {r_ref} wins it.",
                              f"The {short_piece(self.board, self.move.from_square)} was protecting {victim}, and after "
                              f"{self.ref} it no longer does. After {line}, {result}.")
            opened = self._opened_line_to(victim_sq)
            if opened:
                self.tag("opens-line")
                return Reason("opens-line", P_CRITICAL, f"Opens the line for {opened} to hit {victim}.",
                              f"{self.ref} opens the way for {opened} to attack {victim}. After {line}, {result}.")
        quiet = not self.after.is_capture(r) and not self.after.gives_check(r)
        threat_clause = self._refutation_threat(r) if (deep or quiet) else ""
        lead = f"Allows {r_ref}" + (f", which {threat_clause}" if threat_clause else "")
        if "mate" in threat_clause:
            # 30.Be3?? Bc6 threatens 31...Ra1+ 32.Bc1 Rxc1#: the rook goes only to stop the mate, so the
            # mate is the headline and the material is the price of stopping it.
            return Reason("loses-material", P_CRITICAL - 5, sentence(lead),
                          f"{self.ref} allows {r_ref}, which {threat_clause}. Stopping it costs material: "
                          f"after {line}, {result}.")
        short = f"{lead}; {result} by force." if deep else f"{lead}, and {result}."
        long = (f"{self.ref} allows {r_ref}" + (f", which {threat_clause}" if threat_clause else "")
                + f": after {line}, {result}.")
        return Reason("loses-material", P_CRITICAL - 5, short, long)

    def _capture_ref_in_reply(self, square: int, plies: int = 5) -> str:
        """The move of the engine's reply line that captures on ``square`` ("16.Nxh8"), if any."""
        reply = self.ctx.reply_line
        if reply is None:
            return ""
        b = self.after.copy(stack=False)
        for m in list(reply.pv)[:plies]:
            if m not in b.legal_moves:
                break
            if m.to_square == square and b.is_capture(m) and b.turn == self.opp:
                return move_ref(b, m)
            b.push(m)
        return ""

    def _opened_line_to(self, victim_sq: int) -> str:
        for attacker in self.after.attackers(self.opp, victim_sq):
            if self.after.piece_type_at(attacker) in (chess.BISHOP, chess.ROOK, chess.QUEEN):
                if self.move.from_square in chess.SquareSet(chess.between(attacker, victim_sq)):
                    return piece_at(self.after, attacker)
        return ""

    def _misses_material_reason(self) -> Optional[Reason]:
        best = self.best_outcome
        best_move = self.ctx.best_move
        if best is None or best_move is None:
            return None
        best_ref = move_ref(self.board, best_move)
        target = best.material_by(QUICK)
        deeper = best.material_by(LONG)
        if deeper >= target + 2 and best.material_by(LONG + 2) >= target + 2:
            target = deeper  # the win keeps growing: describe the full haul
        elif 1 <= best.gain(quick=QUICK) <= target - 3:
            target = best.gain(quick=QUICK)  # part of the haul goes straight back: describe what is kept
        # 15.Nxh8 takes the same rook that 15.Bxg5 Qxg5 16.Nxh8 wins: "Misses 15.Bxg5, which wins a
        # rook" reads as if the move played won nothing.  The difference lies elsewhere.
        if target >= 1 and self.outcome.gain(quick=QUICK + 1) >= target:
            return None
        plies, gain_text = best.describe_change(target)
        gain_text = gain_text or "wins material"
        prev = self.ctx.prev
        prev_board = prev.board if prev is not None else self.board
        after_best = self.board.copy(stack=False)
        after_best.push(best_move)
        restores = balance(after_best, self.me) <= balance(prev_board, self.me) + 1
        if self.history.last_capture_square == best_move.to_square and self.board.is_capture(best_move) and restores:
            return self._missed_recapture_reason()
        if self.captured and value(self.captured) >= target and any(
                best.board_at(i).is_capture(m) and m.to_square == self.move.to_square
                for i, m in enumerate(best.moves[:QUICK]) if i % 2 == 0):
            return None  # 69...Kxf5 took the pawn that 69...Ke4 70.Kc3 Kxf5 wins: the difference lies elsewhere
        self.tag("missed-win")
        motif = motif_phrase(self.board, best_move)
        captured = captured_piece_type(self.board, best_move)
        # "Would have won the queen" only if the capture keeps it (not a trade).
        # ... and only if the line keeps it: 24...Nxd3 takes the queen, 25.Rxd5 takes ours back.
        # 22.Nxc7+ "wins the pawn on c7" is not the point when 23...Kxc7 takes the knight back.
        taken_back = any(m.to_square == best_move.to_square for m in best.moves[1:5:2])
        # 22.Nxd6+ takes a pawn but the line wins a rook: "winning the pawn on d6" undersells it.
        if (captured and not motif and see(self.board, best_move) >= value(captured) and target >= value(captured) - 1
                and target <= value(captured) + 1 and not taken_back):
            victim_sq = captured_square(self.board, best_move)
            victim = piece_at(self.board, victim_sq)
            if self.board.is_en_passant(best_move):
                victim += " en passant"  # 25.gxf6 takes the pawn on f5, not "the f6-square"
            why = ", which was unprotected" if not is_defended(self.board, victim_sq) else ""
            long = f"{best_ref} would have won {victim}{why}"
            if plies > 1:
                long += f" ({best.text(plies=plies)})"
            long += f"; after {self.ref} the chance is gone."
            if self.ctx.classification == "miss" and prev is not None:
                long += f" Capturing was the way to punish {move_ref(prev.board, prev.move)}."
            return Reason("missed-win", P_CRITICAL - 5, f"Misses {best_ref}, winning {victim}{why}.", sentence(long))
        motif_text = f", {motif}," if motif else ","
        ahead_after = balance(self.board, self.me) + target >= 1  # not just winning back a gambit pawn
        if target <= 2 and _pawns_only(gain_text) and ahead_after and _pawns(self.ctx.best_score) < target - 1:
            # 6.exd5 "wins two pawns" at +0.49: the engine sees play for them.
            them = "it" if target == 1 else "them"
            gain_text += f", though {self.side(self.opp)} {self.verb(self.opp, 'gets', 'get')} play for {them}"
        if target >= 2 and self._decisive(-self.ctx.best_score):
            # 53.Re8 wins a rook for a pawn, but the e-pawn still queens: the move only softens the loss.
            gain_text += f", though {self.side(self.me)} {self.verb(self.me, 'is', 'are')} still losing"
        return Reason("missed-win", P_CRITICAL - 5, f"Misses {best_ref}{motif_text} which {gain_text}.",
                      f"{self.say('could', 'have played')} {best_ref}{motif_text} which {gain_text}: {best.text(plies=plies)}.")

    def _missed_chance_reasons(self) -> list[Reason]:
        """A miss without a quick material swing: describe what the better
        move would have done."""
        best_move = self.ctx.best_move
        if best_move is None:
            return []
        self.tag("missed-chance")
        best_ref = move_ref(self.board, best_move)
        clauses = self._best_move_clauses(force_threat=True)
        # "Misses 11.Qh5+, which gives check" / "10...O-O, which castles": not why it was the punishment.
        clauses = [c for c in clauses if not c.startswith(_STATIC_REFUTATION + ("trades",))]
        prev = self.ctx.prev
        what = f", which {join_list(clauses[:2])}" if clauses else ""
        line = self.best_outcome.text(plies=5) if self.best_outcome else ""
        long = f"{self.ref} misses {best_ref}{what} ({format_score(self.ctx.eval_before)})."
        if line:
            long += f" The engine's line is {line}."
        if prev is not None:
            long += f" That was the way to punish {move_ref(prev.board, prev.move)}."
        if what:
            short = f"Misses {best_ref}{what}."
        elif prev is not None:
            short = f"Misses {best_ref}, the way to punish {move_ref(prev.board, prev.move)}."
        else:
            short = f"Misses {best_ref}; after {self.ref}, {self._swing_tail()}."
        return [Reason("missed-chance", P_CRITICAL - 8, short, long)]

    def _castling_danger_reasons(self) -> list[Reason]:
        """Castling toward heavy enemy pieces lined up on the king's file."""
        if not self.board.is_castling(self.move):
            return []
        f = chess.square_file(self.after.king(self.me))
        if self.after.pieces_mask(chess.PAWN, self.opp) & chess.BB_FILES[f]:
            return []
        heavy = [s for s in chess.SquareSet(chess.BB_FILES[f])
                 if self.after.color_at(s) == self.opp and self.after.piece_type_at(s) in (chess.ROOK, chess.QUEEN)]
        if not heavy:
            return []
        self.tag("castles-into-danger")
        names = join_list(sorted({PIECE_NAMES[self.after.piece_type_at(s)] for s in heavy}, reverse=True))
        verb = "are" if " and " in names else "is"
        fname = chess.FILE_NAMES[f]
        return [Reason("castles-into-danger", P_CRITICAL - 20,
                       sentence(f"The king lands on the {fname}-file, where {self.v.poss(self.opp)} {names} {verb} already lined up"),
                       f"Castling puts the king on the {fname}-file, where {self.v.poss(self.opp)} {names} {verb} already waiting.")]

    def _positional_error_reasons(self) -> list[Reason]:
        """Errors that don't lose material by force."""
        refutation = self.ctx.reply_line
        faced = self.faced
        if (faced and faced.significant and self.threat_persists(faced)
                and refutation and refutation.move == faced.move):
            self.tag("ignores-threat")
            return [Reason("ignores-threat", P_CRITICAL - 10,
                           sentence(f"{self.say('overlooks')} {self.v.poss(self.opp)} {faced.threat_noun()}"),
                           f"{self.side(self.opp, True)} {self.verb(self.opp, 'was', 'were')} threatening {faced.threat()}, "
                           f"and {self.ref} doesn't address it.")]
        if not refutation or not refutation.move:
            return []
        r = refutation.move
        r_ref = self.ref_after(r)
        if self.captured and r.to_square == self.move.to_square:
            trade = self._bad_trade_reason(r)
            if trade is not None:
                return [trade]
        hole = self._hole_reason()
        if hole is not None:
            return [hole]
        # "...allows 6.O-O, which castles the king into safety" explains nothing.
        # "...allows 15.Qc4, which protects the pawn on d4" or "which gives check" is a static feature,
        # not why the reply hurts: leave it out and show the line instead.
        clauses = [c for c in self._cached_refutation_clauses(r) if not c.startswith(_STATIC_REFUTATION)]
        if self.after.is_capture(r) and see(self.after, r) >= 1 and not self._trades_back(r):
            # 34.Rxa5 "takes the open a-file": say first that it wins the pawn.
            taken = self.after.piece_type_at(r.to_square)
            net = see(self.after, r)
            # 14.Bxe4 dxe4 15.Nxe4 takes a knight but nets a pawn: not "wins a knight".
            won = (a_or_an(PIECE_NAMES[taken]) if net >= value(taken) - 1
                   else "a pawn" if net == 1 else "material")
            clauses = [f"wins {won}"] + [c for c in clauses if not c.startswith(("takes the", "wins"))]
        shut = self._shut_in_by(r)
        if shut:
            clauses.insert(0, shut)
        strong = [c for c in clauses if not c.startswith(_WEAK_CLAUSES)]
        short = f"Allows {r_ref}" + (f", which {clauses[0]}" if clauses else "") + "."
        if not strong and self.ctx.best_move is not None:
            best_clauses = [c for c in self._best_move_clauses() if not c.startswith("captures")]
            best_strong = [c for c in best_clauses if not c.startswith(_WEAK_CLAUSES)
                           or (c.startswith("develops") and self.phase == "opening")]
            bm = self.ctx.best_move
            same_target = self.captured and bm.to_square == self.move.to_square  # 5.Bxd5 vs 5.exd5: both take it
            if (self.board.is_capture(bm) and see(self.board, bm) >= 1 and self.board.piece_type_at(bm.to_square)
                    and not same_target):
                won_type = self.board.piece_type_at(bm.to_square)
                kept = self.best_outcome.gain(quick=QUICK) if self.best_outcome is not None else 0
                if kept >= value(won_type) - 1:
                    best_strong.insert(0, f"wins {a_or_an(PIECE_NAMES[won_type])}")
                elif kept >= 1:
                    # 11.Nxd4 takes the queen, but 11...Bxd1 takes ours: it wins a knight in the end.
                    what = self.best_outcome.describe_change(kept)[1]
                    if what:
                        best_strong.insert(0, what)
            best_ref = move_ref(self.board, self.ctx.best_move)
            if best_strong:
                short = f"{best_ref} was stronger: it {best_strong[0]}."
            else:
                # No verified reason on either side: say so plainly instead of naming a
                # file or an outpost that isn't the point (41.Rf6+ "gives check").
                short = f"{best_ref} was better; after {r_ref}, {self._swing_tail()}."
            self.tag("better-plan")
        long = f"{self.ref} allows {r_ref}" + (f", which {join_list(clauses[:2])}" if clauses else "") + "."
        if not clauses:
            follow = self.outcome.text(skip=1, plies=7)
            if follow:
                long += f" The engine's continuation is {follow}, and {self._swing_tail()}."
        return [Reason("positional-error", P_CRITICAL - 25, short, long)]

    def _shut_in_by(self, r: chess.Move) -> str:
        """10.Bxa7? b6: the piece that just moved is attacked and has no safe
        square left (even if it is defended for now)."""
        sq = self.move.to_square
        if self.piece_type not in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN) or self.after.is_capture(r):
            return ""
        after_r = self.after.copy(stack=False)
        after_r.push(r)
        if after_r.is_check() or after_r.piece_at(sq) is None or not after_r.attackers(self.opp, sq):
            return ""
        escapes = [m for m in after_r.legal_moves if m.from_square == sq]
        if any(see(after_r, m) >= 0 for m in escapes):
            return ""
        before = with_turn(self.after, self.me)
        if before is None or not any(see(before, m) >= 0 for m in before.legal_moves if m.from_square == sq):
            return ""  # it was already stuck: not what the reply does
        return f"shuts in {piece_at(self.after, sq)}: it has no safe square left"

    def _trades_back(self, r: chess.Move) -> bool:
        """The reply recaptures no more than this capture took: 7...Qxd1+ 8.Rxd1 is
        a trade, not "wins a queen"."""
        if not self.captured or not self.after.is_capture(r):
            return False
        taken = captured_piece_type(self.after, r)
        if r.to_square != self.move.to_square:
            # 16.Nxd7 Bxb3: queens traded on two squares (but 38.Kxf4 Rxh3 takes a second pawn).
            return (taken == self.captured and value(taken) >= 5
                    and self.history.last_capture_square != self.move.to_square)
        return value(taken) <= value(self.captured)

    def _hole_reason(self) -> Optional[Reason]:
        """A pawn move that gives up control of a square for good, which an
        enemy piece then occupies in the engine's line."""
        if self.piece_type != chess.PAWN or self.captured:
            return None
        holes = [sq for sq in _candidate_holes(self.move, self.me)
                 if _pawn_can_cover(self.board, sq, self.me) and not _pawn_can_cover(self.after, sq, self.me)]
        if not holes:
            return None
        o = self.outcome
        for i in range(1, min(len(o.moves), 7), 2):
            m = o.moves[i]
            board_i = o.board_at(i)
            if m.to_square in holes and board_i.piece_type_at(m.from_square) not in (chess.PAWN, chess.KING):
                sq = chess.square_name(m.to_square)
                piece = PIECE_NAMES[board_i.piece_type_at(m.from_square)]
                self.tag("creates-hole")
                return Reason(
                    "creates-hole", P_CRITICAL - 20,
                    sentence(f"{self.say('gives', f'up control of {sq} for good')} — {self.v.poss(self.opp)} {piece} "
                             f"settles there"),
                    sentence(f"{self.ref} gives up control of {sq} for good: {self._no_pawn_of(self.me)} can "
                             f"ever attack that square again, so it becomes a safe post for {self.v.poss(self.opp)} "
                             f"pieces. The engine's line shows it: {o.text(skip=1, plies=i + 1)}"))
        return None

    def _no_pawn_of(self, color: chess.Color) -> str:
        """"no white pawn" / "none of your pawns" ("no of your pawn" read wrong)."""
        if self.v.is_you(color):
            return "none of your pawns"
        return f"no {'white' if color == chess.WHITE else 'black'} pawn"

    def _swing_tail(self) -> str:
        """How the balance shifts after an error: "Black takes over" /
        "White's advantage shrinks" / "the position is level"."""
        e_before, e_after = self.ctx.e_best, expected_score(self.ctx.played_score)
        side, band = eval_band(self.ctx.eval_after)
        if band == "equal":
            return f"{self.v.poss(self.me)} advantage is gone" if e_before >= 0.6 else "the position is level"
        if side == self.me:
            return f"{self.v.poss(self.me)} advantage shrinks"
        if e_before <= 0.4:
            return f"{self.v.poss(self.opp)} advantage grows"
        return f"{self.side(self.opp)} {self.verb(self.opp, 'takes', 'take')} over"

    def _bad_trade_reason(self, r: chess.Move) -> Optional[Reason]:
        """The move starts a trade that helps the opponent."""
        after_r = self.after.copy(stack=False)
        after_r.push(r)
        r_ref = self.ref_after(r)
        mover, victim = self.piece_word, PIECE_NAMES[self.captured]
        what = f"trading {mover}s" if mover == victim else f"giving up {a_or_an(mover)} for {a_or_an(victim)}"
        notes = []
        if self.piece_type == chess.BISHOP and self.captured == chess.KNIGHT and len(self.board.pieces(chess.BISHOP, self.me)) == 2:
            notes.append(f"{self.side(self.opp)} {self.verb(self.opp, 'is', 'are')} left with the bishop pair")
        r_piece = self.after.piece_type_at(r.from_square)
        if r_piece == chess.PAWN:
            before = pawn_structure(self.after, self.opp)
            after = pawn_structure(after_r, self.opp)
            opened = [f for f in range(8) if file_state(after_r, f, self.opp) != "closed"
                      and file_state(self.after, f, self.opp) == "closed"]
            rooks = after_r.pieces(chess.ROOK, self.opp) or after_r.pieces(chess.QUEEN, self.opp)
            if opened and rooks:  # 50.bxa3?? in a king and pawn ending: there are no rooks to use the file
                notes.append(f"the {chess.FILE_NAMES[opened[0]]}-file opens for {self.v.poss(self.opp)} rooks")
            elif len(after.doubled) > len(before.doubled):
                notes.append(f"{self.v.poss(self.opp)} pawns are doubled, but that matters less here")
        if not notes:
            return None
        follow = self.outcome.text(skip=2, plies=6)
        long = f"{self.ref} is not a good trade: after {r_ref}"
        long += f", {join_list(notes)}" if notes else f" {self.side(self.opp)} {self.verb(self.opp, 'is', 'are')} comfortable"
        if follow:
            long += f". The engine continues {follow}"
        self.tag("bad-trade")
        short = sentence(f"{capitalize(what)} here helps {self.side(self.opp)}" + (f": {notes[0]}" if notes else ""))
        return Reason("bad-trade", P_CRITICAL - 25, short, sentence(long))

    def _refutation_threat(self, r: chess.Move) -> str:
        reply = self.ctx.reply_line
        if (self.after.is_capture(r) and reply is not None and len(reply.pv) > 1
                and reply.pv[1].to_square == r.to_square):
            return ""  # the capture is simply recaptured; its "threat" is to keep the piece
        threat_line = self.parent.threat_after(self.after, r)
        if threat_line is None:
            return ""
        r_after = self.after.copy()
        r_after.push(r)
        reply = self.ctx.reply_line
        baseline = expected_score(reply.pov(self.opp)) if reply is not None else 0.5
        info = make_threat(r_after, threat_line, self.opp, baseline)
        if info is not None and info.real:
            return f"threatens {info.threat()}"
        return ""

    def _refutation_clauses(self, r: chess.Move) -> list[str]:
        clauses = []
        sac = find_sacrifice(self.after, r)
        reply = self.ctx.reply_line
        if sac is not None and reply is not None and reply.move == r:
            # 4...Nxe4 5.Nxe4 d5 (the fork trick) wins the piece back at once: no sacrifice.
            o = play_line(self.after, list(reply.pv)[:QUICK + 1], self.opp, max_plies=QUICK + 1)
            if len(o.moves) >= 3 and o.material_by(len(o.moves)) >= 0:
                sac = None
        if sac is not None:
            clauses.append(f"sacrifices the {PIECE_NAMES[sac.piece_type]} to break through")
        threat_clause = self._refutation_threat(r)
        if threat_clause:
            clauses.append(threat_clause)
        for c in _purpose_clauses(self.after, r, self.v, line=self.ctx.reply_line, history=self._reply_history()):
            if c.startswith(("wins", "captures", "gives up", "trades", "recaptures", "takes back")) and not c.startswith("wins back"):
                continue
            if threat_clause and c.startswith(("forks", "attacks", "skewers")):
                continue
            if c == "gives check" and clauses:
                continue
            clauses.append(c)
        king_note = self._own_king_exposed(r)
        if king_note:
            clauses.append(king_note)
        clauses.sort(key=lambda c: c == "gives check")
        return _unique(clauses)

    def _own_king_exposed(self, r: chess.Move) -> str:
        """The refutation itself hits a king that is stuck in the center: it
        gives check, or adds an attacker on the king or opens a central file,
        while the king can't simply castle away. Only with the opponent's
        queen on the board (not after a queen trade); an endgame king belongs
        in the center."""
        after_r = self.after.copy(stack=False)
        after_r.push(r)
        king = after_r.king(self.me)
        if (king is None or castled_side(after_r, self.me) is not None or chess.square_file(king) not in (2, 3, 4, 5)
                or not after_r.pieces(chess.QUEEN, self.opp) or self.after.piece_type_at(r.to_square) == chess.QUEEN):
            return ""
        if after_r.is_check():
            return f"exposes {self.v.poss(self.me)} uncastled king"
        if after_r.has_castling_rights(self.me):
            return ""

        def pressure(b: chess.Board) -> tuple[int, int]:
            return len(b.attackers(self.opp, king)), sum(file_state(b, f, self.me) != "closed" for f in (3, 4))

        hits, files = pressure(after_r)
        old_hits, old_files = pressure(self.after)
        if files and hits + files >= 2 and (hits > old_hits or files > old_files):
            return f"exposes {self.v.poss(self.me)} uncastled king"
        return ""

    def _best_move_clauses(self, force_threat: bool = False, move: Optional[chess.Move] = None,
                           line: Optional[EngineLine] = None, outcome=None, value: Optional[float] = None) -> list[str]:
        """Why the engine's move (or ``move``, with its ``line``, ``outcome`` and
        expected ``value``) is good."""
        ctx = self.ctx
        best_move = move or ctx.best_move
        best_line = line if move else ctx.best_line
        best_outcome = outcome if move else self.best_outcome
        e_best = value if move else ctx.e_best
        faced = self.faced if (self.faced and self.faced.significant
                               and (self.threat_persists(self.faced)
                                    or (self.faced.mate_in is not None and self.being_mated))) else None
        clauses = _purpose_clauses(self.board, best_move, self.v, line=best_line, outcome=best_outcome,
                                   faced=faced, history=self.history)
        if (self.captured and self.board.is_capture(best_move) and best_move.to_square == self.move.to_square
                and self.board.piece_type_at(best_move.from_square) != self.piece_type):
            other = PIECE_NAMES[self.board.piece_type_at(best_move.from_square)]
            verb = "recaptures" if self.history.last_capture_square == self.move.to_square else "captures"
            same_haul = self.see_value >= 1 and see(self.board, best_move) >= 1
            clauses = [f"{verb} with the {other} instead"] + [
                c for c in clauses if not c.startswith(("captures", "recaptures", "takes back", "wins back"))
                and not (same_haul and c.startswith(("wins a", "wins the", "grabs")))]
        # 7.e5?! "7.Bg5 was stronger: it develops the bishop": the point of 7.Bg5 is the threat on the
        # queen, so look for it even on a small loss when all we have is a static clause.
        only_static = all(c.startswith(_WEAK_CLAUSES + ("protects",)) for c in clauses)
        if ((force_threat or ctx.loss >= 0.1 or (ctx.loss >= 0.05 and only_static))
                and not any("threat" in c or "mate" in c for c in clauses)):
            threat_line = self.parent.threat_after(self.board, best_move)
            if threat_line is not None:
                after_best = self.board.copy()
                after_best.push(best_move)
                info = make_threat(after_best, threat_line, self.me, e_best)
                if info is not None and info.real and not _mutual_trade(info):
                    clauses = [c for c in clauses if not c.startswith(("forks", "attacks"))]
                    clauses.insert(0 if force_threat else len(clauses), f"threatens {info.threat()}")
        shared = {_clause_key(c) for c in _purpose_clauses(self.board, self.move, self.v, history=self.history)}
        clauses = [c for c in clauses if _clause_key(c) not in shared]
        # 10.Bxa7? "10.O-O threatens to win a pawn with 11.Bxa7": the threat is the mistake itself.
        played = re.compile(r"\d+\.(?:\.\.)?" + re.escape(self.ctx.san.rstrip("+#")) + r"(?![\w=])")
        clauses = [c for c in clauses if not ("threat" in c and played.search(c))]
        if best_outcome is not None and best_outcome.gain(quick=QUICK) <= self.outcome.gain(quick=QUICK):
            clauses = [c for c in clauses if not c.startswith(("wins a", "wins the", "wins two", "wins back"))]
        return _rank_clauses(_unique(clauses))

    # =========================================================================
    # Composition
    # =========================================================================
    def _finish(self, reasons: list[Reason], negative: bool) -> Explanation:
        ctx = self.ctx
        reasons = _dedupe(sorted(reasons, key=lambda r: -r.priority))
        primary = reasons[0] if reasons else Reason("quiet", 0, "", "")
        parts: list[str] = []
        opening_reason = next((r for r in reasons if r.key == "opening"), None)
        opening = ctx.opening.name if (opening_reason and ctx.opening) else ""

        if negative:
            label = LABELS[ctx.classification].lower()
            intent = self._intent() if primary.key not in ("bad-capture", "hangs-piece", "missed-chance") else ""
            parts.append(f"{self.ref} {intent}, but it is {a_or_an(label)}" if intent else f"{self.ref} is {a_or_an(label)}")
            parts.append(primary.long)
            for r in reasons[1:3]:
                if r.priority >= P_CRITICAL - 25:
                    parts.append(r.long)
            if (primary.key not in ("bad-capture", "hangs-piece", "missed-chance", "ignores-threat", "missed-recapture")
                    and not any(t.startswith("missed") for t in self.tags)):
                parts.append(self._obvious_reply_text())
            parts.append(self._line_end_threat_text())
            parts.append(self._better_block())
            break_note = self._break_note(" ".join(parts))
            if break_note is not None:
                reasons.append(break_note)
                parts.append(break_note.long)
            parts.append(self._eval_change_text())
            warnings = [r for r in reasons[1:] if r.key in _WARNING_KEYS and r.long not in parts]
            plus = [r for r in reasons[1:] if r.key in _PLUS_KEYS
                    and not (intent.startswith("develops") and r.key == "development")
                    and not (intent == "castles" and r.key == "castling")]
            if warnings:
                parts.append(warnings[0].long)
            # No "On the plus side" in an error's card: praise next to the label reads as a
            # contradiction ("12.Rg1?! ... rooks belong on open files").
        else:
            if opening_reason and ctx.classification == "book":
                parts.append(opening_reason.long)
            parts.append(primary.long)
            budget = 2
            for r in reasons[1:]:
                if budget == 0:
                    break
                if r.key == "opening" or r.priority < P_INFO + 5:
                    continue
                if r.long:
                    parts.append(r.long)
                    budget -= 1
            if opening_reason and ctx.classification != "book":
                parts.append(opening_reason.long)
            footnotes = [r for r in reasons[1:] if r.key in _WARNING_KEYS]
            if footnotes and footnotes[0].long not in parts:
                parts.append(footnotes[0].long)
            if (ctx.classification in ("excellent", "good") and ctx.best_move and not ctx.is_best
                    and "slower-mate" not in self.tags):
                parts.append(self._alternative_text())
            if not self.after.is_checkmate() and not self.after.is_stalemate() and primary.key != "no-defense":
                # Only say where the game stands when this move changed the verdict.
                if eval_band(ctx.eval_before) != eval_band(ctx.eval_after):
                    parts.append(f"Now {describe_eval(ctx.eval_after, self.v)}.")
        long = _drop_repeated_check(_compose(parts, self.ref))
        shown = [primary] + [r for r in reasons[1:] if r.long and r.long in parts]
        shapes = board_shapes(shown)
        human_line, human_line_uci, human_note = self._human_line()
        find = self._hard_find() if not negative else None
        lens = self._hard_find_text(find) if find else self._level_lens_text()
        # The note is for errors, where the engine line is quoted; the line itself is always in the report.
        long = " ".join(t for t in (long, human_note if negative else "", lens) if t)

        best_san = best_line = ""
        best_plies = line_plies = 0
        # A move labelled "Best" is as good as the engine's choice: no "Better" line.
        if ctx.best_move and not ctx.is_best and ctx.classification != "best":
            best_san = self.board.san(ctx.best_move)
            best_plies = self._shown_plies(self.board, ctx.best_line.pv, self.me)
            best_line = format_line(self.board, list(ctx.best_line.pv)[:best_plies])
        line = ""
        if ctx.reply_line:
            line_plies = self._shown_plies(self.after, ctx.reply_line.pv, self._line_side())
            line = format_line(self.after, list(ctx.reply_line.pv)[:line_plies])
        short = primary.short
        if ctx.classification == "book" and opening and primary.key != "opening":
            short = f"{opening}: {short}"
        if find:
            short = f"{sentence(short)} {sentence(f'Few {self.parent.players_at(self.me)} would find it')}".strip()
        return Explanation(short=sentence(short), long=long, tags=list(self.tags), line=line,
                           best=best_san, best_line=best_line, opening=opening, side_lines=list(self.side_lines),
                           human_line=human_line, human_line_uci=human_line_uci, human_note=human_note,
                           played_probability=self._played_probability(), better=self.better,
                           line_plies=line_plies, best_line_plies=best_plies, shapes=shapes)

    # -- how much of a line to show -------------------------------------------------------
    LINE_PLIES = 10
    ONLY_DEPTH = 10          # the only-move check: a quick search, as for a threat

    def _line_side(self) -> chess.Color:
        """Whose idea the line after the move is: the opponent's punishment
        after an error, otherwise the mover's follow-up."""
        return self.opp if self.ctx.classification in NEGATIVE else self.me

    def _shown_plies(self, start: chess.Board, pv, side: chess.Color) -> int:
        """How much of a line to show, like a puzzle: the first move and the
        reply, then on while ``side`` (whose idea it is) has only one good
        move, and at least until the point is made (the material it wins is
        taken, or the mate).  What the engine plays after that is a guess at
        quiet moves, not part of the idea."""
        pv = list(pv)[:self.LINE_PLIES]
        point = point_plies(play_line(start, pv, side, max_plies=len(pv)))
        depth = min(self.ONLY_DEPTH, getattr(getattr(self.parent.engine, "settings", None), "depth", self.ONLY_DEPTH))
        board = start.copy(stack=False)
        end = 0
        for i, move in enumerate(pv):
            if move not in board.legal_moves:
                break
            if i >= 2 and i >= point and board.turn == side and not self._only_move(board, move, depth):
                break
            board.push(move)
            end = i + 1
        return end

    def _only_move(self, board: chess.Board, move: chess.Move, depth: int) -> bool:
        """Whether ``move`` is the only good move (the second-best is worse by
        ONLY_GAP or more), as in a puzzle."""
        if board.legal_moves.count() == 1:
            return True
        engine = self.parent.engine
        if engine is None:
            return False
        top = engine.analyse(board, multipv=2, depth=depth)
        if len(top) < 2 or top[0].move != move:
            return False
        return expected_score(top[0].pov(board.turn)) - expected_score(top[1].pov(board.turn)) >= ONLY_GAP

    # -- human model --------------------------------------------------------------------
    def _played_probability(self) -> Optional[float]:
        human = self.parent.human
        if human is None:
            return None
        predictions = human.predict(self.board)
        return round(probability_of(predictions, self.move), 3) if predictions else None

    def _level_lens_text(self) -> str:
        """How the move looks at the reader's level: a common error, or a find."""
        human, ctx = self.parent.human, self.ctx
        p = self._played_probability()
        if human is None or p is None or ctx.classification in ("book", "forced"):
            return ""
        if ctx.classification in NEGATIVE and p >= 0.35:
            return sentence(f"{percent(p)} of {self.parent.players_at(self.me)} would play {self.ref} here, "
                            "so this is a common slip")
        if ctx.classification in ("best", "great", "brilliant") and p <= 0.08:
            return sentence(f"Only {percent(p)} of {self.parent.players_at(self.me)} would find {self.ref}")
        return ""

    # A hard find: a (nearly) best move that few players at the mover's level
    # would play, while the moves they do play are clearly worse.  It becomes a
    # key moment; the move keeps its engine label (Best, Great move, ...).
    FIND_MAX_P = 0.15       # at most this share of players at the level play it
    FIND_HUMAN_LOSS = 0.10  # what the moves they play give up, on average (expected score)
    FIND_TOP_LOSS = 0.10    # and what their most popular move gives up
    FIND_MASS = 0.90        # the moves looked at: the likeliest, until they cover this share
    FIND_MIN_Q = 0.03       # ... each played by at least this share

    def _hard_find(self) -> Optional[tuple[float, chess.Move, float, EngineLine]]:
        """(the share who would play the move, their most popular move, its
        share, its line) when the move is a hard find, else None."""
        ctx, human, engine = self.ctx, self.parent.human, self.parent.engine
        if (human is None or engine is None or ctx.classification in NEGATIVE
                or ctx.classification in ("book", "forced") or ctx.loss >= 0.02 or ctx.e_played < 0.30
                or self.after.is_checkmate() or self.after.is_stalemate() or is_recapture(ctx)):
            return None
        if self.board.is_capture(self.move):
            captured = captured_piece_type(self.board, self.move)
            if captured and see(self.board, self.move) >= value(captured) >= 3:
                return None  # simply taking a free piece
        predictions = human.predict(self.board)
        p = probability_of(predictions, self.move) if predictions else 1.0
        if p > self.FIND_MAX_P:
            return None
        rows, mass = [], 0.0   # (move, share, the mover's expected score after it, its line)
        for move, q in predictions:
            if mass >= self.FIND_MASS or q < self.FIND_MIN_Q:
                break
            mass += q
            if move == self.move:
                rows.append((move, q, ctx.e_played, None))
                continue
            line = ctx.line_for(move) or self.parent.line_for(self.board, move)
            if line is not None:
                rows.append((move, q, expected_score(line.pov(self.me)), line))
        if not rows or rows[0][0] == self.move or rows[0][3] is None:
            return None
        human_value = sum(q * v for _, q, v, _ in rows) / sum(q for _, q, _, _ in rows)
        common, common_p, common_value, common_line = rows[0]
        if (human_value >= 0.90 or ctx.e_played - human_value < self.FIND_HUMAN_LOSS
                or ctx.e_played - common_value < self.FIND_TOP_LOSS):
            return None
        self.tag("hard-find")
        return p, common, common_p, common_line

    def _hard_find_text(self, find: tuple[float, chess.Move, float, EngineLine]) -> str:
        """For example: Only 8% of players at your level would find 18.Bh3.
        Most would play 18.Qa6+, after which White would only be clearly better."""
        p, common, common_p, line = find
        players = self.parent.players_at(self.me)
        # No share for a mating check or capture: the model's numbers for rare tactics are unverified.
        if self.mating and (self.board.is_capture(self.move) or self.board.gives_check(self.move)):
            first = f"Few {players} would find {self.ref}"
        else:
            first = f"Only {percent(p)} of {players} would find {self.ref}"
        who = ("Almost all of them" if common_p >= 0.90 else "Most" if common_p >= 0.60 else "Many"
               if common_p >= 0.25 else "Some" if common_p >= 0.10 else "A few")
        played, instead = rank(self.ctx.eval_after, self.me), rank(line.score, self.me)
        if instead < played:
            only = "only " if instead > 0 else ""
            then = f"after which {self.side(self.me)} would {only}be {level_word(instead)}"
            then += f" instead of {level_word(played)}"
        else:
            then = "which is clearly weaker"
        return " ".join((sentence(first), sentence(f"{who} would play {move_ref(self.board, common)}, {then}")))

    def _human_line(self) -> tuple[str, list, str]:
        """The engine line follows the engine's best move at every step, but a
        player would not always play it.  Where the move people prefer is
        nearly as good, show that line, and call the engine's move the
        "toughest defence" (or the strongest continuation)."""
        human, reply, engine = self.parent.human, self.ctx.reply_line, self.parent.engine
        if (human is None or engine is None or reply is None or not reply.pv or self.being_mated or self.mating
                or self.ctx.classification in ("book", "forced")):
            return "", [], ""
        negative = self.ctx.classification in NEGATIVE
        defender = self.me if negative else self.opp
        board = self.after.copy()  # with its moves, for Maia-3's history
        pv = list(reply.pv)
        for idx in range(min(len(pv), 2)):   # the immediate reply and the answer to it
            if pv[idx] not in board.legal_moves:
                return "", [], ""
            predictions = human.predict(board)
            if not predictions:
                return "", [], ""
            likely, p = predictions[0]
            if likely != pv[idx] and p >= 0.40:
                mover = board.turn
                line = self.parent.line_for(board, likely)
                if line is None or expected_score(line.pov(mover)) < expected_score(reply.pov(mover)) - 0.05:
                    return "", [], ""  # the likely move is clearly worse: that is the obvious-reply case
                moves = pv[:idx] + list(line.pv)
                moves = moves[:self._shown_plies(self.after, moves, self._line_side())]
                engine_ref = move_ref(board, pv[idx])
                likely_ref = move_ref(board, likely)
                kind = "toughest defence" if mover == defender else "strongest continuation"
                note = sentence(f"{percent(p)} of {self.parent.players_at(mover)} would play {likely_ref}; "
                                f"the engine's {kind} is {engine_ref}")
                self.tag("human-line")
                return format_line(self.after, moves), [m.uci() for m in moves], note
            board.push(pv[idx])
        return "", [], ""

    def _obvious_reply_text(self) -> str:
        """"Why not the obvious reply?"  The line shown after a mistake is the
        opponent's best *defence*; the reply a person would reach for first is
        often not it.  Candidates are the rule-based natural replies (taking
        back, taking the checking piece) and, with a human model, the moves
        people of that rating actually play.  Search them and say so when one
        fails."""
        reply, engine = self.ctx.reply_line, self.parent.engine
        if reply is None or engine is None or len(reply.pv) < 2 or self.being_mated or self.mating:
            return ""
        shown = expected_score(reply.pov(self.me))
        pv = list(reply.pv)
        board = self.after.copy()
        if pv[0] not in board.legal_moves:
            return ""
        board.push(pv[0])  # now the defender (the player who erred) is to move
        return self._failing_natural_reply(board, pv, 1, shown)

    # A losing reply is worth refuting only if people would actually play it:
    # at least "many" players at the level (the wording ladder's 25%), or the
    # single most popular reply when nothing reaches that.
    NATURAL_MIN_P = 0.25
    NATURAL_TOP_MIN_P = 0.15

    def _likely_enough(self, predictions: list, move: chess.Move, p: float) -> bool:
        return p >= self.NATURAL_MIN_P or (p >= self.NATURAL_TOP_MIN_P and predictions[0][0] == move)

    def _failing_natural_reply(self, board: chess.Board, pv: list, idx: int, shown: float) -> str:
        """``board`` is the position before ``pv[idx]``, the engine's defence.
        Return the sentence about a natural reply that fails, or "".  With a
        human model, a reply (rule-based ones too) is only refuted when people
        at the level are reasonably likely to play it."""
        candidates: list[tuple[chess.Move, Optional[float]]] = []
        human = self.parent.human
        predictions = human.predict(board) if human is not None else []
        candidates += [(move, p) for move, p in predictions if self._likely_enough(predictions, move, p)][:3]
        if idx == 1 and not predictions:  # a model already says which natural replies people play
            candidates += [(move, None) for move in self._natural_replies(board, pv[0])]
        for move, p in candidates:
            if move == pv[idx]:
                continue
            line = self.parent.line_for(board, move)
            if line is None:
                continue
            if expected_score(line.pov(self.me)) > shown - 0.05:
                continue  # about as good as the engine's own choice: nothing to warn about
            moves = list(line.pv)[:5]
            self.side_lines.append((board.fen(), self.ctx.index + 2 + idx, [m.uci() for m in moves]))
            self.tag("obvious-reply")
            text = format_line(board, moves)
            if p is not None and human is not None:
                return sentence(f"{percent(p)} of {self.parent.players_at(board.turn)} would answer "
                                f"{move_ref(board, move)}, "
                                f"but it fails: {text} ({format_score(line.score)})")
            how = "Taking back" if move.to_square == pv[0].to_square else "Taking the checking piece"
            return sentence(f"{how} looks natural but fails: {text} ({format_score(line.score)})")
        return ""

    def _natural_replies(self, board: chess.Board, refutation: chess.Move) -> list[chess.Move]:
        """The replies a person tries first: out of check, take the checking
        piece; after a capture, take back (cheapest piece first)."""
        legal = list(board.legal_moves)
        if board.is_check():
            checkers = list(board.checkers())
            taking = [m for m in legal if len(checkers) == 1 and m.to_square == checkers[0]]
            taking.sort(key=lambda m: value(board.piece_type_at(m.from_square)))
            return taking[:2]
        if self.after.is_capture(refutation):
            back = [m for m in legal if m.to_square == refutation.to_square]
            back.sort(key=lambda m: value(board.piece_type_at(m.from_square)))
            return back[:2]
        return []

    def _line_end_threat_text(self) -> str:
        """Where the quoted line stops, what is about to happen?  One null-move
        search explains the number when nothing is won inside the line itself
        (``6.Ng5`` threatens ``7.Ne6+``, forking king and queen)."""
        reply = self.ctx.reply_line
        if reply is None or self.parent.engine is None or self.being_mated or {"threat", "forced-mate"} & set(self.tags):
            return ""
        moves = list(reply.pv)[:4]
        if len(moves) < 2:
            return ""
        end = self.after.copy(stack=False)
        for m in moves:
            if m not in end.legal_moves:
                return ""
            end.push(m)
        last_mover = not end.turn  # the side whose move ended the quoted line
        # Only the threat of the side the card is about to favour: in an error's card the
        # punisher's, in a good move's card the mover's ("After 23...Qg4+ 24.Kh2 Bh6 25.Ne4, you
        # threaten 26.Nf6+" under your own miss confuses more than it explains).
        wanted = self.opp if self.ctx.classification in NEGATIVE else self.me
        if last_mover != wanted:
            return ""
        if end.is_check() or end.is_game_over(claim_draw=False):
            return ""
        board_before_last = self.after.copy(stack=False)
        for m in moves[:-1]:
            board_before_last.push(m)
        if board_before_last.is_capture(moves[-1]):
            return ""  # an exchange is still in progress
        t = make_threat(end, self.parent.engine.threat(end), last_mover, expected_score(reply.pov(last_mover)))
        if t is None or not t.significant:
            return ""
        if t.mate_in is None and t.gain < 2:
            return ""  # only threats worth about 1.5 pawns or more
        self.tag("line-end-threat")
        shown = format_line(self.after, moves)
        return sentence(f"After {shown}, {self.side(last_mover)} {self.verb(last_mover, 'threatens', 'threaten')} {t.threat()}")

    def _better_move_text(self, move: Optional[chess.Move] = None, line: Optional[EngineLine] = None) -> str:
        """"Better was ...": the engine's move, or ``move`` with its ``line``."""
        ctx = self.ctx
        if move is None:
            if ctx.best_move is None or ctx.best_move == self.move:
                return ""
            if any(t in self.tags for t in ("missed-win", "missed-mate", "missed-recapture", "wrong-recapture", "misses-pawn-run",
                                            "missed-chance")):
                return ""  # the primary reason already explains the better move
            best_move, best_line, outcome, value, score = ctx.best_move, ctx.best_line, None, None, ctx.eval_before
        else:
            best_move, best_line, score = move, line, line.score
            outcome = play_line(self.board, list(line.pv), self.me, max_plies=LONG + 2)
            value = expected_score(line.pov(self.me))
        best_ref = move_ref(self.board, best_move)
        clauses = self._best_move_clauses(move=move, line=best_line, outcome=outcome, value=value)
        # "Better was 41...Rb2+, which gives check" / "50...Re2+, which takes the open e-file": a static
        # feature is not why the move is better. Keep real reasons; with none left, say what it avoids.
        clauses = [c for c in clauses if not c.startswith(_STATIC_BETTER)]
        if self._allows_mate or not self._early_enough_to_develop:
            # 24.Kd3?? allows mate: "Better was 24.Nd2, which develops the knight" misses the point.
            clauses = [c for c in clauses if not c.startswith(("develops", "castles"))]
        if not clauses:
            avoided = self._avoids_refutation_clause(best_move, value if value is not None else ctx.e_best)
            clauses = [avoided] if avoided else []
        text = f"Better was {best_ref}" + (f", which {join_list(clauses[:2])}" if clauses else "")
        text += f" ({format_score(score)})"
        if not clauses:
            idea = self._follow_up_idea(best_line)
            if idea:
                text += f", with the idea {idea}"
        return text + "."

    # -- a better move the player could find ------------------------------------------
    MAX_OPTIONS = 5
    MAX_EXTRA_SEARCHES = 3   # likely moves outside the engine's lines get a search of their own
    ROUTE_STEPS = 3          # puzzle steps followed after the move
    ROUTE_DEPTH = 14

    def _better_block(self) -> str:
        """"Better was ...", choosing a move the player could find (see
        findable.py); without a human model, the engine's move."""
        default = self._better_move_text()
        human, ctx = self.parent.human, self.ctx
        if (not default or human is None or self.parent.engine is None
                or (ctx.best_score.is_mate() and ctx.best_score.mate() > 0)):
            return default  # a forced mate is always the move to show
        options = self._findable_options()
        if not options:
            return default
        level = level_of(human, self.me)
        self.better = Better(played_value=round(expected_score(ctx.played_score), 4), level=level,
                             style=DEFAULT_STYLE, text="", options=options, players=self.parent.players_at(self.me),
                             **self._better_templates(options))
        self.better.text = compose(self.better, level, DEFAULT_STYLE, self.better.players)
        self.tag("findable")
        return self.better.text

    def _better_templates(self, options: list[Option]) -> dict:
        best = max(options, key=lambda o: o.value)
        return {
            "engine_hard": f"The engine's top move is {best.ref}, but only {{pct}} of {{players}} "
                           "would find it.",
            "hard": "It is hard to find: only {pct} of {players} would play it.",
        }

    def _findable_options(self) -> list[Option]:
        ctx, engine, human = self.ctx, self.parent.engine, self.parent.human
        grid = levels_of(human)
        predictions = predict_grid(human, self.board)
        # A move below every style's bar can only ever be shown as the engine's own choice.
        bar = min(z for _, z in STYLES.values() if z > 0)
        reach = {m: max(probability_of(predictions[level], m) for level in grid) for m in self.board.legal_moves}
        lines = {line.move: line for line in ctx.lines_before if line.move is not None and line.pv}
        likely: dict[chess.Move, float] = {}
        for rows in predictions.values():
            for move, p in rows[:6]:
                if p >= bar and move not in lines and move != self.move:
                    likely[move] = max(likely.get(move, 0.0), p)
        for move in sorted(likely, key=lambda m: -likely[m])[: self.MAX_EXTRA_SEARCHES]:
            line = self.parent.line_for(self.board, move)
            if line is not None and line.pv:
                lines[move] = line
        values = {m: expected_score(line.pov(self.me)) for m, line in lines.items()}
        if ctx.best_move not in values:
            return []
        best_value, played = values[ctx.best_move], expected_score(ctx.played_score)
        floor = played + max(MIN_GAIN, 0.5 * (best_value - played))
        keep = [m for m in values if m != self.move and values[m] >= played + MIN_GAIN
                and (values[m] >= best_value - STYLES["easy"][0] or values[m] >= floor)
                and (m == ctx.best_move or reach[m] >= bar)]
        keep = sorted(keep, key=lambda m: -values[m])[: self.MAX_OPTIONS]
        if ctx.best_move not in keep:
            return []
        options = []
        for move in keep:
            line = lines[move]
            pv = list(line.pv)[:10]
            p = {level: round(probability_of(predictions[level], move), 4) for level in grid}
            options.append(Option(
                uci=move.uci(), ref=move_ref(self.board, move), value=round(values[move], 4),
                engine=move == ctx.best_move, p=p, san=self.board.san(move),
                score=format_score(ctx.eval_before if move == ctx.best_move else line.score),
                # A move too rare to pass any style's bar stays out of reach whatever follows it.
                steps=self._route(line, grid) if reach[move] >= bar else [],
                line_uci=[m.uci() for m in pv], line=format_line(self.board, pv),
                text=self._better_move_text(move, line) if move != ctx.best_move else self._better_move_text(),
                simpler=self._simpler_text(move, line),
            ))
        return options

    def _route(self, line: EngineLine, grid) -> list[Step]:
        """The moves ``line``'s first move still needs: after each best
        defence, the mover's next move while it is the only good one (the
        second-best is worse by ONLY_GAP or more), with how likely players at
        each level are to find it.  One search per step: the defence comes from
        the line (then from the previous search's line)."""
        engine, human = self.parent.engine, self.parent.human
        depth = min(self.ROUTE_DEPTH, engine.settings.depth)
        board = self.board.copy()  # with its moves: Maia-3 looks at the last few positions
        pv = list(line.pv)
        board.push(pv[0])
        steps: list[Step] = []
        for _ in range(self.ROUTE_STEPS):
            if len(pv) < 2 or pv[1] not in board.legal_moves:
                break
            after = move_ref(board, pv[1])
            board.push(pv[1])
            if board.is_game_over(claim_draw=False) or board.legal_moves.count() == 1:
                break
            top = engine.analyse(board, multipv=2, depth=depth)
            if len(top) < 2 or top[0].move is None:
                break
            if expected_score(top[0].pov(self.me)) - expected_score(top[1].pov(self.me)) < ONLY_GAP:
                break  # more than one good move: the position has opened up
            nxt = top[0].move
            ref = move_ref(board, nxt)
            steps.append(Step(
                ref=ref, after=after, uci=nxt.uci(),
                p={level: round(probability_of(rows, nxt), 4) for level, rows in predict_grid(human, board).items()},
                text=sentence(f"It only works if, after {after}, {self.v.side(self.me)} "
                              f"{self.v.verb(self.me, 'follows', 'follow')} up with {ref}, "
                              "which only {pct} of {players} find"),
            ))
            board.push(nxt)
            pv = list(top[0].pv)
        return steps

    def _simpler_text(self, move: chess.Move, line: EngineLine) -> str:
        """Offered when the best move is too hard: a simpler move that still
        keeps most of the advantage."""
        subject = self.v.side(self.me)
        see_ = self.v.verb(self.me, "doesn't see", "don't see")
        return sentence(f"If {subject} {see_} it, {move_ref(self.board, move)} is easier and still recovers most "
                        f"of the ground ({format_score(line.score)})")

    def _avoids_refutation_clause(self, best: Optional[chess.Move] = None, e_best: Optional[float] = None) -> str:
        """Why the better move (the engine's, unless given) is better when nothing
        positive can be said about it: it avoids the move that punishes the one
        played.  Checked on the board: either the punishing reply is no longer
        possible, or forcing it (one search) no longer hurts."""
        ctx, engine = self.ctx, self.parent.engine
        if best is None:
            best, e_best = ctx.best_move, ctx.e_best
        reply = ctx.reply_line
        if reply is None or reply.move is None or best is None or self.being_mated:
            return ""
        refutation = reply.move
        after_best = self.board.copy(stack=False)
        after_best.push(best)
        # The punishment takes the piece that just moved: a recapture of our own capture (12...Bxc3 13.Bxc3)
        # or a piece put en prise (3...d5 4.exd5). "12...Ng6 rules out 13.Bxc3" says nothing: the better
        # move just doesn't trade, or doesn't put the piece there.
        if refutation.to_square == self.move.to_square:
            if self.captured and not self.board.is_capture(best):
                return "avoids the trade"
            return ""
        # 14...Be6? 15.Bxg5 Qxg5 16.Nxh8: the line ends by taking the rook that 14...Rh7 moves away.
        # Name that piece, not the bishop the first move trades.
        moved = self.board.piece_type_at(best.from_square)
        if moved not in (None, chess.PAWN, chess.KING) and best.from_square in en_prise(self.board, self.me):
            b = self.after.copy(stack=False)
            for i, m in enumerate(list(reply.pv)[:4]):
                if m not in b.legal_moves:
                    break
                if i % 2 == 0 and i > 0 and m.to_square == best.from_square and b.is_capture(m):
                    return f"keeps the {PIECE_NAMES[moved]} safe"
                b.push(m)
        taken = self.after.piece_type_at(refutation.to_square) if self.after.is_capture(refutation) else None
        if taken is not None:
            if see(self.after, refutation) <= 0 and self.outcome.material_by(LONG) >= 0:
                return ""  # 28.Rxh3 Rxh3 is a trade: there was no rook to keep safe
            if refutation not in after_best.legal_moves or not after_best.is_capture(refutation):
                # The better move took the piece away (43.Ne8): "meets 43...Rd6+ with 44.Nxd6" would
                # describe a line nobody plays.
                return f"keeps the {PIECE_NAMES[taken]} safe"
        if refutation not in after_best.legal_moves:
            return f"rules out {self.ref_after(refutation)}"  # written where it is legal, so the check sign shows
        if engine is None:
            return ""
        line = self.parent.line_for(after_best, refutation)
        if line is None or expected_score(line.pov(self.me)) < e_best - 0.05:
            return ""  # the punishment would still work: don't claim otherwise
        if not self._refutation_has_point(refutation):
            return ""  # "takes the sting out of 10.b3" when nobody said what the sting is
        # 13.b3 Qxg2: the pawn is still taken for free after the better move, so it is not "kept safe";
        # the better move only makes the capture less harmful (no trapped rook).
        if (taken is not None and not self.after.gives_check(refutation) and see(after_best, refutation) <= 0
                and see(self.after, refutation) > 0):  # a trade on the first move (15.Bxg5 Qxg5) kept nothing
            return f"keeps the {PIECE_NAMES[taken]} safe"
        # Say how the threat is met rather than "takes the sting out of 20.Re1".
        if len(line.pv) >= 2 and line.pv[0] == refutation:  # the line starts with the forced refutation
            after_r = after_best.copy(stack=False)
            after_r.push(refutation)
            if line.pv[1] in after_r.legal_moves:
                return f"meets {move_ref(after_best, refutation)} with {move_ref(after_r, line.pv[1])}"
        return f"takes the sting out of {self.ref_after(refutation)}"

    def _refutation_has_point(self, r: chess.Move) -> bool:
        """Has the text a reason for the punishing reply (a threat, a tactic,
        material), so that naming it explains something?"""
        if self.after.is_capture(r) or self.after.gives_check(r):
            return True
        clauses = self._cached_refutation_clauses(r)
        return any(not c.startswith(_WEAK_CLAUSES) and not c.startswith(("castles", "develops")) for c in clauses)

    def _cached_refutation_clauses(self, r: chess.Move) -> list[str]:
        cache = self.__dict__.setdefault("_refutation_cache", {})
        if r not in cache:
            cache[r] = self._refutation_clauses(r)
        return cache[r]

    def _follow_up_idea(self, best: Optional[EngineLine]) -> str:
        """The same piece's next move in the line ("...Kc7")."""
        if not best or len(best.pv) < 3:
            return ""
        first, follow = best.pv[0], best.pv[2]
        if follow.from_square != first.to_square:
            return ""
        board = self.board.copy()
        board.push(best.pv[0])
        board.push(best.pv[1])
        if follow not in board.legal_moves:
            return ""
        return move_ref(board, follow)

    def _alternative_text(self) -> str:
        best_ref = move_ref(self.board, self.ctx.best_move)
        clauses = self._best_move_clauses()
        return f"The engine slightly prefers {best_ref}" + (f", which {join_list(clauses[:2])}" if clauses else "") + "."

    def _eval_change_text(self) -> str:
        ctx = self.ctx
        return (f"The evaluation swings from {format_score(ctx.eval_before)} to {format_score(ctx.eval_after)}: "
                f"{describe_eval(ctx.eval_after, self.v, with_score=False)}.")


# ---------------------------------------------------------------------------
# Describing an arbitrary move (for "Better was ..." and refutations)
# ---------------------------------------------------------------------------

def motif_phrase(board: chess.Board, move: chess.Move) -> str:
    """Name the main tactic a move creates: "forking the king and the rook"."""
    tactics = analyse_move(board, move)
    after = board.copy(stack=False)
    after.push(move)
    if tactics.trapped and _piece_safe(after, move.to_square):
        return f"trapping {piece_at(after, tactics.trapped[0])}"  # a trap beats a fork: it wins the piece
    if tactics.fork and _piece_safe(after, move.to_square):
        names = [_target_name(after, t) for t in tactics.fork.targets[:3]]
        return f"forking {join_list(names)}"
    if tactics.skewers:
        s = tactics.skewers[0]
        return f"skewering {_target_name(after, s.front)} and {_target_name(after, s.back)}"
    if any(after.piece_type_at(t) == chess.KING for _, t in tactics.discovered):
        return "with a discovered check"
    if tactics.discovered:
        slider, target = tactics.discovered[0]
        return f"uncovering an attack on {_target_name(after, target)} by {piece_at(after, slider)}"
    pins = [p for p in tactics.pins if after.piece_type_at(p.front) != chess.PAWN]
    if pins:
        return f"pinning {piece_at(after, pins[0].front)} to {_target_name(after, pins[0].back)}"
    if tactics.attacks_pinned:
        return f"attacking the pinned {PIECE_NAMES[after.piece_type_at(tactics.attacks_pinned[0])]}"
    if tactics.trapped:
        return f"trapping {piece_at(after, tactics.trapped[0])}"
    if tactics.removed_defenders:
        return f"removing the defender of {piece_at(after, tactics.removed_defenders[0][1])}"
    return ""


def _piece_safe(board: chess.Board, square: int) -> bool:
    """No capture of the piece on ``square`` is even-or-better for the opponent."""
    for m in board.generate_legal_captures(to_mask=chess.BB_SQUARES[square]):
        if see(board, m) >= 0:
            return False
    return True


def _pawns_only(gain_text: str) -> bool:
    return gain_text in ("wins a pawn", "wins two pawns")


def _pawns(score: chess.engine.Score) -> float:
    """A mover's-view score in pawns (mates count as a lot)."""
    if score.is_mate():
        return 100.0 if score.mate() > 0 else -100.0
    return score.score() / 100


def _early_haul(o: LineOutcome, won: int) -> int:
    """The material to describe for a line that wins ``won``: the first point where
    (nearly) all of it is in.  14.Bg4 Qxg4 15.hxg4 wins the queen for the bishop;
    counting to ply 11 adds pawn trades and gives "the queen for two pawns"."""
    for k in (3, QUICK, LONG):
        if o.material_by(k) >= max(2, won - 1):
            return o.material_by(k)
    return won


def _trade_back_clause(board: chess.Board, move: chess.Move, history: History,
                       outcome: Optional[LineOutcome]) -> str:
    """A capture that answers the opponent's capture on another square: 16...Nxe5
    17.Bxd8 trades queens ("wins back the queen"), and 16.Bxe7 Nxe5 17.Bxd8 Raxd8
    leaves the material level ("wins the material back").  Empty otherwise."""
    captured = captured_piece_type(board, move)
    if not captured or history.last_captured is None or history.before_capture is None:
        return ""
    if history.last_capture_square == move.to_square or value(captured) < 3:
        return ""
    if history.answered_mine:
        return ""  # 16...Nxe2+ 17.Qxe2 Qxf4: a trade, then a fresh win, not material "won back"
    if captured == history.last_captured:
        return f"wins back the {PIECE_NAMES[captured]}"
    now = balance(board, board.turn)
    if outcome is None or now >= history.before_capture or see(board, move) <= 0:
        return ""  # 16.Nxc6 bxc6 is a trade of its own
    if now + outcome.material_by(LONG) == history.before_capture:
        return "wins the material back"
    return ""


def _checking_capture_goes_on(outcome: LineOutcome) -> bool:
    """The mover's second move captures with check, and the same piece captures again on its
    next move (3...Qh4+ 4.Ke2 Qxe4+ 5.Kf2 Qxf5+, or 4.g3 Qxe4+ 5.Qe2 Qxh1): one haul, counted to
    the end."""
    moves = outcome.moves
    if len(moves) < 5 or not outcome.board_at(2).is_capture(moves[2]) or not outcome.board_at(3).is_check():
        return False
    return moves[4].from_square == moves[2].to_square and outcome.board_at(4).is_capture(moves[4])


def _has_pieces(board: chess.Board, color: chess.Color) -> bool:
    """Does ``color`` have a knight, bishop, rook or queen?  An "outpost" only
    matters against pieces: with king and pawns left (57...Bd4) it means nothing."""
    return any(board.pieces(pt, color) for pt in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN))


def _purpose_clauses(
    board: chess.Board,
    move: chess.Move,
    voice: Voice,
    line: Optional[EngineLine] = None,
    outcome: Optional[LineOutcome] = None,
    faced: Optional[ThreatInfo] = None,
    history: Optional[History] = None,
) -> list[str]:
    """Verb phrases describing what ``move`` achieves, most important first:
    ["wins a pawn", "develops the knight", ...].  ``faced`` is a threat that
    should be mentioned if the move stops it."""
    me = board.turn
    after = board.copy(stack=False)
    after.push(move)
    clauses: list[str] = []
    piece_type = board.piece_type_at(move.from_square)
    piece = PIECE_NAMES[piece_type]
    history = history or History()
    if after.is_checkmate():
        return ["is checkmate"]
    if outcome is None and line is not None:
        outcome = play_line(board, list(line.pv), me)
    if line is not None:
        score = line.pov(me)
        if score.is_mate() and score.mate() > 0:
            clauses.append(f"forces mate in {score.mate()}")
    captured = captured_piece_type(board, move)
    trade_back = _trade_back_clause(board, move, history, outcome) if captured else ""
    if captured and history.last_capture_square == move.to_square:
        clauses.append(f"recaptures with the {piece}")
    elif captured and balance(after, me) > balance(board, me) and \
            any(b == balance(after, me) for b in history.recent_balances):
        clauses.append(f"wins back the {PIECE_NAMES[captured]}")
    elif trade_back:
        clauses.append(trade_back)
    elif outcome is not None and not clauses:
        quick = 1 if captured else 3
        kept = outcome.gain(quick=quick)
        if captured and kept < 1 and outcome.gain(quick=QUICK) >= 2:
            # 10.Nxe5 Nxe5 11.Qh5+ and 12.Qxe5: not "trades knights" but a won piece.
            quick = QUICK
            kept = outcome.gain(quick=quick)
        elif (not captured and kept >= 1 and _checking_capture_goes_on(outcome)
              and outcome.gain(quick=QUICK) > kept):
            # 3...Qh4+ 4.g3 Qxe4+ 5.Qe2 Qxh1: the capture checks and the haul goes on.
            quick = QUICK
            kept = outcome.gain(quick=quick)
        if kept >= 1:
            # 24.Nxd5 takes the queen but 24...Nxd3 takes ours back: describe what is kept,
            # not "wins the queen for a knight".
            first, soon = outcome.material_by(quick), outcome.material_by(QUICK)
            # 14.Bxe4 dxe4 15.Ne5 ... 16.Nxe4 takes a knight but keeps a pawn: "wins a pawn", not "a knight".
            target = first if soon >= max(first - 3, first // 2 + 1) else max(1, min(kept, soon))
            plies, needs_settle = outcome.decisive(target)
            gained, lost = outcome.transaction(plies, needs_settle)
            what = outcome.describe(plies, needs_settle)
            capture_squares = [m.to_square for i, m in enumerate(outcome.moves[:plies]) if i % 2 == 0 and i > 0]
            if (not captured and history.last_capture_square is not None
                    and history.last_capture_square in capture_squares):
                clauses.append(f"keeps the recapture on {chess.square_name(history.last_capture_square)} for later")
            elif what and (captured or not lost):
                clauses.append(what)
    motif = motif_phrase(board, move)
    if motif:
        clauses.append(_motif_to_clause(motif))
    if faced is not None and not _threat_still_works(after, faced):
        clauses.append("stops the mate threat" if faced.mate_in is not None else f"stops {faced.ref()}")
    protected = _newly_protected(board, after, move)
    if protected:
        clauses.append(f"protects {protected}")
    if piece_type == chess.QUEEN and any(after.piece_type_at(s) == chess.QUEEN and after.color_at(s) != me
                                         for s in after.attacks(move.to_square)):
        clauses.append("offers a queen trade")
    elif line is not None and piece_type == chess.QUEEN and _trades_queens(board, line):
        clauses.append("forces a queen trade")
    if captured and not clauses:
        ex = exchange(board, move)
        if ex.net == 0 and len(ex.moves) == 2:
            victim = PIECE_NAMES[captured]
            clauses.append(f"trades {piece}s" if victim == piece else f"trades {a_or_an(piece)} for {a_or_an(victim)}")
        else:
            clauses.append(f"captures {piece_at(board, move.to_square)}")
    if board.is_castling(move):
        rook_sq = _castled_rook_square(board, move)
        pinned = {r.front for r in line_relations(after, me) if r.kind == "pin"}
        hit = [s for s in after.attacks(rook_sq) if s in pinned]
        if hit:
            fname = chess.FILE_NAMES[chess.square_file(rook_sq)]
            clauses.append(f"brings the rook to the {fname}-file against the pinned {PIECE_NAMES[after.piece_type_at(hit[0])]}")
        else:
            clauses.append("castles the king into safety")
    elif is_development(board, move) and not captured:
        clauses.append(f"develops the {piece}" + (" toward the center" if center_squares_hit(after, move.to_square) else ""))
    if after.is_check() and not any("mate" in c or "check" in c for c in clauses):
        clauses.append("gives check")
    if piece_type == chess.PAWN and move.to_square in (chess.D4, chess.E4, chess.D5, chess.E5) and not captured:
        clauses.append("grabs space in the center")
    if piece_type == chess.PAWN and not captured:
        kicked = [t for t in after.attacks(move.to_square)
                  if after.color_at(t) == (not me) and after.piece_type_at(t) not in (None, chess.PAWN, chess.KING)]
        if kicked:
            clauses.append(f"attacks {join_list([piece_at(after, t) for t in kicked])}")
        denied = _denied_squares(board, after, move)
        if denied:
            names = join_list([chess.square_name(s) for s, _ in denied])
            clauses.append(f"takes {names} away from the {PIECE_NAMES[board.piece_type_at(denied[0][1])]}")
    if piece_type == chess.ROOK and not board.is_castling(move):
        state = file_state(after, chess.square_file(move.to_square), me)
        if state in ("open", "semi-open") and chess.square_file(move.to_square) != chess.square_file(move.from_square):
            clauses.append(f"takes the {state} {chess.FILE_NAMES[chess.square_file(move.to_square)]}-file")
    if piece_type in (chess.KNIGHT, chess.BISHOP) and is_outpost(after, move.to_square, me) and _has_pieces(after, not me):
        clauses.append(f"plants the {piece} on an outpost")
    if not clauses:
        hits = [t for t in after.attacks(move.to_square)
                if after.color_at(t) == (not me) and after.piece_type_at(t) not in (None, chess.KING)
                and value(after.piece_type_at(t)) > value(piece_type)]
        if hits:
            clauses.append(f"attacks {piece_at(after, hits[0])}")
    return _unique(clauses)


def _denied_squares(board: chess.Board, after: chess.Board, move: chess.Move) -> list[tuple[int, int]]:
    """Empty squares a pawn move newly controls that an enemy knight or bishop
    could have jumped to: [(square, enemy piece square)]."""
    me = board.turn
    new_squares = [s for s in after.attacks(move.to_square) if s not in board.attacks(move.from_square)]
    denied = []
    for s in new_squares:
        if after.piece_at(s) is not None:
            continue
        users = [a for a in board.attackers(not me, s)
                 if board.piece_type_at(a) in (chess.KNIGHT, chess.BISHOP) and _useful_square(board, a, s)]
        if users:
            denied.append((s, users[0]))
    return denied


def _useful_square(board: chess.Board, piece_sq: int, square: int) -> bool:
    """Would the enemy piece on ``piece_sq`` do something on ``square``:
    attack a piece (not a pawn), pin something, or (knights) land in our
    half of the board?"""
    piece = board.piece_at(piece_sq)
    me = not piece.color
    test = board.copy(stack=False)
    test.remove_piece_at(piece_sq)
    test.set_piece_at(square, piece)
    hits = [t for t in test.attacks(square)
            if test.color_at(t) == me and test.piece_type_at(t) not in (chess.PAWN, None)]
    if hits:
        return True
    if piece.piece_type == chess.BISHOP:
        return any(r.attacker == square for r in line_relations(test, piece.color))
    return relative_rank(square, me) <= 3


def _castled_rook_square(board: chess.Board, move: chess.Move) -> int:
    rank = chess.square_rank(move.from_square)
    return chess.square(5 if board.is_kingside_castling(move) else 3, rank)


def _candidate_holes(move: chess.Move, color: chess.Color) -> list[int]:
    """Squares on the files next to a pawn's file, in the mover's half of the
    board or the center, that the pawn might stop guarding."""
    file = chess.square_file(move.from_square)
    ranks = range(2, 5) if color == chess.WHITE else range(3, 6)  # 3rd-5th rank from the mover's side
    out = []
    for f in (file - 1, file + 1):
        if 0 <= f <= 7:
            for r in ranks:
                out.append(chess.square(f, r))
    return out


def _pawn_can_cover(board: chess.Board, square: int, color: chess.Color) -> bool:
    """Could one of ``color``'s pawns ever attack ``square`` (it stands on an
    adjacent file, behind the square)?"""
    f, r = chess.square_file(square), chess.square_rank(square)
    for p in board.pieces(chess.PAWN, color):
        if abs(chess.square_file(p) - f) != 1:
            continue
        pr = chess.square_rank(p)
        if (color == chess.WHITE and pr < r) or (color == chess.BLACK and pr > r):
            return True
    return False


def _newly_protected(board: chess.Board, after: chess.Board, move: chess.Move) -> str:
    """A friendly piece that was under-defended and is now protected by the
    moved piece (or by a line it opened)."""
    me = board.turn
    if board.is_capture(move):
        return ""
    before_threats = en_prise(board, me)
    if not before_threats:
        return ""
    after_threats = en_prise(after, me)
    for sq in sorted(before_threats, key=lambda s: -value(board.piece_type_at(s))):
        if sq == move.from_square or sq in after_threats:
            continue
        if sq in after.attacks(move.to_square):
            return piece_at(board, sq)
        for defender in after.attackers(me, sq):
            if move.from_square in chess.SquareSet(chess.between(defender, sq)):
                return piece_at(board, sq)
    return ""


def _motif_to_clause(motif: str) -> str:
    """"forking the king and the rook" -> "forks the king and the rook"."""
    if motif.startswith("with a discovered check"):
        return "gives a discovered check"
    head, _, rest = motif.partition(" ")
    mapping = {"forking": "forks", "skewering": "skewers", "uncovering": "uncovers", "pinning": "pins",
               "attacking": "attacks", "trapping": "traps", "removing": "removes"}
    return f"{mapping.get(head, head)} {rest}".strip()


def _trades_queens(board: chess.Board, line: EngineLine) -> bool:
    b = board.copy(stack=False)
    if len(b.pieces(chess.QUEEN, chess.WHITE)) + len(b.pieces(chess.QUEEN, chess.BLACK)) < 2:
        return False
    for move in list(line.pv)[:4]:
        if move not in b.legal_moves:
            return False
        b.push(move)
    return not b.pieces(chess.QUEEN, chess.WHITE) and not b.pieces(chess.QUEEN, chess.BLACK)


def _threat_still_works(board: chess.Board, t: ThreatInfo) -> bool:
    """Would threat ``t`` still work in ``board`` (``t.by`` to move)?"""
    if board.turn != t.by or t.move not in board.legal_moves:
        return False
    if t.mate_in is not None:
        replay = play_line(board, t.outcome.moves, t.by, max_plies=len(t.outcome.moves))
        return replay.mate_for_pov and len(replay.moves) == len(t.outcome.moves)
    if t.immediate.net >= 1:
        return exchange(board, t.move).net >= t.immediate.net
    n = min(3, len(t.outcome.moves))
    replay = play_line(board, t.outcome.moves[:n], t.by, max_plies=n)
    return len(replay.moves) == n and replay.material_by(n) >= max(1, t.gain)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _sac_name(sac) -> str:
    if sac.piece_type == chess.ROOK and sac.net <= 2:
        return "the exchange"
    return f"the {PIECE_NAMES[sac.piece_type]}"


def _target_name(board: chess.Board, square: int) -> str:
    piece_type = board.piece_type_at(square)
    if piece_type == chess.KING:
        return "the king"
    if piece_type == chess.QUEEN:
        return "the queen"
    return piece_at(board, square)


_VERB_FORMS = {
    "wins": ("winning", "win"), "loses": ("losing", "lose"), "gives": ("giving", "give"),
    "trades": ("trading", "trade"), "promotes": ("promoting", "promote"),
}


def _participle(phrase: str) -> str:
    """"wins a pawn" -> "winning a pawn"."""
    head, _, rest = phrase.partition(" ")
    return f"{_VERB_FORMS.get(head, (head, head))[0]} {rest}".strip()


def _base(phrase: str) -> str:
    """"loses a pawn" -> "lose a pawn"."""
    head, _, rest = phrase.partition(" ")
    return f"{_VERB_FORMS.get(head, (head, head))[1]} {rest}".strip()


def _conj(voice: Voice, color: chess.Color, phrase: str) -> str:
    """Conjugate a third-person phrase for ``color`` ("loses" vs "lose")."""
    return _base(phrase) if voice.is_you(color) else phrase


def _split_verb(phrase: str) -> tuple[str, str]:
    head, _, rest = phrase.partition(" ")
    return head, rest


def _times(n: int) -> str:
    return {1: "once", 2: "twice", 3: "three times"}.get(n, f"{n} times")


def _ordinal(n: int) -> str:
    return {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth", 6: "sixth", 7: "seventh",
            8: "eighth"}[n]


def _lower_first(text: str) -> str:
    return text[:1].lower() + text[1:] if text else text


def _strip_ref_subject(text: str, ref: str) -> str:
    """"12.Nf3 develops the knight." -> "it develops the knight."."""
    if text.startswith(ref + " "):
        return "it " + text[len(ref) + 1:]
    return text


_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")
_MOVE_REF = re.compile(r"\b\d+\.(?:\.\.)?[A-Za-z]")


def _compose(parts: list[str], ref: str) -> str:
    """Join sentences, replacing repeated leading move references with "It".

    "It" is only used when it can't be mistaken for another move: if the
    previous sentence talks about a different move ("Black's best answer is
    9.Nf5."), the full reference is kept.
    """
    out = []
    seen_ref = False
    for part in parts:
        if not part or not part.strip():
            continue
        text = sentence(part)
        if text.startswith("It "):
            # Reason texts written as follow-ups ("It also ..."), which may
            # end up first or right after a sentence about another move.
            if not seen_ref:
                text = ref + " " + text[len("It also "):] if text.startswith("It also ") else ref + text[2:]
            elif not _it_is_clear(out[-1] if out else "", ref):
                text = ref + text[2:]
            seen_ref = True
        elif text.startswith(ref + " "):
            if seen_ref and _it_is_clear(out[-1] if out else "", ref):
                text = "It " + text[len(ref) + 1:]
            seen_ref = True
        elif ref in text:
            seen_ref = True
        out.append(text)
    return " ".join(out)


def _it_is_clear(previous: str, ref: str) -> bool:
    last = _SENTENCE_BREAK.split(previous)[-1] if previous else ""
    if last.startswith((ref + " ", "It ")):
        return True
    return not _MOVE_REF.search(last)


def _unique(items: Iterable[str]) -> list[str]:
    seen, out = set(), []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


_HALF_PAWNS = ("", "half a pawn", "a pawn", "a pawn and a half", "two pawns", "two and a half pawns",
               "three pawns", "more than three pawns")


def _pawns_worth(costs: list[float]) -> str:
    """A probe's value in words: "about a pawn" when the depths agree within
    half a pawn, else "at least" the smaller one."""
    def words(halves: int) -> str:
        return _HALF_PAWNS[min(halves, len(_HALF_PAWNS) - 1)]
    lo, hi = min(costs), max(costs)
    if hi - lo <= 0.5:
        halves = max(1, round(lo + hi))  # the mean, in half pawns
        return words(halves) if halves >= len(_HALF_PAWNS) - 1 else "about " + words(halves)
    return "at least " + words(max(1, int(lo * 2)))


def _adds_unit(board: chess.Board, move: chess.Move, square: int) -> bool:
    """Does the moved piece itself newly bear on ``square`` (attack an enemy
    pawn there, or defend an own one), adding to its side's count?  A line
    opened for another piece doesn't count: "the knight adds an attacker"
    must be true of the knight."""
    me = board.turn
    after = board.copy(stack=False)
    after.push(move)
    if square not in after.attacks(move.to_square) or square in board.attacks(move.from_square):
        return False
    return len(after.attackers(me, square)) > len(board.attackers(me, square))


def _did_lately(ctx, square: int, turns: int = 3) -> bool:
    """Did one of the mover's last ``turns`` moves already add a unit on ``square``?"""
    c = ctx.prev.prev if ctx.prev is not None else None
    for _ in range(turns):
        if c is None:
            return False
        if c.board.color_at(square) is not None and _adds_unit(c.board, c.move, square):
            return True
        c = c.prev.prev if c.prev is not None else None
    return False


def _promotion_square(square: int, color: chess.Color) -> int:
    return chess.square(chess.square_file(square), 7 if color == chess.WHITE else 0)


def _file_arrow(board: chess.Board, square: int, color: chess.Color) -> list[dict]:
    """An arrow up the file from ``square``, as far as the piece there sees."""
    end = file_run(board, square, color)
    return [arrow(square, end)] if end is not None else []


def _drop_repeated_check(text: str) -> str:
    """"25.Rxa7+ gives check, which only delays 25...Qxc3 ... It gives check.":
    the second mention adds nothing."""
    tail = " It gives check."
    idx = text.find(tail)
    if idx > 0 and ("gives check" in text[:idx] or "with a check" in text[:idx]):
        return text[:idx] + text[idx + len(tail):]
    return text


def _dedupe(reasons: Iterable[Reason]) -> list[Reason]:
    seen, out = set(), []
    for r in reasons:
        if r.key in seen:
            continue
        seen.add(r.key)
        out.append(r)
    return out


def short_piece(board: chess.Board, square: int) -> str:
    """"a4-pawn" (without the article)."""
    return short_piece_at(board, square)[len("the "):]


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


_CLAUSE_RANK = (
    ("forces mate", 0), ("threatens", 1), ("forks", 2), ("skewers", 2), ("pins", 3), ("traps", 3),
    ("wins", 4), ("uncovers", 4), ("stops", 5), ("protects", 5), ("recaptures", 6), ("offers", 7),
    ("attacks", 7), ("brings the rook", 7), ("castles", 8), ("develops", 9), ("takes ", 10),
    ("grabs space", 10), ("trades", 11), ("captures", 12), ("gives check", 13),
)


def _rank_clauses(clauses: list[str]) -> list[str]:
    def rank(c: str) -> int:
        if c.endswith(" instead"):
            return 1  # "captures with the bishop instead": the key difference
        for prefix, r in _CLAUSE_RANK:
            if c.startswith(prefix):
                return r
        return 9
    return sorted(clauses, key=rank)


def _clause_key(clause: str) -> str:
    """"develops the knight toward the center" -> "develops the knight"."""
    return clause.replace(" toward the center", "").replace(" instead", "")


def _mutual_trade(t: ThreatInfo) -> bool:
    """The "threat" is just taking a like piece that attacks us back (a trade
    offer) -- unless the trade is only the first step of a combination."""
    attacker = t.board.piece_type_at(t.move.from_square)
    target = t.board.piece_type_at(t.move.to_square)
    if not (attacker is not None and attacker == target
            and t.move.from_square in t.board.attacks(t.move.to_square)):
        return False
    return not (t.immediate.net <= 0 and t.outcome.gain(quick=3, long=6) >= 1)


def _new_passer(start: chess.Board, moves: list, side: chess.Color) -> Optional[tuple[int, int]]:
    """(plies, square) of a pawn of ``side`` on its fifth rank or beyond that
    becomes passed during ``moves`` (it wasn't at the start) and is still
    passed and alive at the end."""
    board = start.copy(stack=False)

    def passers(b: chess.Board) -> set[int]:
        enemy = b.pieces(chess.PAWN, not side)
        return {sq for sq in b.pieces(chess.PAWN, side)
                if relative_rank(sq, side) >= 4 and is_passed(sq, side, enemy)}

    before = passers(board)
    first: dict[int, int] = {}
    for ply, move in enumerate(moves):
        if move not in board.legal_moves:
            break
        board.push(move)
        for sq in passers(board) - before:
            first.setdefault(sq, ply + 1)
    end = passers(board) - before
    found = [(first[sq], sq) for sq in end if sq in first]
    return min(found) if found else None
