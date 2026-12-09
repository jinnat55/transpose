# Decision Brief — Transpose (Relate by Neo4j Hackathon)

Date: 2026-12-09 (Asia/Dhaka). Official deadline: Fri 11 Dec 2026 18:00 PST = Sat 12 Dec 08:00 Dhaka. Internal deadline: Sat 12 Dec 02:00 Dhaka.

## Research findings (sources)
- Rules/criteria (Devpost): Creativity 10, Relate+connected context 30, Functionality 25, Usefulness 20, Docs 15. Required: public repo tagged `relate`, README template, persistent store, running code, 1-2 min demo. [Verified: relate.devpost.com]
- Relate facts tested locally (relate-db 1.6.0): file store, vector index, full-text index, `SEARCH ... IN (VECTOR INDEX ...)`, traversal after SEARCH, transactions. [Verified by running]
- Limits: one writer per store, graph must fit RAM, WASM only :memory:/opfs. [Verified: relatedb.ai/docs/reference/limitations]
- Gallery on 9 Dec: 296 submissions. Saturated themes: agent memory, traces/provenance, "what breaks"/blast radius, agent data-leak paths (ChokePoint, Prism, GraphSentinel, MCP Blast Radius), decision/ADR memory, PR-for-memory (memory-pr), stale-fact gates. No chess/game-theory/ecology/anatomy project found in the 296. [Verified: relate.devpost.com/project-gallery pages 1-13]
- Data reachable from sandbox: GitHub raw, PyPI, npm, Hugging Face. Lichess games CC0 (HF Lichess/standard-chess-games), openings list (lichess-org/chess-openings). [Verified: curl/hf_fs]

## Dropped ideas (reason)
- Agent lethal-trifecta/leak graph: 4+ direct duplicates.
- Graph PR/diff for agent memory: memory-pr exists.
- Ecology food-web cascades (user's domain): Mangal/GloBI unreachable from sandbox; hand-typed data would be fabricated.
- Generic agent memory / code impact / provenance: dozens of duplicates.

## Chosen idea: Transpose
One line: openings are a tree, chess is a graph. Transpose merges every move order that reaches the same position into one Relate node, so statistics, repertoire coverage and plans are pooled across move orders.

User: club/online chess players and coaches who build opening repertoires (global audience).
Problem: repertoire files are trees; the same position arrives by many move orders, so coverage gaps, transposition traps and reusable plans stay hidden.
What connects to what: Position -PLAYED(san,n,w,d,b)-> Position; Opening/Family hierarchy; Position -HAS_STRUCTURE-> PawnStructure; position vectors for "same plan" search.

Relate features used (all runnable offline, no API key): single-file persistent .rl store, Cypher 25 traversal + variable-length paths, vector index (pawn-structure embeddings), full-text index (opening names), transactions with rollback (what-if repertoire edits), read-only open, parameters, plan/profile summary, MCP server exposing JSON-envelope tools.

Differentiators vs existing tools (Lichess explorer merges transpositions but does not do repertoire gap/transposition-risk analysis, structure-family retrieval, or measured pooling benefit): see README comparison.

Measured claim (held-out, reproducible): next-move prediction on held-out games, merged-position graph vs move-order tree, same training games.

## Judge attack (strongest reasons to lose) and answers
1. "Chess is a toy / not agent-focused" -> ship MCP + CLI JSON tools for coaching agents, show real held-out numbers, show repertoire-gap tool on real lines.
2. "Lichess already merges transpositions" -> say so honestly; our additions are gap/risk analysis, structure families via vectors, transactions what-if, measured pooling gain, agent surface, embedded single file.
3. "Graph use shallow" -> variable-length path enumeration of move orders, vector+graph in one query, hybrid FTS names, transactional what-if.

## Build plan
Day 1 (9 Dec): data pipeline, store, queries, eval. Day 2 (10 Dec): UI (3D board, universe graph), MCP/CLI, tests. Day 3 (11 Dec): README, video with voiceover, review, fixes. 12 Dec 00:00-02:00 final checks.
Cut list (in order): static docs/ snapshot page, MCP server, structure vectors UI polish.
Do not push to GitHub; user posts.
