# chess-explainer

Give it a PGN and it explains **every move** of the game. Each move gets a one-line summary and a longer,
instructive paragraph that says *why* the move is good or bad:

- what it threatens, or how it answers the opponent's threat;
- what it wins, and whether it keeps the material;
- what the refutation of a mistake is, and which move was better and what that move would have done;
- why a sacrifice works, and which mating net finishes the game.

Stockfish does the calculating. The explanations come from verified facts: engine lines played out on the
board, tactical and positional pattern detection, and a few targeted extra searches.

```
13.Rxd7!!      Brilliant  +5.80
    White sacrifices the exchange on d7 — and it works.
    13.Rxd7 sacrifices the exchange on d7. If Black takes it, 13...Nxd7 14.Bxe7 Bxe7 15.Bxd7+ Rxd7
    16.Qb8+ leaves White with a decisive attack (+5.92). Black's king is still stuck in the center,
    where open lines expose it. Now White is winning (+5.80).

15...Nxd7?     Mistake  +7.00 -> #2
    Allows mate in 2: 16.Qb8+ Nxb8 17.Rd8#.
    15...Nxd7 recaptures with the knight, but it is a mistake. It allows a forced mate in 2: 16.Qb8+
    Nxb8 17.Rd8#. Better was 15...Qxd7, which recaptures with the queen instead (+7.00). The
    evaluation swings from +7.00 to #2: White has a forced mate in 2.

16.Qb8+!!      Brilliant  #1
    White sacrifices the queen to force mate: 16...Nxb8 17.Rd8#.
    16.Qb8+ starts a forced mate in 2: 16.Qb8+ Nxb8 17.Rd8#. The point is deflection: taking on b8
    pulls the knight off d7, opening the line for the rook to reach d8. Now White has a forced mate
    in 1 (#1).

17.Rd8#        Best  1-0
    Checkmate.
    17.Rd8# is checkmate: the rook on d8 gives check and the king has no way out. The rook can't be
    captured because the bishop on g5 protects it. Meanwhile, the rook on d8 covers d7, the bishop
    on g5 covers e7, and Black's own pieces block f7 and f8.
```

