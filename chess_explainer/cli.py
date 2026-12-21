"""Command-line interface: ``chess-explainer game.pgn``."""

from __future__ import annotations

import argparse
import atexit
import os
import sys
import threading
import time
from pathlib import Path
from typing import Optional

import chess

from . import explain_game, read_game
from .engine import AnalysisCache, EngineNotFoundError, EngineSettings
from .human import DEFAULT_LEVEL, find_human_models
from .ratings import POOLS, pool_from_headers
from .lines import move_ref
from .render import (
    render_json,
    render_markdown,
    render_move_text,
    render_pgn,
    render_text,
    render_text_summary,
    render_text_title,
)

DEFAULT_CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "chess-explainer" / "analysis.json"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="chess-explainer",
        description="Explain every move of a chess game (Stockfish analysis + plain-English explanations).",
        epilog="Run 'chess-explainer serve' to open the web viewer (see 'chess-explainer serve --help'). "
               "To analyse a PGN file that is literally named 'serve', pass it as ./serve.",
    )
    p.add_argument("pgn", help="PGN file to analyse ('-' for stdin)")
    p.add_argument("-f", "--format", choices=["text", "markdown", "json", "pgn"], default="text",
                   help="output format (default: text)")
    p.add_argument("-o", "--output", help="write to this file instead of stdout")
    p.add_argument("--game", type=int, default=1, help="which game in the PGN file to analyse (1-based)")
    p.add_argument("--as", dest="perspective", metavar="SIDE_OR_NAME",
                   help="address one player as 'you': 'white', 'black', or a player name from the PGN headers")
    p.add_argument("--rating", type=int, metavar="RATING",
                   help="your rating (with --as), so the explanations fit your level; default: the PGN's")
    p.add_argument("--pool", choices=list(POOLS), metavar="POOL",
                   help="where --rating comes from: " + ", ".join(POOLS) +
                        " (default: the game's site and time control, else 'other', used as is)")
    p.add_argument("--short", action="store_true", help="only print the one-line explanations")
    add_engine_options(p)

    out = p.add_argument_group("display")
    out.add_argument("--color", choices=["auto", "always", "never"], default="auto", help="colored text output")
    out.add_argument("--width", type=int, default=92, help="text wrap width")
    out.add_argument("-q", "--quiet", action="store_true", help="no progress messages")
    out.add_argument("--no-stream", action="store_true",
                     help="print the text report only when the whole game is done (by default each "
                          "move is printed as soon as it is analysed, with the summary at the end)")
    return p


def add_engine_options(p: argparse.ArgumentParser) -> argparse._ArgumentGroup:
    """The engine and cache options, shared by the main command and ``serve``."""
    eng = p.add_argument_group("engine")
    eng.add_argument("--engine", help="path to a UCI engine (default: auto-detect Stockfish)")
    eng.add_argument("--depth", type=int, default=18, help="search depth per position (default: 18)")
    eng.add_argument("--movetime", type=float, help="seconds per position (overrides --depth)")
    eng.add_argument("--max-time", type=float, default=10.0,
                     help="stop any single search after this many seconds even if the depth isn't "
                          "reached (default: 10; 0 = no limit)")
    eng.add_argument("--multipv", type=int, default=3, help="lines per position (default: 3, min 2)")
    eng.add_argument("--workers", type=int,
                     help="engine processes analysing positions side by side (default: one per "
                          "performance core, at most 8)")
    eng.add_argument("--threads", type=int, default=1,
                     help="threads per engine process (default: 1; at a fixed depth, more engines "
                          "beat more threads)")
    eng.add_argument("--hash", type=int, default=256,
                     help="engine hash in MB, shared between the processes (default: 256)")
    eng.add_argument("--cache", default=str(DEFAULT_CACHE),
                     help=f"analysis cache file (default: {DEFAULT_CACHE})")
    eng.add_argument("--no-cache", action="store_true", help="don't read or write the analysis cache")
    hum = p.add_argument_group("human model (optional)")
    hum.add_argument("--human-level", type=int, default=DEFAULT_LEVEL, metavar="RATING",
                     help=f"rating to assume for a player when the PGN has none, on Lichess blitz's scale "
                          f"(default: {DEFAULT_LEVEL}); with Maia-1 each side uses the nearest installed band. "
                          "Needs Maia-3 or lc0 and the Maia weights, see the README")
    hum.add_argument("--no-human", action="store_true", help="don't use the human model even if it is installed")
    hum.add_argument("--lc0", help="path to lc0 (default: $CHESS_EXPLAINER_LC0 or lc0 on the PATH)")
    hum.add_argument("--maia-dir", help="folder with maia-1100.pb.gz ... maia-1900.pb.gz "
                                         "(default: $CHESS_EXPLAINER_MAIA_DIR or ~/.cache/chess-explainer/maia)")
    hum.add_argument("--human-model", choices=("auto", "maia3", "maia1"), default="auto",
                     help="which human model: Maia-3 when installed, else Maia-1 (default: auto)")
    hum.add_argument("--maia3", metavar="FILE",
                     help="Maia-3 weights, maia3-5m.pt (default: $CHESS_EXPLAINER_MAIA3 or "
                          "~/.cache/chess-explainer/maia3/maia3-5m.pt); needs the maia3 package and PyTorch")
    return eng


