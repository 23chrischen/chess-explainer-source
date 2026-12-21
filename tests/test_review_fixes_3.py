"""Fixes from the third review of real rapid games (2026-11-04, games 11-15):
recaptures in a trade are not wins, "keeps the X safe" only when X was lost."""

import chess
from chess.engine import Cp

from chess_explainer.explain import Explainer, _MoveExplainer

from tests.test_quick_wins import StubEngine, _better_ctx, line_of, make_ctx


def _explainer(fen, uci, reply_sans, score, prev=None):
    ctx = make_ctx(fen, uci)
    ctx.lines_after = [line_of(ctx.after, reply_sans, score)]  # scores are White's point of view
    if prev is not None:
        ctx.prev = make_ctx(*prev)
    return _MoveExplainer(Explainer(engine=StubEngine()), ctx)


# -- R1: a recapture in an even trade is not "wins a queen" -------------------------------------

def test_queen_trade_recapture_is_not_a_win():
    # 7...Qxd1+?! 8.Rxd1: "Allows 8.Rxd1, which wins a queen" was wrong, queens were traded.
    fen = "rnbqk2r/ppp1ppb1/5npp/4P3/8/2N1B3/PPP2PPP/R2QKBNR b KQkq - 0 7"
    ctx = _better_ctx(fen, "d8d1", "f6g4", "a1d1", played=Cp(-60), classification="inaccuracy")
    ex = _MoveExplainer(Explainer(engine=StubEngine()), ctx)
    assert ex._trades_back(chess.Move.from_uci("a1d1"))
    reasons = ex._positional_error_reasons()
    assert reasons and "wins a queen" not in reasons[0].short + reasons[0].long


def test_queens_traded_on_different_squares():
    # 16...Nxe5 17.Bxd8: the bishop takes back the queen; it doesn't "win the queen for a bishop".
    fen = "r2qr1k1/pp2Bppp/8/3Pn3/8/2N5/PP3PPP/R3R1K1 w - - 0 17"
    prev = ("r2qr1k1/pp2Bppp/8/3PQ3/6n1/2N5/PP3PPP/R3R1K1 b - - 0 16", "g4e5")
    ex = _explainer(fen, "e7d8", "Raxd8 b3", Cp(100), prev=prev)
    reasons = ex._capture_reasons()
    assert reasons and reasons[0].key == "recapture"
    assert "wins back the queen" in reasons[0].short and "for a bishop" not in reasons[0].short


# -- R2: "keeps the X safe" only when X was really lost ------------------------------------------

def test_no_keeps_safe_for_a_rook_that_is_only_traded():
    # 27...Nc6 28.Rxh3 Rxh3: nothing was hanging, so "27...Nd5, which keeps the rook safe" was wrong.
    fen = "2k4r/1pp1n3/p7/5p2/1PNP1Pp1/7r/P5K1/R6R b - - 0 27"
    ctx = _better_ctx(fen, "e7c6", "e7d5", "h1h3", played=Cp(380), best=Cp(-480))
    ctx.lines_after = [line_of(ctx.after, "Rxh3 Rxh3 Re1 Nxd4", Cp(380))]
    ex = _MoveExplainer(Explainer(engine=StubEngine()), ctx)
    assert ex._avoids_refutation_clause() == ""


def test_keeps_safe_when_the_better_move_takes_the_piece_away():
    # 43.Kd5? Rxd6+ loses the knight; 43.Ne8 moves it ("meets 43...Rd6+ with 44.Nxd6" was nonsense).
    fen = "8/8/3Nr1k1/7p/r1PK4/8/P7/8 w - - 2 43"
    ctx = _better_ctx(fen, "d4d5", "d6e8", "e6d6", played=Cp(-3500), best=Cp(-720))
    ctx.lines_after = [line_of(ctx.after, "Rxd6+ Kc5", Cp(-3500))]
    ex = _MoveExplainer(Explainer(engine=StubEngine()), ctx)
    assert ex._avoids_refutation_clause() == "keeps the knight safe"


# -- R4/R5: static refutation clauses and principle notes on tactical errors -----------------------

