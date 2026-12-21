"""Game-story detectors: repeated missed chances and runs of errors."""

from types import SimpleNamespace

import chess
import chess.engine

from chess_explainer.episodes import episodes, error_streaks, missed_chances
from chess_explainer.language import Voice

BXF7 = chess.Move.from_uci("c4f7")
OTHER = chess.Move.from_uci("a2a3")
FEN = "rnbqkbnr/pppp1ppp/8/4p3/2B1P3/8/PPPP1PPP/RNBQK1NR w KQkq - 0 3"


def ctx(number, color, best, played, loss, classification="best"):
    return SimpleNamespace(move_number=number, color=color, best_move=best, move=played, loss=loss,
                           classification=classification, board=chess.Board(FEN),
                           eval_before=chess.engine.Cp(0), eval_after=chess.engine.Cp(0))


def test_the_same_chance_missed_three_turns_running():
    contexts = []
    for n in (5, 6, 7):
        contexts.append(ctx(n, chess.WHITE, BXF7, OTHER, 0.12, "mistake"))
        contexts.append(ctx(n, chess.BLACK, None, None, 0.0))
    found = missed_chances(contexts, Voice())
    assert [item[1] for item in found] == ["White could have played Bxf7+ on moves 5, 6 and 7 and never did."]


def test_said_to_the_reader_when_the_reader_missed_it():
    contexts = [ctx(n, chess.WHITE, BXF7, OTHER, 0.12, "mistake") for n in (5, 6, 7)]
    assert missed_chances(contexts, Voice(chess.WHITE))[0][1].startswith("You could have played Bxf7+")


def test_a_chance_played_in_between_breaks_the_run():
    contexts = [ctx(5, chess.WHITE, BXF7, OTHER, 0.12, "mistake"),
                ctx(6, chess.WHITE, BXF7, BXF7, 0.0),
                ctx(7, chess.WHITE, BXF7, OTHER, 0.12, "mistake")]
    assert missed_chances(contexts, Voice()) == []


def test_small_losses_do_not_make_a_story():
    contexts = [ctx(n, chess.WHITE, BXF7, OTHER, 0.01, "good") for n in (5, 6, 7)]
    assert missed_chances(contexts, Voice()) == []


def test_two_in_a_row_need_a_big_loss():
    big = [ctx(n, chess.WHITE, BXF7, OTHER, 0.2, "blunder") for n in (5, 6)]
    small = [ctx(n, chess.WHITE, BXF7, OTHER, 0.07, "inaccuracy") for n in (5, 6)]
    assert "moves 5 and 6" in missed_chances(big, Voice())[0][1]
    assert missed_chances(small, Voice()) == []


def test_non_consecutive_moves_are_not_a_run():
    contexts = [ctx(n, chess.WHITE, BXF7, OTHER, 0.07, "inaccuracy") for n in (5, 6, 9)]
    assert missed_chances(contexts, Voice()) == []


def test_error_streak():
    contexts = []
    for n in (14, 15, 16):
        contexts.append(ctx(n, chess.BLACK, None, None, 0.1, "mistake"))
        contexts.append(ctx(n, chess.WHITE, None, None, 0.0, "best"))
    (total, text, *_), = error_streaks(contexts, Voice())
    assert text == "Black made three errors in a row, from move 14 to move 16." and total > 0.29


def test_two_errors_are_not_a_streak():
    contexts = [ctx(n, chess.BLACK, None, None, 0.1, "mistake") for n in (14, 15)]
    assert error_streaks(contexts, Voice()) == []


def test_episodes_are_capped_and_ordered_by_cost():
    contexts = [ctx(n, chess.BLACK, None, None, 0.1, "mistake") for n in (1, 2, 3)]
    contexts += [ctx(n, chess.WHITE, BXF7, OTHER, 0.3, "blunder") for n in (5, 6, 7)]
    texts = episodes(contexts, Voice())
    assert texts[0].startswith("White could have played") and len(texts) == 2