def human_model(args: argparse.Namespace):
    """The installed human model, Maia-3 or Maia-1 (else None);
    ``--human-level`` is the rating assumed for a player whose rating isn't
    known."""
    if args.no_human:
        return None
    return find_human_models(args.human_level, lc0=args.lc0, weights_dir=args.maia_dir,
                             family=args.human_model, maia3=args.maia3)


def engine_settings(args: argparse.Namespace) -> EngineSettings:
    """EngineSettings from the options added by :func:`add_engine_options`."""
    return EngineSettings(
        path=args.engine, depth=args.depth, movetime=args.movetime,
        multipv=max(2, args.multipv), threads=max(1, args.threads), workers=args.workers, hash_mb=args.hash,
        max_time=args.max_time or None,
    )


def cache_path(args: argparse.Namespace) -> Optional[str]:
    """The analysis cache file, or None with --no-cache."""
    return None if args.no_cache else args.cache


def _port(value: str) -> int:
    try:
        port = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a port number: {value!r}") from None
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError(f"port must be between 0 and 65535, not {port}")
    return port


def build_serve_parser() -> argparse.ArgumentParser:
    from .server import DEFAULT_HOST, DEFAULT_PORT, WEB_DIR_ENV

    p = argparse.ArgumentParser(
        prog="chess-explainer serve",
        description="Run the web viewer: a local web server with the board, the explanations, and an "
                    "Analyse button that runs Stockfish on this computer.",
    )
    p.add_argument("--host", default=DEFAULT_HOST,
                   help=f"address to listen on (default: {DEFAULT_HOST}, reachable from this computer only)")
    p.add_argument("--port", type=_port, default=DEFAULT_PORT,
                   help=f"port to listen on (default: {DEFAULT_PORT}; 0 picks a free one)")
    p.add_argument("--open", action="store_true", help="open the web viewer in your browser")
    p.add_argument("--web-dir", metavar="DIR",
                   help=f"serve the web app from DIR (default: ${WEB_DIR_ENV}, or the build inside the "
                        f"package, made with: cd web && npm install && npm run build)")
    p.add_argument("--verbose", action="store_true", help="log every request")
    hosted = p.add_argument_group("hosting for other people")
    hosted.add_argument("--public", action="store_true",
                        help="this server is for other people: the page says games are sent to it, and the "
                             "limits below apply")
    hosted.add_argument("--max-plies", type=int, metavar="N",
                        help="refuse games with more than N half-moves (default: 240 with --public, else no limit)")
    hosted.add_argument("--rate-limit", type=int, metavar="N",
                        help="analyses per visitor per hour (default: 15 with --public, else no limit)")
    hosted.add_argument("--trust-proxy", action="store_true",
                        help="identify visitors by X-Forwarded-For (use behind Cloud Run or another proxy that "
                             "sets it; never when the server is reachable directly)")
    add_engine_options(p)
    return p


def serve_main(argv: list[str]) -> int:
    """``chess-explainer serve ...``"""
    from .server import serve

    args = build_serve_parser().parse_args(argv)
    return serve(host=args.host, port=args.port, settings=engine_settings(args), cache_path=cache_path(args),
                 human=human_model(args),
                 web_dir=args.web_dir, open_browser=args.open, verbose=args.verbose,
                 password=os.environ.get("CHESS_EXPLAINER_PASSWORD") or None, public=args.public,
                 max_plies=args.max_plies, rate_limit=args.rate_limit, trust_proxy=args.trust_proxy)


