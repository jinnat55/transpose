---
name: transpose
description: Audit a chess opening repertoire for holes (positions where you are to move and nothing is prepared), reading transpositions correctly, optionally against a specific opponent. Use when a user shares opening lines (PGN or move lists) and asks what they are missing.
---

# Transpose repertoire audit

Run from the repo root. Every command prints one JSON envelope `{"ok": true, "data": ...}` or `{"ok": false, "error": ...}`.

```bash
python -m transpose.cli audit presets/queen-s-gambit--white.white.pgn --color white --depth 10 --top 8
python -m transpose.cli audit "1. d4 d5 2. c4 e6 3. Nc3 Nf6" --color white --opponent Nikvol
python -m transpose.cli orders "<EPD of a hole>" --limit 10
python -m transpose.cli players
```

Or use the MCP server (`python -m transpose.mcp_server`): tools `audit_repertoire`, `find_opening`, `move_orders`, `list_players`, `similar_structures`.

## How to read the result
- `graph.exit` is the share of games that reach a hole when transpositions are merged; `tree.exit` is the same if you only trust exact move orders. `false_alarm_mass` is the difference.
- Each hole has `mass` (share of your games), `name`, `suggestions` (most-played replies with a score) and `orders` (move orders that arrive there).
- `opponent` blends that player's own move habits into the opponent model (12 players from 2013 Lichess data).
- Mass assumes you always play your repertoire move and the opponent replies like the data. It is not a win-rate.

## Rules
- Never claim a move is good; suggestions are the most-played replies with their result score, not engine verdicts.
- Say which data the store holds (Lichess, Jun-Jul 2013, rating 1400+, non-bullet) when the user plays a modern line.
- Rebuild the store with `python -m transpose.build` after downloading other months.
