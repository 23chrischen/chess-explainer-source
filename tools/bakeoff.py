#!/usr/bin/env python3
"""Which human model predicts the moves in these games better: Maia-1 or Maia-3?

    python tools/bakeoff.py GAMES.pgn [MORE.pgn ...] [--as NAME] [--json OUT]

For every move (or only the moves of the player named with --as), each
model is asked what a player at the mover's rating would play, the rating
coming from the PGN (Elo headers, converted from the site's pool as the
explainer does; 1500 when unknown, or --rating).  Reported per model:

- top-1: how often the model's most likely move is the move played;
- top-3: how often the move played is among its three likeliest;
- log-loss: the mean -ln p(move played) (lower is better; p floored at 0.1%);
- p(played): the mean probability given to the move played.

The same numbers are shown after the opening (from move 11), where book
moves no longer flatter every model.  For Maia-3 the tool also finds the
rating whose predictions fit the player's moves best ("your moves look most
like a ~1650 player").  Maia-3 runs twice: with the last positions as
history (as the explainer runs it) and with the current position only (the
maia3-uci default).

Maia-1 games made by tools/make_corpus.py were played *by* Maia-1, so they
favour it: use real games.  Needs lc0 + the Maia-1 weights and/or the maia3
package + its weights ($CHESS_EXPLAINER_MAIA3); a missing model is skipped.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import chess
import chess.pgn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chess_explainer.human import (MAIA3_GRID, Maia3Bridge, Maia3Set, MaiaSet, find_lc0, installed_levels,  # noqa: E402
                                   maia3_checkpoint, maia3_installed, probability_of)
from chess_explainer.ratings import player_ratings  # noqa: E402

FLOOR = 0.001
OPENING_PLIES = 20


def positions(paths, name, default):
    """(board before the move with its history, the move, mover's rating, opponent's rating, ply)."""
    for path in paths:
        with open(path, encoding="utf-8", errors="replace") as fh:
            while (game := chess.pgn.read_game(fh)) is not None:
                ratings = player_ratings(game.headers, default=default)
                sides = {chess.WHITE: game.headers.get("White", ""), chess.BLACK: game.headers.get("Black", "")}
                board = game.board()
                for ply, move in enumerate(game.mainline_moves()):
                    mover = board.turn
                    if name is None or sides[mover].lower() == name.lower():
                        yield board.copy(), move, ratings[mover].model, ratings[not mover].model, ply
                    board.push(move)


class Score:
    def __init__(self):
        self.n = self.top1 = self.top3 = 0
        self.loss = self.p = 0.0

    def add(self, preds, move):
        p = probability_of(preds, move)
        ranked = [m for m, _ in preds]
        self.n += 1
        self.top1 += bool(ranked) and ranked[0] == move
        self.top3 += move in ranked[:3]
        self.loss += -math.log(max(p, FLOOR))
        self.p += p

    def row(self):
        n = max(self.n, 1)
        return {"moves": self.n, "top1": self.top1 / n, "top3": self.top3 / n, "log_loss": self.loss / n,
                "p_played": self.p / n}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pgn", nargs="+")
    ap.add_argument("--as", dest="name", help="only this player's moves (the PGN's White/Black name)")
    ap.add_argument("--rating", type=int, default=1500, help="rating on Maia's scale when the PGN has none")
    ap.add_argument("--maia-dir", help="Maia-1 weights folder")
    ap.add_argument("--maia3", help="Maia-3 weights (maia3-5m.pt)")
    ap.add_argument("--maia3-model", default="5m", help="Maia-3 size: 5m, 23m or 79m")
    ap.add_argument("--json", help="also write the numbers here")
    args = ap.parse_args()

    models = {}
    lc0 = find_lc0()
    if lc0 and installed_levels(args.maia_dir):
        maia1 = MaiaSet(lc0, args.maia_dir)
        models["Maia-1"] = lambda board, me, opp: maia1.model(me).predict(board)
        print(f"Maia-1 bands: {', '.join(map(str, maia1.levels))}", file=sys.stderr)
    maia3 = None
    weights = maia3_checkpoint(args.maia3)
    if weights and maia3_installed():
        maia3 = Maia3Set(Maia3Bridge(str(weights), model=args.maia3_model))
        models["Maia-3"] = lambda board, me, opp: maia3.predict_levels(board, (maia3.band(me),), opp)[maia3.band(me)]
        models["Maia-3, no history"] = (
            lambda board, me, opp: maia3.predict_levels(chess.Board(board.fen()), (maia3.band(me),), opp)[maia3.band(me)])
    if not models:
        sys.exit("no human model installed (see the docstring)")

    scores = {name: (Score(), Score()) for name in models}
    fit = {level: 0.0 for level in MAIA3_GRID}  # Maia-3 log-loss of every move at each rating
    for board, move, me, opp, ply in positions(args.pgn, args.name, args.rating):
        for name, predict in models.items():
            preds = predict(board, me, opp)
            scores[name][0].add(preds, move)
            if ply >= OPENING_PLIES:
                scores[name][1].add(preds, move)
        if maia3 is not None:
            for level, preds in maia3.predict_grid(board, opp).items():
                fit[level] += -math.log(max(probability_of(preds, move), FLOOR))

    out = {name: {"all": all_.row(), "after_opening": later.row()} for name, (all_, later) in scores.items()}
    print("| model | moves | top-1 | top-3 | log-loss | p(played) | after move 10: top-1 | log-loss |")
    print("|---|---|---|---|---|---|---|---|")
    for name, rows in out.items():
        a, b = rows["all"], rows["after_opening"]
        print(f"| {name} | {a['moves']} | {a['top1']:.1%} | {a['top3']:.1%} | {a['log_loss']:.3f} | "
              f"{a['p_played']:.1%} | {b['top1']:.1%} | {b['log_loss']:.3f} |")
    if maia3 is not None:
        best = min(fit, key=fit.get)
        out["maia3_best_fit_rating"] = best
        print(f"\nMaia-3 fits these moves best at a rating of about {best} (Lichess blitz scale).")
        maia3.close()
    if args.json:
        Path(args.json).write_text(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
