"""Ratings from any pool on the human model's scale, read from the PGN or
given by the reader, and a human model per player."""

import json
from pathlib import Path

import chess
import chess.engine
import pytest

from chess_explainer.explain import Explainer, _MoveExplainer
from chess_explainer.language import Voice
from chess_explainer.human import MaiaSet, PlayerModels, find_human_models, installed_levels, level_of
from chess_explainer.ratings import (MAX_RATING, MIN_RATING, POOLS, PlayerRating, model_rating, player_ratings,
                                     pool_from_headers)
from chess_explainer.server import _BadRequest, _parse_ratings

from test_human import StubHuman
from test_quick_wins import IMMORTAL_11, make_ctx

Cp = chess.engine.Cp
CASES = json.loads((Path(__file__).parent / "data" / "rating_cases.json").read_text())["cases"]


# -- conversion --------------------------------------------------------------------------------

@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c['pool']}-{c['rating']}")
def test_shared_cases(case):
    # The same table is checked by web/src/lib/ratings.test.ts.
    assert model_rating(case["rating"], case["pool"]) == case["model"]


def test_matches_the_published_anchors():
    # ChessGoals: chess.com blitz 1500 = Lichess blitz 1755; Lichess rapid 1905 = Lichess blitz 1755.
    assert model_rating(1500, "chesscom_blitz") == 1755
    assert model_rating(1905, "lichess_rapid") == 1755
    assert model_rating(1655, "chesscom_rapid") == 1755
    # chess.com rapid 1500 is about Lichess blitz 1620.
    assert abs(model_rating(1500, "chesscom_rapid") - 1620) <= 10


def test_every_pool_is_increasing_and_clamped():
    for pool in POOLS:
        values = [model_rating(r, pool) for r in range(200, 3201, 100)]
        assert values == sorted(values), pool
        assert MIN_RATING <= min(values) and max(values) <= MAX_RATING


def test_ecf_goes_through_fide():
    assert model_rating(2000, "ecf") == model_rating(2000, "fide")  # parity above ECF 1750
    assert model_rating(1500, "ecf") == model_rating(1600, "fide")  # 0.6 x 1500 + 700


def test_unknown_pool():
    with pytest.raises(ValueError):
        model_rating(1500, "icc")


# -- reading the PGN ---------------------------------------------------------------------------

@pytest.mark.parametrize("site,tc,pool", [
    ("Chess.com", "600", "chesscom_rapid"),
    ("Chess.com", "180+2", "chesscom_blitz"),
    ("Chess.com", "60", "chesscom_bullet"),
    ("Chess.com", "1/86400", "chesscom_daily"),
    ("https://lichess.org/abcd1234", "300+3", "lichess_blitz"),
    ("https://lichess.org/abcd1234", "600+5", "lichess_rapid"),
    ("https://lichess.org/abcd1234", "1800+20", "lichess_classical"),
    ("https://lichess.org/abcd1234", "60+0", "lichess_bullet"),
    ("Hastings ENG", "5400+30", None),
    ("Chess.com", "-", None),
])
def test_pool_from_headers(site, tc, pool):
    assert pool_from_headers({"Site": site, "TimeControl": tc}) == pool


def test_player_ratings_from_pgn_request_and_default():
    headers = {"Site": "Chess.com", "TimeControl": "600", "WhiteElo": "1450", "BlackElo": "?"}
    ratings = player_ratings(headers, {chess.BLACK: (1900, "fide")}, default=1300)
    assert ratings[chess.WHITE] == PlayerRating(1450, "chesscom_rapid", model_rating(1450, "chesscom_rapid"), "pgn")
    assert ratings[chess.BLACK].source == "request" and ratings[chess.BLACK].model == model_rating(1900, "fide")
    unknown = player_ratings({"WhiteElo": "1450"}, default=1300)  # no site: the pool is unknown
    assert unknown[chess.WHITE] == PlayerRating(None, None, 1300, "default")


# -- a model per player ------------------------------------------------------------------------

def _two_levels():
    after_c6 = chess.Board(IMMORTAL_11)
    white = StubHuman({}, level=1900)
    black = StubHuman({after_c6.epd(): [("c6b5", 0.50), ("h7h5", 0.10)]}, level=1100)
    ratings = {chess.WHITE: PlayerRating(2000, "fide", 1900, "pgn"), chess.BLACK: PlayerRating(None, None, 1100, "default")}
    return PlayerModels({chess.WHITE: white, chess.BLACK: black}, ratings)


def test_player_models_predict_for_the_side_to_move():
    human = _two_levels()
    board = chess.Board(IMMORTAL_11)  # Black to move
    assert human.predict(board)[0][0] == chess.Move.from_uci("c6b5")
    assert level_of(human, chess.WHITE) == 1900 and level_of(human, chess.BLACK) == 1100
    assert level_of(StubHuman(level=1500), chess.BLACK) == 1500  # a single model has one level


