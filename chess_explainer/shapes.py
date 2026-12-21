"""Board shapes for what the text says: arrows, circled targets and shaded
squares (design/long-term-strategy.md, section 6).

Each reason carries the shapes of its own sentence, and a move's report only
gets the shapes of the sentences it shows, so the picture never says more
than the text.  A shape is a plain dict, ready for JSON:

    {"kind": "arrow",  "orig": "e1", "dest": "e7", "role": "plan"}
    {"kind": "circle", "orig": "f7", "role": "target"}
    {"kind": "square", "orig": "d5", "role": "outpost"}

Roles: ``plan`` (where a piece or pawn is heading, or the line it works
along), ``target`` (what it is aiming at), ``outpost`` (a square it holds).
"""

from __future__ import annotations

from typing import Iterable, Optional

import chess

MAX_SHAPES = 4


def arrow(orig: int, dest: int, role: str = "plan") -> dict:
    return {"kind": "arrow", "orig": chess.square_name(orig), "dest": chess.square_name(dest), "role": role}


def circle(at: int, role: str = "target") -> dict:
    return {"kind": "circle", "orig": chess.square_name(at), "role": role}


def square(at: int, role: str = "outpost") -> dict:
    return {"kind": "square", "orig": chess.square_name(at), "role": role}


def file_run(board: chess.Board, start: int, color: chess.Color) -> Optional[int]:
    """The last square a piece on ``start`` sees up its file, towards the
    opponent's side: the first occupied square, else the board's edge.  None
    when it sees nothing."""
    step = 8 if color == chess.WHITE else -8
    sq, last = start + step, None
    while 0 <= sq < 64:
        last = sq
        if board.piece_at(sq):
            break
        sq += step
    return last


def board_shapes(reasons: Iterable) -> list[dict]:
    """The shapes of ``reasons`` in order, without repeats, at most MAX_SHAPES."""
    out: list[dict] = []
    for r in reasons:
        for shape in getattr(r, "shapes", None) or ():
            if shape not in out:
                out.append(shape)
    return out[:MAX_SHAPES]
