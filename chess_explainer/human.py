"""A model of what people at a given rating would play.

Stockfish says what is best; explaining a game to a club player also needs
what *they* would reach for.  Two model families predict that, each giving a
probability for every legal move:

- Maia-1 (Leela Chess Zero weights trained on human games, one network per
  rating band 1100-1900), run through ``lc0`` with a single node:
  :class:`MaiaModel`, and :class:`MaiaSet` for several bands.
- Maia-3 (one transformer for any rating 600-2600, which also takes the
  opponent's rating and the last few positions): :class:`Maia3Set`.  It is
  AGPL-3, so it runs as its own process (maia3_bridge.py) behind a pipe.

:class:`HumanModel` is the small interface the explainer uses.  Everything
that uses it is optional: without a model the explainer behaves as before
(see :func:`find_human_models`).
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Mapping, Optional, Protocol, Sequence

import chess

from .ratings import PlayerRating

LEVELS = (1100, 1200, 1300, 1400, 1500, 1600, 1700, 1800, 1900)
DEFAULT_LEVEL = 1500
DEFAULT_WEIGHTS_DIR = Path.home() / ".cache" / "chess-explainer" / "maia"
CACHE_SIZE = 4096

# Maia-3: one network for every rating; predictions are asked for on this grid
# (every 100 points of the range it was trained on) in one batch per position.
MAIA3_GRID = tuple(range(600, 2601, 100))
MAIA3_HISTORY = 8  # positions the network looks at, the current one included
DEFAULT_MAIA3_FILE = Path.home() / ".cache" / "chess-explainer" / "maia3" / "maia3-5m.pt"

# "info string e2e4  (322 ) N:       0 (+ 0) (P: 17.96%) (WL: ..." as printed by
# lc0 --verbose-move-stats.
_MOVE_STAT = re.compile(r"info string (\S+)\s+\(\s*\d+\s*\)\s+N:.*?\(P:\s*([\d.]+)%\)")


class HumanModel(Protocol):
    """Predicts the move a player of ``level`` would choose."""

    level: int

    def predict(self, board: chess.Board) -> list[tuple[chess.Move, float]]:
        """Legal moves with their probabilities, most likely first."""
        ...

    def close(self) -> None: ...


def nearest_level(rating: int) -> int:
    """The Maia band closest to ``rating``."""
    return min(LEVELS, key=lambda level: abs(level - rating))


def parse_move_stats(output: str, board: chess.Board) -> list[tuple[chess.Move, float]]:
    """Read lc0's verbose move stats into (legal move, probability) pairs,
    sorted by probability.  Probabilities are renormalised to sum to 1."""
    found: dict[chess.Move, float] = {}
    for text, percent in _MOVE_STAT.findall(output):
        move = _legal_move(board, text)
        if move is not None:
            found[move] = float(percent) / 100.0
    total = sum(found.values())
    if total <= 0:
        return []
    return sorted(((m, p / total) for m, p in found.items()), key=lambda item: -item[1])


def _legal_move(board: chess.Board, text: str) -> Optional[chess.Move]:
    try:
        move = chess.Move.from_uci(text)
    except ValueError:
        return None
    # lc0 may write castling as king-takes-rook (e1h1): use the standard e1g1.
    for legal in board.legal_moves:
        if board.is_castling(legal) and board.uci(legal, chess960=True) == text:
            return legal
    return move if move in board.legal_moves else None


class MaiaModel:
    """A Maia network run through ``lc0`` (one node per position)."""

    def __init__(self, lc0_path: str, weights_path: str, level: int, threads: int = 1):
        self.level = level
        self._lock = threading.Lock()
        self._cache: OrderedDict[str, list[tuple[chess.Move, float]]] = OrderedDict()
        self._proc = subprocess.Popen(
            [lc0_path, f"--weights={weights_path}", f"--threads={threads}", "--verbose-move-stats"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1,
        )
        self._send("uci")
        self._read_until("uciok")
        self._send("isready")
        self._read_until("readyok")

    # -- protocol -----------------------------------------------------------------
    def predict(self, board: chess.Board) -> list[tuple[chess.Move, float]]:
        if board.is_game_over(claim_draw=False):
            return []
        key = board.epd()
        with self._lock:
            hit = self._cache.get(key)
            if hit is not None:
                self._cache.move_to_end(key)
                return hit
            self._send(f"position fen {board.fen()}")
            self._send("go nodes 1")
            output = self._read_until("bestmove")
            result = parse_move_stats(output, board)
            self._cache[key] = result
            if len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)
            return result

    def close(self) -> None:
        if self._proc.poll() is None:
            try:
                self._send("quit")
                self._proc.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                self._proc.kill()

    # -- UCI plumbing ---------------------------------------------------------------
    def _send(self, line: str) -> None:
        assert self._proc.stdin is not None
        self._proc.stdin.write(line + "\n")
        self._proc.stdin.flush()

    def _read_until(self, token: str) -> str:
        assert self._proc.stdout is not None
        lines = []
        for line in self._proc.stdout:
            lines.append(line)
            if line.startswith(token):
                return "".join(lines)
        raise RuntimeError("lc0 exited unexpectedly")


# ---------------------------------------------------------------------------
# Finding a model
# ---------------------------------------------------------------------------

def find_lc0(path: Optional[str] = None) -> Optional[str]:
    candidate = path or os.environ.get("CHESS_EXPLAINER_LC0")
    if candidate:
        return candidate if shutil.which(candidate) or Path(candidate).is_file() else None
    return shutil.which("lc0")


def weights_file(level: int, directory: Optional[os.PathLike] = None) -> Optional[Path]:
    """The weights for the band nearest ``level`` in ``directory`` (default:
    ``$CHESS_EXPLAINER_MAIA_DIR`` or ``~/.cache/chess-explainer/maia``)."""
    folder = Path(directory or os.environ.get("CHESS_EXPLAINER_MAIA_DIR") or DEFAULT_WEIGHTS_DIR)
    band = nearest_level(level)
    for name in (f"maia-{band}.pb.gz", f"maia-{band}.pb"):
        if (folder / name).is_file():
            return folder / name
    return None


def installed_levels(directory: Optional[os.PathLike] = None) -> tuple[int, ...]:
    """The Maia bands whose weights are in ``directory``."""
    folder = Path(directory or os.environ.get("CHESS_EXPLAINER_MAIA_DIR") or DEFAULT_WEIGHTS_DIR)
    return tuple(level for level in LEVELS
                 if any((folder / f"maia-{level}{ext}").is_file() for ext in (".pb.gz", ".pb")))


class PlayerModels:
    """A human model for each side, each at that player's rating: White's
    moves are predicted at White's level, Black's at Black's."""

    def __init__(self, models: Mapping[chess.Color, HumanModel], ratings: Mapping[chess.Color, PlayerRating],
                 source: Optional["MaiaSet"] = None):
        self.models, self.ratings, self.source = dict(models), dict(ratings), source
        self.level = self.models[chess.WHITE].level

    def level_for(self, color: chess.Color) -> int:
        return self.models[color].level

    @property
    def grid(self) -> tuple[int, ...]:
        """Every level a prediction can be asked for."""
        return self.source.levels if self.source is not None else tuple(sorted({m.level for m in self.models.values()}))

    def predict_at(self, board: chess.Board, level: int) -> list[tuple[chess.Move, float]]:
        if self.source is not None:
            return self.source.model(level).predict(board)
        model = next((m for m in self.models.values() if m.level == level), self.models[board.turn])
        return model.predict(board)

    def predict(self, board: chess.Board) -> list[tuple[chess.Move, float]]:
        return self.models[board.turn].predict(board)

    def close(self) -> None:
        pass  # the models belong to the MaiaSet that made them


