#!/usr/bin/env bash
# Install everything the web viewer needs and start it on http://127.0.0.1:8765.
#
#   scripts/run-local.sh                 # install what's missing, then serve and open the browser
#   scripts/run-local.sh --no-maia3      # skip Maia-3 (PyTorch is a large download); Maia-1 is used if available
#   scripts/run-local.sh --no-human      # Stockfish only
#   scripts/run-local.sh --setup-only    # install, don't start the server
#   scripts/run-local.sh -- --port 9000 --depth 20   # anything after -- goes to `chess-explainer serve`
#
# Safe to run again: steps that are already done are skipped. Made for macOS with Homebrew; on
# Linux it uses what is installed and says what to add. Only Stockfish and Node are required;
# the human-move models (Maia-1 via lc0, Maia-3 via PyTorch) are optional and are skipped with a
# warning if they can't be installed.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="$ROOT/.venv"
CACHE="$HOME/.cache/chess-explainer"
# Keep these in step with the Dockerfile.
MAIA3_COMMIT=1e13597c42d4858b7cfd7cfdae01e297263364b2
MAIA3_REVISION=b6559de2398d7140b985f28fd2c19fb5e47ddabe
MAIA3_SHA256=ba14208b2992d85502f5fb501934abf6aaaeb355e9f3fdf90e326911f562524f

WANT_HUMAN=1
WANT_MAIA3=1
SETUP_ONLY=0
SERVE_ARGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --no-human) WANT_HUMAN=0; WANT_MAIA3=0 ;;
    --no-maia3) WANT_MAIA3=0 ;;
    --setup-only) SETUP_ONLY=1 ;;
    -h|--help) sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    --) shift; [ $# -gt 0 ] && SERVE_ARGS+=("$@"); break ;;
    *) SERVE_ARGS+=("$1") ;;
  esac
  shift
done

if [ -t 1 ]; then B=$'\e[1m'; G=$'\e[32m'; Y=$'\e[33m'; R=$'\e[31m'; N=$'\e[0m'; else B= G= Y= R= N=; fi
step() { printf '\n%s==> %s%s\n' "$B" "$*" "$N"; }
ok()   { printf '  %s✓%s %s\n' "$G" "$N" "$*"; }
warn() { printf '  %s!%s %s\n' "$Y" "$N" "$*"; }
die()  { printf '  %s✗ %s%s\n' "$R" "$*" "$N"; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }
sha256() { if have sha256sum; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1; }

OS="$(uname -s)"
HAVE_BREW=0
if have brew; then HAVE_BREW=1
elif [ -x /opt/homebrew/bin/brew ]; then eval "$(/opt/homebrew/bin/brew shellenv)"; HAVE_BREW=1
elif [ -x /usr/local/bin/brew ]; then eval "$(/usr/local/bin/brew shellenv)"; HAVE_BREW=1
fi

brew_get() {  # brew_get FORMULA COMMAND: install FORMULA with Homebrew unless COMMAND exists
  have "$2" && return 0
  [ "$HAVE_BREW" = 1 ] || return 1
  echo "  installing $1 with Homebrew ..."
  brew install "$1" >/dev/null && have "$2"
}

# --- Python --------------------------------------------------------------------------
step "Python"
# The explainer runs on 3.9+, but Maia-3 needs 3.10+ (macOS ships 3.9), so ask for 3.10 unless
# Maia-3 is off.
if [ "$WANT_MAIA3" = 1 ]; then MIN_MINOR=10; else MIN_MINOR=9; fi
py_ok() { "$1" -c "import sys; sys.exit(sys.version_info < (3, $MIN_MINOR))" 2>/dev/null; }
PY=""
for candidate in python3.12 python3.13 python3.11 python3.10 python3; do
  if have "$candidate" && py_ok "$candidate"; then PY="$candidate"; break; fi
done
if [ -z "$PY" ] && [ "$HAVE_BREW" = 1 ]; then
  echo "  no Python 3.$MIN_MINOR+ found; installing python@3.12 with Homebrew ..."
  brew install python@3.12 >/dev/null && have python3.12 && PY=python3.12
