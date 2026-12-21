"""Fixes from the second review of real rapid games (2026-11-03, games 6-10):
verbs ending in -zes, what the better move does about the punishment, rook-file
praise in rook endings."""

import chess

from chess_explainer.explain import Explainer, _MoveExplainer
from chess_explainer.language import _base_form
from chess.engine import Mate

from tests.test_quick_wins import IMMORTAL_11, StubEngine, _better_ctx, line_of, Cp, make_ctx


def test_verbs_ending_in_izes_keep_their_stem():
    assert _base_form("neutralizes the threat") == "neutralize the threat"
    assert _base_form("centralizes the knight on e4") == "centralize the knight on e4"
    assert _base_form("buzzes") == "buzz"


def test_better_move_that_just_does_not_trade():
    # 1.Bxc6? bxc6 (the trade helps Black); "1.Kd2 rules out 1...bxc6" would say nothing.
    fen = "4k3/1p6/2n5/1B6/8/8/8/4K3 w - - 0 1"
    ctx = _better_ctx(fen, "b5c6", "e1d2", "b7c6", played=Cp(-145))
    assert _MoveExplainer(Explainer(engine=StubEngine()), ctx)._avoids_refutation_clause() == "avoids the trade"


def test_better_move_for_a_piece_put_en_prise_needs_no_clause():
    fen = "4k3/8/2n5/8/8/8/8/R3K3 w - - 0 1"  # 1.Ra5? Nxa5
    ctx = _better_ctx(fen, "a1a5", "a1a2", "c6a5", played=Cp(-500))
    assert _MoveExplainer(Explainer(engine=StubEngine()), ctx)._avoids_refutation_clause() == ""


def test_better_move_keeps_the_piece_safe():
    # 1.Kf1? leaves the knight on d4 to 1...cxd4; 1.Nb5 keeps it.
    fen = "4k3/8/8/2p5/3N4/8/8/4K3 w - - 0 1"
    ctx = _better_ctx(fen, "e1f1", "d4b5", "c5d4", played=Cp(-300))
    assert _MoveExplainer(Explainer(engine=StubEngine()), ctx)._avoids_refutation_clause() == "keeps the knight safe"


def test_better_move_says_how_it_meets_the_punishment():
    ctx = _better_ctx(IMMORTAL_11, "c6b5", "h7h5", "h2h4", played=Cp(-145))
    after_best = ctx.board.copy()
    after_best.push(chess.Move.from_uci("h7h5"))
    harmless = line_of(after_best, "h4 Qg6", Cp(-15))  # White's POV: fine for Black
    ex = _MoveExplainer(Explainer(engine=StubEngine(forced={"h2h4": harmless})), ctx)
    assert ex._avoids_refutation_clause() == "meets 12.h4 with 12...Qg6"


def test_no_open_file_praise_in_a_rook_ending():
    rook_ending = "6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1"
    with_knight = "6k1/5ppp/8/8/8/8/5PPP/R4NK1 w - - 0 1"
    keys = lambda fen: [r.key for r in _MoveExplainer(Explainer(), make_ctx(fen, "a1d1"))._rook_reasons()]
    assert "open-file" not in keys(rook_ending)
    assert "open-file" in keys(with_knight)


# -- what captures win --------------------------------------------------------------------

def _explainer(fen, uci, reply_sans, score):
    ctx = make_ctx(fen, uci)
    ctx.lines_after = [line_of(ctx.after, reply_sans, score)]  # scores are White's point of view
    return _MoveExplainer(Explainer(engine=StubEngine()), ctx)


def test_a_capture_that_forks_leads_with_the_fork():
    # 9...Nxc2+ takes a pawn but forks king, queen and rook: the queen is the point.
    ex = _explainer("7k/8/8/8/3n4/4Q3/2P5/R3K3 b - - 0 9", "d4c2", "Kd2 Nxe3 Kxe3", Cp(-600))
    reasons = ex._capture_reasons()
    assert reasons and reasons[0].short.startswith("Black forks the king, the queen, and the rook on a1 and wins the queen")


