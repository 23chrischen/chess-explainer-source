"""Strategy probes with a scripted engine: consensus targets and the idea-ban probe."""

import chess
import chess.engine

from chess_explainer.engine import EngineLine
from chess_explainer.strategy import agreed, ban_cost, consensus_targets, line_targets, pawn_breaks, pawn_to

from test_quick_wins import make_ctx

Cp = chess.engine.Cp


def test_line_targets_count_what_the_side_hits():
    board = chess.Board("4k3/8/8/3p4/8/8/8/4K1N1 w - - 0 1")
    pv = [chess.Move.from_uci(u) for u in ("g1f3", "e8e7", "f3e5", "e7e6", "e5c6")]
    hits, goes = line_targets(board, pv, chess.WHITE)
    assert hits[chess.D5] == 0  # a knight on f3 or e5 doesn't hit d5
    assert goes[chess.E5] == 1 and goes[chess.F3] == 1
    pv = [chess.Move.from_uci(u) for u in ("g1e2", "e8e7", "e2c3")]
    hits, _ = line_targets(board, pv, chess.WHITE)
    assert hits[chess.D5] == 1


def test_consensus_targets_add_up_over_plies_and_lines():
    ctx = make_ctx("4k3/8/8/3p4/8/8/8/4K1N1 w - - 0 1", "g1e2")
    route = tuple(chess.Move.from_uci(u) for u in ("g1e2", "e8e7", "e2c3"))
    ctx.lines_before = [EngineLine(route, Cp(0), 14), EngineLine(route, Cp(0), 14)]
    t = consensus_targets([ctx, ctx], 0, 2, chess.WHITE)
    assert t.lines == 4 and t.hits[chess.D5] == 4 and t.share(chess.D5) == 1.0
    assert t.top(1) == [("d5", 4)]


def test_pawn_breaks_are_pushes_that_hit_an_enemy_pawn():
    board = chess.Board("4k3/8/8/3p4/8/8/2P1P3/4K3 b - - 0 1")  # Black to move: White's breaks still count
    assert set(pawn_breaks(board, chess.WHITE)) == {chess.C4, chess.E4}


class ScriptedEngine:
    """Scores a position by White's material, plus a bonus when the e-pawn has reached e4:
    the "idea" the probe should value. The best move is the first legal one that gets there."""

    def analyse(self, board, multipv=1, depth=None, root_moves=None, **kw):
        moves = list(root_moves) if root_moves else list(board.legal_moves)
        push = [m for m in moves if m.uci() == "e2e4"]
        move = push[0] if push else sorted(moves, key=lambda m: m.uci())[0]
        after = board.copy(stack=False)
        after.push(move)
        return [EngineLine((move,), Cp(self.score(after)), depth or 0)]

    @staticmethod
    def score(board):
        return 150 if board.piece_at(chess.E4) == chess.Piece(chess.PAWN, chess.WHITE) else 0


def test_ban_cost_is_what_the_idea_is_worth_after_the_same_moves():
    board = chess.Board("4k3/8/8/8/8/8/4P3/4K3 w - - 0 1")
    result = ban_cost(ScriptedEngine(), board, chess.WHITE, pawn_to(chess.E4), depth=12)
    assert result is not None and result.cost == 1.5
    assert chess.Move.from_uci("e2e4") not in result.line


def test_ban_cost_is_zero_for_an_idea_the_free_line_never_plays():
    board = chess.Board("4k3/8/8/8/8/8/4P3/4K3 w - - 0 1")
    result = ban_cost(ScriptedEngine(), board, chess.WHITE, pawn_to(chess.E3), depth=12)
    assert result is not None and result.cost == 0


def test_agreed_needs_every_depth():
    board = chess.Board("4k3/8/8/8/8/8/4P3/4K3 w - - 0 1")
    r = ban_cost(ScriptedEngine(), board, chess.WHITE, pawn_to(chess.E4), depth=12)
    assert agreed([r, r], 1.0)
    assert not agreed([r, None], 1.0)
    assert not agreed([], 0.0)


# -- live targets and aims (stage 2) -----------------------------------------------------

from chess_explainer.strategy import aims, live_target  # noqa: E402

