# SPDX-License-Identifier: AGPL-3.0-or-later
"""Maia-3 as a separate program: positions in, move probabilities out.

Maia-3 (https://github.com/CSSLab/maia3) is AGPL-3.  This file is the only
part of chess-explainer that imports it, and it is licensed AGPL-3 too.  The
explainer never imports this module: it starts it as its own process
(``python -m chess_explainer.maia3_bridge``) and talks to it over a pipe,
as it does with Stockfish and lc0 (see human.py, :class:`Maia3Set`).  The
maia3 package is used unmodified.

Protocol, one JSON object per line.  Request::

    {"fens": ["<oldest>", ..., "<current>"], "self": [600, 700, ...], "oppo": 1500}

``fens`` are the current position and up to 7 before it (the model looks
at the last 8); ``self`` the ratings to predict the mover at (one batch);
``oppo`` the opponent's rating.  Reply::

    {"moves": ["e2e4", ...], "p": [[...], ...]}

with ``p[i][j]`` the probability that a player rated ``self[i]`` plays
``moves[j]``, over the legal moves.  The first line written is
``{"ready": true, "model": "maia3-5m"}`` once the weights are loaded, or
``{"error": "..."}``.

    python -m chess_explainer.maia3_bridge --model 5m --checkpoint /path/maia3-5m.pt
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import deque


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Maia-3 move probabilities over a JSON pipe")
    p.add_argument("--model", default="5m", help="Maia-3 alias: 5m, 23m or 79m (sets the architecture)")
    p.add_argument("--checkpoint", help="local .pt file (default: download from Hugging Face into its cache)")
    p.add_argument("--threads", type=int, default=1, help="CPU threads for PyTorch")
    p.add_argument("--random-weights", action="store_true",
                   help="skip loading weights (for timing the architecture only)")
    args = p.parse_args(argv)
    try:
        import chess
        import torch
        from maia3.dataset import get_historical_tokens, get_legal_moves_mask, tokenize_board
        from maia3.model_registry import resolve_checkpoint_path, resolve_model_spec
        from maia3.models import MAIA3Model
        from maia3.utils import get_all_possible_moves, mirror_move

        torch.set_num_threads(max(1, args.threads))
        spec = resolve_model_spec(args.model)
        cfg = argparse.Namespace(**spec.config)
        model = MAIA3Model(cfg)
        if not args.random_weights:
            path = args.checkpoint or resolve_checkpoint_path(spec)
            state = torch.load(path, map_location="cpu", weights_only=True)
            state = state.get("model_state_dict", state) if isinstance(state, dict) else state
            missing, unexpected = model.load_state_dict({k.replace("smolgen", "gab"): v for k, v in state.items()},
                                                        strict=False)
            if missing or unexpected:
                raise RuntimeError(f"checkpoint does not fit {spec.name}: missing {missing[:3]}, "
                                   f"unexpected {unexpected[:3]}")
        model.eval()
    except Exception as exc:  # noqa: BLE001 - reported to the parent process
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}), flush=True)
        return 1

    vocab = {m: i for i, m in enumerate(get_all_possible_moves())}
    print(json.dumps({"ready": True, "model": spec.name}), flush=True)

    for raw in sys.stdin:
        if not raw.strip():
            continue
        try:
            req = json.loads(raw)
            boards = [chess.Board(fen) for fen in req["fens"]][-cfg.history:]
            board = boards[-1]
            history = deque((tokenize_board(b) for b in boards), maxlen=cfg.history)
            tokens = get_historical_tokens(history, cfg, base=0.0, inc=0.0, clk_left_before=0.0, clk_ponder=0.0)
            selfs = [int(e) for e in req["self"]]
            legal = list(board.legal_moves)
            if not legal:
                print(json.dumps({"moves": [], "p": [[] for _ in selfs]}), flush=True)
                continue
            # The model sees the board from the mover's side: Black's moves are mirrored.
            index = [vocab[m.uci() if board.turn == chess.WHITE else mirror_move(m.uci())] for m in legal]
            mask = get_legal_moves_mask(board, vocab)
            with torch.no_grad():
                logits, _value, _ = model(tokens.unsqueeze(0).expand(len(selfs), -1, -1),
                                          torch.tensor(selfs, dtype=torch.long),
                                          torch.full((len(selfs),), int(req["oppo"]), dtype=torch.long))
                probs = torch.softmax(logits.float().masked_fill(~mask, float("-inf")), dim=-1)[:, index]
            print(json.dumps({"moves": [m.uci() for m in legal],
                              "p": [[round(x, 5) for x in row] for row in probs.tolist()]}), flush=True)
        except Exception as exc:  # noqa: BLE001 - one bad request shouldn't end the process
            print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