class MaiaSet:
    """Every installed Maia band, each started on first use and shared by all
    games.  :meth:`for_players` picks the band nearest each player's rating."""

    family = "maia1"

    def __init__(self, lc0_path: str, weights_dir: Optional[os.PathLike] = None, default_rating: int = DEFAULT_LEVEL):
        self.lc0_path, self.weights_dir, self.default_rating = lc0_path, weights_dir, default_rating
        self.levels = installed_levels(weights_dir)
        self._models: dict[int, MaiaModel] = {}
        self._lock = threading.Lock()

    def band(self, rating: int) -> int:
        return min(self.levels, key=lambda level: abs(level - rating))

    def model(self, rating: int) -> MaiaModel:
        band = self.band(rating)
        with self._lock:
            if band not in self._models:
                self._models[band] = MaiaModel(self.lc0_path, str(weights_file(band, self.weights_dir)), band)
            return self._models[band]

    def for_players(self, ratings: Mapping[chess.Color, PlayerRating]) -> PlayerModels:
        return PlayerModels({color: self.model(r.model) for color, r in ratings.items()}, ratings, self)

    def close(self) -> None:
        with self._lock:
            for model in self._models.values():
                model.close()
            self._models.clear()


# ---------------------------------------------------------------------------
# Maia-3
# ---------------------------------------------------------------------------

