"""Output formats: plain/colored text, Markdown, JSON and annotated PGN."""

from __future__ import annotations

import io
import json
import textwrap
from typing import Optional

import chess
import chess.pgn

from .classify import ORDER
from .report import GameReport, MoveReport, player_name

_COLORS = {
    "brilliant": "\033[96m",   # bright cyan
    "great": "\033[94m",       # blue
    "best": "\033[92m",        # green
    "excellent": "\033[92m",
    "good": "\033[32m",
    "book": "\033[33m",        # amber/brown
    "forced": "\033[37m",
    "inaccuracy": "\033[93m",  # yellow
    "mistake": "\033[38;5;208m",  # orange
    "miss": "\033[91m",
    "blunder": "\033[31m",     # red
}
_BOLD, _DIM, _RESET = "\033[1m", "\033[2m", "\033[0m"

_NAGS = {
    "brilliant": chess.pgn.NAG_BRILLIANT_MOVE,
    "great": chess.pgn.NAG_GOOD_MOVE,
    "inaccuracy": chess.pgn.NAG_DUBIOUS_MOVE,
    "mistake": chess.pgn.NAG_MISTAKE,
    "miss": chess.pgn.NAG_MISTAKE,
    "blunder": chess.pgn.NAG_BLUNDER,
}

_SUMMARY_ORDER = ["brilliant", "great", "best", "excellent", "good", "book", "forced",
                  "inaccuracy", "mistake", "miss", "blunder"]


def _title(report: GameReport) -> str:
    return _title_from_headers(report.headers)


def _title_from_headers(h) -> str:
    white, black = player_name(h, chess.WHITE), player_name(h, chess.BLACK)
    bits = [f"{white} vs {black}"]
    event = ", ".join(x for x in (h.get("Event", ""), h.get("Date", "")) if x and "?" not in x)
    if event:
        bits.append(event)
    if h.get("Result"):
        bits.append(h["Result"])
    return " — ".join(bits)


# ---------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------

def _colorizer(color: bool):
    def c(code: str, text: str) -> str:
        return f"{code}{text}{_RESET}" if color else text
    return c


def render_text(report: GameReport, color: bool = False, width: int = 92, short_only: bool = False,
                show_lines: bool = True) -> str:
    c = _colorizer(color)
    out = io.StringIO()
    w = out.write
    w(c(_BOLD, _title(report)) + "\n")
    w(_summary_block(report, c, width))
    for m in report.moves:
        w(_move_text(m, c, width, short_only, show_lines))
    return out.getvalue()


# Pieces for streaming text output: the title first, each move as soon as it
# is explained, the summary once the whole game is done.

def render_text_title(headers, color: bool = False) -> str:
    return _colorizer(color)(_BOLD, _title_from_headers(headers)) + "\n\n"


def render_move_text(m: MoveReport, color: bool = False, width: int = 92, short_only: bool = False,
                     show_lines: bool = True) -> str:
    return _move_text(m, _colorizer(color), width, short_only, show_lines)


def render_text_summary(report: GameReport, color: bool = False, width: int = 92) -> str:
    c = _colorizer(color)
    return c(_BOLD, "Summary") + "\n" + _summary_block(report, c, width)


def _summary_block(report: GameReport, c, width: int) -> str:
    out = []
    if report.opening:
        out.append(f"Opening: {report.opening} ({report.eco})\n")
    if report.engine:
        out.append(c(_DIM, f"Analysis: {report.engine}, {report.depth}") + "\n")
    out.append("\n" + _summary_table(report, c) + "\n")
    if report.summary:
        out.append(textwrap.fill(report.summary, width) + "\n\n")
    return "".join(out)


def _summary_table(report: GameReport, c) -> str:
    rows = []
    wp, bp = report.white, report.black
    name_w = max(len(wp.name), len(bp.name), 10)
    rows.append(f"{'':{name_w}}  {'Accuracy':>8}  {'ACPL':>5}")
    for p in (wp, bp):
        acc = f"{p.accuracy:.1f}" if p.accuracy is not None else "-"
        acpl = str(p.acpl) if p.acpl is not None else "-"
        rows.append(f"{p.name:{name_w}}  {acc:>8}  {acpl:>5}")
    rows.append("")
    for key in _SUMMARY_ORDER:
        a, b = wp.counts.get(key, 0), bp.counts.get(key, 0)
        if a == 0 and b == 0:
            continue
        label = key.capitalize()
        rows.append(f"  {c(_COLORS[key], f'{label:<11}')} {a:>3} {b:>3}")
    return "\n".join(rows) + "\n"