AIMING = "4k3/8/8/3p4/8/2N5/8/4K3 w - - 0 1"   # Nc3 and Black's d5 pawn
ROUTE = ("c3e2", "e8e7", "e2c3")               # every line ends with the knight hitting d5 again


def _chain(n: int, last_uci: str = "e1d1", route=ROUTE):
    """``n`` plies whose engine lines all aim White's knight at d5, linked by prev."""
    out = []
    for i in range(n):
        ctx = make_ctx(AIMING, last_uci if i == n - 1 else "e1d1")
        ctx.index = i
        line = EngineLine(tuple(chess.Move.from_uci(u) for u in route), Cp(0), 14)
        ctx.lines_before = [line, line, line]
        ctx.prev = out[-1] if out else None
        out.append(ctx)
    return out


def test_live_target_needs_both_windows():
    chain = _chain(12)
    t = live_target(chain[-1], chess.WHITE)
    assert t is not None and t.square == chess.D5 and t.side == chess.WHITE
    assert live_target(chain[10], chess.WHITE) is None  # 11 plies: the earlier window is not complete
    assert live_target(chain[-1], chess.BLACK) is None


def test_no_live_target_when_lines_hit_nothing_often():
    chain = _chain(12, route=("c3b5", "e8e7", "b5a7"))
    assert live_target(chain[-1], chess.WHITE) is None


def test_aims_tell_what_happened_to_the_pawn():
    standing = aims(_chain(18))
    assert [(a.side, a.square, a.outcome) for a in standing] == [(chess.WHITE, chess.D5, "standing")]
    taken = aims(_chain(18, last_uci="c3d5"))
    assert taken[0].outcome == "taken" and taken[0].outcome_ply == 17


def test_a_move_that_joins_the_aim_says_so_once():
    from chess_explainer.explain import Explainer

    board = "4k3/8/8/3p4/8/2N5/4P3/4K3 w - - 0 20"  # a middlegame move number
    chain = _chain(12, route=("c3b1", "e8e7", "b1c3"))  # e2 is taken by the pawn here
    for ctx in chain[:-1]:
        ctx.board = chess.Board(board)
        ctx.after = chess.Board(board)
    last = make_ctx(board, "e2e4")
    last.index, last.prev, last.lines_before = 11, chain[-2], chain[-1].lines_before
    ex = Explainer().explain(last)
    assert "target" in ex.tags and "pressure" not in ex.tags
    assert "which White's play has been aiming at since move 20" in ex.long
    assert {"kind": "circle", "orig": "d5", "role": "target"} in ex.shapes


# -- pawn breaks (stage 3) -------------------------------------------------------------

from chess_explainer.strategy import BreakValue, break_values, line_breaks, probe_depths  # noqa: E402

LEVER = "4k3/8/8/3p4/8/8/4P3/4K3 w - - 0 20"   # e2-e4 hits the d5 pawn


class BreakEngine(ScriptedEngine):
    """The scripted engine with the extras the explainer asks for."""

    workers = 1

    def threat(self, board):
        return None


def test_probe_depths_follow_the_analysis_depth():
    class S:
        def __init__(self, depth, movetime=None):
            self.settings = type("Settings", (), {"depth": depth, "movetime": movetime})()
    assert probe_depths(S(18)) == (12, 14)
    assert probe_depths(S(14)) == (12, 14)
    assert probe_depths(S(13)) == ()
    assert probe_depths(S(10, movetime=1.0)) == (12, 14)


def test_break_values_and_their_rules():
    board = chess.Board(LEVER)
    [value] = break_values(BreakEngine(), [(board, chess.WHITE, chess.E4)], (12, 14))
    assert value.possible and value.costs == [1.5, 1.5]
    assert value.worth() and not value.worth(2.0)
    none = BreakValue(chess.WHITE, chess.E4, False, [])
    assert value.beats(none) and not none.worth()
    assert not value.beats(BreakValue(chess.WHITE, chess.E4, True, [None, None]))  # a search failed
    tactic = BreakValue(chess.WHITE, chess.E4, True, [None, None])
    tactic.results = [type("R", (), {"cost": 6.0})(), type("R", (), {"cost": 6.0})()]
    assert not tactic.worth()  # that much is a tactic, not a pawn break


