#!/usr/bin/env python3
"""Build chess_explainer/data/openings.tsv from the Lichess opening lists.

Source: https://github.com/lichess-org/chess-openings (CC0 / public domain),
copied into tools/openings-src/.  The output maps every position (EPD) that
occurs along a named line to the name of the line ending there, if any:

    epd <TAB> eco <TAB> name      (eco/name empty for unnamed book positions)

Run from the repository root:  python tools/build_openings.py
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

import chess

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "tools" / "openings-src"
OUT = ROOT / "chess_explainer" / "data" / "openings.tsv"

_MOVE_NUMBER = re.compile(r"^\d+\.+")


def main() -> None:
    named: dict[str, tuple[str, str, int]] = {}
    book: set[str] = set()
    for path in sorted(SRC.glob("*.tsv")):
        with path.open(encoding="utf-8") as fh:
            reader = csv.reader(fh, delimiter="\t")
            next(reader, None)
            for eco, name, pgn, *_ in reader:
                board = chess.Board()
                plies = 0
                for token in pgn.split():
                    token = _MOVE_NUMBER.sub("", token)
                    if not token:
                        continue
                    board.push_san(token)
                    plies += 1
                    book.add(board.epd())
                key = board.epd()
                # When two lines reach the same position, keep the one reached
                # in fewer moves (the more general / canonical name).
                if key not in named or plies < named[key][2]:
                    named[key] = (eco, name, plies)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="") as fh:
        for epd in sorted(book):
            eco, name, _ = named.get(epd, ("", "", 0))
            fh.write(f"{epd}\t{eco}\t{name}\n")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(book)} positions, {len(named)} named")


if __name__ == "__main__":
    main()