def history_fens(board: chess.Board, n: int = MAIA3_HISTORY) -> list[str]:
    """``board``'s position and up to ``n - 1`` before it (from its move
    stack), oldest first."""
    b = board.copy()
    fens = [b.fen()]
    while b.move_stack and len(fens) < n:
        b.pop()
        fens.append(b.fen())
    return fens[::-1]


def nearest_on(grid: Sequence[int], rating: int) -> int:
    return min(grid, key=lambda level: abs(level - rating))


class Maia3Bridge:
    """The Maia-3 process (maia3_bridge.py, started with this Python).  Its
    file is run directly rather than as part of this package, so the AGPL
    program and the explainer stay separate programs."""

    def __init__(self, checkpoint: Optional[str], model: str = "5m", threads: int = 1,
                 python: Optional[str] = None, random_weights: bool = False):
        script = Path(__file__).with_name("maia3_bridge.py")
        cmd = [python or sys.executable, "-I", str(script), "--model", model, "--threads", str(threads)]
        cmd += ["--random-weights"] if random_weights else (["--checkpoint", checkpoint] if checkpoint else [])
        self._lock = threading.Lock()
        self._proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, text=True, bufsize=1)
        hello = self._read()
        if not hello.get("ready"):
            self.close()
            raise RuntimeError(f"Maia-3 did not start: {hello.get('error', 'no reply')}")
        self.model = hello.get("model", model)

    def query(self, fens: Sequence[str], selfs: Sequence[int], oppo: int) -> tuple[list[str], list[list[float]]]:
        """The legal moves (UCI) and, for each rating in ``selfs``, their probabilities."""
        with self._lock:
            assert self._proc.stdin is not None
            self._proc.stdin.write(json.dumps({"fens": list(fens), "self": list(selfs), "oppo": oppo}) + "\n")
            self._proc.stdin.flush()
            reply = self._read()
        if "error" in reply:
            raise RuntimeError(f"Maia-3: {reply['error']}")
        return reply["moves"], reply["p"]

    def _read(self) -> dict:
        assert self._proc.stdout is not None
        line = self._proc.stdout.readline()
        if not line:
            return {"error": "the Maia-3 process exited"}
        return json.loads(line)

    def close(self) -> None:
        if self._proc.poll() is None:
            try:
                assert self._proc.stdin is not None
                self._proc.stdin.close()
                self._proc.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                self._proc.kill()


