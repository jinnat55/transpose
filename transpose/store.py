"""Load a PositionGraph into a single-file Relate store, and read it back with Cypher."""
from __future__ import annotations

import csv
import os
from pathlib import Path

import chess
import relate

from .ingest import START_EPD, PositionGraph

SCHEMA = [
    "CREATE CONSTRAINT position_epd IF NOT EXISTS FOR (p:Position) REQUIRE p.epd IS UNIQUE",
    "CREATE CONSTRAINT opening_key IF NOT EXISTS FOR (o:Opening) REQUIRE o.key IS UNIQUE",
    "CREATE CONSTRAINT family_name IF NOT EXISTS FOR (f:Family) REQUIRE f.name IS UNIQUE",
    "CREATE CONSTRAINT player_name IF NOT EXISTS FOR (p:Player) REQUIRE p.name IS UNIQUE",
    "CREATE INDEX position_ply IF NOT EXISTS FOR (p:Position) ON (p.ply)",
    "CREATE FULLTEXT INDEX opening_names IF NOT EXISTS FOR (o:Opening) ON EACH [o.name]",
]

PAWN_DIM = 128


def _batches(rows, size=4000):
    for i in range(0, len(rows), size):
        yield rows[i : i + size]


def load_openings(data_dir: str | Path) -> list[dict]:
    """Read the Lichess opening book (a-e.tsv) and replay each line to its EPD."""
    out = []
    for letter in "abcde":
        with open(Path(data_dir) / f"{letter}.tsv", newline="") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                board = chess.Board()
                ok = True
                for tok in row["pgn"].replace(".", ". ").split():
                    if tok[0].isdigit():
                        continue
                    try:
                        board.push_san(tok)
                    except ValueError:
                        ok = False
                        break
                if not ok:
                    continue
                name = row["name"]
                family, _, variation = name.partition(":")
                out.append(
                    {
                        "key": f"{row['eco']}|{name}|{row['pgn']}",
                        "eco": row["eco"],
                        "name": name,
                        "family": family.strip(),
                        "variation": variation.strip(),
                        "pgn": row["pgn"],
                        "epd": board.epd(),
                        "ply": len(board.move_stack),
                    }
                )
    return out


def pawn_vector(epd: str) -> list[float]:
    """128 dims: white pawns on 64 squares then black pawns on 64 squares (binary, L2-normalised)."""
    b = chess.Board()
    b.set_epd(epd)
    v = [0.0] * PAWN_DIM
    for sq in b.pieces(chess.PAWN, chess.WHITE):
        v[sq] = 1.0
    for sq in b.pieces(chess.PAWN, chess.BLACK):
        v[64 + sq] = 1.0
    norm = sum(x * x for x in v) ** 0.5 or 1.0
    return [x / norm for x in v]


def build_store(
    graph: PositionGraph,
    openings: list[dict],
    path: str | Path,
    min_n: int = 5,
    vector_min_n: int = 40,
    player_min_n: int = 2,
) -> dict:
    """Create (overwrite) a Relate store from the merged graph. Returns summary counts."""
    path = str(path)
    if os.path.exists(path):
        os.remove(path)
    conn = relate.connect(path)
    for stmt in SCHEMA:
        conn.execute(stmt)

    keep = {k for k in graph.ply if graph.total(k) >= min_n}
    keep.add(START_EPD)
    opening_epds = {o["epd"] for o in openings}

    pos_rows = []
    for epd in keep | (opening_epds - keep):
        w, d, b = graph.wdb.get(epd, [0, 0, 0])
        pos_rows.append(
            {
                "epd": epd,
                "ply": graph.ply.get(epd, -1),
                "turn": "w" if epd.split()[1] == "w" else "b",
                "n": w + d + b,
                "w": w,
                "d": d,
                "b": b,
            }
        )
    for batch in _batches(pos_rows):
        conn.execute(
            "UNWIND $rows AS r CREATE (:Position {epd: r.epd, ply: r.ply, turn: r.turn, n: r.n, w: r.w, d: r.d, b: r.b})",
            {"rows": batch},
        )

    edge_rows = []
    for (src, san), (dst, uci, w, d, b) in graph.edges.items():
        if src in keep and dst in keep:
            edge_rows.append({"a": src, "b": dst, "san": san, "uci": uci, "n": w + d + b, "w": w, "d": d, "bl": b})
    for batch in _batches(edge_rows):
        conn.execute(
            "UNWIND $rows AS r MATCH (a:Position {epd: r.a}), (b:Position {epd: r.b}) "
            "CREATE (a)-[:PLAYED {san: r.san, uci: r.uci, n: r.n, w: r.w, d: r.d, b: r.bl}]->(b)",
            {"rows": batch},
        )

    # openings + families
    fam_rows = sorted({o["family"] for o in openings})
    for batch in _batches([{"name": f} for f in fam_rows]):
        conn.execute("UNWIND $rows AS r CREATE (:Family {name: r.name})", {"rows": batch})
    for batch in _batches(openings):
        conn.execute(
            "UNWIND $rows AS r "
            "MATCH (p:Position {epd: r.epd}), (f:Family {name: r.family}) "
            "CREATE (o:Opening {key: r.key, eco: r.eco, name: r.name, variation: r.variation, pgn: r.pgn, ply: r.ply}) "
            "CREATE (o)-[:AT]->(p) CREATE (o)-[:IN_FAMILY]->(f)",
            {"rows": batch},
        )

    # pawn-structure vectors for well-travelled positions
    conn.execute(
        "CREATE VECTOR INDEX pawn_structure IF NOT EXISTS FOR (p:Position) ON (p.pawns) "
        f"OPTIONS {{indexConfig: {{`vector.dimensions`: {PAWN_DIM}, `vector.similarity_function`: 'cosine'}}}}"
    )
    vec_rows = [
        {"epd": e, "v": pawn_vector(e)}
        for e in keep
        if graph.total(e) >= vector_min_n and graph.ply.get(e, 0) >= 4
    ]
    for batch in _batches(vec_rows, 1000):
        conn.execute(
            f"UNWIND $rows AS r MATCH (p:Position {{epd: r.epd}}) SET p.pawns = vector(r.v, {PAWN_DIM}, FLOAT32)",
            {"rows": batch},
        )

    # per-player move tables (for opponent preparation)
    prow = []
    names = set()
    for (player, src, san), (dst, uci, n) in graph.player_edges.items():
        if n >= player_min_n and src in keep and dst in keep:
            prow.append({"player": player, "a": src, "b": dst, "san": san, "uci": uci, "n": n})
            names.add(player)
    for batch in _batches([{"name": n} for n in sorted(names)]):
        conn.execute("UNWIND $rows AS r CREATE (:Player {name: r.name})", {"rows": batch})
    for batch in _batches(prow):
        conn.execute(
            "UNWIND $rows AS r MATCH (a:Position {epd: r.a}), (b:Position {epd: r.b}) "
            "CREATE (a)-[:PLAYER_MOVE {player: r.player, san: r.san, uci: r.uci, n: r.n}]->(b)",
            {"rows": batch},
        )

    summary = {
        "positions": len(pos_rows),
        "moves": len(edge_rows),
        "openings": len(openings),
        "families": len(fam_rows),
        "vectors": len(vec_rows),
        "players": len(names),
        "player_moves": len(prow),
        "games": graph.n_games,
        "min_n": min_n,
    }
    conn.execute("MERGE (m:Meta {id: 'build'}) SET m.games = $g, m.min_n = $m", {"g": graph.n_games, "m": min_n})
    conn.close()
    summary["bytes"] = os.path.getsize(path)
    return summary
