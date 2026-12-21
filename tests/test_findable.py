"""Choosing a "Better was ..." move the player could find (findable.py), and
the explainer collecting the options and their puzzle steps."""

import json
import random
from pathlib import Path

import chess
import chess.engine
import pytest

from chess_explainer.engine import EngineLine
from chess_explainer.explain import Explainer, _MoveExplainer
from chess_explainer.findable import DEFAULT_STYLE, PLACEHOLDER, STYLES, Better, Option, Step, compose, fill, pick

from test_human import StubHuman
from test_quick_wins import line_of, make_ctx

Cp = chess.engine.Cp
CASES = json.loads((Path(__file__).parent / "data" / "findable_cases.json").read_text())


def opt(ref, value, p, engine=False, steps=()):
    return Option(uci=ref, ref=ref, value=value, engine=engine, p={1500: p, 1100: p / 2},
                  steps=[Step(ref=s, after="x", uci=s, p={1500: q, 1100: q / 2}, text=f"Then {s} ({{pct}}).")
                         for s, q in steps],
                  text=f"Better was {ref}.", simpler=f"Or {ref}.")


def better(options, played=0.30):
    return Better(played_value=played, level=1500, style="balanced", text="", options=options,
                  engine_hard="The engine's top move is E, but only {pct} of players around {level} would find it.",
                  hard="It is hard to find: only {pct} of players around {level} would play it.")


# -- the ladder ----------------------------------------------------------------------------------

def test_keeps_the_engine_move_when_it_is_findable():
    e, a = opt("E", 0.60, 0.15, engine=True), opt("A", 0.59, 0.50)
    assert pick([e, a], 0.30, 1500, "balanced") == (e, False, None)


def test_swaps_in_an_easier_move_that_is_nearly_as_good():
    e, a, far = opt("E", 0.60, 0.02, engine=True), opt("A", 0.57, 0.40), opt("F", 0.50, 0.90)
    assert pick([e, a, far], 0.30, 1500, "balanced") == (a, False, None)
    assert compose(better([e, a, far]), 1500, "balanced") == (
        "Better was A. The engine's top move is E, but only 2% of players around 1500 would find it.")
    # "Moves I'd find" gives up more for an easier move; "Engine's best" never does.
    assert pick([e, a, far], 0.30, 1500, "easy")[0] is far
    assert compose(better([e, a, far]), 1500, "engine") == "Better was E."


def test_hard_engine_move_with_a_simpler_fallback():
    e, simpler = opt("E", 0.80, 0.03, engine=True), opt("S", 0.62, 0.30)
    assert pick([e, simpler], 0.30, 1500, "balanced") == (e, True, simpler)
    assert compose(better([e, simpler]), 1500, "balanced") == (
        "Better was E. It is hard to find: only 3% of players around 1500 would play it. Or S.")


def test_a_fallback_must_keep_most_of_the_advantage():
    e, weak = opt("E", 0.80, 0.03, engine=True), opt("W", 0.50, 0.60)  # recovers 0.20 of 0.50
    assert pick([e, weak], 0.30, 1500, "balanced") == (e, True, None)


def test_the_hardest_step_decides_and_is_named():
    # The first move is easy, but the plan needs a rare follow-up.
    e = opt("E", 0.70, 0.45, engine=True, steps=[("S1", 0.08), ("S2", 0.60)])
    a = opt("A", 0.66, 0.30)
    assert e.findability(1500) == (0.08, 0)
    chosen, hard, _ = pick([e, a], 0.30, 1500, "balanced")
    assert chosen is a and not hard
    hard_only = opt("E", 0.70, 0.45, engine=True, steps=[("S1", 0.04)])
    assert compose(better([hard_only]), 1500, "balanced") == "Better was E. Then S1 (4%)."


def test_levels_change_the_choice():
    e, a = opt("E", 0.60, 0.16, engine=True), opt("A", 0.58, 0.60)
    assert pick([e, a], 0.30, 1500, "balanced")[0] is e      # 16% at 1500
    assert pick([e, a], 0.30, 1100, "balanced")[0] is a      # 8% at 1100


def test_moves_id_find_is_never_harder_than_balanced():
    # 13.e5? at 1100: the engine's 13.Rfd1 (3%), 13.Ne5 (17%) and nothing in reach at 20%.
    # "Moves I'd find" used to fall back to the engine's move where "Balanced" took 13.Ne5.
    e, ne5, be2 = opt("E", 0.673, 0.054, engine=True), opt("N", 0.657, 0.332), opt("B", 0.617, 0.123)
    assert pick([e, ne5, be2], 0.566, 1100, "balanced")[0] is ne5
    assert pick([e, ne5, be2], 0.566, 1100, "easy")[0] is ne5
    rng = random.Random(7)
    for _ in range(2000):
        options = [opt(str(i), rng.uniform(0.3, 0.9), rng.uniform(0, 0.6), engine=i == 0) for i in range(4)]
        played = rng.uniform(0.1, 0.6)
        for level in (1100, 1500):
            easy, balanced = (pick(options, played, level, style)[0].findability(level)[0]
                              for style in ("easy", "balanced"))
            assert easy >= balanced