fi
if [ -z "$PY" ]; then
  [ "$MIN_MINOR" = 10 ] && die "Maia-3 needs Python 3.10 or newer (macOS: brew install python@3.12), or run with --no-maia3."
  die "Python 3.9 or newer is needed (macOS: brew install python@3.12)."
fi
if [ -x "$VENV/bin/python" ] && ! py_ok "$VENV/bin/python"; then
  echo "  .venv has $("$VENV/bin/python" --version 2>&1), too old; recreating it with $PY ..."
  rm -rf "$VENV"
fi
if [ ! -x "$VENV/bin/python" ]; then
  echo "  creating $VENV with $("$PY" --version 2>&1) ..."
  "$PY" -m venv "$VENV" || die "could not create the virtual environment"
fi
VPY="$VENV/bin/python"
"$VPY" -m pip install -q --upgrade pip >/dev/null 2>&1
"$VPY" -m pip install -q -e "$ROOT" || die "pip install -e . failed"
ok "chess-explainer installed in .venv ($("$VPY" --version))"

# --- Stockfish (required) ----------------------------------------------------------------
step "Stockfish"
STOCKFISH="${STOCKFISH_PATH:-}"
if [ -z "$STOCKFISH" ]; then
  brew_get stockfish stockfish >/dev/null
  for p in "$(command -v stockfish 2>/dev/null)" /usr/games/stockfish /usr/local/bin/stockfish /opt/homebrew/bin/stockfish; do
    [ -n "$p" ] && [ -x "$p" ] && { STOCKFISH="$p"; break; }
  done
fi
if [ -z "$STOCKFISH" ]; then
  [ "$OS" = Darwin ] && die "Stockfish not found. Install Homebrew (https://brew.sh), then run this again."
  die "Stockfish not found. Install it (sudo apt install stockfish) or set STOCKFISH_PATH, then run this again."
fi
ok "Stockfish: $STOCKFISH"

# --- the web app (needs Node) -------------------------------------------------------------
step "Web app"
WEBAPP="$ROOT/chess_explainer/webapp/index.html"
if [ ! -f "$WEBAPP" ] || [ -n "$(find "$ROOT/web" -path "$ROOT/web/node_modules" -prune -o -type f -newer "$WEBAPP" -print -quit)" ]; then
  brew_get node npm >/dev/null || die "Node.js 20.19+ is needed to build the app (macOS: brew install node; else nodejs.org)."
  echo "  building the app (npm ci && npm run build) ..."
  (cd "$ROOT/web" && npm ci --no-audit --no-fund --no-update-notifier --loglevel=error >/dev/null && npm run build >/dev/null) \
    || die "the web build failed; run 'cd web && npm ci && npm run build' to see why"
  ok "built into chess_explainer/webapp"
else
  ok "already built and up to date"
fi

# --- Maia-1: lc0 plus the rating-band networks (optional) ---------------------------------
MAIA1="off"
if [ "$WANT_HUMAN" = 1 ]; then
  step "Maia-1 (optional: lc0 + networks for 1100/1500/1900)"
  LC0="${CHESS_EXPLAINER_LC0:-}"
  MAIA_DIR="${CHESS_EXPLAINER_MAIA_DIR:-$CACHE/maia}"
  if [ -z "$LC0" ]; then
    brew_get lc0 lc0 >/dev/null
    LC0="$(command -v lc0 2>/dev/null || true)"
  fi
  if [ -z "$LC0" ]; then
    warn "lc0 not found, so Maia-1 is skipped (macOS: brew install lc0; Linux: build it from lczero.org)"
    MAIA1="no lc0"
  elif "$VPY" "$ROOT/tools/fetch_maia.py" --dir "$MAIA_DIR" >/dev/null 2>&1 || ls "$MAIA_DIR"/maia-*.pb.gz >/dev/null 2>&1; then
    export CHESS_EXPLAINER_LC0="$LC0" CHESS_EXPLAINER_MAIA_DIR="$MAIA_DIR"
    ok "lc0: $LC0"
    ok "networks in $MAIA_DIR: $(cd "$MAIA_DIR" && ls maia-*.pb.gz | tr '\n' ' ')"
    MAIA1="on"
  else
    warn "could not download the Maia networks; Maia-1 is skipped"
    MAIA1="no weights"
  fi
