"""Fixes from the review of real rapid games (2026-11-03): sacrifice wording
that contradicted the eval, verb agreement after "and", no "Better" line for a
move labelled Best."""

import chess

from chess_explainer.explain import Explainer, _MoveExplainer
from chess_explainer.language import _base_form
from tests.test_quick_wins import Cp, StubEngine, line_of, make_ctx

# White leaves the rook on a5 where the c6-knight can take it.
FEN = "4k3/8/2n5/8/8/8/8/R3K3 w - - 0 1"


def _sac_reasons(played, accept_score):
    ctx = make_ctx(FEN, "a1a5", best=played, played=played)
    after = ctx.after
    ctx.lines_after = [line_of(after, "Nxa5 Kd2", accept_score)]  # scores are White's point of view
    exp = _MoveExplainer(Explainer(engine=StubEngine()), ctx)
    assert exp.sacrifice is not None  # the detector sees the rook as offered
    return exp._sacrifice_reasons()


def test_sacrifice_that_works_says_so():
    reasons = _sac_reasons(Cp(300), Cp(300))
    assert reasons and "and it works" in reasons[0].short
    assert "still favors you" not in reasons[0].long  # no perspective set: "White"


def test_no_sacrifice_talk_when_the_mover_is_lost():
    reasons = _sac_reasons(Cp(-650), Cp(-650))
    assert reasons == []


def test_no_sacrifice_talk_when_taking_is_good_for_the_taker():
    # Level overall, but accepting leaves White clearly worse: the piece just hangs.
    reasons = _sac_reasons(Cp(0), Cp(-300))
    assert reasons == []


def test_acceptance_never_says_favors_the_losing_side():
    ctx = make_ctx(FEN, "a1a5", best=Cp(0), played=Cp(0))
    exp = _MoveExplainer(Explainer(engine=StubEngine()), ctx)
    line = line_of(ctx.after, "Nxa5 Kd2", Cp(-250))  # White is worse
    assert "favors White" not in exp._acceptance_consequence(line)
    level = line_of(ctx.after, "Nxa5 Kd2", Cp(0))
    assert "level" in exp._acceptance_consequence(level)


def test_second_verb_after_and_agrees_with_you():
    assert _base_form("occupies the center and opens lines for the bishop") == \
        "occupy the center and open lines for the bishop"
    assert _base_form("develops the knight and gains time") == "develop the knight and gain time"
    # A plural noun after "and" is left alone.
    assert _base_form("attacks the knight and bishops") == "attack the knight and bishops"


# -- pawn runs ----------------------------------------------------------------------

from chess_explainer.lines import pawn_run  # noqa: E402


def _moves(board, sans):
    board = board.copy()
    out = []
    for san in sans.split():
        m = board.parse_san(san)
        out.append(m)
        board.push(m)
    return out


def test_pawn_run_finds_a_promotion():
    board = chess.Board("8/8/8/8/8/1p6/6K1/4k3 b - - 0 1")
    run = pawn_run(board, _moves(board, "b2 Kf3 b1=Q"), chess.BLACK)
    assert run is not None and run.queens and chess.square_name(run.square) == "b1"
    assert run.name == "the b-pawn" and run.plies == 3
    board2 = chess.Board("4k3/8/2p5/3P4/8/8/8/4K3 w - - 0 1")
    run2 = pawn_run(board2, _moves(board2, "dxc6 Kd8 c7+"), chess.WHITE)
    assert run2 is not None and run2.name == "the pawn"


def test_pawn_run_finds_a_pawn_on_the_seventh():
    board = chess.Board("4k3/8/8/6P1/8/8/8/4K3 w - - 0 1")
    run = pawn_run(board, _moves(board, "g6 Kf8 g7+"), chess.WHITE)
    assert run is not None and not run.queens and chess.square_name(run.square) == "g7"


def test_captured_pawn_is_no_run():
    board = chess.Board("4k3/8/5r2/6P1/8/8/8/4K3 w - - 0 1")
    assert pawn_run(board, _moves(board, "g6 Rxg6"), chess.WHITE) is None


