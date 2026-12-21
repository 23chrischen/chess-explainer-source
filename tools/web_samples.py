#!/usr/bin/env python3
"""Rebuild web/public/samples/index.json from the sample reports.

The Home page's "Study the classics" cards read this index: who played, where,
which move to feature, and that move's own explanation.  Everything about a game
is read from its report (web/public/samples/<id>.json); only the editorial
choices live here: the title, the one-line blurb, which move to feature, and the
card tone.  No engine runs: the reports are read as they are.

    feature.short   the featured move's one-line explanation (move["short"])
    feature.symbol  its engine symbol ("!!"), '' when it has none
    feature.tone    peach | mint | yellow | cream: the card background

Run from the repository root:

    python tools/web_samples.py            # rewrite the index
    python tools/web_samples.py --check    # exit 1 when the index is out of date
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "web" / "public" / "samples"
INDEX = SAMPLES / "index.json"

TONES = ("peach", "mint", "yellow", "cream")

# id, title, place, blurb, the featured ply (1-based), card tone.
CLASSICS = [
    {
        "id": "opera",
        "title": "The Opera Game",
        "place": "Paris, 1858",
        "blurb": "Morphy develops with tempo, sacrifices, and mates with his last two pieces.",
        "ply": 19,
        "tone": "peach",
    },
    {
        "id": "immortal",
        "title": "The Immortal Game",
        "place": "London, 1851",
        "blurb": "Anderssen gives up both rooks and his queen to mate with three minor pieces.",
        "ply": 45,
        "tone": "mint",
    },
    {
        "id": "evergreen",
        "title": "The Evergreen Game",
        "place": "Berlin, 1852",
        "blurb": "A quiet-looking position turns into a cascade of sacrifices against the king.",
        "ply": 41,
        "tone": "yellow",
    },
    {
        "id": "century",
        "title": "The Game of the Century",
        "place": "New York, 1956",
        "blurb": "Thirteen-year-old Fischer leaves his queen en prise and wins with a windmill.",
        "ply": 22,
        "tone": "cream",
    },
]


def build_entry(classic: dict) -> dict:
    path = SAMPLES / f"{classic['id']}.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    moves = report["moves"]
    ply = classic["ply"]
    if not 1 <= ply <= len(moves):
        raise SystemExit(f"{path.name}: featured ply {ply} is outside 1..{len(moves)}")
    if classic["tone"] not in TONES:
        raise SystemExit(f"{classic['id']}: tone must be one of {', '.join(TONES)}")
    move = moves[ply - 1]
    headers = report["headers"]
    return {
        "id": classic["id"],
        "title": classic["title"],
        "place": classic["place"],
        "blurb": classic["blurb"],
        "white": headers.get("White", "White"),
        "black": headers.get("Black", "Black"),
        "result": headers.get("Result", "*"),
        "moves": len(moves),
        "opening": report.get("opening"),
        "feature": {
            "ply": ply,
            "ref": move["ref"],
            "fen": move["fen_after"],
            "lastMove": [move["uci"][:2], move["uci"][2:4]],
            "classification": move["classification"],
            "short": move["short"],
            "symbol": move.get("symbol", ""),
            "tone": classic["tone"],
        },
    }


def render() -> str:
    index = [build_entry(classic) for classic in CLASSICS]
    return json.dumps(index, indent=1, ensure_ascii=False) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="exit 1 when index.json is out of date")
    args = parser.parse_args()
    text = render()
    if args.check:
        current = INDEX.read_text(encoding="utf-8") if INDEX.exists() else ""
        if current != text:
            print(f"{INDEX.relative_to(ROOT)} is out of date; run python tools/web_samples.py", file=sys.stderr)
            return 1
        return 0
    INDEX.write_text(text, encoding="utf-8")
    print(f"wrote {INDEX.relative_to(ROOT)} ({len(CLASSICS)} games)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
