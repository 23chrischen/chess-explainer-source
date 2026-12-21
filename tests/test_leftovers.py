"""Template fixes: when 'capturing toward the centre' and 'luft' may be said."""

import chess

from chess_explainer.explain import Explainer, _MoveExplainer

from test_quick_wins import make_ctx


def reasons(fen, uci):
    return _MoveExplainer(Explainer(), make_ctx(fen, uci))._pawn_reasons()


def keys(fen, uci):
    return [r.key for r in reasons(fen, uci)]


def test_pawn_taking_a_pawn_toward_the_centre_is_still_named():
    fen = "rnbqkbnr/ppp1pppp/8/3p4/2P5/8/PP1PPPPP/RNBQKBNR w KQkq - 0 2"
    assert "capture-toward-center" in keys(fen, "c4d5")


def test_pawn_taking_a_piece_is_about_the_piece_not_the_centre():
    # 1.e4 d5 2.exd5 Nf6 3.d4? no: a pawn takes a knight on the way to the centre
    fen = "rnbqkb1r/pppppppp/8/8/1n6/2P5/PP1PPPPP/RNBQKBNR w KQkq - 0 1"
    assert "capture-toward-center" not in keys(fen, "c3b4")


def test_taking_back_is_not_about_the_centre_either():
    # Black's c-pawn took on d4; White takes it back with the e-pawn... the file moves toward the centre
    fen = "rnbqkbnr/pp2pppp/8/8/3pP3/2P5/PP3PPP/RNBQKBNR w KQkq - 0 4"
    ex = _MoveExplainer(Explainer(), make_ctx(fen, "c3d4"))
    ex.tag("recapture")
    assert "capture-toward-center" not in [r.key for r in ex._pawn_reasons()]


def test_luft_names_the_move_it_is_about():
    # White's back rank was weak (enemy rook on a8); 1.h3 gives the king air and the text says which move does it.
    fen = "r5k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1"
    found = [r for r in _MoveExplainer(Explainer(), make_ctx(fen, "h2h3"))._king_cover_reasons() if r.key == "luft"]
    assert found and found[0].long.startswith("1.h3 creates luft") and "This creates" not in found[0].long
