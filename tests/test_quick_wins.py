"""Engine-free tests for the explanation fixes (traps, mate floor, key moments,
verb agreement, queen development)."""

from types import SimpleNamespace

import chess
import chess.engine

from chess_explainer.analysis import PlyContext
from chess_explainer.classify import classify
from chess_explainer.engine import EngineLine
from chess_explainer.explain import Explainer, _MoveExplainer, motif_phrase
from chess_explainer.language import Voice, _base_form
from chess_explainer.report import _key_moments
from chess_explainer.tactics import analyse_move

Cp, Mate = chess.engine.Cp, chess.engine.Mate


def make_ctx(fen: str, uci: str, best=Cp(0), played=Cp(0), other_uci: str = "") -> PlyContext:
    board = chess.Board(fen)
    move = chess.Move.from_uci(uci)
    after = board.copy()
    after.push(move)
    other = chess.Move.from_uci(other_uci) if other_uci else move
    return PlyContext(
        index=0, board=board, move=move, after=after, san=board.san(move), color=board.turn,
        lines_before=[EngineLine((other,), best if board.turn == chess.WHITE else -best, 18)],
        lines_after=[], threat=None, faced_threat=None, best_score=best, played_score=played,
    )


# -- classification: allowing mate is never "Good" (even when little is lost) ----------

def test_allowing_mate_from_a_lost_position_is_not_excellent():
    fen = "4k3/7p/8/8/8/8/PPP5/R3K3 w Q - 0 1"
    ctx = make_ctx(fen, "a2a3", best=Cp(-1200), played=Mate(-4), other_uci="b2b3")
    assert ctx.loss < 0.02  # small expected-score loss: used to be labelled "excellent"
    assert classify(ctx) == "inaccuracy"


def test_allowing_mate_from_a_fair_position_is_a_blunder():
    ctx = make_ctx("4k3/7p/8/8/8/8/PPP5/R3K3 w Q - 0 1", "a2a3", best=Cp(200), played=Mate(-9), other_uci="b2b3")
    assert classify(ctx) == "blunder"


def test_ordinary_good_move_is_unaffected_by_the_mate_floor():
    ctx = make_ctx("4k3/7p/8/8/8/8/PPP5/R3K3 w Q - 0 1", "a2a3", best=Cp(100), played=Cp(80), other_uci="b2b3")
    assert classify(ctx) in ("excellent", "good", "best")


# -- key moments: walking into a mate always counts --------------------------------------

def test_blunder_is_a_key_moment_even_with_a_tiny_expected_loss():
    contexts = [
        SimpleNamespace(classification="mistake", loss=0.15),
        SimpleNamespace(classification="blunder", loss=0.01),
        SimpleNamespace(classification="inaccuracy", loss=0.05),
        SimpleNamespace(classification="best", loss=0.0),
    ]
    assert _key_moments(contexts) == [0, 1]


# -- language: verb agreement and possessives for "you" ----------------------------------

def test_every_verb_in_a_clause_agrees_with_you():
    assert _base_form("wins a pawn and attacks the queen") == "win a pawn and attack the queen"
    assert _base_form("gives check, wins the rook") == "give check, win the rook"
    assert _base_form("trades bishops and rooks") == "trade bishops and rooks"  # nouns stay


def test_voice_says_with_two_verbs():
    voice = Voice(chess.WHITE)
    assert voice.says(chess.WHITE, "wins a pawn and attacks the queen") == "you win a pawn and attack the queen"
    assert Voice().says(chess.WHITE, "wins a pawn and attacks the queen") == "White wins a pawn and attacks the queen"


def test_possessive_never_produces_you_s():
    voice = Voice(chess.BLACK)
    assert voice.poss(chess.BLACK, True) == "Your"
    assert voice.poss(chess.WHITE, True) == "Your opponent's"
    assert "You's" not in voice.poss(chess.BLACK, True)


# -- traps -------------------------------------------------------------------------------

