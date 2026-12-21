#!/usr/bin/env python3
"""Print the strategy evidence for a game (stage 0 of design/long-term-strategy.md).

Two probes, for checking by hand which strategic claims the engine backs:

- Targets: per stretch of the game, which enemy pawns and pieces each side's
  moves keep hitting across the engine lines (no extra searches).
- Pawn breaks: for each pawn break a side has, what banning it for that
  side's next 3 moves costs, at two depths.  "agreed" marks breaks worth at
  least --min-cost pawns at every depth.

    python tools/strategy_probe.py game.pgn
    python tools/strategy_probe.py game.pgn --at 15 --alt gxf3   # also try 8.gxf3 instead of 8.Bxf3

No LLM and nothing stored except the usual analysis cache.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import chess
import chess.pgn

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chess_explainer.analysis import analyse_game  # noqa: E402
from chess_explainer.engine import AnalysisCache, Engine, EngineSettings  # noqa: E402
from chess_explainer.lines import move_ref  # noqa: E402
from chess_explainer.strategy import agreed, ban_cost, consensus_targets, pawn_breaks, pawn_to  # noqa: E402

SIDES = ((chess.WHITE, "White"), (chess.BLACK, "Black"))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("pgn")
    p.add_argument("--depth", type=int, default=14, help="depth of the game analysis (default: 14)")
    p.add_argument("--probe-depths", default="12,16", help="depths of the ban probes (default: 12,16)")
    p.add_argument("--window", type=int, default=8, help="plies per targets window (default: 8)")
    p.add_argument("--every", type=int, default=6, help="probe pawn breaks every N plies (default: 6)")
    p.add_argument("--at", type=int, action="append", help="probe pawn breaks after this ply (1-based) only")
    p.add_argument("--alt", help="with one --at: also probe the position after this move instead of the game's")
    p.add_argument("--min-cost", type=float, default=0.5, help="pawns a break must be worth (default: 0.5)")
    p.add_argument("--cache", help="analysis cache file")
    p.add_argument("--workers", type=int)
    args = p.parse_args(argv)
    depths = [int(d) for d in args.probe_depths.split(",")]

    with open(args.pgn) as f:
        game = chess.pgn.read_game(f)
    settings = EngineSettings(depth=args.depth, multipv=3, workers=args.workers)
    with Engine(settings, AnalysisCache(args.cache)) as engine:
        contexts = analyse_game(game, engine)
        white, black = game.headers.get("White", "?"), game.headers.get("Black", "?")
        print(f"# {white} - {black}, {len(contexts)} plies, analysis depth {args.depth}\n")

        print("## Targets (enemy units hit by each side's moves, first 6 half-moves of 3 lines per ply)\n")
        step = max(1, args.window // 2)
        for start in range(0, max(1, len(contexts) - step), step):
            end = min(len(contexts), start + args.window)
            first, last = contexts[start], contexts[end - 1]
            span = f"{move_ref(first.board, first.move)} to {move_ref(last.board, last.move)}"
            cells = []
            for side, name in SIDES:
                t = consensus_targets(contexts, start, end, side)
                hits = ", ".join(f"{sq} {k / t.lines:.1f}" for sq, k in t.top(3)) if t.lines else "-"
                cells.append(f"{name} hits {hits}")
            print(f"- {span}: " + "; ".join(cells))

        print(f"\n## Pawn breaks (cost of banning the break for 3 own moves, pawns, depths {args.probe_depths})\n")
        plies = args.at or list(range(args.every, len(contexts) + 1, args.every))
        boards = []
        for ply in plies:
            if 1 <= ply <= len(contexts):
                ctx = contexts[ply - 1]
                boards.append((f"after {move_ref(ctx.board, ctx.move)}", ctx.after))
                if args.alt and len(plies) == 1:
                    alt = ctx.board.copy(stack=False)
                    move = alt.parse_san(args.alt)
                    label = f"after {move_ref(alt, move)} instead"
                    alt.push(move)
                    boards.append((label, alt))
        for label, board in boards:
            rows = []
            for side, name in SIDES:
                for sq in pawn_breaks(board, side):
                    results = [ban_cost(engine, board, side, pawn_to(sq), depth=d) for d in depths]
                    if all(r is None or abs(r.cost) < 0.005 for r in results):
                        continue  # not possible, or the free line never plays it
                    costs = " / ".join("-" if r is None else f"{r.cost:+.2f}" for r in results)
                    mark = "  agreed" if agreed(results, args.min_cost) else ""
                    rows.append(f"  - {name} ...{chess.square_name(sq)}: {costs}{mark}"
                                if side == chess.BLACK else f"  - {name} {chess.square_name(sq)}: {costs}{mark}")
            print(f"- {label}" + ("" if rows else ": no pawn breaks"))
            for row in rows:
                print(row)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