def test_the_level_lens_uses_the_movers_level():
    ctx = make_ctx(IMMORTAL_11, "c6b5", best=Cp(21), played=Cp(-145), other_uci="h7h5")
    ctx.classification = "mistake"
    ex = _MoveExplainer(Explainer(engine=None, human=_two_levels()), ctx)
    assert ex._level_lens_text().startswith("50% of players around 1100 would")  # Black's rating is unknown


def test_players_are_named_by_whose_level_not_by_the_models_number():
    """A converted rating (chess.com rapid 800 is about 1060 on the model's
    Lichess blitz scale) never shows up as an unexplained number."""
    models = {chess.WHITE: StubHuman(level=1100), chess.BLACK: StubHuman(level=1900)}
    ratings = {chess.WHITE: PlayerRating(800, "chesscom_rapid", 1060, "request"),
               chess.BLACK: PlayerRating(1500, "chesscom_rapid", 1655, "pgn")}
    human = PlayerModels(models, ratings)
    you = Explainer(human=human, voice=Voice(chess.WHITE))
    assert you.players_at(chess.WHITE) == "players at your level"
    assert you.players_at(chess.BLACK) == "players at your opponent's level"
    assert Explainer(human=human).players_at(chess.BLACK) == "players at Black's level"
    low = PlayerModels(models, {**ratings, chess.WHITE: PlayerRating(400, "chesscom_rapid", 738, "request")})
    assert Explainer(human=low).players_at(chess.WHITE) == "players around 1100 (the lowest level modelled)"
    unknown = PlayerModels(models, {**ratings, chess.WHITE: PlayerRating(None, None, 1500, "default")})
    assert Explainer(human=unknown).players_at(chess.WHITE) == "players around 1100"
    assert Explainer(human=StubHuman(level=1500)).players_at(chess.WHITE) == "players around 1500"


def test_maia_set_picks_the_nearest_installed_band(tmp_path):
    for level in (1100, 1900):
        (tmp_path / f"maia-{level}.pb.gz").write_bytes(b"x")
    assert installed_levels(tmp_path) == (1100, 1900)
    maia = MaiaSet("/nonexistent/lc0", tmp_path)
    assert maia.band(1450) == 1100 and maia.band(1550) == 1900 and maia.band(2600) == 1900
    assert find_human_models(lc0="/nonexistent/lc0", weights_dir=tmp_path, family="maia1") is None  # no lc0


def test_real_maia_set_when_installed():
    maia = find_human_models(family="maia1")
    if maia is None:
        pytest.skip("lc0 / Maia weights not installed")
    try:
        ratings = player_ratings({"Site": "Chess.com", "TimeControl": "600", "WhiteElo": "800", "BlackElo": "2400"})
        human = maia.for_players(ratings)
        assert level_of(human, chess.WHITE) == min(maia.levels)
        assert level_of(human, chess.BLACK) == max(maia.levels)
        assert human.predict(chess.Board())[0][0] == chess.Move.from_uci("e2e4")
    finally:
        maia.close()


# -- the request -------------------------------------------------------------------------------

def test_parse_ratings():
    assert _parse_ratings(None) == {}
    assert _parse_ratings({"black": {"rating": 1450, "pool": "chesscom_rapid"}}) == {chess.BLACK: (1450, "chesscom_rapid")}
    assert _parse_ratings({"white": {"rating": 1450}}) == {chess.WHITE: (1450, "other")}
    for bad in ([1], {"white": {"rating": "1450"}}, {"white": {"rating": 50}}, {"white": {"rating": 1450, "pool": "icc"}}):
        with pytest.raises(_BadRequest):
            _parse_ratings(bad)


def test_report_fields():
    from chess_explainer.language import Voice
    from chess_explainer.report import _human_level, _ratings
    human = _two_levels()
    assert _ratings(Explainer(engine=None, human=human))["white"] == {
        "rating": 2000, "pool": "fide", "model": 1900, "source": "pgn", "level": 1900}
    assert _human_level(Explainer(engine=None, voice=Voice(chess.BLACK), human=human)) == 1100
    assert _human_level(Explainer(engine=None, human=human)) is None  # neutral, and the levels differ
    assert _ratings(Explainer(engine=None, human=StubHuman())) is None


def test_cli_rating_needs_a_side(tmp_path, capsys):
    from chess_explainer.cli import main
    game = tmp_path / "g.pgn"
    game.write_text("1. e4 e5 *\n")
    assert main([str(game), "--rating", "1500", "--no-human"]) == 2
    assert "--rating needs --as" in capsys.readouterr().err
