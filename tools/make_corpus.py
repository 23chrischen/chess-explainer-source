#!/usr/bin/env python3
"""Generate human-like test games with Maia self-play, for checking summaries on many kinds of game.

    python tools/make_corpus.py OUT_DIR [SEED] [COUNT]

Moves are sampled from the Maia policy (1100, 1500 and 1900 networks against each other).  Games end
the way real games do: mate, resignation when hopeless, draw rules, agreed draws and time losses.
Needs lc0, the Maia weights (tools/fetch_maia.py) and Stockfish.
"""
import random
import shutil
import sys
from pathlib import Path

import chess
import chess.engine
import chess.pgn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chess_explainer.human import MaiaModel, find_lc0, weights_file  # noqa: E402

OUT = Path(sys.argv[1])
SEED = int(sys.argv[2]) if len(sys.argv) > 2 else 1
LC0 = find_lc0()
if LC0 is None or any(weights_file(lvl) is None for lvl in (1100, 1500, 1900)):
    sys.exit("needs lc0 and the Maia 1100/1500/1900 weights (see the README)")
models = {lvl: MaiaModel(LC0, str(weights_file(lvl)), lvl) for lvl in (1100, 1500, 1900)}
sf = chess.engine.SimpleEngine.popen_uci(shutil.which("stockfish") or "/usr/games/stockfish")
sf.configure({"Threads": 1, "Hash": 32})

MATCHUPS = [(1100, 1100), (1500, 1500), (1900, 1900), (1900, 1100), (1100, 1900), (1500, 1100),
            (1500, 1900), (1900, 1500), (1100, 1500)]


def sample(preds, temp):
    moves, ps = zip(*preds)
    ws = [p ** (1 / temp) for p in ps]
    return random.choices(moves, ws)[0]


def play(white, black, temp, ending):
    board = chess.Board()
    hopeless = {chess.WHITE: 0, chess.BLACK: 0}  # the side to move's own turns in a row it was lost
    termination, result = "Normal", "*"
    while not board.is_game_over(claim_draw=True) and board.fullmove_number <= 90:
        lvl = white if board.turn == chess.WHITE else black
        board.push(sample(models[lvl].predict(board), temp))
        if board.is_game_over(claim_draw=True):
            break
        if len(board.move_stack) >= 16:
            info = sf.analyse(board, chess.engine.Limit(depth=9))
            pov = info["score"].pov(board.turn).score(mate_score=10000)
            hopeless[board.turn] = hopeless[board.turn] + 1 if pov < -700 else 0
            if hopeless[board.turn] >= 2 and random.random() < 0.7:
                result = "1-0" if board.turn == chess.BLACK else "0-1"
                termination = "resigned"
                break
            if ending == "time" and len(board.move_stack) > 50 and random.random() < 0.04:
                result = "1-0" if board.turn == chess.BLACK else "0-1"
                termination = "time forfeit"
                break
            if ending == "agree" and len(board.move_stack) > 30 and abs(pov) < 60 and random.random() < 0.1:
                result, termination = "1/2-1/2", "agreed"
                break
    if result == "*":
        outcome = board.outcome(claim_draw=True)
        if outcome:
            result = outcome.result()
            termination = outcome.termination.name.lower().replace("_", " ")
        else:
            result, termination = "1/2-1/2", "agreed"
    return board, result, termination


random.seed(SEED)
OUT.mkdir(parents=True, exist_ok=True)
n = int(sys.argv[3]) if len(sys.argv) > 3 else 12
for k in range(n):
    white, black = MATCHUPS[(k + SEED) % len(MATCHUPS)]
    temp = random.choice([0.8, 1.0, 1.0, 1.2])
    ending = random.choice(["normal", "normal", "time", "agree"])
    board, result, termination = play(white, black, temp, ending)
    game = chess.pgn.Game.from_board(board)
    game.headers.update({"Event": "Maia self-play", "Site": "corpus", "White": f"Maia {white}",
                         "Black": f"Maia {black}", "WhiteElo": str(white), "BlackElo": str(black),
                         "Result": result, "Termination": termination, "Round": f"{SEED}.{k}"})
    path = OUT / f"maia_{SEED}_{k:02d}.pgn"
    path.write_text(str(game) + "\n")
    print(path.name, white, black, result, termination, len(board.move_stack), flush=True)
for m in models.values():
    m.close()
sf.quit()
