"""Parse Lichess games into a merged position graph (in memory).

Positions are keyed by EPD (piece placement, side to move, castling rights, legal en-passant
square), so every move order that reaches the same position lands on the same key.  The
graph is built once, then loaded into Relate by `transpose.store`.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

import chess

MAX_PLY = 14
_COMMENT = re.compile(r"\{[^}]*\}|\([^)]*\)|\$\d+")
_MOVENO = re.compile(r"\d+\.(\.\.)?")
RESULT_INDEX = {"1-0": 0, "1/2-1/2": 1, "0-1": 2}  # index into the (w, d, b) counters
START_EPD = chess.Board().epd()


def split_movetext(movetext: str, max_ply: int = MAX_PLY) -> list[str]:
    """First `max_ply` SAN tokens of a PGN movetext string (comments/numbers/result removed)."""
    text = _COMMENT.sub(" ", movetext)
    text = _MOVENO.sub(" ", text)
    toks = [t for t in text.split() if t not in RESULT_INDEX and t != "*"]
    return toks[:max_ply]


@dataclass
class PositionGraph:
    ply: dict[str, int] = field(default_factory=dict)
    wdb: dict[str, list[int]] = field(default_factory=dict)  # games through the position by result
    edges: dict[tuple[str, str], list] = field(default_factory=dict)  # (src, san) -> [dst, uci, w, d, b]
    player_edges: dict[tuple[str, str, str], list] = field(default_factory=dict)  # (player, src, san) -> [dst, uci, n]
    n_games: int = 0
    # insertion-ordered, deduplicated game paths are not stored; see `games` for held-out evaluation
    games: list[tuple[tuple[str, str], ...]] = field(default_factory=list)

    def total(self, epd: str) -> int:
        return sum(self.wdb[epd])


def parse_games(rows, max_ply: int = MAX_PLY, players: set[str] | None = None, keep_games: bool = False) -> PositionGraph:
    """rows: iterable of (movetext, result, white, black). Returns the merged graph.

    (epd, san) -> (child_epd, uci) is memoised so a repeated opening is replayed from the cache.
    """
    g = PositionGraph()
    players = players or set()
    memo: dict[tuple[str, str], tuple[str, str] | None] = {}
    boards: dict[str, chess.Board] = {}
    for movetext, result, white, black in rows:
        r = RESULT_INDEX.get(result)
        if r is None:
            continue
        sans = split_movetext(movetext, max_ply)
        if len(sans) < 2:
            continue
        g.n_games += 1
        cur = START_EPD
        if cur not in g.ply:
            g.ply[cur] = 0
            g.wdb[cur] = [0, 0, 0]
        g.wdb[cur][r] += 1
        played: list[str] = []
        for i, san in enumerate(sans):
            key = (cur, san)
            hit = memo.get(key, 0)
            if hit == 0:
                b = boards.get(cur)
                if b is None:
                    b = chess.Board()
                    b.set_epd(cur)
                    boards[cur] = b
                try:
                    mv = b.parse_san(san)
                except ValueError:
                    memo[key] = None
                    break
                nb = b.copy(stack=False)
                nb.push(mv)
                hit = (nb.epd(), mv.uci())
                boards.setdefault(hit[0], nb)
                memo[key] = hit
            if hit is None:
                break
            child, uci = hit
            if child not in g.ply:
                g.ply[child] = i + 1
                g.wdb[child] = [0, 0, 0]
            g.wdb[child][r] += 1
            e = g.edges.get(key)
            if e is None:
                e = [child, uci, 0, 0, 0]
                g.edges[key] = e
            e[2 + r] += 1
            mover = white if i % 2 == 0 else black
            if mover in players:
                pk = (mover, cur, san)
                pe = g.player_edges.get(pk)
                if pe is None:
                    g.player_edges[pk] = [child, uci, 1]
                else:
                    pe[2] += 1
            played.append((cur, san))
            cur = child
        if keep_games:
            g.games.append(tuple(played))
    return g