def test_blunder_that_lets_a_pawn_queen_says_so():
    # 1.Kg6?? Rg3+ 2.Kh7 Rxg7+ 3.Kxg7 b2 and the b-pawn queens (game 5, 51.Kg6).
    fen = "8/6R1/4kp1K/7P/4P3/1p1r4/8/8 w - - 0 51"
    board = chess.Board(fen)
    move = board.parse_san("Kg6")
    ctx = make_ctx(fen, move.uci(), best=Cp(0), played=Cp(-640), other_uci=board.parse_san("Rg8").uci())
    ctx.classification = "blunder"
    reply = line_of(ctx.after, "Rg3+ Kh7 Rxg7+ Kxg7 b2 e5 fxe5 Kg6 b1=Q", Cp(-640))
    ctx.lines_after = [reply]
    exp = _MoveExplainer(Explainer(engine=StubEngine()), ctx)
    reasons = exp._pawn_run_error_reasons()
    assert reasons and "b-pawn queens on b1" in reasons[0].short


# -- reasons or nothing ----------------------------------------------------------------

def test_quiet_reply_without_a_reason_has_no_point():
    # A quiet pawn move with nothing behind it: "takes the sting out of 2.a3" would explain nothing.
    fen = "4k3/8/8/8/8/8/P7/4K3 b - - 0 1"
    ctx = make_ctx(fen, "e8d8")
    exp = _MoveExplainer(Explainer(engine=StubEngine()), ctx)
    a3 = chess.Move.from_uci("a2a3")
    assert not exp._refutation_has_point(a3)


def test_capture_or_check_reply_has_a_point():
    fen = "4k3/8/8/8/8/8/r7/R3K3 b - - 0 1"
    ctx = make_ctx(fen, "e8d8")
    exp = _MoveExplainer(Explainer(engine=StubEngine()), ctx)
    assert exp._refutation_has_point(chess.Move.from_uci("a1a2"))


# -- templates, self-blocks ----------------------------------------------------------------

from chess_explainer.positional import is_outpost  # noqa: E402


def test_rim_square_is_no_outpost():
    board = chess.Board("4k3/8/8/8/N7/1P6/8/4K3 w - - 0 1")
    assert not is_outpost(board, chess.A4, chess.WHITE)


def test_queen_that_takes_its_kings_flight_square_is_called_out():
    # Game 4, 19.Qh1??: the queen takes h1, so 19...Qg3+ 20.Kf1 Qf2# works.
    fen = "r3k2r/p1p2pp1/2p5/2bpq3/7p/2N2P2/PPP3K1/R1BQ4 w kq - 0 19"
    board = chess.Board(fen)
    ctx = make_ctx(fen, board.parse_san("Qh1").uci(), best=Cp(-640), played=chess.engine.Mate(-2),
                   other_uci=board.parse_san("Ne2").uci())
    ctx.classification = "blunder"
    ctx.lines_after = [line_of(ctx.after, "Qg3+ Kf1 Qf2#", chess.engine.Mate(-2))]
    reasons = _MoveExplainer(Explainer(engine=StubEngine()), ctx)._allows_mate_reasons()
    assert reasons and reasons[0].short.startswith("Takes h1 away from White's own king")


def test_blunder_that_frees_a_passed_pawn_says_so():
    # Game 1, 43...Ra2??: 44.Rh1 Re2 45.Rxh7 leaves White's g-pawn passed (the line wins only a pawn).
    fen = "8/2B4p/p7/2pk1KP1/P2p4/6P1/4r3/5R2 b - - 4 43"
    board = chess.Board(fen)
    ctx = make_ctx(fen, board.parse_san("Ra2").uci(), best=Cp(0), played=Cp(-540),
                   other_uci=board.parse_san("c4").uci())
    ctx.classification = "blunder"
    ctx.lines_after = [line_of(ctx.after, "Rh1 Re2 Rxh7 Re8", Cp(540))]
    reasons = _MoveExplainer(Explainer(engine=StubEngine()), ctx)._pawn_run_error_reasons()
    assert reasons and "g-pawn gets a free run to g8" in reasons[0].short
