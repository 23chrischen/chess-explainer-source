"""Small natural-language helpers: naming sides, pieces, moves and evaluations.

``Voice`` handles perspective.  By default sides are "White" and "Black"; with
a player colour set, that side becomes "you" and the other "your opponent",
with verb agreement handled by :meth:`Voice.verb`.
"""

from __future__ import annotations

import re
from typing import Iterable, Optional, Sequence

import chess
import chess.engine

from .board_tools import PIECE_NAMES
from .scoring import eval_band, format_score

COLOR_NAMES = {chess.WHITE: "White", chess.BLACK: "Black"}


class Voice:
    def __init__(self, player: Optional[chess.Color] = None):
        self.player = player

    # -- sides -----------------------------------------------------------------
    def is_you(self, color: chess.Color) -> bool:
        return self.player is not None and color == self.player

    def side(self, color: chess.Color, capital: bool = False) -> str:
        """Subject form: "White" / "you" / "your opponent"."""
        if self.player is None:
            return COLOR_NAMES[color]
        text = "you" if color == self.player else "your opponent"
        return text[0].upper() + text[1:] if capital else text

    def obj(self, color: chess.Color) -> str:
        """Object form (same as subject in English, kept for readability)."""
        return self.side(color)

    def poss(self, color: chess.Color, capital: bool = False) -> str:
        """Possessive: "White's" / "your" / "your opponent's"."""
        if self.player is None:
            return COLOR_NAMES[color] + "'s"
        text = "your" if color == self.player else "your opponent's"
        return text[0].upper() + text[1:] if capital else text

    def verb(self, color: chess.Color, third_person: str, base: Optional[str] = None) -> str:
        """Conjugate for the side: verb(WHITE, "wins") -> "wins" or "win" for "you"."""
        if self.is_you(color):
            if base is not None:
                return base
            return _base_form(third_person)
        return third_person

    def says(self, color: chess.Color, third_person: str, base: Optional[str] = None, capital: bool = False) -> str:
        """"White wins" / "you win" / "Your opponent wins"."""
        return f"{self.side(color, capital)} {self.verb(color, third_person, base)}"

    def reflexive_king(self, color: chess.Color) -> str:
        return f"{self.poss(color)} king"


_VERB_AFTER_AND = re.compile(r"(\band |, )(\w+s) ((?:the|a|an|it|its|his|her|their|your)\b)")
# Verbs that can follow "and" without a determiner ("... and opens lines for the bishop").
_BARE_VERBS = ("opens", "gains", "creates", "wins", "keeps", "takes", "gives", "frees", "clears", "makes",
               "threatens", "attacks", "controls", "defends", "protects", "grabs", "stops", "prepares")
_BARE_VERB_AFTER_AND = re.compile(r"(\band )(" + "|".join(_BARE_VERBS) + r") (?!(?:the|a|an|it|its|his|her|their|your)\b)(\w+)")


def _base_form(verb: str) -> str:
    irregular = {"is": "are", "has": "have", "does": "do", "was": "were"}
    if verb in irregular:
        return irregular[verb]
    words = verb.split(" ", 1)
    head = words[0]
    if head in irregular:
        head = irregular[head]
    elif head.endswith("ies") and len(head) > 3:
        head = head[:-3] + "y"
    elif head.endswith(("ches", "shes", "sses", "xes", "zzes")):  # not "neutralizes" -> "neutraliz"
        head = head[:-2]
    elif head.endswith("s") and not head.endswith("ss"):
        head = head[:-1]
    rest = words[1] if len(words) > 1 else ""
    if rest:  # "wins a pawn and attacks the queen": conjugate the later verbs too
        rest = _VERB_AFTER_AND.sub(lambda m: f"{m.group(1)}{_base_form(m.group(2) + ' ' + m.group(3))}", rest)
        rest = _BARE_VERB_AFTER_AND.sub(lambda m: f"{m.group(1)}{_base_form(m.group(2))} {m.group(3)}", rest)
    return head if not rest else f"{head} {rest}"


# ---------------------------------------------------------------------------
# Pieces and squares
# ---------------------------------------------------------------------------

def piece_name(piece_type: int) -> str:
    return PIECE_NAMES[piece_type]


def piece_at(board: chess.Board, square: int) -> str:
    """"the knight on f3" (or "the pawn on e4")."""
    piece_type = board.piece_type_at(square)
    if piece_type is None:
        return f"the {chess.square_name(square)}-square"
    if piece_type == chess.KING:
        return "the king"
    return f"the {PIECE_NAMES[piece_type]} on {chess.square_name(square)}"


def short_piece_at(board: chess.Board, square: int) -> str:
    """"the f3-knight" / "the e4-pawn"."""
    piece_type = board.piece_type_at(square)
    if piece_type is None:
        return chess.square_name(square)
    if piece_type == chess.KING:
        return "the king"
    return f"the {chess.square_name(square)}-{PIECE_NAMES[piece_type]}"


def owned_piece_at(board: chess.Board, square: int, voice: Voice) -> str:
    """"Black's knight on f6" / "your knight on f6"."""
    piece = board.piece_at(square)
    if piece is None:
        return chess.square_name(square)
    if piece.piece_type == chess.KING:
        return f"{voice.poss(piece.color)} king"
    return f"{voice.poss(piece.color)} {PIECE_NAMES[piece.piece_type]} on {chess.square_name(square)}"


def a_or_an(word: str) -> str:
    return ("an " if word[:1].lower() in "aeiou" else "a ") + word


def join_list(items: Sequence[str], conj: str = "and") -> str:
    items = [i for i in items if i]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        sep = f", {conj} " if "," in items[0] else f" {conj} "
        return f"{items[0]}{sep}{items[1]}"
    return ", ".join(items[:-1]) + f", {conj} " + items[-1]


def capitalize(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def sentence(text: str) -> str:
    text = text.strip()
    if not text:
        return ""
    text = capitalize(text)
    if text[-1] not in ".!?":
        text += "."
    return text


def paragraph(sentences: Iterable[str]) -> str:
    return " ".join(sentence(s) for s in sentences if s and s.strip())


# ---------------------------------------------------------------------------
# Evaluations
# ---------------------------------------------------------------------------

def describe_eval(white_score: chess.engine.Score, voice: Voice, with_score: bool = True) -> str:
    """"White is clearly better (+1.20)", "the position is equal (0.00)"."""
    side, band = eval_band(white_score)
    shown = f" ({format_score(white_score)})" if with_score else ""
    if band == "checkmate":
        return "checkmate"
    if band == "mate":
        n = abs(white_score.mate())
        return f"{voice.says(side, 'has')} a forced mate in {n}{shown}"
    if band == "equal":
        return f"the position is equal{shown}"
    phrase = {
        "slight": ("is slightly better", "are slightly better"),
        "clear": ("is clearly better", "are clearly better"),
        "large": ("has a large advantage", "have a large advantage"),
        "winning": ("is winning", "are winning"),
    }[band]
    return f"{voice.side(side)} {voice.verb(side, phrase[0], phrase[1])}{shown}"


def eval_short(white_score: chess.engine.Score) -> str:
    return format_score(white_score)