def test_the_fork_trick_is_not_called_a_sacrifice():
    fen = "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/2N2N2/PPPP1PPP/R1BQK2R b KQkq - 5 4"
    ex = _explainer(fen, "f6e4", "Nxe4 d5 Bd3 dxe4", Cp(15))
    assert ex.sacrifice is not None
    reasons = ex._sacrifice_reasons()
    assert reasons and "for a moment" in reasons[0].short and "and it works" not in reasons[0].short
    assert "5.Nxe4 d5 6.Bd3 dxe4" in reasons[0].short


def test_winning_material_back_says_back():
    fen = "r1bqkb1r/pppp1ppp/2n5/4p3/2B1N3/5N2/PPPP1PPP/R1BQK2R b KQkq - 0 5"  # after 4...Nxe4 5.Nxe4
    ex = _explainer(fen, "d7d5", "Bd3 dxe4 Bxe4", Cp(15))
    reasons = ex._quiet_win_reasons()
    assert reasons and "wins back the knight" in reasons[0].short


# -- basic mates: king and rook (or queen) against a lone king ----------------------------------

from chess_explainer.classify import classify  # noqa: E402
from chess_explainer.positional import basic_mate_winner  # noqa: E402

KRK = "8/8/8/7r/8/3K1k2/8/8 w - - 30 89"  # game 1 after 88...Rh5: Black has king and rook


def test_basic_mate_detector():
    assert basic_mate_winner(chess.Board(KRK)) == chess.BLACK
    assert basic_mate_winner(chess.Board("8/8/8/8/8/3K1k2/8/7Q b - - 0 1")) == chess.WHITE
    assert basic_mate_winner(chess.Board("8/8/8/8/8/3K1k2/8/7B b - - 0 1")) is None  # no mate with a bishop
    # The lone king can take the hanging rook: no win to claim.
    assert basic_mate_winner(chess.Board("8/8/8/8/8/3Kr1k1/8/8 w - - 0 1")) is None
    assert basic_mate_winner(chess.Board("k7/2Q5/1K6/8/8/8/8/8 b - - 0 1")) is None  # stalemate


def test_lone_king_moves_are_not_graded():
    ctx = make_ctx(KRK, "d3c3", best=Cp(-500), played=Mate(-11))
    assert ctx.book_win == chess.BLACK and ctx.loss == 0
    assert classify(ctx) == "forced"


def test_slower_route_to_the_basic_mate_is_no_blunder():
    # 88...Rh5 after mate in 14 was there: the engine prints -4.11, the win is still in hand.
    fen = "8/8/8/8/7r/3K1k2/8/8 b - - 29 88"
    ctx = make_ctx(fen, "h4h5", best=Mate(14), played=Cp(411), other_uci="h4e4")
    assert ctx.book_win == chess.BLACK and ctx.loss == 0
    assert classify(ctx) == "excellent"


# -- long allowed mates: the first move's own threat ------------------------------------------

def test_long_allowed_mate_names_the_threat_and_the_blocked_square():
    # 19...Re7?? 20.Qh4: the threat is 21.Qh7+ Kf8 22.Qh8#, because the rook now stands on e7.
    fen = "r2qr1k1/pp3pp1/6p1/2pP2N1/2P3Q1/2P5/P5PP/R4RK1 b - - 1 19"
    ctx = make_ctx(fen, "e8e7", best=Cp(-583), played=Mate(-10))
    ctx.lines_after = [line_of(ctx.after, "Qh4 Rd7 Qh7+ Kf8 Rae1 Qxg5 Qh8#", Mate(4))]
    after_qh4 = ctx.after.copy()
    after_qh4.push_san("Qh4")
    passed = after_qh4.copy()
    passed.push(chess.Move.null())
    threat = line_of(passed, "Qh7+ Kf8 Qh8#", Mate(2))
    ex = _MoveExplainer(Explainer(engine=StubEngine(threat_line=threat)), ctx)
    reasons = ex._allows_mate_reasons()
    assert reasons[0].short == "Takes e7 away from Black's own king: 20.Qh4 threatens 21.Qh7+ Kf8 22.Qh8#."