def test_trap_beats_fork_in_the_headline():
    # 1.Qg1 attacks the knight on h1 (no safe square) and also forks: "trapping" must win.
    board = chess.Board("4kbQ1/r7/2P5/4p3/8/8/8/4K2n w - - 0 1")
    move = chess.Move.from_uci("g8g1")
    assert analyse_move(board, move).fork is not None
    assert motif_phrase(board, move) == "trapping the knight on h1"


def test_a_fork_without_a_trap_is_still_a_fork():
    board = chess.Board("r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1")
    assert motif_phrase(board, chess.Move.from_uci("d5c7")).startswith("forking")


def test_move_that_takes_its_own_pieces_last_square_is_named():
    # The knight on h7 hangs to ...Bxh7 and its only safe square was g5; 1.Qg5 takes it.
    fen = "4k3/4p2N/5Q2/5b2/2R5/8/2b5/4K3 w - - 0 1"
    explainer = _MoveExplainer(Explainer(), make_ctx(fen, "f6g5"))
    reason = explainer._self_trap_check()
    assert reason is not None and reason.key == "self-trap"
    assert "last safe square of the knight on h7" in reason.long
    assert "self-trap" in explainer.tags


def test_self_trap_not_claimed_when_the_piece_can_still_escape():
    fen = "4k3/4p2N/5Q2/5b2/2R5/8/2b5/4K3 w - - 0 1"
    assert _MoveExplainer(Explainer(), make_ctx(fen, "f6f7"))._self_trap_check() is None  # g5 still free


def test_self_trap_not_claimed_when_the_move_only_uncovers_the_attack():
    # Qb4-b2 opens the bishop's diagonal onto the rook (a discovered attack), it took no escape square.
    fen = "4k3/8/8/b1p4P/1Q6/8/3R3n/4K3 w - - 0 1"
    assert _MoveExplainer(Explainer(), make_ctx(fen, "b4b2"))._self_trap_check() is None


# -- queen development --------------------------------------------------------------------

def test_queen_development_only_in_the_opening():
    # Same position (minor pieces out); only the move number differs.
    fen = "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/2N2N2/PPPP1PPP/R1BQK2R w KQkq - 6 {}"
    early = _MoveExplainer(Explainer(), make_ctx(fen.format(5), "d1e2"))
    late = _MoveExplainer(Explainer(), make_ctx(fen.format(18), "d1e2"))
    assert any(r.key == "queen-development" for r in early._queen_reasons())
    assert not any(r.key == "queen-development" for r in late._queen_reasons())


# -- stub-engine tests: deterministic versions of the engine-backed features ---------------

class StubEngine:
    """Answers the questions the explainer asks: threat(), analyse(root_moves=...)
    and, from ``top`` (EPD -> best lines), a plain multi-line analyse()."""

    def __init__(self, threat_line=None, forced=None, top=None):
        self.threat_line, self.forced, self.top = threat_line, forced or {}, top or {}

    def threat(self, board):
        return self.threat_line

    def analyse(self, board, multipv=1, root_moves=None, **kw):
        if root_moves is None:
            return self.top.get(board.epd(), [])[:multipv]
        move = list(root_moves)[0]
        line = self.forced.get(move.uci())
        return [line] if line else []


def line_of(board: chess.Board, sans: str, score) -> EngineLine:
    board = board.copy()
    moves = []
    for san in sans.split():
        m = board.parse_san(san)
        moves.append(m)
        board.push(m)
    return EngineLine(tuple(moves), score, 18)


def explainer_for(fen, uci, reply, engine, played=Cp(0)):
    ctx = make_ctx(fen, uci, played=played)
    ctx.lines_after = [reply]
    return _MoveExplainer(Explainer(engine=engine), ctx)


def test_threat_probe_says_what_is_about_to_happen():
    # After 1...Kf8 2.Kf1 Qa4 Black threatens 3...Qxa1 (the rook has no defender).
    fen = "4k3/3q4/8/8/8/8/8/R3K2R b - - 0 1"
    after = chess.Board(fen)
    after.push_san("Kf8")
    reply = line_of(after, "Kf1 Qa4", Cp(100))
    end = after.copy()
    for m in reply.pv:
        end.push(m)
    threat = EngineLine((chess.Move.from_uci("a4a1"),), Cp(-500), 18)
    text = explainer_for(fen, "e8f8", reply, StubEngine(threat))._line_end_threat_text()
    assert text.startswith("After 2.Kf1 Qa4, Black threatens")
    assert "Qxa1" in text


