"""Assemble a full game report: per-move explanations plus a game summary
(accuracy, average centipawn loss, classification counts, key moments and
how the game ended)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional

import chess
import chess.engine
import chess.pgn

from .analysis import PlyContext
from .classify import LABELS, NEGATIVE, ORDER, SYMBOLS
from .episodes import episodes, level_word, turning_points
from .explain import Explainer, Explanation
from .human import level_of
from .story import base_time, clock_note, game_story
from .strategy import OPENING_MOVES, aims
from .language import Voice, describe_eval, piece_at
from .lines import move_ref
from .openings import Opening
from .scoring import CP_CAP, format_score, game_accuracy, move_accuracy, to_cp, win_percent

Score = chess.engine.Score


@dataclass
class MoveReport:
    ply: int                     # 1-based
    move_number: int
    color: str                   # "white" / "black"
    san: str
    uci: str
    ref: str                     # "12.Nf3" / "12...Nf6"
    fen_before: str
    fen_after: str
    classification: str
    label: str
    symbol: str
    eval_before: str             # White's POV, e.g. "+0.45", "#3"
    eval_after: str
    eval_after_cp: Optional[int]   # White's POV; None when mate
    eval_after_mate: Optional[int]
    win_percent_after: float       # White's winning chances after the move
    expected_loss: float
    accuracy: float
    best_move: str
    best_line: str
    line: str
    short: str
    long: str
    tags: list[str] = field(default_factory=list)
    opening: str = ""
    best_line_uci: list[str] = field(default_factory=list)
    line_uci: list[str] = field(default_factory=list)
    # For viewers (e.g. the web app): numbers behind ``eval_before``, the
    # lines as move lists, and what the move threatens when the explanation
    # mentions it (played from ``fen_after`` as if the opponent passed).
    eval_before_cp: Optional[int] = None
    eval_before_mate: Optional[int] = None
    win_percent_before: float = 50.0
    best_line_san: list[str] = field(default_factory=list)
    line_san: list[str] = field(default_factory=list)
    threat_uci: list[str] = field(default_factory=list)
    threat_san: list[str] = field(default_factory=list)
    # Side lines quoted in the text ("Taking back with 5...Kxf7 looks natural
    # but fails: 6.Ng5+ ..."), each {"fen", "ply", "uci"}, so a viewer can play them.
    side_lines: list[dict] = field(default_factory=list)
    # With a human model (Maia): the line people would more likely play when it
    # is nearly as good as the engine's (from ``fen_after``), a sentence about
    # it, and how likely a player of the model's level is to play this move.
    human_line: str = ""
    human_line_uci: list[str] = field(default_factory=list)
    human_note: str = ""
    # With a human model, for errors: the alternatives behind "Better was ..."
    # (findable.Better), so a viewer can choose again for another rating or style.
    better: Optional[dict] = None
    played_probability: Optional[float] = None
    # What the text points at, drawn on the board after the move (see shapes.py):
    # {"kind": "arrow" | "circle" | "square", "orig", "dest"?, "role"}.
    shapes: list[dict] = field(default_factory=list)


@dataclass
class PlayerSummary:
    name: str
    color: str
    accuracy: Optional[float]
    acpl: Optional[int]
    counts: dict[str, int]


@dataclass
class GameReport:
    headers: dict[str, str]
    opening: Optional[str]
    eco: Optional[str]
    engine: str
    depth: str
    white: PlayerSummary
    black: PlayerSummary
    moves: list[MoveReport]
    key_moments: list[int]       # indices into ``moves``
    summary: str
    ending: str
    capped_searches: int = 0     # searches stopped by the time cap before reaching the depth
    human_level: Optional[int] = None  # rating band of the human model used, if any (the reader's side's)
    # Per side, when the human model is set per player: the rating given, its
    # pool, the rating on the model's scale and the band used.
    ratings: Optional[dict] = None
    human_model: str = ""              # "maia3" or "maia1" when a human model was used
    headline: str = ""                 # one sentence: what kind of game it was (also opens the summary)
    story_shape: str = ""              # e.g. "comeback", "miniature", "missed-win" (see story.SHAPES)
    lesson: str = ""                   # for the reader (--as): the one move to take away
    # Pawns a side's play kept aiming at (strategy.aims): side, square, 1-based
    # plies from_ply..to_ply, since_move, outcome ("taken" | "moved" | "standing"), outcome_ply.
    plans: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def build_report(
    game: chess.pgn.Game,
    contexts: list[PlyContext],
    explainer: Explainer,
    engine_name: str = "",
    depth: str = "",
    progress=None,
    moves: Optional[list[MoveReport]] = None,
) -> GameReport:
    """Assemble the report.  ``moves`` may hold the per-move reports already
    built (e.g. while streaming); otherwise every move is explained here."""
    voice = explainer.voice
    if moves is None:
        moves = []
        for i, ctx in enumerate(contexts):
            moves.append(move_report(ctx, explainer.explain(ctx)))
            if progress:
                progress(i + 1, len(contexts))

    white_wins = [_white_win(c, c.eval_before) for c in contexts]
    white_wins += [_white_win(contexts[-1], contexts[-1].eval_after)] if contexts else [50.0]
    move_wins = [(100.0 * c.e_best, 100.0 * c.e_played) for c in contexts]
    accuracy = game_accuracy(white_wins, contexts[0].color if contexts else chess.WHITE, move_wins)
    headers = dict(game.headers)
    white = _player_summary(player_name(headers, chess.WHITE), chess.WHITE, contexts, accuracy[chess.WHITE])
    black = _player_summary(player_name(headers, chess.BLACK), chess.BLACK, contexts, accuracy[chess.BLACK])

    opening = _final_opening(contexts)
    key = _key_moments(contexts, moves)
    ending = _ending_text(game, contexts, voice)
    story = game_story(contexts, moves, headers.get("Result", "*"), headers.get("Termination", ""), voice)
    summary = _summary_text(contexts, moves, key, opening, ending, voice)
    clocks = [node.clock() for node in game.mainline()][: len(contexts)]
    clock = clock_note(contexts, clocks, voice, base_time(headers.get("TimeControl", "")),
                       key=key, refs=[f"{m.ref}{m.symbol}" for m in moves])
    if clock:
        summary = summary.replace(ending, f"{clock} {ending}", 1) if ending and summary.endswith(ending) else \
            f"{summary} {clock}"
    plans = aims(contexts)
    plans_text = _aims_text(plans, contexts, voice)
    if plans_text:
        summary = summary[: -len(ending)] + f"{plans_text} {ending}" if ending and summary.endswith(ending) else \
            f"{summary} {plans_text}"
    if story is not None:
        summary = " ".join(t for t in (story.headline, summary, story.lesson) if t)
    return GameReport(
        headers=headers,
        opening=opening.name if opening else None,
        eco=opening.eco if opening else None,
        engine=engine_name,
        depth=depth,
        white=white,
        black=black,
        moves=moves,
        key_moments=key,
        summary=summary,
        ending=ending,
        human_level=_human_level(explainer),
        ratings=_ratings(explainer),
        human_model=_human_model(explainer),
        headline=story.headline if story else "",
        story_shape=story.shape if story else "",
        lesson=story.lesson if story else "",
        plans=[_aim_dict(a, contexts) for a in plans],
    )


MAX_AIMS = 2


def _aims_text(plans: list, contexts: list[PlyContext], voice: Voice) -> str:
    """One sentence per pawn a side kept aiming at (the longest two, in game order)."""
    longest = sorted(plans, key=lambda a: a.first - a.last)[:MAX_AIMS]
    out = []
    for a in sorted(longest, key=lambda a: a.first):
        start = contexts[a.first]
        pawn = piece_at(start.board, a.square)
        who = voice.poss(a.side, capital=True)
        since = "the opening" if a.since_move <= OPENING_MOVES else f"move {a.since_move}"
        if a.outcome_ply is not None:
            c = contexts[a.outcome_ply]
            ref = move_ref(c.board, c.move)
            how = "took it" if a.outcome == "taken" else "pushed it on"
            out.append(f"{who} play aimed at {pawn} from {since} until {ref} {how}.")
        else:
            end = contexts[a.last].board.fullmove_number
            tail = "to the end of the game" if a.last == len(contexts) - 1 else f"to move {end}, and the pawn held"
            out.append(f"{who} play aimed at {pawn} from {since} {tail}.")
    return " ".join(out)


def _aim_dict(a, contexts: list[PlyContext]) -> dict:
    return {
        "side": chess.COLOR_NAMES[a.side],
        "square": chess.square_name(a.square),
        "from_ply": a.first + 1,
        "to_ply": a.last + 1,
        "since_move": a.since_move,
        "outcome": a.outcome,
        "outcome_ply": a.outcome_ply + 1 if a.outcome_ply is not None else None,
    }


def _human_level(explainer: Explainer) -> Optional[int]:
    human = explainer.human
    if human is None:
        return None
    side = explainer.voice.player
    if side is not None:
        return level_of(human, side)
    white, black = level_of(human, chess.WHITE), level_of(human, chess.BLACK)
    return white if white == black else None


def _human_model(explainer: Explainer) -> str:
    human = explainer.human
    return getattr(human, "family", None) or getattr(getattr(human, "source", None), "family", None) or ""


def _ratings(explainer: Explainer) -> Optional[dict]:
    ratings = getattr(explainer.human, "ratings", None)
    if not ratings:
        return None
    return {chess.COLOR_NAMES[color]: {**r.to_dict(), "level": level_of(explainer.human, color)}
            for color, r in ratings.items()}


def _white_win(ctx: PlyContext, score) -> float:
    """White's winning chances; 100 or 0 in a basic mate (king and rook against king is
    won, whatever the engine's number says)."""
    won = ctx.book_win
    if won is not None:
        return 100.0 if won == chess.WHITE else 0.0
    return win_percent(score)


