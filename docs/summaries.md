# Game summaries: what kind of game was it?

The summary used to be the same for every game: the opening, a list of the biggest mistakes, and how it
ended. That reads fine for a game decided by one blunder and badly for almost anything else. This note
records what we found about summaries, what the code now does, and what is still open.

## What other tools and coaches do

- **chess.com Game Review**: an advantage graph, accuracy per side, move classes, "key moves" from the
  last book move, and opening/middlegame/endgame grades
  ([how it works](https://support.chess.com/en/articles/8584089-how-does-game-review-work)).
- **Lichess**: the advantage graph and "Learn from your mistakes", which replays errors as puzzles.
  Errors are chosen by change in winning chances, so a swing in a won position doesn't count
  ([blog](https://lichess.org/@/lichess/blog/learn-from-your-mistakes/WFvLpiQA)).
- **Aimchess**: aggregates across many games rather than summarising one. Two of its categories map well
  onto single games: *advantage capitalization* (did you convert?) and *resourcefulness* (did you fight
  back?) ([review](https://mychessplan.com/aimchess-review-2026-signal-vs-noise/)).
- **DecodeChess**: per-move explanations plus a game overview built on the graph
  ([features](https://decodechess.com/features/)).
- **Coaches** suggest:
  - pick 3-5 turning points;
  - give one or two *concrete* lessons per game, not "play better";
  - concentrate on the errors that decided the result
    ([1](https://aa-chess.com/blogs/sharing/how-to-analyze-your-chess-games-like-a-coach-step-by-step-guide),
    [2](https://zwischenzug.substack.com/p/peak-inside-group-coaching-game-review),
    [3](https://www.chess.com/blog/Chessmo/analyze-your-own-games)).
- **Thrown wins** come from impatience, fear and over-control
  ([Illingworth](https://www.chess.com/blog/Illingworth/how-to-convert-a-winning-position)).
- **Time trouble** matters: one player traced 9 of 20 losses to it
  ([64 squares](https://64squares.substack.com/p/time-management-explorations)).
- **Research on generated commentary**:
  - Unguided language-model commentary often names illegal moves or misreads tactics
    ([arXiv 2410.20811](https://arxiv.org/html/2410.20811v1)).
  - Advice tied to concrete move sequences helps more than concept labels, most of all for weaker
    players ([arXiv 2607.11486](https://arxiv.org/html/2607.11486)).

None of these tools writes a different summary for a different kind of game. That is the gap this work
fills. Every claim is computed from the engine evaluations, never guessed.

## Situations and what a summary should lead with

| Situation | Lead with | Built |
|---|---|---|
| Miniature or opening trap | The move that lost it | `miniature` |
| One-sided game | Who was in control, from when | `one-way` |
| Level until one blunder | "Level until 23.Rd1??, which decided it" | `one-mistake` |
| Comeback | How bad it got, and where it turned | `comeback` |
| See-saw or mutual blunders | How often the lead changed, and the last error | `seesaw` |
| Blunder left unpunished | "Black let White off the hook after 11.O-O-O?? (11...d4? missed 11...Nxc4)" | `reprieve` |
| Slow squeeze | No single big mistake; the edge grew bit by bit | `squeeze` (plus "slid" episodes) |
| Decided in the endgame | That it was the endgame, and the move | `endgame` |
| Thrown win, drawn | Who was winning, when, and the move that let it go | `missed-win` |
| Stalemate from a won position | That it was a win, and the stalemate | `stalemate-escape` |
| Agreed draw while better | That someone was still better | `uneasy-draw` |
| Balanced draw | Neither side was ever more than slightly better | `balanced-draw` |
| Lost on time | What the board said when the flag fell | `time` |
| Resigned too early | That there was still a game to play | `early-resignation` |
| Unfinished | Who is better now | `unfinished` |

Inside the summary:

- **Turning points**: a key moment that moved the game by three or more bands says so, e.g. "which took
  White from much better to losing".
- **Linked moves**: "Both sides missed Bxf7+ on moves 5, 6 and 7: White never played it and Black never
  stopped it."
- **Patterns**: errors in a row ("Black made three errors in a row") and slow slides.
- **Time trouble**, from the PGN's `[%clk]` comments: "Time trouble: 25.Rc1?? was played with under a
  minute left."

## Reader, length and lessons

- **Whose side**: `--as white|black` turns every sentence to "you" and adds one lesson: the reader's
  costliest error ("The move to learn from is 13...Qxe5??: allows 14.Re3, trapping the queen on e5"), or
  their brilliant or great move when they made no real error.
- **Length**: the report has the one-line `headline` on its own (for game lists, sharing and
  notifications), the full `summary` paragraph (headline + story + ending + lesson), and `story_shape` for
  a UI that wants an icon or a filter.

## Tested on

44 games:

- 30 Maia self-play games: 1100, 1500 and 1900 networks against each other, sampled from the policy;
- the classics (Immortal, Evergreen, Opera, Game of the Century, Légal, Scholar's mate, a stalemate
  trap, the Saavedra study);
- variants cut short to cover resignations, agreed draws and time losses;
- one game with synthetic clock times.

Nine shapes came up in the corpus: see-saw 9, miniature 6, and one-way, reprieve, comeback and time 5
each. The rest came up 3 times each. `squeeze`, `one-mistake`, `endgame`, `decided`, `balanced-draw`,
`early-resignation` and `unfinished` did not come up; unit tests in `tests/test_story.py` cover them.

## Still open

- **Phase verdicts**: "level out of the opening, lost in the middlegame", using per-phase accuracy as
  chess.com does.
- **Named traps** for miniatures (Légal, Fishing Pole, ...), from a small table of opening traps.
- **Lessons by situation**, e.g. for a thrown win, the reader's checks and captures they missed while
  ahead. These must stay concrete, never a platitude.
- **Where the time went**: the clock spent in the middlegame, not just at the end.
- **Calibration** on real club games (the user's chess.com games). Maia self-play has more blunders than
  real 1500 games, so `seesaw` is probably over-represented.