# -- both sides missing the same move -----------------------------------------------------------

from chess_explainer.episodes import rank, slow_slides, turning_points  # noqa: E402

Cp = chess.engine.Cp


def test_both_sides_missed_it_when_the_other_side_kept_allowing_it():
    contexts = []
    for n in (5, 6, 7):
        contexts.append(ctx(n, chess.WHITE, BXF7, OTHER, 0.12, "mistake"))
        reply = ctx(n, chess.BLACK, None, None, 0.08, "inaccuracy")
        reply.reply_line = SimpleNamespace(move=BXF7)
        contexts.append(reply)
    text = missed_chances(contexts, Voice())[0][1]
    assert text == "Both sides missed Bxf7+ on moves 5, 6 and 7: White never played it and Black never stopped it."
    assert missed_chances(contexts, Voice(chess.BLACK))[0][1].endswith("your opponent never played it and you never stopped it.")


def test_one_side_only_when_the_other_side_did_not_allow_it_each_time():
    contexts = []
    for n, allowed in ((5, True), (6, False), (7, True)):
        contexts.append(ctx(n, chess.WHITE, BXF7, OTHER, 0.12, "mistake"))
        reply = ctx(n, chess.BLACK, None, None, 0.08 if allowed else 0.0)
        reply.reply_line = SimpleNamespace(move=BXF7 if allowed else OTHER)
        contexts.append(reply)
    assert missed_chances(contexts, Voice())[0][1].startswith("White could have played Bxf7+")


# -- slow slides -----------------------------------------------------------------------------------

def scored(number, color, before_cp, after_cp, loss, classification="inaccuracy"):
    c = ctx(number, color, None, None, loss, classification)
    c.eval_before, c.eval_after = Cp(before_cp), Cp(after_cp)
    return c


def test_slow_slide_with_no_single_big_mistake():
    # White: +0.30 -> -1.60 over four moves, each losing a little.
    evals = [(30, -10), (-10, -50), (-50, -100), (-100, -160)]
    contexts = [scored(20 + k, chess.WHITE, b, a, 0.04) for k, (b, a) in enumerate(evals)]
    (_, text, *_), = slow_slides(contexts, Voice())
    assert text.startswith("White slid from equal to ") and "between move 20 and move 23" in text
    assert "no single move was a blunder" in text


def test_no_slide_when_one_move_was_a_real_mistake_or_the_level_held():
    big = [scored(20, chess.WHITE, 30, -10, 0.04), scored(21, chess.WHITE, -10, -200, 0.25, "mistake"),
           scored(22, chess.WHITE, -200, -250, 0.04)]
    assert slow_slides(big, Voice()) == []
    held = [scored(20 + k, chess.WHITE, 400, 380, 0.04) for k in range(4)]  # still winning throughout
    assert slow_slides(held, Voice()) == []


# -- turning points -------------------------------------------------------------------------------

def test_rank_is_from_the_movers_side():
    assert rank(Cp(500), chess.WHITE) == 4 and rank(Cp(500), chess.BLACK) == -4 and rank(Cp(0), chess.BLACK) == 0


def test_turning_point_must_stand_after_the_reply():
    swing = scored(18, chess.WHITE, 150, -400, 0.4, "blunder")
    taken = scored(18, chess.BLACK, -400, -450, 0.0, "best")      # Black keeps it
    missed = scored(18, chess.BLACK, -400, 150, 0.4, "miss")      # Black gives it back
    assert turning_points([swing, taken]) == {0: (2, -4)}
    # White's slip is not a turning point; Black handing it back is one (for Black).
    assert turning_points([swing, missed]) == {1: (4, -2)}


def test_small_band_changes_are_not_turning_points():
    nudge = scored(10, chess.WHITE, 40, -40, 0.06)  # slightly better -> slightly worse
    assert turning_points([nudge]) == {}
