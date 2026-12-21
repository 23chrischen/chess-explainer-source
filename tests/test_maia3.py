"""Maia-3 as the human model: one network for every rating, asked over a
pipe (maia3_bridge.py), with the opponent's rating and the last positions."""

import json
import os

import chess
import pytest

from chess_explainer.human import (MAIA3_GRID, Maia3Bridge, Maia3Set, find_human_models, history_fens, level_of,
                                   levels_of, maia3_installed, predict_grid)
from chess_explainer.ratings import PlayerRating

from test_server import ENGINE_PATH, request, running


class FakeBridge:
    """Answers like the bridge: every legal move, the first one likelier
    the higher the rating.  Records each request."""

    def __init__(self):
        self.calls = []

    def query(self, fens, selfs, oppo):
        self.calls.append((list(fens), list(selfs), oppo))
        moves = [m.uci() for m in chess.Board(fens[-1]).legal_moves]
        rows = []
        for elo in selfs:
            first = min(0.9, elo / 3000)
            rest = (1 - first) / (len(moves) - 1)
            rows.append([first] + [rest] * (len(moves) - 1))
        return moves, rows

    def close(self):
        pass


def _ratings(white, black):
    return {chess.WHITE: PlayerRating(None, None, white, "default"),
            chess.BLACK: PlayerRating(None, None, black, "default")}


def test_history_is_oldest_first_and_capped():
    board = chess.Board()
    for san in "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d4".split():
        board.push_san(san)
    fens = history_fens(board)
    assert len(fens) == 8 and fens[-1] == board.fen()
    assert history_fens(chess.Board()) == [chess.Board().fen()]
    assert history_fens(chess.Board(board.fen())) == [board.fen()]  # no moves known: just the position


def test_levels_round_to_the_grid_and_the_opponent_is_the_other_player():
    bridge = FakeBridge()
    human = Maia3Set(bridge).for_players(_ratings(1620, 1180))
    assert level_of(human, chess.WHITE) == 1600 and level_of(human, chess.BLACK) == 1200
    assert levels_of(human) == MAIA3_GRID
    board = chess.Board()
    assert human.predict(board)[0][0] == next(iter(board.legal_moves))
    fens, selfs, oppo = bridge.calls[-1]
    assert selfs == [1600] and oppo == 1200  # White to move, facing Black's rating
    board.push_san("e4")
    human.predict(board)
    assert bridge.calls[-1][1:] == ([1200], 1600)
    assert len(bridge.calls[-1][0]) == 2  # with the position before e4


def test_the_grid_is_one_batch_and_reuses_what_is_cached():
    bridge = FakeBridge()
    human = Maia3Set(bridge).for_players(_ratings(1500, 1500))
    board = chess.Board()
    human.predict(board)
    grid = predict_grid(human, board)
    assert sorted(grid) == list(MAIA3_GRID)
    assert len(bridge.calls) == 2 and 1500 not in bridge.calls[1][1]  # the mover's level came from the cache
    assert len(bridge.calls[1][1]) == len(MAIA3_GRID) - 1
    predict_grid(human, board)
    human.predict(board)
    assert len(bridge.calls) == 2
    assert grid[2600][0][1] > grid[600][0][1]


def test_game_over_needs_no_question():
    bridge = FakeBridge()
    human = Maia3Set(bridge).for_players(_ratings(1500, 1500))
    mate = chess.Board("rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3")
    assert human.predict(mate) == [] and not bridge.calls


def test_choosing_the_family(tmp_path, monkeypatch):
    monkeypatch.setenv("CHESS_EXPLAINER_MAIA3", str(tmp_path / "missing.pt"))
    assert find_human_models(family="maia3") is None  # no weights: nothing, not Maia-1
    assert find_human_models(lc0="/nonexistent/lc0", weights_dir=tmp_path) is None  # auto: nothing installed


needs_maia3 = pytest.mark.skipif(not maia3_installed(), reason="the maia3 package / PyTorch are not installed")


@needs_maia3
def test_bridge_process_answers_with_legal_moves():
    # The architecture with untrained weights: checks the plumbing, not the predictions.
    bridge = Maia3Bridge(None, random_weights=True)
    try:
        board = chess.Board()
        for san in "e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5 d5 exd5".split():
            board.push_san(san)  # Black to move: the model sees a mirrored board
        human = Maia3Set(bridge).for_players(_ratings(1500, 1500))
        grid = predict_grid(human, board)
        for level in (600, 1500, 2600):
            rows = grid[level]
            assert {m for m, _ in rows} == set(board.legal_moves)
            assert abs(sum(p for _, p in rows) - 1) < 1e-3
        promo = chess.Board("8/P6k/8/8/8/8/8/K7 w - - 0 1")
        assert chess.Move.from_uci("a7a8n") in {m for m, _ in human.predict(promo)}
    finally:
        bridge.close()


@needs_maia3
def test_bridge_reports_missing_weights():
    with pytest.raises(RuntimeError):
        Maia3Bridge("/nonexistent/maia3-5m.pt")


@pytest.mark.skipif(not os.environ.get("CHESS_EXPLAINER_MAIA3"), reason="no Maia-3 weights ($CHESS_EXPLAINER_MAIA3)")
def test_real_maia3_when_installed():
    human = find_human_models(family="maia3")
    assert human is not None
    try:
        players = human.for_players(_ratings(1500, 1500))
        top = [m.uci() for m, _ in players.predict(chess.Board())[:2]]
        assert {"e2e4", "d2d4"} & set(top)
        board = chess.Board()
        board.push_san("e4")
        board.push_san("e5")
        board.push_san("Qh5")
        board.push_san("Nc6")
        board.push_san("Bc4")
        board.push_san("Nf6")  # Qxf7 is mate: strong players see it more often
        grid = predict_grid(players, board)
        qxf7 = chess.Move.from_uci("h5f7")
        p = {level: dict(grid[level]).get(qxf7, 0) for level in (800, 2400)}
        assert p[2400] > p[800] > 0.3
    finally:
        human.close()


@pytest.mark.skipif(ENGINE_PATH is None, reason="Stockfish is not installed")
def test_server_offers_the_maia3_source():
    with running(human=Maia3Set(FakeBridge())) as server:
        status, _, body = request(server, "GET", "/api/status")
        info = json.loads(body)
        assert info["human_model"] == "maia3" and info["human_levels"] == list(MAIA3_GRID)
        status, headers, body = request(server, "GET", "/source/maia3_bridge.py")
        assert status == 200 and headers["Content-Type"].startswith("text/plain")
        assert b"AGPL-3.0" in body and b"github.com/CSSLab/maia3" in body