def move_report(ctx: PlyContext, exp: Explanation) -> MoveReport:
    after = ctx.eval_after
    before = ctx.eval_before
    before_win = 100.0 * ctx.e_best
    after_win = 100.0 * ctx.e_played
    best_uci, best_san = (_line_moves(ctx.board, ctx.best_line.pv, limit=exp.best_line_plies)
                          if (exp.best and ctx.best_line) else ([], []))
    line_uci, line_san = _line_moves(ctx.after, ctx.reply_line.pv, limit=exp.line_plies) if ctx.reply_line else ([], [])
    threat_uci, threat_san = [], []
    if "threat" in exp.tags and ctx.threat is not None:
        passed = ctx.after.copy(stack=False)
        passed.push(chess.Move.null())
        threat_uci, threat_san = _line_moves(chess.Board(passed.fen()), ctx.threat.pv, limit=4)
    return MoveReport(
        ply=ctx.index + 1,
        move_number=ctx.move_number,
        color="white" if ctx.color == chess.WHITE else "black",
        san=ctx.san,
        uci=ctx.move.uci(),
        ref=move_ref(ctx.board, ctx.move),
        fen_before=ctx.board.fen(),
        fen_after=ctx.after.fen(),
        classification=ctx.classification,
        label=LABELS[ctx.classification],
        symbol=SYMBOLS[ctx.classification],
        eval_before=format_score(ctx.eval_before),
        eval_after=format_score(after),
        eval_after_cp=None if after.is_mate() else after.score(),
        eval_after_mate=after.mate() if after.is_mate() else None,
        win_percent_after=round(_white_win(ctx, after), 1),
        expected_loss=round(ctx.loss, 4),
        accuracy=round(move_accuracy(before_win, after_win), 1),
        best_move=exp.best,
        best_line=exp.best_line,
        line=exp.line,
        short=exp.short,
        long=exp.long,
        tags=exp.tags,
        opening=exp.opening,
        best_line_uci=best_uci,
        line_uci=line_uci,
        eval_before_cp=None if before.is_mate() else before.score(),
        eval_before_mate=before.mate() if before.is_mate() else None,
        win_percent_before=round(_white_win(ctx, before), 1),
        best_line_san=best_san,
        line_san=line_san,
        threat_uci=threat_uci,
        threat_san=threat_san,
        side_lines=[{"fen": fen, "ply": ply, "uci": uci} for fen, ply, uci in exp.side_lines],
        shapes=list(exp.shapes),
        human_line=exp.human_line,
        human_line_uci=exp.human_line_uci,
        human_note=exp.human_note,
        better=exp.better.to_dict() if exp.better is not None else None,
        played_probability=exp.played_probability,
    )