class Status:
    """One live line on stderr: "Analysing 17...Bf7 (34/54) · 1:05".

    The clock keeps ticking while a long search runs, so a slow position is
    visibly working rather than looking stuck.  ``write`` prints to stdout
    without garbling the status line.
    """

    def __init__(self, enabled: bool, interactive: bool):
        self.enabled, self.interactive = enabled, interactive
        self.start = time.monotonic()
        self.text = ""
        self._lock = threading.Lock()
        self._stop = threading.Event()
        if enabled and interactive:
            threading.Thread(target=self._tick, daemon=True).start()

    def _elapsed(self) -> str:
        seconds = int(time.monotonic() - self.start)
        return f"{seconds // 60}:{seconds % 60:02d}"

    def _draw(self) -> None:
        if self.text:
            sys.stderr.write(f"\r\033[K{self.text} · {self._elapsed()}")
            sys.stderr.flush()

    def _tick(self) -> None:
        while not self._stop.wait(1.0):
            with self._lock:
                self._draw()

    def update(self, text: str) -> None:
        if not self.enabled:
            return
        with self._lock:
            self.text = text
            if self.interactive:
                self._draw()

    def write(self, output: str) -> None:
        with self._lock:
            if self.enabled and self.interactive and self.text:
                sys.stderr.write("\r\033[K")
                sys.stderr.flush()
            sys.stdout.write(output)
            sys.stdout.flush()
            if self.enabled and self.interactive:
                self._draw()

    def finish(self, message: str = "", extra: str = "") -> None:
        self._stop.set()
        with self._lock:
            if self.enabled and self.interactive and self.text:
                sys.stderr.write("\r\033[K")
            if self.enabled and message:
                sys.stderr.write(f"{message} ({self._elapsed()}){extra}\n")
            sys.stderr.flush()
            self.text = ""


def _move_refs(game) -> list[str]:
    """"1.e4", "1...e5", ... for the progress line."""
    board = game.board()
    refs = []
    for move in game.mainline_moves():
        refs.append(move_ref(board, move))
        board.push(move)
    return refs


def resolve_perspective(value: Optional[str], headers) -> Optional[chess.Color]:
    if not value:
        return None
    v = value.strip().lower()
    if v in ("white", "w"):
        return chess.WHITE
    if v in ("black", "b"):
        return chess.BLACK
    if headers.get("White", "").lower() == v:
        return chess.WHITE
    if headers.get("Black", "").lower() == v:
        return chess.BLACK
    raise SystemExit(f"--as: '{value}' is neither 'white'/'black' nor a player in this game "
                     f"({headers.get('White', '?')} vs {headers.get('Black', '?')})")


def main(argv: Optional[list[str]] = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv and argv[0] == "serve":
        return serve_main(argv[1:])
    args = build_parser().parse_args(argv)
    text = sys.stdin.read() if args.pgn == "-" else Path(args.pgn).read_text(encoding="utf-8", errors="replace")
    try:
        game = read_game(text, args.game - 1)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    perspective = resolve_perspective(args.perspective, game.headers)
    ratings = None
    if args.rating is not None:
        if perspective is None:
            print("error: --rating needs --as, to say which player it is", file=sys.stderr)
            return 2
        ratings = {perspective: (args.rating, args.pool or pool_from_headers(game.headers) or "other")}
    settings = engine_settings(args)
    cache = None if args.no_cache else AnalysisCache(args.cache)
    human = human_model(args)
    if human is not None:
        atexit.register(human.close)

    use_color = args.color == "always" or (args.color == "auto" and not args.output and sys.stdout.isatty())
    stream = args.format == "text" and not args.output and not args.no_stream
    status = Status(enabled=not args.quiet, interactive=sys.stderr.isatty())
    refs = _move_refs(game)

    def progress(stage: str, done: int, total: int) -> None:
        if done < total:
            status.update(f"Analysing {refs[done]} ({done + 1}/{total})")

    def on_move(move) -> None:
        if stream:
            status.write(render_move_text(move, color=use_color, width=args.width, short_only=args.short))

    if stream:
        status.write(render_text_title(game.headers, color=use_color))
    try:
        report = explain_game(game, settings=settings, cache=cache, perspective=perspective,
                              progress=progress, on_move=on_move, human=human, ratings=ratings)
    except EngineNotFoundError as exc:
        status.finish()
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        status.finish()
        print("\nInterrupted. The analysis so far is saved in the cache: run the same command again "
              "to continue where it stopped.", file=sys.stderr)
        return 130
    capped = (f"; {report.capped_searches} searches stopped at the {settings.max_time:g}s limit"
              if report.capped_searches and settings.max_time else "")
    status.finish(f"Analysed {len(refs)} moves", capped)

    if stream:
        sys.stdout.write(render_text_summary(report, color=use_color, width=args.width))
        return 0

    if args.format == "json":
        output = render_json(report)
    elif args.format == "pgn":
        output = render_pgn(report, game, short_only=args.short)
    elif args.format == "markdown":
        output = render_markdown(report, short_only=args.short)
    else:
        output = render_text(report, color=use_color, width=args.width, short_only=args.short)

    if args.output:
        Path(args.output).write_text(output, encoding="utf-8")
        if not args.quiet:
            print(f"Wrote {args.output}", file=sys.stderr)
    else:
        sys.stdout.write(output)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
