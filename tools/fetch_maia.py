#!/usr/bin/env python3
"""Download the Maia weights (Leela Chess Zero networks trained on human games).

    python tools/fetch_maia.py                 # 1100, 1500 and 1900 into ~/.cache/chess-explainer/maia
    python tools/fetch_maia.py 1300 1700 --dir weights/

The weights are released by the Maia project (https://github.com/CSSLab/maia-chess)
under their own terms; they are not part of this repository.  You also need an
``lc0`` binary (https://lczero.org); the CPU-only Eigen build is enough.
"""

from __future__ import annotations

import argparse
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chess_explainer.human import DEFAULT_WEIGHTS_DIR, LEVELS  # noqa: E402

URL = "https://github.com/CSSLab/maia-chess/releases/download/v1.0/maia-{level}.pb.gz"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("levels", nargs="*", type=int, default=[1100, 1500, 1900], help=f"rating bands, from {LEVELS}")
    p.add_argument("--dir", default=str(DEFAULT_WEIGHTS_DIR), help="where to put them")
    args = p.parse_args()
    folder = Path(args.dir).expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    for level in args.levels:
        if level not in LEVELS:
            print(f"skipping {level}: Maia has bands {LEVELS[0]}-{LEVELS[-1]} in steps of 100", file=sys.stderr)
            continue
        target = folder / f"maia-{level}.pb.gz"
        if target.exists():
            print(f"{target} already there")
            continue
        print(f"downloading {level} ...", flush=True)
        urllib.request.urlretrieve(URL.format(level=level), target)
        print(f"  -> {target} ({target.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