def _move_text(m: MoveReport, c, width: int, short_only: bool, show_lines: bool) -> str:
    indent = "    "
    head_move = f"{m.ref}{m.symbol}"
    evals = m.eval_after if m.classification not in ("inaccuracy", "mistake", "miss", "blunder") \
        else f"{m.eval_before} -> {m.eval_after}"
    label = m.label + (f" · {m.opening}" if m.opening and m.classification == "book" else "")
    head = f"{c(_BOLD, f'{head_move:<14}')} {c(_COLORS[m.classification], f'{label}')}  {c(_DIM, evals)}\n"
    body = textwrap.fill(m.short, width, initial_indent=indent, subsequent_indent=indent) + "\n"
    if not short_only and m.long:
        body += textwrap.fill(m.long, width, initial_indent=indent, subsequent_indent=indent) + "\n"
    if show_lines and not short_only:
        extra = []
        if m.best_move and m.classification in ("inaccuracy", "mistake", "miss", "blunder"):
            extra.append(f"Best: {m.best_line}")
        elif m.line and m.classification not in ("book",):
            extra.append(f"Line: {m.line}")
        if m.human_line:
            extra.append(f"Likely: {m.human_line}")
        for e in extra:
            body += c(_DIM, textwrap.fill(e, width, initial_indent=indent, subsequent_indent=indent + "  ")) + "\n"
    return head + body + "\n"


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------

def render_markdown(report: GameReport, short_only: bool = False) -> str:
    out = io.StringIO()
    w = out.write
    w(f"# {_title(report)}\n\n")
    if report.opening:
        w(f"**Opening:** {report.opening} ({report.eco})  \n")
    if report.engine:
        w(f"**Analysis:** {report.engine}, {report.depth}\n\n")
    wp, bp = report.white, report.black
    w(f"| | {wp.name} | {bp.name} |\n|---|---:|---:|\n")
    w(f"| Accuracy | {wp.accuracy if wp.accuracy is not None else '-'} | {bp.accuracy if bp.accuracy is not None else '-'} |\n")
    w(f"| ACPL | {wp.acpl if wp.acpl is not None else '-'} | {bp.acpl if bp.acpl is not None else '-'} |\n")
    for key in _SUMMARY_ORDER:
        a, b = wp.counts.get(key, 0), bp.counts.get(key, 0)
        if a or b:
            w(f"| {key.capitalize()} | {a} | {b} |\n")
    w("\n")
    if report.summary:
        w(f"{report.summary}\n\n")
    w("## Moves\n\n")
    for m in report.moves:
        evals = f"{m.eval_before} → {m.eval_after}" if m.classification in ("inaccuracy", "mistake", "miss", "blunder") else m.eval_after
        w(f"**{m.ref}{m.symbol}** — *{m.label}* ({evals})  \n")
        w(f"{m.short}")
        if not short_only and m.long:
            w(f"  \n{m.long}")
        if not short_only and m.best_move and m.classification in ("inaccuracy", "mistake", "miss", "blunder"):
            w(f"  \n*Best:* {m.best_line}")
        if not short_only and m.human_line:
            w(f"  \n*Likely:* {m.human_line}")
        w("\n\n")
    return out.getvalue()


# ---------------------------------------------------------------------------
# JSON
# ---------------------------------------------------------------------------

def render_json(report: GameReport, indent: Optional[int] = 2) -> str:
    return json.dumps(report.to_dict(), indent=indent, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Annotated PGN
# ---------------------------------------------------------------------------

def render_pgn(report: GameReport, game: chess.pgn.Game, short_only: bool = False) -> str:
    """The original game with NAGs, [%eval] tags, explanations as comments,
    and the engine's best line as a variation after each error."""
    annotated = chess.pgn.Game()
    for key, value in game.headers.items():
        annotated.headers[key] = value
    annotated.headers["Annotator"] = f"chess-explainer ({report.engine}, {report.depth})"
    board = game.board()
    annotated.setup(board)
    node = annotated
    moves = list(game.mainline_moves())
    if report.summary:
        annotated.comment = report.summary
    for move, m in zip(moves, report.moves):
        parent = node
        node = node.add_main_variation(move)
        nag = _NAGS.get(m.classification)
        if nag:
            node.nags.add(nag)
        text = m.short if short_only else f"{m.short} {m.long}"
        eval_tag = _pgn_eval(m)
        node.comment = f"{eval_tag} [{m.label}] {text}".strip()
        if m.best_line_uci and m.classification in ("inaccuracy", "mistake", "miss", "blunder"):
            _add_variation(parent, m.fen_before, m.best_line_uci)
    return str(annotated) + "\n"


def _pgn_eval(m: MoveReport) -> str:
    if m.eval_after_mate is not None:
        return f"[%eval #{m.eval_after_mate}]"
    if m.eval_after_cp is not None:
        return f"[%eval {m.eval_after_cp / 100:.2f}]"
    return ""


def _add_variation(parent: chess.pgn.GameNode, fen: str, ucis: list[str]) -> None:
    board = chess.Board(fen)
    node = None
    for uci in ucis:
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            break
        node = parent.add_variation(move) if node is None else node.add_main_variation(move)
        board.push(move)
