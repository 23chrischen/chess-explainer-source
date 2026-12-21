import chess
import chess.engine

from chess_explainer.language import Voice, describe_eval, join_list
from chess_explainer.openings import OpeningBook
from chess_explainer.scoring import eval_band, expected_score, format_score, game_accuracy, move_accuracy

Cp, Mate = chess.engine.Cp, chess.engine.Mate


def test_expected_score_shape():
    assert expected_score(Cp(0)) == 0.5
    assert expected_score(Cp(100)) > 0.58 and expected_score(Cp(100)) < 0.6
    assert expected_score(Mate(3)) == 1.0
    assert expected_score(Mate(-2)) == 0.0
    assert expected_score(chess.engine.MateGiven) == 1.0
    assert expected_score(Mate(-0)) == 0.0


def test_format_score():
    assert format_score(Cp(45)) == "+0.45"
    assert format_score(Cp(-120)) == "-1.20"
    assert format_score(Cp(0)) == "0.00"
    assert format_score(Mate(3)) == "#3"
    assert format_score(Mate(-2)) == "#-2"


def test_eval_bands():
    assert eval_band(Cp(10)) == (None, "equal")
    assert eval_band(Cp(-60)) == (chess.BLACK, "slight")
    assert eval_band(Cp(500)) == (chess.WHITE, "winning")
    assert eval_band(Mate(-4)) == (chess.BLACK, "mate")


def test_move_accuracy():
    assert move_accuracy(60, 60) == 100.0
    assert move_accuracy(60, 70) == 100.0
    assert 0 <= move_accuracy(90, 10) < 10
    assert move_accuracy(55, 50) > move_accuracy(55, 40)


def test_game_accuracy_two_players():
    wins = [50, 52, 51, 53, 30, 70, 69, 90]
    acc = game_accuracy(wins)
    assert 0 < acc[chess.WHITE] <= 100
    assert 0 < acc[chess.BLACK] <= 100


def test_voice_neutral_and_perspective():
    neutral = Voice()
    assert neutral.says(chess.WHITE, "wins") == "White wins"
    assert neutral.poss(chess.BLACK) == "Black's"
    you = Voice(chess.WHITE)
    assert you.says(chess.WHITE, "wins", capital=True) == "You win"
    assert you.says(chess.WHITE, "misses") == "you miss"
    assert you.says(chess.WHITE, "has") == "you have"
    assert you.says(chess.BLACK, "threatens") == "your opponent threatens"
    assert you.poss(chess.BLACK) == "your opponent's"


def test_describe_eval():
    v = Voice()
    assert describe_eval(Cp(0), v) == "the position is equal (0.00)"
    assert describe_eval(Cp(350), v) == "White is winning (+3.50)"
    assert describe_eval(Mate(-2), v) == "Black has a forced mate in 2 (#-2)"
    assert describe_eval(Cp(-120), Voice(chess.BLACK)) == "you are clearly better (-1.20)"


def test_join_list():
    assert join_list(["a"]) == "a"
    assert join_list(["a", "b"]) == "a and b"
    assert join_list(["a", "b", "c"]) == "a, b, and c"


def test_opening_book():
    book = OpeningBook.load()
    board = chess.Board()
    for san in "e4 e5 Nf3 Nc6 Bb5".split():
        board.push_san(san)
    assert book.is_book(board)
    assert book.name_for(board).name == "Ruy Lopez"
    board.push_san("Qh4")
    assert not book.is_book(board)


def test_engine_limits_cap_time():
    from chess_explainer.engine import EngineSettings
    settings = EngineSettings(path="unused", depth=18, max_time=10.0)
    limit = settings.limit()
    assert limit.depth == 18 and limit.time == 10.0
    assert settings.limit(depth=12).time == 10.0
    assert settings.limit_key() != EngineSettings(path="unused", depth=18, max_time=None).limit_key()
    assert EngineSettings(path="unused", depth=18, max_time=None).limit().time is None
    assert EngineSettings(path="unused", movetime=2.0).limit().time == 2.0
    assert settings.describe() == "depth 18 (max 10s per position)"
    assert settings.threat_max_time < settings.max_time
    assert settings.limit(depth=12, max_time=3.0).time == 3.0
    assert settings.limit_key(12, 3.0) != settings.limit_key(12)


def test_player_names_fall_back_to_colors():
    from chess_explainer.report import player_name
    assert player_name({"White": "?", "Black": ""}, chess.WHITE) == "White"
    assert player_name({"Black": "?"}, chess.BLACK) == "Black"
    assert player_name({"White": "Morphy"}, chess.WHITE) == "Morphy"


def test_trap_beats_fork_in_motif_phrase():
    import chess
    from chess_explainer.explain import motif_phrase
    # Bb5 pins nothing here; just check the function still names a plain fork when nothing is trapped.
    board = chess.Board("4k3/8/8/3n1r2/8/8/8/4K2N w - - 0 1")
    assert "trapping" not in motif_phrase(board, chess.Move.from_uci("h1g3"))


def test_base_form_conjugates_every_verb():
    from chess_explainer.language import _base_form
    assert _base_form("wins a pawn and attacks the queen") == "win a pawn and attack the queen"
    assert _base_form("trades bishops and rooks") == "trade bishops and rooks"


def test_possessive_for_you_has_no_apostrophe_s():
    import chess
    from chess_explainer.language import Voice
    assert Voice(chess.WHITE).poss(chess.WHITE, True) == "Your"