class Maia3Set:
    """Maia-3 for every player: one process shared by all games.  A position
    is asked at the mover's level, or for the whole rating grid in one batch
    where the browser needs every level (the "Better was" choice), always
    with the opponent at their own rating, and cached.  Ratings are rounded
    to the grid, as Maia-1's are to its bands."""

    family = "maia3"

    def __init__(self, bridge: Maia3Bridge, default_rating: int = DEFAULT_LEVEL):
        self.bridge, self.default_rating = bridge, default_rating
        self.levels = MAIA3_GRID
        self._lock = threading.Lock()
        self._cache: OrderedDict[tuple, dict[int, list[tuple[chess.Move, float]]]] = OrderedDict()

    def band(self, rating: int) -> int:
        return nearest_on(self.levels, rating)

    def predict_levels(self, board: chess.Board, levels: Sequence[int], oppo: int
                       ) -> dict[int, list[tuple[chess.Move, float]]]:
        """Predictions for the side to move at each of ``levels`` (on the
        grid), against an opponent rated ``oppo``.  The levels not cached yet
        are asked for in one batch: each extra level costs about as much as
        the first, so a single level is asked alone when that is all that is
        needed."""
        if board.is_game_over(claim_draw=False):
            return {level: [] for level in levels}
        fens, oppo = tuple(history_fens(board)), self.band(oppo)
        out: dict[int, list[tuple[chess.Move, float]]] = {}
        with self._lock:
            for level in levels:
                hit = self._cache.get((fens, oppo, level))
                if hit is not None:
                    self._cache.move_to_end((fens, oppo, level))
                    out[level] = hit
        missing = [level for level in levels if level not in out]
        if missing:
            moves, rows = self.bridge.query(fens, missing, oppo)
            legal = [chess.Move.from_uci(m) for m in moves]
            with self._lock:
                for level, row in zip(missing, rows):
                    out[level] = sorted(zip(legal, row), key=lambda item: -item[1])
                    self._cache[(fens, oppo, level)] = out[level]
                while len(self._cache) > CACHE_SIZE * 8:
                    self._cache.popitem(last=False)
        return out

    def predict_grid(self, board: chess.Board, oppo: int) -> dict[int, list[tuple[chess.Move, float]]]:
        """Predictions for the side to move at every level of the grid."""
        return self.predict_levels(board, self.levels, oppo)

    def for_players(self, ratings: Mapping[chess.Color, PlayerRating]) -> "Maia3Players":
        return Maia3Players(self, ratings)

    def close(self) -> None:
        self.bridge.close()


class Maia3Players:
    """:class:`PlayerModels` for Maia-3: each side's moves at that player's
    rating, facing the other player's."""

    def __init__(self, source: Maia3Set, ratings: Mapping[chess.Color, PlayerRating]):
        self.source, self.ratings = source, dict(ratings)
        self.level = self.level_for(chess.WHITE)

    def level_for(self, color: chess.Color) -> int:
        return self.source.band(self.ratings[color].model)

    @property
    def grid(self) -> tuple[int, ...]:
        return self.source.levels

    def predict_grid(self, board: chess.Board) -> dict[int, list[tuple[chess.Move, float]]]:
        return self.source.predict_grid(board, self.level_for(not board.turn))

    def predict_at(self, board: chess.Board, level: int) -> list[tuple[chess.Move, float]]:
        level = nearest_on(self.grid, level)
        return self.source.predict_levels(board, (level,), self.level_for(not board.turn))[level]

    def predict(self, board: chess.Board) -> list[tuple[chess.Move, float]]:
        return self.predict_at(board, self.level_for(board.turn))

    def close(self) -> None:
        pass  # the process belongs to the Maia3Set


def maia3_checkpoint(path: Optional[os.PathLike] = None) -> Optional[Path]:
    """The Maia-3 weights: ``path``, else ``$CHESS_EXPLAINER_MAIA3``, else
    ~/.cache/chess-explainer/maia3/maia3-5m.pt, when the file is there."""
    candidate = Path(path or os.environ.get("CHESS_EXPLAINER_MAIA3") or DEFAULT_MAIA3_FILE).expanduser()
    return candidate if candidate.is_file() else None


