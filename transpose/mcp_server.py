"""MCP server: lets an agent audit repertoires and prep against a named opponent.

A fresh read-only connection is opened per call (Relate connections are thread-affine).
"""
from __future__ import annotations

from contextlib import contextmanager

try:  # mcp >= 2
    from mcp.server.mcpserver import MCPServer as FastMCP
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP

from .audit import Auditor, Store, parse_repertoire
from .cli import DEFAULT_STORE

mcp = FastMCP("transpose")


@contextmanager
def _store():
    s = Store(DEFAULT_STORE)
    try:
        yield s
    finally:
        s.close()


@mcp.tool()
def audit_repertoire(repertoire_pgn: str, color: str, depth: int = 10, opponent: str | None = None, top: int = 8) -> dict:
    """Find the holes in an opening repertoire: positions likely to arise where you have no prepared move.
    `repertoire_pgn` is PGN or one line of moves per row. Transpositions are merged (graph reading)."""
    with _store() as s:
        return Auditor(s).audit(parse_repertoire(repertoire_pgn, color), depth, opponent, top)


@mcp.tool()
def find_opening(query: str, limit: int = 8) -> list:
    """Full-text search over named openings; returns name, ECO, the PGN line and how many games reach it."""
    with _store() as s:
        return s.find_openings(query, limit)


@mcp.tool()
def move_orders(epd: str, limit: int = 20) -> list:
    """All distinct move orders that reach this position, with how often each is played."""
    with _store() as s:
        return s.move_orders(epd, limit)


@mcp.tool()
def list_players() -> list:
    """Players whose own move choices are stored, usable as `opponent` in audit_repertoire."""
    with _store() as s:
        return s.players()


@mcp.tool()
def similar_structures(epd: str, k: int = 5) -> list:
    """Positions with the most similar pawn structure (vector index)."""
    with _store() as s:
        return s.similar_structures(epd, k)


if __name__ == "__main__":
    mcp.run()