def test_static_refutation_clause_is_left_out():
    # 14...Bf4? "Allows 15.Qc4, which protects the pawn on d4" said nothing about why it hurts.
    fen = "r2qk2r/ppp2ppp/2nb4/8/3P4/PPN1pN1P/4Q1P1/R4RK1 b kq - 3 14"
    ctx = _better_ctx(fen, "d6f4", "e8g8", "e2c4", played=Cp(-56), best=Cp(172))
    ctx.lines_after = [line_of(ctx.after, "Qc4 Bg3 Ne4 Bf2+ Nxf2 exf2+", Cp(56))]
    reasons = _MoveExplainer(Explainer(engine=StubEngine()), ctx)._positional_error_reasons()
    assert reasons and "protects" not in reasons[0].short + reasons[0].long


def test_no_tempo_lecture_on_a_move_that_hangs_the_queen():
    # 7.Nh4?? opens g4-d1: "In the opening every tempo counts" is beside the point.
    fen = "r3kbnr/pppq2pp/2n2p2/3pp3/5Pb1/4PNP1/PPPP2BP/RNBQ1RK1 w kq - 1 7"
    ctx = _better_ctx(fen, "f3h4", "f4e5", "g4d1", played=Cp(-650), best=Cp(-108), classification="blunder")
    assert _MoveExplainer(Explainer(engine=StubEngine()), ctx)._principle_warnings() == []


def test_no_early_queen_note_for_a_queen_trade():
    fen = "rnbqk2r/ppp1ppb1/5npp/4P3/8/2N1B3/PPP2PPP/R2QKBNR b KQkq - 0 7"
    ctx = _better_ctx(fen, "d8d1", "f6g4", "a1d1", played=Cp(-60), best=Cp(15), classification="inaccuracy")
    ctx.lines_after = [line_of(ctx.after, "Rxd1 Nfd7", Cp(60))]
    keys = [r.key for r in _MoveExplainer(Explainer(engine=StubEngine()), ctx)._principle_warnings()]
    assert "early-queen" not in keys


# -- R3: a trap's haul is counted when the trapped piece falls ------------------------------------

def test_trap_haul_stops_when_the_queen_is_taken():
    from chess_explainer.explain import _early_haul
    from chess_explainer.lines import play_line
    # 14.Bg4! traps the queen on f5: "wins the queen for two pawns" over ten plies undersold it.
    board = chess.Board("2kr3r/ppp3pp/2n2p2/2bp1q2/5P2/5BPP/PPPP2K1/RNBR4 w - - 0 14")
    moves = []
    b = board.copy()
    for san in "Bg4 Qxg4 hxg4 h5 gxh5 Rxh5 d4 Nxd4 Be3 Nxc2 Bxc5".split():
        moves.append(b.parse_san(san))
        b.push(moves[-1])
    o = play_line(board, moves, chess.WHITE)
    plies, what = o.describe_change(_early_haul(o, o.material_by(12)))
    assert plies == 3 and what == "wins the queen for a bishop"


# -- R6: a recapture is not the turning point or the best moment ---------------------------------

def test_story_names_the_error_behind_a_recapture():
    from chess_explainer.language import Voice
    from chess_explainer.story import game_story
    from tests.test_story import MIDDLEGAME, game
    evals = [20, 20, 20, 20, 20, 60, 60, 60] + [300] * 30
    contexts, moves = game(evals, blunders=(5,))
    moves[8].tags = ["recapture"]  # 5.M8 takes back a piece
    s = game_story(contexts, moves, "1-0", "", Voice(), final=MIDDLEGAME)
    assert "Black went wrong with 3...M5??" in s.headline and "M8" not in s.headline


def test_best_moment_is_not_a_recapture():
    from chess_explainer.language import Voice
    from chess_explainer.story import game_story
    from tests.test_story import MIDDLEGAME, game
    contexts, moves = game([20, -10] * 10 + [300] * 10)
    contexts[20].classification = "great"
    moves[20].tags = ["recapture"]
    assert game_story(contexts, moves, "1-0", "", Voice(chess.WHITE), final=MIDDLEGAME).lesson == ""


# -- batch 4 (games 16-20) ------------------------------------------------------------------------

def test_hangs_headline_only_when_the_piece_is_lost():
    # 10...Be6?! 11.Nxe6 fxe6 12.Qxe6+: the bishop is traded and a pawn goes, so not "Hangs the bishop".
    fen = "r1b1kb1r/1p3ppp/p1np1q1n/3Q2N1/2B1P3/8/PP3PPP/RNB2RK1 b kq - 4 10"
    ctx = _better_ctx(fen, "c8e6", "f8e7", "g5e6", played=Cp(-227), best=Cp(-161), classification="inaccuracy")
    ctx.lines_after = [line_of(ctx.after, "Nxe6 fxe6 Qxe6+ Qxe6 Bxe6", Cp(227))]
    ex = _MoveExplainer(Explainer(engine=StubEngine()), ctx)
    reason = ex._loses_material_reason(ex.outcome.material_by(6))
    assert reason is None or not reason.short.startswith("Hangs the bishop")