def test_threat_probe_stays_quiet_for_small_threats():
    fen = "4k3/3q4/8/8/8/8/8/R3K2R b - - 0 1"
    after = chess.Board(fen)
    after.push_san("Kf8")
    reply = line_of(after, "Kf1 Qa4", Cp(100))
    # The "threat" is a harmless queen move: nothing to report.
    quiet = EngineLine((chess.Move.from_uci("a4a5"),), Cp(-100), 18)
    assert explainer_for(fen, "e8f8", reply, StubEngine(quiet))._line_end_threat_text() == ""


def test_threat_probe_needs_an_engine():
    fen = "4k3/3q4/8/8/8/8/8/R3K2R b - - 0 1"
    after = chess.Board(fen)
    after.push_san("Kf8")
    reply = line_of(after, "Kf1 Qa4", Cp(100))
    ctx = make_ctx(fen, "e8f8")
    ctx.lines_after = [reply]
    assert _MoveExplainer(Explainer(), ctx)._line_end_threat_text() == ""


def _opera_position():
    """Opera game after 9.Bg5, Black to play 9...b5? (reached by playing the moves)."""
    board = chess.Board()
    for san in "e4 e5 Nf3 d6 d4 Bg4 dxe5 Bxf3 Qxf3 dxe5 Bc4 Nf6 Qb3 Qe7 Nc3 c6 Bg5".split():
        board.push_san(san)
    return board


def test_obvious_reply_refuted_and_exposed_as_a_clickable_line():
    board = _opera_position()
    fen = board.fen()
    after = board.copy()
    after.push_san("b5")
    # The engine's own defence is ...Qb4+; the natural reply 10...cxb5 loses (+5.1).
    reply = line_of(after, "Nxb5 Qb4+ Qxb4", Cp(300))
    played = after.copy()
    played.push_san("Nxb5")
    natural = line_of(played, "cxb5 Bxb5+ Nbd7 O-O-O", Cp(514))
    engine = StubEngine(forced={"c6b5": natural})
    ex = explainer_for(fen, "b7b5", reply, engine, played=Cp(-300))
    text = ex._obvious_reply_text()
    assert text.startswith("Taking back looks natural but fails: 10...cxb5 11.Bxb5+")
    assert "(+5.14)" in text
    assert "obvious-reply" in ex.tags
    fen_side, ply, ucis = ex.side_lines[0]
    assert ply == ex.ctx.index + 3  # the reply comes two plies after the move played
    assert ucis[0] == "c6b5"
    assert chess.Board(fen_side).is_legal(chess.Move.from_uci(ucis[0]))


def test_obvious_reply_not_reported_when_it_is_about_as_good():
    board = _opera_position()
    after = board.copy()
    after.push_san("b5")
    reply = line_of(after, "Nxb5 Qb4+ Qxb4", Cp(300))
    played = after.copy()
    played.push_san("Nxb5")
    fine = line_of(played, "cxb5 Bxb5+ Nbd7 O-O-O", Cp(-300))  # same verdict as the engine's defence
    ex = explainer_for(board.fen(), "b7b5", reply, StubEngine(forced={"c6b5": fine}), played=Cp(-300))
    assert ex._obvious_reply_text() == ""
    assert not ex.side_lines


def test_obvious_reply_skips_the_engines_own_choice():
    board = _opera_position()
    after = board.copy()
    after.push_san("b5")
    reply = line_of(after, "Nxb5 cxb5 Bxb5+", Cp(300))  # the engine's defence IS the natural recapture
    ex = explainer_for(board.fen(), "b7b5", reply, StubEngine(), played=Cp(-300))
    assert ex._obvious_reply_text() == ""


# -- "Better was ..." gets a reason ------------------------------------------------------------

