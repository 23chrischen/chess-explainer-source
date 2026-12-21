"""Fixes from the sixth to eighth reviews of real rapid games (2026-11-05, games 26-40):
material is counted once the dust settles, recaptures are not finds, long mates in decided
games are not errors, and a threat the opponent can parry is not "unstoppable"."""

import chess
from chess.engine import Cp, Mate

from chess_explainer.classify import Thresholds, _special, classify
from chess_explainer.explain import Explainer, _MoveExplainer
from chess_explainer.engine import EngineLine

from tests.test_quick_wins import StubEngine, _better_ctx, line_of, make_ctx


def _chain(fen, sans):
    """Contexts for each move of ``sans`` from ``fen``, linked through ``prev``."""
    board, prev, out = chess.Board(fen), None, []
    for san in sans.split():
        move = board.parse_san(san)
        ctx = make_ctx(board.fen(), move.uci())
        ctx.prev = prev
        out.append(ctx)
        prev = ctx
        board.push(move)
    return out


# -- long mates in a decided game ------------------------------------------------------------------

def test_allowing_a_long_mate_in_a_lost_position_keeps_its_label():
    # At -13, "38.Kc3?! allows mate in 7" and ten more such cards were noise.
    ctx = make_ctx("4k3/7p/8/8/8/8/PPP5/R3K3 w Q - 0 1", "a2a3", best=Cp(-1300), played=Mate(-7),
                   other_uci="b2b3")
    assert classify(ctx) not in ("inaccuracy", "mistake", "blunder")


def test_missing_a_long_mate_when_winning_anyway_is_not_a_blunder():
    # 43...Rf7 missed a mate in 6 but stayed at +9: not a blunder.
    ctx = make_ctx("4k3/7p/8/8/8/8/PPP5/R3K3 w Q - 0 1", "a2a3", best=Mate(6), played=Cp(900),
                   other_uci="b2b3")
    assert classify(ctx) not in ("mistake", "blunder")


def test_short_mates_still_count():
    ctx = make_ctx("4k3/7p/8/8/8/8/PPP5/R3K3 w Q - 0 1", "a2a3", best=Cp(-1300), played=Mate(-3),
                   other_uci="b2b3")
    assert classify(ctx) == "inaccuracy"


# -- no Great for winning back what was just taken ---------------------------------------------------

def test_taking_back_a_pawn_is_not_great():
    # 5...b5 6.Bxb5 Qxd5: "the only move" but it only wins back the pawn.
    *_, prev, ctx = _chain("r1bqkb1r/ppp2ppp/2n2n2/3Pp1N1/2B5/8/PPPP1PPP/RNBQK2R b KQkq - 0 5",
                           "b5 Bxb5 Qxd5")
    ctx.lines_before = [EngineLine((ctx.move,), Cp(-20), 18),
                        EngineLine((chess.Move.from_uci("f6d5"),), Cp(400), 18)]
    ctx.best_score = ctx.played_score = Cp(20)
    assert _special(ctx, Thresholds()) is None


# -- a capture that completes a trade is a recapture -------------------------------------------------

def test_king_takes_back_the_knight_after_the_rook_trade():
    # 27.Nxf8 Rxe5 28.Rxe5 Kxf8: "28...Kxf8 wins a knight" was wrong.
    chain = _chain("5rk1/p1p5/b1p1N2p/3pRrp1/8/P1P2P2/1P4PP/4R1K1 w - - 2 27", "Nxf8 Rxe5 Rxe5 Kxf8")
    ex = _MoveExplainer(Explainer(engine=StubEngine()), chain[-1])
    assert ex._delayed_recapture() == "27.Nxf8"


def test_skewer_completion_is_not_a_recapture():
    # 39.Rxa4?? Rh4+ 40.Ke3 Rxa4: the rook on a4 was safe after 39.Rxa4; the skewer won it.
    chain = _chain("8/8/3Nr1k1/R3P2p/p4K2/7r/P1P5/8 w - - 0 39", "Rxa4 Rh4+ Ke3 Rxa4")
    ex = _MoveExplainer(Explainer(engine=StubEngine()), chain[-1])
    assert ex._delayed_recapture() == ""


# -- "can't be stopped" only when no reply stops it -------------------------------------------------

def test_threat_the_opponent_can_parry_is_not_unstoppable():
    # 36...Ra3: "37...Rxa2 can't be stopped" was wrong, 37.Ra1 defends.
    ctx = make_ctx("6k1/8/p4pp1/1p2p3/4P3/2r2P1P/P1PN2K1/2R5 b - - 1 36", "c3a3")
    ctx.lines_after = [line_of(ctx.after, "Nb1 Rxa2 Nc3", Cp(-306))]
    ex = _MoveExplainer(Explainer(engine=StubEngine()), ctx)
    assert not ex._no_reply_stops(chess.Move.from_uci("a3a2"))


# -- a queening pawn is named as such -----------------------------------------------------------------

def test_allowing_a_pawn_to_queen_says_so():
    # 25...Qh5?! 26.d8=Q: "you give up the queen for a pawn" told it backwards.
    fen = "8/p2P1p1p/kp3B2/2pq4/3p4/8/PPPN2PP/1K1R3R b - - 3 25"
    ctx = _better_ctx(fen, "d5h5", "d5d7", "d7d8q", played=Cp(-1390), best=Cp(-682), classification="inaccuracy")
    ctx.lines_after = [line_of(ctx.after, "d8=Q Qxd1+ Rxd1", Cp(1390))]
    ex = _MoveExplainer(Explainer(engine=StubEngine()), ctx)
    reason = ex._loses_material_reason(ex.outcome.material_by(4))
    assert reason is not None and "pawn queens" in reason.short and "gives up" not in reason.short


# -- a missed recapture leads -------------------------------------------------------------------------

def test_missed_recapture_leads_a_blunder():
    # 18...Rxe3 19.Re1?? Rxe1+: the first thing wrong is that 19.fxe3 never came.
    prev = make_ctx("r3r1k1/ppp2pbp/3p2p1/3P4/8/2PBR3/PP3PPP/1R4K1 b - - 0 18", "e8e3")
    fen = "r5k1/ppp2pbp/3p2p1/3P4/8/2PBr3/PP3PPP/1R4K1 w - - 0 19"
    ctx = _better_ctx(fen, "b1e1", "f2e3", "e3e1", played=Cp(-925), best=Cp(-24), classification="blunder")
    ctx.lines_after = [line_of(ctx.after, "Rxe1+ Bf1 Bxc3", Cp(-925))]
    ctx.prev = prev
    ex = _MoveExplainer(Explainer(engine=StubEngine()), ctx)
    reasons = ex._material_error_reasons()
    assert reasons and max(reasons, key=lambda r: r.priority).key == "missed-recapture"
    assert [r.key for r in reasons].count("missed-recapture") == 1