fi

# --- Maia-3: PyTorch, the maia3 package and its weights (optional) ------------------------
MAIA3="off"
if [ "$WANT_MAIA3" = 1 ]; then
  step "Maia-3 (optional: PyTorch + one network for 600-2600; skip with --no-maia3)"
  if ! "$VPY" -c 'import torch, numpy' 2>/dev/null; then
    echo "  installing PyTorch (CPU) and numpy, a large download the first time ..."
    if [ "$OS" = Darwin ]; then
      "$VPY" -m pip install -q torch numpy
    else
      "$VPY" -m pip install -q torch --index-url https://download.pytorch.org/whl/cpu && "$VPY" -m pip install -q numpy
    fi
  fi
  if ! "$VPY" -c 'import maia3' 2>/dev/null; then
    "$VPY" -m pip install -q --no-deps "git+https://github.com/CSSLab/maia3@$MAIA3_COMMIT" 2>/dev/null \
      || "$VPY" -m pip install -q --no-deps "https://github.com/CSSLab/maia3/archive/$MAIA3_COMMIT.tar.gz"
  fi
  WEIGHTS="${CHESS_EXPLAINER_MAIA3:-$CACHE/maia3/maia3-5m.pt}"
  if [ ! -f "$WEIGHTS" ]; then
    echo "  downloading the Maia-3 weights (~20 MB) ..."
    mkdir -p "$(dirname "$WEIGHTS")"
    curl -fsSL -o "$WEIGHTS.part" "https://huggingface.co/UofTCSSLab/Maia3-5M/resolve/$MAIA3_REVISION/maia3-5m.pt" \
      && [ "$(sha256 "$WEIGHTS.part")" = "$MAIA3_SHA256" ] \
      && mv "$WEIGHTS.part" "$WEIGHTS" || rm -f "$WEIGHTS.part"
  fi
  if ! "$VPY" -c 'import torch, numpy, maia3' 2>/dev/null; then
    warn "PyTorch or the maia3 package didn't install, so Maia-3 is skipped"
    MAIA3="not installed"
  elif [ ! -f "$WEIGHTS" ]; then
    warn "could not download the Maia-3 weights, so Maia-3 is skipped"
    MAIA3="no weights"
  else
    ok "PyTorch $("$VPY" -c 'import torch; print(torch.__version__)'), maia3, weights: $WEIGHTS"
    MAIA3="on"
  fi
fi

# --- summary and start ----------------------------------------------------------------------
step "Engines"
ok "Stockfish  on"
if [ "$MAIA3" = on ]; then
  ok "Maia-3     on (the human model used)"
  [ "$MAIA1" = on ] && echo "    Maia-1     installed, not used while Maia-3 is"
elif [ "$MAIA1" = on ]; then
  [ "$MAIA3" = off ] || warn "Maia-3     $MAIA3"
  ok "Maia-1     on (the human model used)"
elif [ "$WANT_HUMAN" = 1 ]; then
  warn "no human model (Maia-3: $MAIA3, Maia-1: $MAIA1): explanations won't say what people at your level play"
else
  echo "    human model off (--no-human)"
fi

[ "$SETUP_ONLY" = 1 ] && { printf '\nSetup done. Start it with: scripts/run-local.sh\n'; exit 0; }

HUMAN_ARGS=()
[ "$WANT_HUMAN" = 0 ] && HUMAN_ARGS=(--no-human)
[ "$WANT_HUMAN" = 1 ] && [ "$MAIA3" != on ] && HUMAN_ARGS=(--human-model maia1)
export STOCKFISH_PATH="$STOCKFISH"
step "Starting the web viewer (Ctrl-C stops it)"
# ${a[@]+"${a[@]}"}: macOS's bash 3.2 calls an empty array unbound under set -u
exec "$VENV/bin/chess-explainer" serve --open ${HUMAN_ARGS[@]+"${HUMAN_ARGS[@]}"} ${SERVE_ARGS[@]+"${SERVE_ARGS[@]}"}
