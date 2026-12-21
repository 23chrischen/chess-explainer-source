"""Engine-free tests for threat, pin and recapture wording (a club Scotch game,
6 Oct 2026)."""

import chess
import chess.engine

from chess_explainer.engine import EngineLine
from chess_explainer.explain import Explainer, ThreatInfo, _MoveExplainer, make_threat
from chess_explainer.language import Voice

from test_quick_wins import line_of, make_ctx

Cp = chess.engine.Cp

SCOTCH = "e4 e5 Nf3 Nc6 d4 d6 dxe5 dxe5"


def _board(sans: str) -> chess.Board:
    board = chess.Board()
    for san in sans.split():
        board.push_san(san)
    return board


# -- pins: not worth saying when the pinner is clearly about to be taken ---------------

def test_queen_trade_with_check_is_not_called_a_pin():
    ctx = make_ctx(_board(SCOTCH).fen(), "d1d8")  # 5.Qxd8+: Bc8 "pinned" to Ra8
    ex = Explainer().explain(ctx)
    assert "pin" not in ex.tags
    assert "pins" not in ex.long


def _pin_ctx(lines_after):
    # 4.Bb5 pins the c6 knight to the king; Black can take the bishop with ...axb5.
    fen = "r1bqkbnr/1pp2ppp/p1np4/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 4"
    ctx = make_ctx(fen, "f1b5")
    after = ctx.after
    ctx.lines_after = [EngineLine((after.parse_san(san),), score, 18) for san, score in lines_after]
    return _MoveExplainer(Explainer(), ctx)


def test_pin_dropped_when_taking_the_pinner_is_clearly_best():
    ex = _pin_ctx([("axb5", Cp(-300)), ("Bd7", Cp(250))])
    assert ex._pinner_clearly_taken(chess.B5)


def test_pin_kept_when_another_reply_is_about_as_good():
    ex = _pin_ctx([("axb5", Cp(-30)), ("Bd7", Cp(-10))])
    assert not ex._pinner_clearly_taken(chess.B5)


def test_pin_kept_when_the_best_reply_leaves_the_pinner():
    ex = _pin_ctx([("Bd7", Cp(-30)), ("axb5", Cp(0))])
    assert not ex._pinner_clearly_taken(chess.B5)


# -- recaptures: "with the wrong piece" is not "doesn't recapture" ----------------------

def test_recapture_with_the_wrong_piece_says_so_and_why():
    before = _board(SCOTCH + " Qxd8+")
    prev = make_ctx(_board(SCOTCH).fen(), "d1d8")
    ctx = make_ctx(before.fen(), "c6d8", best=Cp(-50), played=Cp(-200), other_uci="e8d8")
    ctx.prev = prev
    ctx.classification = "mistake"
    ctx.lines_after = [line_of(ctx.after, "Nxe5 f6 Nd3", Cp(200))]
    ex = Explainer().explain(ctx)
    assert "Doesn't recapture" not in ex.short
    assert "doesn't take back" not in ex.long
    assert ex.short == "Takes back with the wrong piece — 5...Kxd8 was better."
    assert "the knight on c6 was guarding e5, and 6.Nxe5 wins a pawn" in ex.long
    assert "wrong-recapture" in ex.tags and "missed-recapture" not in ex.tags


# -- threats: lead with the gain, so the threat itself doesn't sound like the win ------

def test_threat_reads_as_threatening_to_win():
    board = _board(SCOTCH + " Qxd8+ Nxd8 Nxe5 Bd6")  # Black threatens ...Bxe5
    line = EngineLine((chess.Move.from_uci("d6e5"),), Cp(-300), 18)
    t = make_threat(board, line, chess.BLACK, 0.5)
    assert isinstance(t, ThreatInfo)
    assert t.threat() == "to win a knight with 7...Bxe5"
    assert t.threat_noun() == "threat to win a knight with 7...Bxe5"


# -- a pawn move that attacks a piece says so, alongside the squares it takes ---------

def test_pawn_kick_and_denied_square_both_named():
    from chess_explainer.explain import _purpose_clauses

    board = _board(SCOTCH + " Qxd8+ Nxd8 Nxe5")  # 6...f6 hits Ne5 and takes g5 from Bc1
    clauses = _purpose_clauses(board, board.parse_san("f6"), Voice())
    assert clauses[:2] == ["attacks the knight on e5", "takes g5 away from the bishop"]