def test_allowing_mate_is_not_a_miss():
    from chess.engine import Mate
    from chess_explainer.classify import classify
    # 16.Bxb5? missed 16.Qa8#; 16...axb5 lets it back: a blunder, not a "miss".
    prev = make_ctx("2kr1b1r/2pq2pp/p3p3/1p2n3/B1pnQ3/2N3B1/PP3PPP/R4RK1 w - - 0 16", "a4b5",
                    best=Mate(1), played=Cp(448), other_uci="e4a8")
    ctx = make_ctx("2kr1b1r/2pq2pp/p3p3/1B2n3/2pnQ3/2N3B1/PP3PPP/R4RK1 b - - 0 16", "a6b5",
                   best=Cp(-441), played=Mate(-1), other_uci="e5c6")
    ctx.prev = prev
    assert classify(ctx) == "blunder"


def test_no_develops_framing_for_a_move_that_allows_mate():
    from chess.engine import Mate
    # 25.Nc3? allows 25...Qd2+ 26.Kc4 Qxc3#: "25.Nc3 develops the knight, but ..." misses the point.
    fen = "5rk1/5ppp/3p1b1q/3Q4/4P3/3K1P2/Pr3P2/RN6 w - - 2 25"
    ctx = _better_ctx(fen, "b1c3", "d5a5", "h6d2", played=Mate(-2), best=Cp(-956))
    ex = _MoveExplainer(Explainer(engine=StubEngine()), ctx)
    assert not ex._intent().startswith("develops")


# -- batch 5 (games 21-25) and the open items from batch 4 -----------------------------------------

def test_reply_that_shuts_in_the_piece_is_named():
    # 10.Bxa7? b6: the bishop is defended by the rook on a1 but has no square left.
    fen = "r1bq1rk1/pp2bppp/2pp1n2/4p3/4P3/1PNPBN1P/1PP2PP1/R2QK2R w KQ - 0 10"
    ctx = _better_ctx(fen, "e3a7", "d3d4", "b7b6", played=Cp(-185), best=Cp(0))
    ex = _MoveExplainer(Explainer(engine=StubEngine()), ctx)
    assert ex._shut_in_by(chess.Move.from_uci("b7b6")) == "shuts in the bishop on a7: it has no safe square left"


def test_queens_traded_across_the_board_are_not_won():
    # 16.Nxd7 Bxb3: "wins a queen" was wrong, the queens came off.
    fen = "r3r3/1ppqnk1p/2npbN2/pBb5/4P3/PQ3N2/1P3PPP/2R2RK1 w - - 1 16"
    ctx = _better_ctx(fen, "f6d7", "b3c3", "e6b3", played=Cp(95), best=Cp(533), classification="blunder")
    ex = _MoveExplainer(Explainer(engine=StubEngine()), ctx)
    assert ex._trades_back(chess.Move.from_uci("e6b3"))


def test_no_rook_file_note_without_rooks():
    # 50.bxa3?? in a king and pawn ending: "the b-file opens for your opponent's rooks" — there are none.
    fen = "8/8/6p1/4k3/1pK5/p6P/PP6/8 w - - 0 50"
    ctx = _better_ctx(fen, "b2a3", "b2b3", "b4a3", played=Cp(5), best=Cp(403), classification="blunder")
    ex = _MoveExplainer(Explainer(engine=StubEngine()), ctx)
    assert ex._bad_trade_reason(chess.Move.from_uci("b4a3")) is None


def test_story_names_the_losers_error_not_a_quiet_move():
    from chess_explainer.language import Voice
    from chess_explainer.story import game_story
    from tests.test_story import MIDDLEGAME, game
    # Black blundered at ply 5, but the eval only crossed the line after Black's quiet ply 7.
    evals = [20, 20, 20, 20, 20, 60, 60, 300] + [300] * 30
    contexts, moves = game(evals, blunders=(5,))
    s = game_story(contexts, moves, "1-0", "", Voice(), final=MIDDLEGAME)
    assert "Black went wrong with 3...M5??" in s.headline and "M7" not in s.headline