*(Morphy's Opera Game, from `tests/games/opera.pgn`.)* Before the moves, the report shows each player's
accuracy, ACPL and classification counts, and a summary of the game's key moments.

`chess-explainer serve` shows the same analysis in a [web viewer](#web-viewer): a board you can step
through, with each move's explanation beside it.

## Installation

**The quick way.** One script installs everything and opens the [web viewer](#web-viewer):

```
git clone https://github.com/23chrischen/chess-explainer-source && cd chess-explainer-source
scripts/run-local.sh
```

On a Mac it uses Homebrew for Stockfish, Node and lc0; on Linux it uses what is installed and says what to
add. It puts the Python packages in `.venv`, builds the app when `web/` has changed, downloads the Maia-1 and
Maia-3 weights, installs PyTorch for Maia-3 (a large download the first time; `--no-maia3` skips it; Maia-3 needs Python
3.10+, so on a Mac whose `python3` is older it installs Homebrew's python@3.12), prints which
engines it found, and starts `chess-explainer serve --open`. Only Stockfish and Node are required: the human
models are skipped with a warning when they can't be installed. Run it again to start the server next time;
finished steps are skipped. `--no-human` runs with Stockfish only, `--setup-only` installs without starting,
and anything after `--` goes to `serve` (`scripts/run-local.sh -- --port 9000 --depth 20`). To use the
command-line tool afterwards, run `source .venv/bin/activate` first.

**By hand.** You need Python 3.9 or newer and a [Stockfish](https://stockfishchess.org/) binary. Stockfish isn't bundled.

```
apt install stockfish        # or: brew install stockfish, or download it from stockfishchess.org
pip install -e .             # add [dev] to get pytest
```

Stockfish is searched for in this order: `--engine PATH`, `$STOCKFISH_PATH`, `stockfish` on `$PATH`, then
`/usr/games`, `/usr/local/bin`, `/opt/homebrew/bin` and `/usr/bin`. Any UCI engine should work, but the
thresholds are tuned for Stockfish.

### Optional: the human model

Stockfish says what is best; explaining a game to a club player also needs what *they* would play. With
[lc0](https://lczero.org/) and the [Maia](https://maiachess.com/) networks (trained on human games, one per
rating band 1100-1900) installed, the explanations also say things like "Around 1500, 62% of players would
play 12...Qxg4", show the line people would play when it is nearly as good as the engine's (labelling the
engine's move the "toughest defence"), and test the moves people reach for before saying "why not the
obvious reply?".

```
python tools/fetch_maia.py            # downloads maia-1100/1500/1900 to ~/.cache/chess-explainer/maia
# install lc0 (any build, CPU is fine) or point $CHESS_EXPLAINER_LC0 at it
chess-explainer game.pgn --as black --rating 1450 --pool chesscom_rapid
```

Each side's moves are judged at that player's own level, using the installed band nearest their rating. The
ratings come from the PGN when it says where the game was played (chess.com or Lichess, from the `Site` and
`TimeControl` headers, with `WhiteElo`/`BlackElo`); `--rating` (with `--as`) or the web page's "Your rating"
field overrides yours. Ratings from chess.com, FIDE, USCF or ECF are converted to Lichess blitz, the scale
the networks were trained on, using public comparison tables (good to about 100-150 points; see
`chess_explainer/ratings.py`). `--human-level` is the rating assumed when nothing says.

"Better was ..." is matched to the level too (`chess_explainer/findable.py`). A plan is as hard to find as its
hardest move: the first move, or a later move the plan depends on (after the best defence, one that is much
better than the second choice). When few players at that level would find the engine's move, the explanation
suggests a findable move that is nearly as good and says what the engine prefers, or names the step that makes
the engine's plan hard and offers a simpler move that keeps most of the advantage. The report carries every
candidate with its chance of being found at each level, so the web page's "Advice for players around ..."
setting (your rating, and "Moves I'd find", "Balanced" or "Engine's best") changes the advice without a new
analysis. "Moves I'd find" is the default, on the server and in the page. Grades and win chances stay the
engine's.

#### Maia-3

[Maia-3](https://github.com/CSSLab/maia3) is one network for every rating from 600 to 2600 (instead of a
network per band), it also takes the opponent's rating, and it looks at the last eight positions rather than
just the current one. When it is installed it is used instead of Maia-1: each side is predicted at its own
rating (rounded to the nearest 100) facing the other's, and the "Better was ..." candidates carry their chance
of being found at every 100 points, so the web page's rating setting moves in steps of 100. It needs Python 3.10
or newer (macOS's own `python3` is 3.9; `brew install python@3.12`).

```
pip install torch --index-url https://download.pytorch.org/whl/cpu   # or any PyTorch build
pip install --no-deps https://github.com/CSSLab/maia3/archive/1e13597c42d4858b7cfd7cfdae01e297263364b2.tar.gz numpy
mkdir -p ~/.cache/chess-explainer/maia3
curl -L -o ~/.cache/chess-explainer/maia3/maia3-5m.pt \
  https://huggingface.co/UofTCSSLab/Maia3-5M/resolve/main/maia3-5m.pt
python tools/bakeoff.py my-games.pgn --as MyName   # which model predicts your moves better
```

Maia-3 is AGPL-3.0. The explainer never imports it: `chess_explainer/maia3_bridge.py` (AGPL-3.0 too) runs it as
its own process, and the explainer talks to that over a pipe. A server that uses it serves that file at
`/source/maia3_bridge.py`, and the page footer links it and Maia-3's source. The 5M network costs about 25 ms
per position at one rating and 200 ms for all 21 ratings (one CPU), which adds roughly 10 s to a 150-move game.

Everything is optional: without lc0 or the weights nothing changes. Options: `--rating`, `--pool`, `--human-level RATING`,
`--no-human`, `--lc0 PATH`, `--maia-dir DIR` (or `$CHESS_EXPLAINER_LC0`, `$CHESS_EXPLAINER_MAIA_DIR`),
`--human-model auto|maia3|maia1`, `--maia3 FILE` (or `$CHESS_EXPLAINER_MAIA3`).
Maia weights are not part of this repository. lc0 is GPL-3.0, so run it as a separate process (as here).

## Usage

```
chess-explainer game.pgn                        # colored text in the terminal
chess-explainer game.pgn --short                # one line per move
chess-explainer game.pgn -f markdown -o game.md
chess-explainer game.pgn -f json -o game.json   # structured data, e.g. for a UI
chess-explainer game.pgn -f pgn -o annotated.pgn
chess-explainer games.pgn --game 3 --as black   # third game, addressing Black as "you"
chess-explainer game.pgn --depth 22 --workers 4 # deeper, on 4 engine processes
cat game.pgn | chess-explainer -
chess-explainer serve --open                    # the web viewer (see below)
```

| Option | Meaning |
| --- | --- |
| `-f, --format` | `text` (default), `markdown`, `json` or `pgn` |
| `-o, --output` | Write to a file instead of stdout |
| `--game N` | Which game in a multi-game PGN to analyse (1-based) |
| `--as SIDE` | Address one player as "you": `white`, `black`, or a player's name from the headers |
| `--short` | Print only the one-line explanations |
| `--engine PATH` | UCI engine to use (default: auto-detect Stockfish) |
| `--depth N` | Search depth per position (default 18) |
| `--max-time S` | Stop any single search after `S` seconds even if the depth isn't reached (default 10; `0` = no limit) |
| `--movetime S` | Seconds per position instead of a fixed depth |
| `--multipv N` | Lines per position (default 3; at least 2, needed to spot "only moves") |
| `--workers N` | Engine processes analysing positions side by side (default: one per performance core, at most 8) |
| `--threads N` | Threads per engine process (default 1) |
| `--hash MB` | Engine hash table in MB, shared between the processes (default 256) |
| `--cache FILE`, `--no-cache` | Analysis cache (default `~/.cache/chess-explainer/analysis.json`) |
| `--color`, `--width`, `-q` | Terminal colors (`auto`/`always`/`never`), wrap width, no progress output |
| `--no-stream` | Print the text report only once the whole game is done |

The game is analysed move by move. In text mode without `-o`, each move's explanation is printed as soon as
it is ready, and the summary (accuracy, key moments) comes at the end. A status line shows the move being
analysed and the elapsed time. With `-o` or the other formats, the report is written when the game is done.

**Speed.** The engine runs as several processes: one single-threaded Stockfish per performance core (at
most 8; `--workers` changes the number), each searching a different position of the game. At a fixed depth
that is far faster than one engine with many threads, because extra threads add little speed to a search of
a given depth. On a 4-core machine, a 54-move game took 14 seconds with four single-threaded processes and
63 seconds with one four-threaded engine (before the change, one 4-thread engine took 3:36 for it on a Mac).
`--threads` sets the threads per process (default 1), and `--hash` the hash table, which is shared out
between the processes.

Stockfish 17, which Homebrew installs, can need many times more work than Stockfish 16 to finish depth 18
in sharp middlegames. That is why every search is also capped at `--max-time` seconds; in a capped position
the engine reports what it found at the depth it reached. For quicker runs use `--depth 16` or
`--max-time 5`.

Every engine result is cached, keyed on the engine, the search settings and the position. The cache is saved
every few seconds and when you press Ctrl-C, so an interrupted run continues where it stopped, and
re-running a game, or a game that shares positions with one already analysed, is much faster.

### Output formats

- **text**: for each move its label, the evaluation (before → after for errors), the short and long
  explanation, and the expected continuation (`Line:`) or the better line (`Best:`), plus the summary table.
  The summary comes at the end when streaming and at the top otherwise.
- **markdown**: the same content as Markdown.
- **json**: `GameReport.to_dict()`, which holds the headers, opening, per-player accuracy, ACPL and counts,
  key moments and the summary. Each move has its SAN and UCI, FENs before and after, classification, label
  and NAG symbol, evaluations (centipawns or mate, White's point of view), White's win percentage,
  expected-score loss, move accuracy, best move and line (SAN and UCI), short and long text, and tags such
  as `fork`, `allows-mate`, `sacrifice` or `creates-hole`.
- **pgn**: the original game with NAGs (`!!`, `!`, `?!`, `?`, `??`), `[%eval]` comments, the
  explanations as comments, and the best line as a variation after each error.

### Python API

```python
import chess
from chess_explainer import explain_pgn, EngineSettings, AnalysisCache

report = explain_pgn(
    open("game.pgn").read(),
    settings=EngineSettings(depth=18, workers=4),   # 4 engine processes
    cache=AnalysisCache("analysis.json"),
    perspective=chess.WHITE,        # optional: address White as "you"
)
print(report.white.accuracy, report.black.accuracy)
for move in report.moves:
    print(move.ref, move.label, move.short)
```

`explain_game(game, ...)` takes a `chess.pgn.Game` instead and can reuse an existing `Engine` across games.
Both accept `on_move=callback` to receive each `MoveReport` as soon as that move is explained, and
`progress=callback(stage, done, total)`. The renderers are in `chess_explainer.render` (`render_text`,
`render_markdown`, `render_json` and `render_pgn`, plus `render_text_title`, `render_move_text` and
`render_text_summary` for streaming).

## Web viewer

Read an analysed game in the browser: a board you can step through, a graph of the game, and each move's
short and long explanation beside it. **Every move mentioned in the text (like `21.Qxh7#`) is a link:**
select it and the board plays that line, one move at a time, from the position it belongs to. Esc (or "Back
to game") returns you to the game.

### Try it locally

`scripts/run-local.sh` does all of this in one step (see [Installation](#installation)). By hand, you need what [Installation](#installation) lists (Python 3.9+ and Stockfish), plus
[Node.js](https://nodejs.org/) 20.19 or newer (22.12+ also works) to build the app once:

```
git clone https://github.com/23chrischen/chess-explainer-source && cd chess-explainer-source
brew install stockfish node        # or apt install stockfish, plus Node from nodejs.org
pip install -e .
(cd web && npm install && npm run build)
chess-explainer serve --open       # http://127.0.0.1:8765
```

Then, in the browser:

1. Import a game: paste a Lichess or Chess.com game link, or type a username and pick from that player's
   recent games. Your browser fetches the game from the site directly, so the server only ever sees the
   PGN. (A Chess.com link may also need the username of one of its players, because Chess.com's public API
   files games by player and month.) Or paste a PGN (on Lichess: Share, then PGN) or use "Upload .pgn".
   Choose "I was White" or "I was Black" if you want the explanations to say "you" (a username import picks
   it for you), then press **Analyse game**.
2. The review opens at once and fills in as Stockfish reaches each move (about half a minute for a
   40-move game on a laptop). Moves not analysed yet are marked with a hollow dot, and "Follow live" keeps
   the board on the newest move until you navigate yourself.
3. Step with the arrow keys, jump between mistakes with **N** and between key moments with **[** and
   **]**, flip the board with **F**, hide the engine arrows with **A**, and press **?** for every
   shortcut. The overview (the Overview button, or the Home key) has the accuracy, a table of how many
   moves of each kind each player made and the key moments of the game.
4. The game is kept under "Recent games" on the start page, in this browser only. "Export JSON" saves the
   report; open it again later with "Open a report (.json)".

You can look around without an engine too: the start page has four analysed classic games, and `npm run
dev` (below) or any static file server works for the built app without `serve`. Only analysing a new game
needs `chess-explainer serve`.

### Running `serve`

```
chess-explainer serve           # http://127.0.0.1:8765
chess-explainer serve --open    # and open it in the browser
```

`serve` runs a small local web server with the web viewer. Paste or open a PGN, and the moves appear on a
board you can step through as soon as each one is analysed, with its explanation beside it. `serve` takes
the same engine options as the main command (`--engine`, `--depth`, `--movetime`, `--max-time`,
`--multipv`, `--workers`, `--threads`, `--hash`, `--cache`, `--no-cache`), plus `--host`, `--port`,
`--web-dir DIR` (or `$CHESS_EXPLAINER_WEB_DIR`) to serve the app from elsewhere, and `--verbose` to log
every request. Ctrl-C stops it; an analysis in progress is stopped and what it found is kept in the cache.
To analyse a PGN file named `serve` with the main command, pass it as `./serve`.

**Building the app.** The viewer's source is in `web/` (React and Vite). Building it needs
[Node.js](https://nodejs.org/):

```
cd web && npm install && npm run build
```

The build goes into `chess_explainer/webapp/` (ignored by git), where `serve` finds it; wheels built
afterwards include it. Until the app is built, `serve` shows a page with these instructions, and the API
works either way.

**Development.** Run `chess-explainer serve` in one terminal and `cd web && npm run dev` in another, then
open the address Vite prints. Vite reloads the app as you edit it and forwards `/api` to the server on
`127.0.0.1:8765`. Without a server running, `?simulate=century` (or `opera`, `immortal`, `evergreen`)
replays a bundled game as if it were being analysed live; add `&ms=200` to change the pace, and
`&queued=1`, `&failAt=20` or `&dropAt=20` to see the waiting, error and lost-connection states, for example
`http://localhost:5173/?simulate=century&failAt=20`. The app is TypeScript with React, Tailwind CSS and
Lichess's [chessground](https://github.com/lichess-org/chessground) board and
[chessops](https://github.com/niklasf/chessops) chess library; its look follows `design.md`.

**API.**

- `GET /api/status` answers `{"ok": true, "engine": "Stockfish 17.1", "settings": "depth 18 (max 10s per
  position)", "workers": 4, "version": "0.1.0"}`, or `{"ok": false, "error": "..."}` when the engine can't
  be started.
- `POST /api/analyse` takes a JSON body (`Content-Type: application/json`, at most 2 MB):
  `{"pgn": "...", "game": 1, "perspective": "white" | "black" | null}`. `game` picks a game in a
  multi-game PGN (1-based) and `perspective` addresses that player as "you". Invalid input gets a 4xx
  answer with `{"error": "..."}`. Otherwise the answer is a stream of JSON objects, one per line
  (`application/x-ndjson`):
  - `{"type": "start", "headers": {...}, "total": N, "engine": "...", "settings": "...", "moves": [...]}`,
    where each move has the fields known before the analysis: `ply`, `move_number`, `color`, `san`, `uci`,
    `ref`, `fen_before` and `fen_after`;
  - `{"type": "queued"}` if another analysis is running (one runs at a time; this one waits its turn);
  - `{"type": "move", "move": {...}}` for each move, in order, with the fields of the JSON report;
  - `{"type": "report", "report": {...}}` at the end: the whole report, as `-f json` writes it;
  - or, instead of the rest, `{"type": "error", "message": "..."}`.

  Closing the connection stops the analysis.

  With `"explore": true` the request explains one move a reader tried on the board: the PGN must have a FEN
  header and exactly one move. It runs on a small engine (2 processes, no cache file) beside any game analysis
  rather than queueing behind it, one such request at a time, and on a `--public` server it has its own limit of
  300 an hour per visitor.

**Putting it online.** `serve` can host the viewer for other people: `--public` applies limits (games of up to
120 moves, 15 analyses an hour per visitor; `--max-plies` and `--rate-limit` change them), `--trust-proxy` tells
visitors apart behind a proxy such as Cloud Run, and the `CHESS_EXPLAINER_PASSWORD` environment variable asks for
a shared password (HTTP Basic, any user name). In this mode `/api/status` also reports `"hosted": true` and
`"max_plies"`, and the page says that games are sent to the server. The repository has a `Dockerfile`, and
[docs/deploy-cloud-run.md](docs/deploy-cloud-run.md) is a step-by-step guide to running it on Google Cloud Run with
your own domain.

**Without the server.** The built app is plain static files with relative paths, so it can be hosted
anywhere, in a subfolder too. Without the server it shows the bundled sample games and opens reports saved
with `chess-explainer game.pgn -f json -o game.json`; only analysing a new game needs `chess-explainer
serve`.

**Analysing in the browser.** A build can instead analyse games in the page itself: the explainer's own Python
runs in [Pyodide](https://pyodide.org/) and Stockfish 19 Lite runs as WebAssembly on the reader's device, one engine
per core (up to 4), at depth 16. The build variable `VITE_ANALYSIS` picks the mode: `server` (the default for `npm
run build`) or `browser` (what the Dockerfile builds, so the hosted site analyses on your own device and the server
only serves files and checks the password).

```
cd web && npm run build:browser     # VITE_ANALYSIS=browser, into chess_explainer/webapp like npm run build
chess-explainer serve               # serves it; no engine needed
npm run dev:browser                 # or develop without a server; Python edits show up on reload
```

The build downloads Stockfish and python-chess (pinned, checked by SHA-256) and adds them, Pyodide and the
explainer's source under `browser/`. Python waits for Stockfish on a `SharedArrayBuffer`, so the page must be served
with the headers `Cross-Origin-Opener-Policy: same-origin` and `Cross-Origin-Embedder-Policy: require-corp`:
`chess-explainer serve` sends them when the app it serves is a browser build, and `dev:browser` and
`preview:browser` send them too. The build also writes a `_headers` file with them, which Cloudflare and Netlify
read. On another host, without them, the page says analysis is unavailable. The human
model (Maia) is not available in this mode yet, so explanations are not tuned to a rating. A 90-move game takes
about a minute on a 4-core laptop. To build the Docker image with server analysis instead, pass
`--build-arg ANALYSIS=server`.

**Free static hosting on Cloudflare.** `web/wrangler.jsonc` deploys the browser build as a Cloudflare Worker
with static assets only (free plan). In the dashboard, under Workers & Pages, create an application from this
repository with:

| Setting | Value |
| --- | --- |
| Path (Advanced settings) | `/web` |
| Build command | `npm ci && npm run build:browser` |
| Deploy command | `npx wrangler deploy` |
| Preview command | `npx wrangler versions upload` |
| Protect with Cloudflare Access | on, to keep the site private (the server's password does not exist here) |

No variables are needed. The live site is https://chessexplainer.app (a custom domain on the Worker).

**Deploying from GitHub.** `.github/workflows/deploy.yml` deploys `main` to that Worker after the tests pass, so
a red build never goes live. It needs two repository secrets: `CLOUDFLARE_API_TOKEN` (create one in Cloudflare,
My Profile, API Tokens, with the "Edit Cloudflare Workers" template) and `CLOUDFLARE_ACCOUNT_ID` (on the Workers &
Pages overview). Then turn off the Worker's own Git builds (Settings, Build, disconnect the repository), or every
push deploys twice. Every file is under the 25 MiB limit (the largest,
Pyodide's WebAssembly, is about 9.6 MB). Check locally with `cd web && npm run build:browser && npx wrangler dev`.

**Security.** The server listens on 127.0.0.1, so other computers can't reach it. It only answers requests
addressed to `localhost`, `127.0.0.1` or `[::1]`, so a web page can't reach it by pointing its own domain
at your computer (DNS rebinding). It sends no CORS headers and only accepts JSON posts, so other sites can't
start analyses. `--host 0.0.0.0` makes it reachable from your network, with no password.

## How it works

### 1. Engine analysis (`engine.py`, `analysis.py`)

Every position in the game is analysed with MultiPV (3 lines by default). After every move there is also a
short **null-move search**: let the side that just moved move again, and see what it would do. That shows
what the move *threatens*. The threat found after the opponent's move is what the current mover had to deal
with. Together these give each move:

- the best move and its line;
- the evaluation of the move played;
- the opponent's best reply;
- the move's own threat;
- the threat it faced.

### 2. Classification (`classify.py`)

Moves are judged by **expected-score loss**. That is how much of the mover's winning chances (0–1, from the
Lichess win-probability curve `1 / (1 + e^(-0.00368208·cp))`) the move gives up compared with the best move.

| Label | Expected-score loss |
| --- | --- |
| Best | the engine's top move, or a loss of at most 0.002 |
| Excellent | under 0.02 |
| Good | under 0.05 |
| Inaccuracy | under 0.10 |
| Mistake | under 0.20 |
| Blunder | 0.20 or more |

Special labels:

- **Book**: still in the Lichess openings database (without leaving it earlier in the game) and losing less
  than 0.05.
- **Forced**: the only legal move.
- **Brilliant**: a sound sacrifice of at least a minor piece or the exchange. The sacrifice must:
  - be within 0.02 of the best move;
  - leave the mover at an expected score of at least 0.45;
  - not come in a position that was already trivially won.

  Leaving an attacked piece en prise on purpose counts (17...Be6!! in the Game of the Century). These don't:
  - a forced king move;
  - a trapped piece;
  - a counterattack that merely trades;
  - the same offer repeated on the next move.
- **Great**: the only good move. Every alternative is at least 0.15 worse, and it isn't just an obvious
  recapture or grabbing a free piece.
- **Miss**: a mistake (loss of 0.10 or more) right after an opponent's error that fails to punish it,
  without making things worse than they were before that error.

Like Lichess, allowing a forced mate (or letting one slip) is never judged too leniently, even when the
position was already decided. A slower mate when a faster one existed is at best "Excellent". Accuracy
(per move and per game) and ACPL use the Lichess formulas, applied to the before/after evaluations of each
move.

### 3. Verified facts (`lines.py`, `tactics.py`, `positional.py`, `board_tools.py`)

Claims are checked before they are made:

- **Line outcomes.** Engine lines are played out move by move. After every ply the *settled* material
  balance is recorded, meaning the balance once any pending recapture on the last square is resolved with
  static exchange evaluation. Material counts as won only if it is won quickly (within five plies) *and*
  kept (still there ten plies deep). Promotions are counted properly: a promoted queen that is captured at
  once means a lost pawn. This rules out nonsense like "1...e5 wins a pawn" based on a capture fifteen moves
  into an engine line.
- **Static exchange evaluation** over legal moves, so pins and checks are respected. It answers whether a
  piece is hanging and whether a capture wins material.
- **Tactics:**
  - forks (pieces and the king only);
  - pins and skewers;
  - discovered attacks and checks, and double check;
  - trapped pieces and removed defenders;
  - interference (a piece that blocks a defender's line);
  - attacks on pinned pieces;
  - unpinning.
- **Mate patterns:** smothered, back-rank, Arabian, Boden's, supported queen and double-check mates. The
  mating net is described square by square.
- **Positional features:**
  - development, castling and king safety;
  - center control, space and pawn breaks;
  - passed, isolated and doubled pawns, and holes;
  - open and semi-open files, the seventh rank and batteries;
  - outposts and blockades;
  - mobility and prophylaxis;
  - opening principles (early queen moves, moving a piece twice, flank pawn moves).

### 4. Explanations (`explain.py`)

Each verified fact becomes a ranked *reason*. The highest-ranked reason becomes the short text.

The long text combines several pieces:

- the main reasons;
- for errors:
  - the concrete refutation (e.g. "after 18...Qxa1+ 19.Ke2 Bxg1, White gives up two rooks for a knight");
  - the better move and what it would have done;
  - how the evaluation swings;
- for good moves, how they meet the opponent's threat;
- for sacrifices, what happens if they're accepted or declined;
- for mates, the mating net.

A few targeted extra engine searches make the explanations concrete:

- what the better move would have threatened;
- what happens if a sacrifice is accepted;
- why carrying out an ignored threat backfires (e.g. "39.Nd1 now walks into a mating attack: 39...Qg1+
  40.Kh3 Bf1+ 41.Qg2 Qxg2#");
- what promoting to a queen would have run into, which explains an underpromotion.

`language.py` handles the phrasing: piece and move references, list grammar, "White/Black" or
"you/your opponent" with verb agreement, and evaluation wording.

### 5. Report (`report.py`, `render.py`, `cli.py`)

The report puts together per-player accuracy and ACPL, classification counts, the four biggest errors as
key moments, the opening (named from the Lichess database), how the game ended, and a short game summary.
The summary opens with a headline for the kind of game it was (`story.py`: a miniature, a comeback, a
see-saw, a win that slipped, a loss on time, ...). It also names turning points and recurring patterns
(`episodes.py`), notes time trouble when the PGN has clock times, and, with `--as`, gives the reader one
move to learn from. See [docs/summaries.md](docs/summaries.md).

## Tests

```
pip install -e .[dev]
pytest                      # unit tests, plus engine tests if Stockfish is installed
pytest -m "not engine"      # unit tests only (instant)
```

The engine-backed tests in `tests/test_integration.py` run the full pipeline on the games in `tests/games/`
and check the key facts:

- the Opera Game's brilliancies and mate;
- Legal's mate and Scholar's mate;
- a stalemate blunder;
- the Saavedra underpromotion;
- Fischer's 17...Be6!!;
- the output formats.

They take about a minute. `CHESS_EXPLAINER_TEST_DEPTH` changes the depth, and the assertions were checked
at the default of 18. `CHESS_EXPLAINER_TEST_CACHE=path.json` caches the analysis between runs.

`tests/test_server.py` tests the web server: input checks, the Host-header guard, path traversal, static
files, and queueing, cancelling and streaming an analysis (most of it without an engine, the rest with
Stockfish at depth 10).

The web app has its own checks, run from `web/`:

```
npm run typecheck           # TypeScript
npm run lint                # oxlint
npm test                    # unit tests (vitest): move links, navigation, game state, formatting, routing, ...
```

## Limitations and ideas

- The explanations are rule-based. Tactics, material and threats come through well. Long-term strategic
  ideas (a minority attack, a bad bishop, a plan spread over many moves) are only partly covered, and some
  quiet moves get a generic explanation.
- Everything rests on Stockfish's judgement at the chosen depth. Without tablebases, some endgames are
  misjudged (for example, it doesn't see that the Saavedra's 6.c8=R is the only win).
- The web viewer runs one analysis at a time; a second one waits until the first is done.
- Possible extensions:
  - narrate the verified facts with a language model, for a more conversational style without inventing
    chess;
  - add a puzzle mode built from the key moments;
  - support Lichess and Chess.com game import.

## License

Chess Explainer is free software: you can redistribute it and/or modify it under the terms of the
[GNU General Public License](LICENSE), version 3 or (at your option) any later version. It comes with no
warranty. The public site ships Stockfish and python-chess (both GPL-3.0) to the browser, and its footer
links to this source.

## Credits

- Opening names come from the [Lichess chess-openings](https://github.com/lichess-org/chess-openings) data
  set (CC0). See `chess_explainer/data/LICENSE-openings.md`. `tools/build_openings.py` rebuilds
  `openings.tsv` from the copy in `tools/openings-src/`.
- Built on [python-chess](https://github.com/niklasf/python-chess) (GPL-3.0) and
  [Stockfish](https://stockfishchess.org/) (GPL-3.0; not bundled, except that a browser-mode build of the web
  app includes [Stockfish.js](https://github.com/nmrugg/stockfish.js) 19 Lite and python-chess). Browser mode
  runs Python with [Pyodide](https://pyodide.org/) (MPL-2.0).
- The web viewer uses Lichess's [chessground](https://github.com/lichess-org/chessground) board with its
  cburnett piece set and [chessops](https://github.com/niklasf/chessops) (both GPL-3.0-or-later), and the
  [Inter](https://rsms.me/inter/) typeface (OFL).