def test_small_gains_keep_the_engine_move():
    e, a = opt("E", 0.33, 0.01, engine=True), opt("A", 0.32, 0.90)
    assert pick([e, a], 0.30, 1500, "balanced") == (e, False, None)


@pytest.mark.parametrize("case", CASES["cases"], ids=lambda c: c["name"])
def test_shared_cases(case):
    # The same cases are checked by web/src/lib/findable.test.ts.
    b = Better(**{**case["better"], "options": [
        Option(**{**o, "p": {int(k): v for k, v in o["p"].items()},
                  "steps": [Step(**{**s, "p": {int(k): v for k, v in s["p"].items()}}) for s in o["steps"]]})
        for o in case["better"]["options"]]})
    assert compose(b, case["level"], case["style"]) == case["text"]
    for level in (600, 1100, 1500, 1900, 2600):
        for style in STYLES:
            for players in (None, "players at your level"):
                assert not PLACEHOLDER.search(compose(b, level, style, players)), (case["name"], level, style)


def test_fill_fills_every_slot_it_knows():
    assert fill("{pct} of {players} ({level}), {pct} again", 0.2, 1500) == (
        "20% of players around 1500 (1500), 20% again")


# -- collecting the options ----------------------------------------------------------------------

class TableEngine:
    """Answers analyse() from a table of positions (and root-move searches from ``forced``)."""

    class settings:
        depth = 18

    def __init__(self, table, forced=None):
        self.table, self.forced = table, forced or {}

    def threat(self, board):
        return None

    def analyse(self, board, multipv=1, root_moves=None, **kw):
        if root_moves:
            line = self.forced.get(list(root_moves)[0].uci())
            return [line] if line else []
        return self.table.get(board.epd(), [])[:multipv]


ITALIAN = "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3"


def test_explainer_offers_a_findable_move_and_follows_the_route():
    board = chess.Board(ITALIAN)
    best = line_of(board, "Nf6 Ng5 d5 exd5", Cp(-30))      # Black's view: +0.30
    easy = line_of(board, "Bc5 c3 Nf6", Cp(-20))
    ctx = make_ctx(ITALIAN, "c6d4", best=Cp(30), played=Cp(-150), other_uci="g8f6")
    ctx.lines_before = [best, easy]
    ctx.classification = "mistake"
    # After 3...Nf6 4.Ng5, 4...d5 is the only good move.
    after = board.copy()
    for san in ("Nf6", "Ng5"):
        after.push_san(san)
    d5, nd4 = after.parse_san("d5"), after.parse_san("Nd4")
    engine = TableEngine({after.epd(): [EngineLine((d5,), Cp(-30), 14), EngineLine((nd4,), Cp(200), 14)]})
    # 12% find 3...Nf6, but only 5% then find 4...d5: the plan is as hard as its hardest move.
    human = StubHuman({board.epd(): [("f8c5", 0.45), ("g8f6", 0.12), ("c6d4", 0.10)],
                       after.epd(): [("d7d5", 0.05)]})
    ex = _MoveExplainer(Explainer(engine=engine, human=human), ctx)
    text = ex._better_block()
    assert text.startswith("Better was 3...Bc5")
    assert "The engine's top move is 3...Nf6, but only 5% of players around 1500 would find it." in text
    options = {o.ref: o for o in ex.better.options}
    assert set(options) == {"3...Nf6", "3...Bc5"} and options["3...Nf6"].engine
    assert [(s.after, s.ref, s.p) for s in options["3...Nf6"].steps] == [("4.Ng5", "4...d5", {1500: 0.05})]
    assert options["3...Bc5"].steps == []
    assert "findable" in ex.tags


def test_explainer_without_a_human_model_keeps_the_engine_move():
    board = chess.Board(ITALIAN)
    ctx = make_ctx(ITALIAN, "c6d4", best=Cp(30), played=Cp(-150), other_uci="g8f6")
    ctx.lines_before = [line_of(board, "Nf6 Ng5 d5", Cp(-30))]
    ctx.classification = "mistake"
    ex = _MoveExplainer(Explainer(engine=TableEngine({})), ctx)
    assert ex._better_block().startswith("Better was 3...Nf6") and ex.better is None


def test_templates_name_whose_level_it_is():
    e, a = opt("E", 0.60, 0.02, engine=True), opt("A", 0.57, 0.40)
    b = better([e, a])
    b.engine_hard = "The engine's top move is E, but only {pct} of {players} would find it."
    assert compose(b, 1500, "balanced", "players at your level") == (
        "Better was A. The engine's top move is E, but only 2% of players at your level would find it.")
    assert compose(b, 1500, "balanced").endswith("only 2% of players around 1500 would find it.")


def test_default_style_is_moves_id_find():
    # The server writes "Better was ..." in this style before the reader picks one (web default: 'easy' too).
    assert DEFAULT_STYLE == "easy"