def maia3_installed() -> bool:
    """Whether this Python can run the bridge (the maia3 package and PyTorch)."""
    return all(importlib.util.find_spec(name) is not None for name in ("maia3", "torch"))


def find_maia3(default_rating: int = DEFAULT_LEVEL, checkpoint: Optional[os.PathLike] = None,
               model: str = "5m") -> Optional[Maia3Set]:
    """A :class:`Maia3Set` when the maia3 package and its weights are installed."""
    weights = maia3_checkpoint(checkpoint)
    if weights is None or not maia3_installed():
        return None
    try:
        return Maia3Set(Maia3Bridge(str(weights), model=model), default_rating)
    except (OSError, RuntimeError, ValueError):
        return None


def find_human_models(default_rating: int = DEFAULT_LEVEL, lc0: Optional[str] = None,
                      weights_dir: Optional[os.PathLike] = None, family: str = "auto",
                      maia3: Optional[os.PathLike] = None):
    """The human model to use: Maia-3 (:class:`Maia3Set`) when it is
    installed, else Maia-1 (:class:`MaiaSet`) when lc0 and at least one
    band's weights are; ``family`` "maia3" or "maia1" asks for one of them
    only.  None when nothing is installed."""
    if family in ("auto", "maia3"):
        found = find_maia3(default_rating, maia3)
        if found is not None or family == "maia3":
            return found
    exe = find_lc0(lc0)
    if exe is None or not installed_levels(weights_dir):
        return None
    return MaiaSet(exe, weights_dir, default_rating)


def level_of(human: HumanModel, color: chess.Color) -> int:
    """The rating band ``human`` predicts ``color``'s moves at."""
    level_for = getattr(human, "level_for", None)
    return level_for(color) if level_for is not None else human.level


def levels_of(human: HumanModel) -> tuple[int, ...]:
    """The levels ``human`` can predict at (one for a single model)."""
    return tuple(getattr(human, "grid", None) or (human.level,))


def predict_at(human: HumanModel, board: chess.Board, level: int) -> list[tuple[chess.Move, float]]:
    """``human``'s prediction for ``board`` at ``level`` (a single model has one level)."""
    at = getattr(human, "predict_at", None)
    return at(board, level) if at is not None else human.predict(board)


def predict_grid(human: HumanModel, board: chess.Board) -> dict[int, list[tuple[chess.Move, float]]]:
    """``human``'s predictions for ``board`` at each of its levels (Maia-3: one batch)."""
    grid = getattr(human, "predict_grid", None)
    if grid is not None:
        return grid(board)
    return {level: predict_at(human, board, level) for level in levels_of(human)}


def find_human_model(level: int = DEFAULT_LEVEL, lc0: Optional[str] = None,
                     weights_dir: Optional[os.PathLike] = None) -> Optional[MaiaModel]:
    """A :class:`MaiaModel` for ``level`` if lc0 and the weights are installed, else None."""
    exe, weights = find_lc0(lc0), weights_file(level, weights_dir)
    if exe is None or weights is None:
        return None
    try:
        return MaiaModel(exe, str(weights), nearest_level(level))
    except (OSError, RuntimeError):
        return None


# ---------------------------------------------------------------------------
# Small helpers used by the explainer
# ---------------------------------------------------------------------------

def probability_of(predictions: Sequence[tuple[chess.Move, float]], move: chess.Move) -> float:
    for candidate, p in predictions:
        if candidate == move:
            return p
    return 0.0


def percent(p: float) -> str:
    """"98%", or "<1%" / ">99%" at the edges."""
    pct = round(p * 100)
    if pct < 1:
        return "<1%"
    if pct > 99:
        return ">99%"
    return f"{pct}%"
