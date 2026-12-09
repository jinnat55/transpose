# Devpost text

**Tagline:** Audit your chess opening repertoire as a graph, in one Relate file.

**Use case.** Every player has holes in their opening repertoire: positions they will actually reach where they are to move and nothing is prepared. Transpose takes the lines you know and shows how much of your real games leave your preparation, where, and which move to add first. The relationship that matters is the transposition: different move orders reach the same position, so a repertoire is a walk over a graph, not a tree. Positions are keyed by EPD so all move orders merge into one node.

**What connects to what.** 66,212 positions, 89,345 PLAYED edges (counts and results), 3,865 named openings, 12 players' own move choices, and the user's repertoire lines, all in one Relate `.rl` file built from 277,400 real Lichess games (CC0).

**How it uses Relate.** Single-file store. Variable-length path Cypher lists every move order into a hole; a vector index on pawn structure finds similar positions; a full-text index adds openings by name; transactions run a what-if audit and roll it back; an MCP server lets an agent audit a repertoire or prepare against a named opponent.

**Results.** On unseen games, position-keyed statistics predict the next move 9.3 points better than move-order-keyed at plies 10 to 14 (95% CI 9.2 to 9.4) and cover twice as many positions. On the same repertoire file, a move-order reader overstates the games that reach a hole by up to 5 points (Queen's Gambit, Caro-Kann), and near zero for others.

**Honest limits.** Data is Lichess 2013, rating 1400+. Opponent model is memoryless. A hole means unprepared, not worse. Gap finders already exist commercially (Chessbook, Chess Prep Pro, Chessboard Magic); Transpose adds an inspectable model, a held-out test, opponent blending, and an open single-file store with MCP.

**Built with:** Relate, Python, python-chess, DuckDB, Flask, MCP, Kokoro TTS (video voiceover).
