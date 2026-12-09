# Transpose

**Audit your opening repertoire as a graph.** Paste the lines you know; Transpose tells you which positions you will actually reach with *nothing prepared* — reading transpositions correctly — and which move to add first. Built on [Relate](https://relatedb.ai), Neo4j's embedded graph database, in a single `.rl` file.

![Transpose dashboard](docs/img/ui-dashboard.png)

*Queen's Gambit (White) vs. everyone: players reach 1.d4 e6 2.c4 d5 as often as 1.d4 d5 2.c4 e6 — the same position. A move-order reader sees a hole; the graph sees a covered position.*

**Demo video (77 s, voiceover + captions):** [`docs/demo.mp4`](docs/demo.mp4)

## How are you using Relate, and why?

| | |
|---|---|
| **Mode** | Single file — `store/transpose.rl` (persistent, opened read-only by the app; 56 MB, shipped gzipped in three parts, 7 MB, and unpacked on first run) |
| **Why a graph** | Chess positions are nodes, moves are edges, and *different move orders into the same position are the whole point*. A position is keyed by its EPD (pieces, side to move, castling, legal en-passant), so every transposition merges into one node. A repertoire audit is then a walk over a DAG, not over a tree of strings. |
| **Why Relate** | It is embedded (no server to start), the whole database is one file you can commit, and it has what this needs in one engine: Cypher path queries, a vector index, a full-text index, transactions and an MCP server. |

**What the graph models** (66,212 positions · 89,345 move edges · 3,865 named openings · from 277,400 real games)

```
(:Position {epd, ply, n, w, d, b, pawns})-[:PLAYED {san, uci, n, w, d, b}]->(:Position)
(:Opening {name, eco, pgn})-[:AT]->(:Position)        (:Opening)-[:IN_FAMILY]->(:Family)
(:Player)-[:PLAYER_MOVE {san, uci, n}]->(:Position)    (:Repertoire)-[:HAS_LINE]->(:RepLine)
                                                        (:Repertoire)-[:PREPARES {uci, san}]->(:Position)
```

**Which Relate features carry the product** (each one is used, none is decoration):

| Feature | Used for |
|---|---|
| Variable-length path Cypher | `Move orders → one node`: every distinct way the games reach a hole, with per-step probabilities (≈12 ms for 200 orders) |
| Vector index (`pawn_structure`, 128 dims) | "Positions with a similar pawn structure" next to a hole |
| Full-text index (`opening_names`) | Add an opening by name (`najdorf poisoned`) |
| Transactions | *What if I add this line?* — written inside a transaction, audited, then **rolled back**; your repertoire is untouched |
| Read-only open + unique constraints | The app opens the store read-only; positions cannot be duplicated |
| MCP (`transpose-mcp`) | An agent audits a repertoire, searches openings, preps against a named opponent |

Honest note: the probability walk itself runs in Python over edges fetched from Relate in batches (`UNWIND`). Relate stores and indexes the graph and answers the path, similarity, text and transaction questions; it does not run the audit DP.

## Use case

An opening repertoire is a set of lines you memorised. Real games arrive by other move orders and leave your lines early. The relationships that matter are *position → move → position* edges with real frequencies, and *which of your prepared positions the opponent's moves actually reach*. Transpose answers: where do I leave my preparation, how often, and what is the cheapest move to add?

## Where the data lives

`store/transpose.rl.gz.part1-3` (7 MB total, committed) join and unpack to `store/transpose.rl` on first run. Open it yourself: `relate` CLI or `relate.connect("store/transpose.rl", read_only=True)`.

## Try it in two minutes (no keys)

```bash
pip install -e .            # relate-db, python-chess, duckdb, flask, mcp
python -m transpose.web.app # http://127.0.0.1:8765  (the 7 MB store unpacks itself)
python -m transpose.cli audit presets/queen-s-gambit--white.white.pgn --color white
python -m pytest -q
```

Rebuild everything from the open data (≈95 s after a ≈260 MB download):

```bash
python scripts/download_data.py   # Lichess games Jun-Aug 2013 (CC0) + lichess-org/chess-openings (CC0)
python -m transpose.build         # writes store/transpose.rl
python -m transpose.evalrun       # reproduces the tables below (≈5 min)
```

MCP client config:

```json
{ "mcpServers": { "transpose": { "command": "python", "args": ["-m", "transpose.mcp_server"], "cwd": "/path/to/transpose" } } }
```

## What the audit computes

Start at the initial position with probability 1. At a position where *you* move, follow the move your repertoire prepares (probability 1). Where the *opponent* moves, follow the observed reply frequencies (optionally blended with one named player's habits). If you are to move and nothing is prepared, that probability mass is a **hole**. Moves seen too rarely to model are **rare**; mass still inside your preparation at the depth limit **survives**.

Run it twice on the same file: once keying positions by *move order* (a tree) and once by *position* (the graph). The gap is the false alarms a move-order reader reports.

## Results (reproducible: `docs/eval.json`)

**E1 — Same file, two readings.** Ten repertoires built mechanically from the Lichess opening book (most-played book move at each of your positions), depth 10.

| Repertoire | Lines | Holes: move-order → graph | Games reaching a hole: move-order → graph | False alarms |
|---|---|---|---|---|
| London System (W) | 13 | 96 → 79 | 96.30% → 95.98% | 0.32 pts |
| **Queen's Gambit (W)** | 49 | 213 → 179 | 93.07% → 88.65% | **4.42 pts** |
| Ruy Lopez (W) | 93 | 99 → 97 | 88.33% → 87.99% | 0.34 pts |
| Italian Game (W) | 42 | 82 → 82 | 86.27% → 86.27% | 0 |
| Sicilian Najdorf (B) | 18 | 68 → 68 | 86.46% → 86.46% | 0 |
| **Caro-Kann (B)** | 66 | 136 → 124 | 93.83% → 88.86% | **4.97 pts** |
| French Defense (B) | 85 | 170 → 152 | 88.82% → 88.57% | 0.25 pts |
| King's Indian (B) | 66 | 85 → 79 | 93.74% → 93.29% | 0.45 pts |
| Slav Defense (B) | 32 | 93 → 92 | 97.83% → 97.81% | 0.02 pts |
| Scandinavian (B) | 6 | 61 → 61 | 92.90% → 92.90% | 0 |

The effect is opening-dependent: large where move orders genuinely cross (Queen's Gambit, Caro-Kann), near zero where they rarely do. (Holes are counted per move-order node in the first reading and per position in the second, so the hole counts also shrink because nodes merge.) The high absolute percentages are real: a book repertoire stops after a handful of moves, and most games leave it.

**E2 — Is position-keyed statistics better than move-order-keyed?** Train on Jun+Jul 2013 (277,400 games), test on Aug 2013 (172,651 games, never seen). For every test move, predict the most frequent reply using (a) the exact move sequence or (b) the position. Bootstrap over games, 200 resamples.

| Plies | Moves tested | Top-1, move-order key | Top-1, position key | Gain (95% CI) | Position seen in training |
|---|---|---|---|---|---|
| 2–5 | 688,074 | 48.11% | 48.19% | +0.08 pts (0.05–0.09) | 99.5% → 99.7% |
| 6–9 | 684,121 | 39.74% | 43.58% | +3.84 pts (3.78–3.95) | 81.3% → 89.9% |
| 10–14 | 849,031 | 15.24% | 24.55% | **+9.31 pts** (9.24–9.41) | 30.9% → 51.8% |

Merging transpositions finds statistics for twice as many positions at depth 10–14. This tests the *modeling choice*, not whether a repertoire wins games.

**E3 — Speed** (laptop-class CPU, store in the page cache): full audit 12 ms warm / 60 ms cold; all move orders into a position 12 ms.

**Opponent prep.** Same Queen's Gambit file, depth 10, 2013 Lichess games of named players:

| Opponent | Games reaching a hole | Biggest hole |
|---|---|---|
| everyone | 88.6% | West Indian Defense, 5.8% |
| `Nikvol` | 96.1% | West Indian Defense (1.d4 Nf6 2.c4 g6), **84.4%** |
| `bmv` | 71.8% | Queen's Gambit Declined, 28.1% |

## Comparison

Gap finding is not new: Chessbook, Chess Prep Pro ("Blind Spot Finder") and Chessboard Magic ("Gap Analysis") all report unprepared replies, and position-based tools handle transpositions. Transpose does not claim to invent either. What it adds:

- an **explicit, inspectable probability model** with a tree-vs-graph reading and a held-out test of the modeling choice;
- **opponent-specific blending** from named players' own habits;
- everything in **one open file** you can query with Cypher, run offline, version in git, and drive from an agent over MCP;
- a transactional **what-if** that is guaranteed not to touch your saved repertoire.

The Lichess opening explorer answers "what is played here"; it does not walk your whole file.

## Limits (read before you rely on it)

- **Data is 2013.** Lichess games from Jun–Aug 2013, both players rated 1400+, bullet excluded. Opening trends have moved; use `scripts/download_data.py --year … --months …` and `python -m transpose.build --train …` for newer months.
- **Memoryless opponent.** Replies depend on the position only, not on the route. That is exactly what position-keying assumes and what E2 supports, but it is a model.
- **Mass is not strength.** A hole is where you are unprepared, not where you are worse. Suggestions are most-played replies with their score, not engine evaluations.
- **Depth ≤ 14 plies.** The store keeps the first 14 plies of each game.
- **Opponent prep covers 12 players** (the most active in the training months), by their 2013 Lichess usernames from the public CC0 export.
- **Relate limits that shaped the design:** one writer per store, the graph must fit in RAM (66k positions here), connections are thread-affine (so each web request and MCP call opens its own).
- **Presets are mechanical**, built from the opening book rather than from a strong player's real file.

## Layout

```
transpose/ingest.py     games → position graph (EPD-keyed, python-chess)
transpose/store.py      schema, indexes, build the .rl store
transpose/audit.py      Store queries + the tree/graph audit
transpose/repstore.py   repertoires in Relate; what-if in a transaction
transpose/cli.py        JSON CLI          transpose/mcp_server.py  MCP tools
transpose/web/          Flask API + single-page UI (3D board)
transpose/evalrun.py    E1–E3            presets/  skills/transpose/SKILL.md
```

## Licence and data

Code: Apache-2.0. Data: Lichess game database and lichess-org/chess-openings, both CC0. `python-chess` (GPL-3.0+) and Relate are used as libraries.

Hackathon: submitted to the Relate by Neo4j Hackathon. Repository topic: `relate`.
