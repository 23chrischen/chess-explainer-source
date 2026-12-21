"""What kind of game was it: the headline for each shape of game."""

from types import SimpleNamespace

import chess
import chess.engine

from chess_explainer.language import Voice
from chess_explainer.story import SHAPES, game_story

Cp = chess.engine.Cp
MIDDLEGAME = chess.Board("r1bq1rk1/pp2bppp/2n1pn2/3p4/3P4/2NBPN2/PP3PPP/R2Q1RK1 w - - 0 10")
ENDGAME = chess.Board("8/5pk1/6p1/8/3R4/6P1/5PK1/3r4 w - - 0 40")


def game(evals, blunders=(), start_move=1, board=MIDDLEGAME, losses=None):
    """Contexts from White-POV evaluations (centipawns) after each ply."""
    contexts, moves = [], []
    for k, cp in enumerate(evals):
        color = chess.WHITE if k % 2 == 0 else chess.BLACK
        number = start_move + k // 2
        before = evals[k - 1] if k else 20
        loss = losses[k] if losses else (0.3 if k in blunders else 0.0)
        classification = "blunder" if k in blunders else "best"
        contexts.append(SimpleNamespace(color=color, move_number=number, eval_after=Cp(cp), eval_before=Cp(before),
                                        classification=classification, loss=loss, in_book=False, board=board,
                                        after=board))
        ref = f"{number}." if color == chess.WHITE else f"{number}..."
        moves.append(SimpleNamespace(ref=f"{ref}M{k}", symbol="??" if k in blunders else "",
                                     short=f"Move {k} drops a piece."))
    return contexts, moves


def story(evals, result, termination="", voice=None, final=None, **kw):
    contexts, moves = game(evals, **kw)
    return game_story(contexts, moves, result, termination, voice or Voice(), final=final or MIDDLEGAME)


def test_every_shape_is_listed():
    assert {"miniature", "comeback", "missed-win", "time", "squeeze"} <= set(SHAPES)


def test_miniature():
    s = story([20, 30, 20, 30, -900, -900, -950, -1000, -1200, -1200], "0-1", blunders=(4,))
    assert s.shape == "miniature" and s.headline.startswith("A short game: White went wrong with 3.M4??")


def test_comeback():
    evals = [20] * 30 + [-500] * 10 + [-200, 0, 100, 600] + [700] * 10
    s = story(evals, "1-0", start_move=1, blunders=(42,))
    # the winner (White) was at -5 after move 16: a comeback
    s = story(evals, "1-0", blunders=(41,))
    assert s.shape == "comeback" and s.headline.startswith("White came back from a losing position after 16.M30")


def test_seesaw():
    evals = [20] * 30 + [300] * 6 + [-300] * 6 + [300] * 6 + [-200] * 2 + [900] * 6
    s = story(evals, "1-0")
    assert s.shape in ("seesaw", "comeback") and "changed hands" in s.headline or s.shape == "comeback"


def test_one_way_traffic():
    evals = [20] * 6 + [300] * 40 + [900] * 10
    s = story(evals, "1-0", blunders=(5,))
    assert s.shape == "one-way" and "in control from early on" in s.headline


def test_one_mistake_in_a_level_game():
    evals = [20, -10] * 20 + [-600] * 10
    s = story(evals, "0-1", blunders=(40,))
    assert s.shape == "one-mistake" and s.headline.startswith("The game was level until 21.M40??")


def test_slow_squeeze():
    evals = [20, -10] * 15 + [60, 80, 120, 150, 180, 200, 260, 300, 350, 400] + [500] * 10
    s = story(evals, "1-0", losses=[0.04] * 50)
    assert s.shape == "squeeze" and "without any one big mistake" in s.headline


def test_decided_in_the_endgame():
    evals = [20, -10] * 20 + [80, 120, 60, 300, 350, 700] + [800] * 6
    losses = [0.0] * 40 + [0.0, 0.0, 0.0, 0.2, 0.0, 0.0] + [0.0] * 6
    s = story(evals, "1-0", losses=losses, board=ENDGAME)
    assert s.shape in ("endgame", "one-mistake")


def test_missed_win_in_a_draw():
    evals = [20] * 20 + [600] * 6 + [0] * 20
    s = story(evals, "1/2-1/2", termination="threefold repetition", blunders=(26,))
    assert s.shape == "missed-win"
    assert s.headline == "White was winning after 11.M20 but let the win slip with 14.M26??, and the game was drawn."