def _line_moves(board: chess.Board, pv, limit: int = 10) -> tuple[list[str], list[str]]:
    """The first ``limit`` moves of a line as UCI and SAN lists (stopping
    early at a move that is not legal, so the lists can always be replayed)."""
    b = board.copy(stack=False)
    uci, san = [], []
    for move in pv[:limit]:
        if move not in b.legal_moves:
            break
        uci.append(move.uci())
        san.append(b.san(move))
        b.push(move)
    return uci, san


def player_name(headers, color: chess.Color) -> str:
    """The player's name, or "White"/"Black" when the PGN has none ("?")."""
    default = "White" if color == chess.WHITE else "Black"
    name = (headers.get(default) or "").strip()
    return default if name in ("", "?", "??") else name


def _lower_first(text: str) -> str:
    """Lower-case the first letter for use mid-sentence, except for the
    side names ("White", "Black")."""
    if text.startswith(("White ", "Black ", "White'", "Black'")):
        return text
    return text[:1].lower() + text[1:]


def _player_summary(name: str, color: chess.Color, contexts: list[PlyContext],
                    accuracy: Optional[float]) -> PlayerSummary:
    mine = [c for c in contexts if c.color == color]
    counts = {key: 0 for key in ORDER}
    losses = []
    for c in mine:
        counts[c.classification] += 1
        if c.book_win is not None:
            losses.append(0)  # mate in 14 or a printed -4.11: the basic mate is won either way
            continue
        best = to_cp(c.best_score, CP_CAP)
        played = to_cp(c.played_score, CP_CAP)
        losses.append(max(0, best - played))
    acpl = round(sum(losses) / len(losses)) if losses else None
    return PlayerSummary(
        name=name,
        color="white" if color == chess.WHITE else "black",
        accuracy=round(accuracy, 1) if accuracy is not None else None,
        acpl=acpl,
        counts=counts,
    )