def test_line_breaks_are_the_breaks_the_line_plays_soon():
    board = chess.Board(LEVER)
    pv = [chess.Move.from_uci(u) for u in ("e1d2", "e8e7", "e2e4")]
    assert line_breaks(board, pv, chess.WHITE) == [chess.E4]
    assert line_breaks(board, pv, chess.WHITE, own_moves=1) == []


def test_a_proved_break_is_named_with_its_value():
    from chess_explainer.explain import Explainer

    ctx = make_ctx(LEVER, "e2e4", best=Cp(150), played=Cp(150))
    ctx.classification = "best"
    ex = Explainer(BreakEngine()).explain(ctx)
    assert "key-break" in ex.tags and "pawn-break" not in ex.tags
    assert "20.e4 is White's key pawn break here: it challenges the pawn on d5" in ex.long
    assert "holding it back would cost White about a pawn and a half" in ex.long
    assert {"kind": "arrow", "orig": "e2", "dest": "e4", "role": "plan"} in ex.shapes
    assert {"kind": "circle", "orig": "d5", "role": "target"} in ex.shapes


def test_no_break_note_without_an_engine_or_in_the_book():
    from chess_explainer.explain import Explainer

    ctx = make_ctx(LEVER, "e2e4", best=Cp(150), played=Cp(150))
    ctx.classification = "best"
    assert "key-break" not in Explainer().explain(ctx).tags
    ctx.in_book = True
    assert "key-break" not in Explainer(BreakEngine()).explain(ctx).tags


def test_an_error_that_lets_in_the_opponents_break():
    from chess_explainer.explain import Explainer

    # Black's 20...Kd8 lets White play e4 against d5; 20...d4 would have ruled it out.
    ctx = make_ctx("4k3/8/8/3p4/8/8/4P3/4K3 b - - 0 20", "e8d8", best=Cp(0), played=Cp(150), other_uci="d5d4")
    ctx.classification = "inaccuracy"
    ctx.lines_after = [EngineLine((chess.Move.from_uci("e2e4"),), Cp(150), 18)]
    ex = Explainer(BreakEngine()).explain(ctx)
    assert "allows-break" in ex.tags
    assert ("After 20...Kd8, White's e4 break challenges the pawn on d5 and is worth about a pawn and a half "
            "to White; 20...d4 would have ruled it out.") in ex.long
    assert {"kind": "arrow", "orig": "e2", "dest": "e4", "role": "plan"} in ex.shapes


def test_an_error_that_misses_the_own_break():
    from chess_explainer.explain import Explainer

    ctx = make_ctx(LEVER, "e1d1", best=Cp(150), played=Cp(0), other_uci="e2e4")
    ctx.classification = "mistake"
    ctx.lines_after = [EngineLine((chess.Move.from_uci("e8e7"),), Cp(0), 18)]
    ex = Explainer(BreakEngine()).explain(ctx)
    assert "missed-break" in ex.tags
    assert ("20.e4 was the key pawn break: it challenges the pawn on d5, and holding it back costs White "
            "about a pawn and a half.") in ex.long


def test_break_probes_have_a_budget_per_game():
    from chess_explainer.explain import Explainer

    ex = Explainer(BreakEngine())
    ex.break_probes_left = 1
    board = chess.Board(LEVER)
    assert ex.break_values([(board, chess.WHITE, chess.E4)]) is not None
    assert ex.break_values([(board, chess.WHITE, chess.E4)]) is not None  # cached: free
    other = chess.Board("4k3/8/8/5p2/8/8/4P3/4K3 w - - 0 20")
    assert ex.break_values([(other, chess.WHITE, chess.E4)]) is None


def test_probes_run_in_lockstep_and_queue_their_searches_ahead():
    from chess_explainer.strategy import ban_costs

    class Queueing(BreakEngine):
        def __init__(self):
            self.wanted = []

        def want(self, board, **kw):
            self.wanted.append(board.fen())

    engine = Queueing()
    board = chess.Board(LEVER)
    one = ban_cost(BreakEngine(), board, chess.WHITE, pawn_to(chess.E4), depth=12)
    both = ban_costs(engine, [(board, chess.WHITE, pawn_to(chess.E4), 12), (board, chess.WHITE, pawn_to(chess.E4), 16)])
    assert [r.cost for r in both] == [one.cost, one.cost] and both[1].depth == 16
    assert engine.wanted  # the second probe's searches were queued while the first one's ran