IMMORTAL_11 = "rnb1kb1r/p2p1ppp/2p2n2/1B3Nq1/4PpP1/3P4/PPP4P/RNBQ1KR1 b kq - 2 11"


def _better_ctx(fen, played_uci, best_uci, reply_uci, played, best=Cp(21), classification="mistake"):
    ctx = make_ctx(fen, played_uci, best=best, played=played, other_uci=best_uci)
    ctx.lines_after = [EngineLine((chess.Move.from_uci(reply_uci),), Cp(145), 18)]
    ctx.classification = classification
    return ctx


def test_better_move_avoids_the_move_that_punished_the_one_played():
    # 11...cxb5? allows 12.h4 (hxg5 next); after 11...h5 that punishment no longer works.
    ctx = _better_ctx(IMMORTAL_11, "c6b5", "h7h5", "h2h4", played=Cp(-145))
    harmless = EngineLine((chess.Move.from_uci("h2h4"),), Cp(-15), 18)  # White's POV: fine for Black
    ex = _MoveExplainer(Explainer(engine=StubEngine(forced={"h2h4": harmless})), ctx)
    assert ex._avoids_refutation_clause() == "takes the sting out of 12.h4"


def test_better_move_reason_not_claimed_when_the_punishment_still_works():
    ctx = _better_ctx(IMMORTAL_11, "c6b5", "h7h5", "h2h4", played=Cp(-145))
    still_bad = EngineLine((chess.Move.from_uci("h2h4"),), Cp(150), 18)
    ex = _MoveExplainer(Explainer(engine=StubEngine(forced={"h2h4": still_bad})), ctx)
    assert ex._avoids_refutation_clause() == ""


def test_better_move_that_rules_out_the_punishment():
    fen = "4k3/r7/8/8/8/8/8/R3K3 b - - 0 1"  # ...Rb7? lets 1.Ra8+; ...Kd7 keeps the rook on a7 blocking the file
    ctx = _better_ctx(fen, "a7b7", "e8d7", "a1a8", played=Cp(-145))
    assert _MoveExplainer(Explainer(engine=StubEngine()), ctx)._avoids_refutation_clause() == "rules out 2.Ra8+"


def test_better_move_reason_needs_no_engine_when_the_reply_is_impossible():
    fen = "4k3/r7/8/8/8/8/8/R3K3 b - - 0 1"
    ctx = _better_ctx(fen, "a7b7", "e8d7", "a1a8", played=Cp(-145))
    assert _MoveExplainer(Explainer(), ctx)._avoids_refutation_clause() == "rules out 2.Ra8+"


def test_better_move_reason_is_skipped_without_an_engine_when_the_reply_remains_legal():
    ctx = _better_ctx(IMMORTAL_11, "c6b5", "h7h5", "h2h4", played=Cp(-145))
    assert _MoveExplainer(Explainer(), ctx)._avoids_refutation_clause() == ""


def test_uncastled_king_needs_the_reply_to_hit_it():
    # 13...Ng4 14.Be2: the d- and e-files were already open, queens are off and
    # Black can still castle, so 14.Be2 exposes nothing.
    fen = "r3k2r/p1p2ppp/bp3n2/2n1P3/2N5/2NB4/PPP2PPP/R4RK1 b kq - 0 13"
    reply = EngineLine((chess.Move.from_uci("d3e2"),), Cp(200), 18)
    ex = explainer_for(fen, "f6g4", reply, StubEngine())
    assert ex._own_king_exposed(chess.Move.from_uci("d3e2")) == ""
    # With White's queen on and a check, the king really is caught in the center.
    fen = "r3k2r/p1p2ppp/bp3n2/2n1P3/2N5/2NB4/PPP2PPP/R2Q1RK1 b kq - 0 13"
    reply = EngineLine((chess.Move.from_uci("c4d6"),), Cp(200), 18)
    ex = explainer_for(fen, "f6g4", reply, StubEngine())
    assert "uncastled king" in ex._own_king_exposed(chess.Move.from_uci("c4d6"))