def _final_opening(contexts: list[PlyContext]) -> Optional[Opening]:
    opening = None
    for c in contexts:
        if c.opening:
            opening = c.opening
    return opening


def _key_moments(contexts: list[PlyContext], moves: Optional[list[MoveReport]] = None,
                 limit: int = 4, finds: int = 2) -> list[int]:
    """The moves that changed the game the most (largest expected-score
    losses among errors), and up to ``finds`` hard finds (good moves few
    players at the mover's level would play, the rarest first), in game order."""
    # A blunder counts even when the position was so lopsided that little expected score was lost
    # (walking into a mate from a winning position).
    errors = [(c.loss, i) for i, c in enumerate(contexts)
              if c.classification in NEGATIVE and (c.loss >= 0.10 or c.classification == "blunder")]
    errors.sort(reverse=True)
    found = sorted((m.played_probability or 0.0, i) for i, m in enumerate(moves or []) if "hard-find" in m.tags)
    return sorted({i for _, i in errors[:limit]} | {i for _, i in found[:finds]})


def _ending_text(game: chess.pgn.Game, contexts: list[PlyContext], voice: Voice) -> str:
    result = game.headers.get("Result", "*")
    termination = game.headers.get("Termination", "").lower()
    if not contexts:
        return ""
    final = contexts[-1].after
    last = contexts[-1]
    if final.is_checkmate():
        winner = not final.turn
        return f"{voice.side(winner, True)} {voice.verb(winner, 'wins', 'win')} by checkmate."
    if final.is_stalemate():
        return "The game ended in stalemate."
    if final.is_insufficient_material():
        return "The game was drawn: neither side has enough material to checkmate."
    if final.can_claim_threefold_repetition() or final.is_repetition(3):
        return "The game was drawn by threefold repetition."
    if final.can_claim_fifty_moves():
        return "The game was drawn under the fifty-move rule."
    position = describe_eval(last.eval_after, voice)
    if result in ("1-0", "0-1"):
        winner = chess.WHITE if result == "1-0" else chess.BLACK
        loser = not winner
        if "time" in termination:
            return f"{voice.side(loser, True)} lost on time. At that point {position}."
        if "abandon" in termination:
            return f"{voice.side(loser, True)} abandoned the game. At that point {position}."
        return f"{voice.side(loser, True)} resigned; {position}."
    if result == "1/2-1/2":
        if "time" in termination:
            return f"The game was drawn on time (insufficient mating material). At that point {position}."
        return f"The game was agreed drawn; {position}."
    return f"The game is unfinished; {position}."


def _summary_text(contexts, moves, key, opening, ending, voice) -> str:
    if not contexts:
        return ""
    parts = []
    book_moves = [c for c in contexts if c.in_book]
    if opening:
        last_book = book_moves[-1] if book_moves else None
        if last_book is not None:
            parts.append(f"The game opened with the {opening.name} ({opening.eco}); after the opening phase "
                         f"{describe_eval(last_book.eval_after, voice)}.")
        else:
            parts.append(f"The game opened with the {opening.name} ({opening.eco}).")
    turns = turning_points(contexts)
    if key:
        bits = []
        for i in key:
            m = moves[i]
            if "hard-find" in m.tags:  # what the move does; "few would find it" is the label
                label, short = "a hard find", m.short.split(". ")[0]
            else:
                label, short = m.label.lower(), m.short
            bit = f"{m.ref}{m.symbol} ({label}: {_lower_first(short).rstrip('.')})"
            if i in turns:
                bit += _turn_clause(contexts[i], turns[i], voice)
            bits.append(bit)
        parts.append("The key moments were " + _join(bits) + ".")
    else:
        parts.append("Neither side made a serious mistake.")
    # A move that changed how the game stood but is not among the biggest errors.
    others = [i for i in turns if i not in key][:2]
    if others:
        bits = []
        for i in others:
            before, after = turns[i]
            bits.append(f"{moves[i].ref}{moves[i].symbol} ({voice.side(contexts[i].color)} went from "
                        f"{level_word(before)} to {level_word(after)})")
        parts.append("The game also turned at " + _join(bits) + ".")
    parts += episodes(contexts, voice)
    if ending:
        parts.append(ending)
    return " ".join(parts)


def _turn_clause(ctx: PlyContext, levels: tuple[int, int], voice: Voice) -> str:
    """", which took White from slightly better to clearly worse"."""
    before, after = levels
    return f", which took {voice.side(ctx.color)} from {level_word(before)} to {level_word(after)}"


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return "; ".join(items[:-1]) + "; and " + items[-1]