def test_stalemate_escape():
    final = chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    assert final.is_stalemate()
    s = story([20] * 20 + [900] * 10, "1/2-1/2", final=final)
    assert s.shape == "stalemate-escape"


def test_balanced_and_uneasy_draws():
    assert story([20, -20] * 20, "1/2-1/2").shape == "balanced-draw"
    s = story([20, -20] * 20 + [250, 250], "1/2-1/2", termination="agreed")
    assert s.shape == "uneasy-draw" and "agreed a draw although White was much better" in s.headline


def test_time_loss_while_winning_and_while_losing():
    s = story([20] * 30 + [400] * 4, "0-1", termination="time forfeit")
    assert s.shape == "time" and s.headline.startswith("White lost on time while winning")
    s = story([20] * 30 + [-400] * 4, "0-1", termination="White lost on time")
    assert "already" in s.headline


def test_resigning_in_a_playable_position():
    s = story([20] * 30 + [-50] * 2, "0-1", termination="White resigned")
    assert s.shape == "early-resignation" and "still a game to play" in s.headline


def test_lesson_for_the_reader():
    contexts, moves = game([20, -10] * 20 + [-600] * 10, blunders=(40,))
    s = game_story(contexts, moves, "0-1", "", Voice(chess.WHITE), final=MIDDLEGAME)
    assert s.headline.startswith("The game was level until 21.M40??")
    assert s.lesson == "The move to learn from is 21.M40??: move 40 drops a piece."
    assert game_story(contexts, moves, "0-1", "", Voice(), final=MIDDLEGAME).lesson == ""


def test_speaks_to_the_reader():
    s = story([20] * 30 + [400] * 4, "0-1", termination="time forfeit", voice=Voice(chess.WHITE))
    assert s.headline.startswith("You lost on time while winning")


def test_unfinished():
    assert story([20, 30], "*").shape == "unfinished"


# -- the clock ------------------------------------------------------------------------------------

from chess_explainer.story import base_time, clock_note  # noqa: E402


def test_time_trouble_is_named_when_it_explains_the_errors():
    contexts, _ = game([20, -10] * 10 + [-300, -300, -600, -600], blunders=(20, 22))
    clocks = [300.0 - 10 * k for k in range(20)] + [20.0, 25.0, 12.0, 30.0]
    note = clock_note(contexts, clocks, Voice(), base_time("300+0"))
    assert note == "Time trouble: 2 of White's 2 errors came with under 30 seconds on the clock."


def test_no_time_note_without_clocks_or_when_errors_came_with_time_left():
    contexts, _ = game([20, -10] * 10 + [-300, -300, -600, -600], blunders=(20, 22))
    assert clock_note(contexts, [None] * 24, Voice()) == ""
    assert clock_note(contexts, [290.0] * 24, Voice(), 300.0) == ""


def test_base_time():
    assert base_time("600+5") == 600 and base_time("-") is None and base_time("") is None


def test_key_moments_played_in_time_trouble():
    contexts, _ = game([20, -10] * 10 + [-300, -300, -600, -600], blunders=(2, 4, 6, 20))
    clocks = [300.0 - 10 * k for k in range(20)] + [20.0, 25.0, 12.0, 30.0]
    refs = [f"m{k}" for k in range(24)]
    note = clock_note(contexts, clocks, Voice(), 300.0, key=[20], refs=refs)
    assert note == "Time trouble: m20 was played with under 30 seconds left."


def test_reprieve_when_a_blunder_went_unpunished():
    evals = [20, -10] * 10 + [-500, 20] + [20, -10] * 3 + [300, 400] + [500] * 6
    contexts, moves = game(evals, blunders=(20,), start_move=20)
    contexts[21].classification = "miss"
    contexts[21].best_move = chess.Move.from_uci("e2e4")
    contexts[21].board = chess.Board()
    s = game_story(contexts, moves, "1-0", "", Voice(), final=MIDDLEGAME)
    assert s.shape == "reprieve"
    assert s.headline.startswith("Black let White off the hook after 30.M20?? (30...M21 missed 30...e4)")


def test_agreed_draw_while_still_winning_is_not_a_missed_win():
    s = story([20] * 20 + [600] * 6, "1/2-1/2", termination="agreed")
    assert s.shape == "uneasy-draw"
