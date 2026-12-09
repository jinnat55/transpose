"""Repertoires stored in Relate, and transactional what-if edits."""
from __future__ import annotations

import chess

from .audit import Auditor, Repertoire, Store, parse_repertoire, _line_sans


def save_repertoire(store: Store, name: str, color: str, text: str) -> int:
    """Replace repertoire `name` with the lines in `text`. Returns the number of lines saved."""
    rep = parse_repertoire(text, color)  # validates every move before anything is written
    c = store.conn
    c.execute("MATCH (r:Repertoire {name: $n}) OPTIONAL MATCH (r)-[:HAS_LINE]->(l:RepLine) DETACH DELETE l, r", {"n": name})
    c.execute("CREATE (:Repertoire {name: $n, color: $c})", {"n": name, "c": color})
    for i, sans in enumerate(rep.lines):
        c.execute(
            "MATCH (r:Repertoire {name: $n}) CREATE (r)-[:HAS_LINE]->(:RepLine {idx: $i, san: $s})",
            {"n": name, "i": i, "s": sans},
        )
    prepares = []
    for epd, moves in rep.graph_map.items():
        uci, san = next(iter(moves.items()))
        prepares.append({"epd": epd, "uci": uci, "san": san})
    for i in range(0, len(prepares), 500):
        c.execute(
            "UNWIND $rows AS x MATCH (r:Repertoire {name: $n}), (p:Position {epd: x.epd}) "
            "CREATE (r)-[:PREPARES {uci: x.uci, san: x.san}]->(p)",
            {"n": name, "rows": prepares[i : i + 500]},
        )
    return len(rep.lines)


def append_line(store: Store, name: str, line: str) -> None:
    rows = store.q("MATCH (r:Repertoire {name: $n}) RETURN r.color AS color", {"n": name})
    if not rows:
        raise KeyError(name)
    idx = store.q("MATCH (:Repertoire {name: $n})-[:HAS_LINE]->(l:RepLine) RETURN count(l) AS c", {"n": name})[0]["c"]
    for sa in _line_sans(line):
        store.conn.execute(
            "MATCH (r:Repertoire {name: $n}) CREATE (r)-[:HAS_LINE]->(:RepLine {idx: $i, san: $s})",
            {"n": name, "i": idx, "s": sa},
        )
        idx += 1


def load_repertoire(store: Store, name: str) -> Repertoire:
    rows = store.q("MATCH (r:Repertoire {name: $n}) RETURN r.color AS color", {"n": name})
    if not rows:
        raise KeyError(f"no repertoire named {name!r}")
    lines = store.q(
        "MATCH (:Repertoire {name: $n})-[:HAS_LINE]->(l:RepLine) RETURN l.san AS san ORDER BY l.idx", {"n": name}
    )
    text = "\n".join(" ".join(r["san"]) for r in lines)
    return parse_repertoire(text, rows[0]["color"])


def list_repertoires(store: Store) -> list[dict]:
    return store.q(
        "MATCH (r:Repertoire) OPTIONAL MATCH (r)-[:HAS_LINE]->(l:RepLine) "
        "RETURN r.name AS name, r.color AS color, count(l) AS lines ORDER BY name"
    )


def what_if(store: Store, name: str, extra_line: str, depth: int = 10, opponent: str | None = None) -> dict:
    """Add `extra_line` inside a Relate transaction, audit, then roll the transaction back."""
    aud = Auditor(store)
    before = aud.audit(load_repertoire(store, name), depth, opponent, top=5)
    c = store.conn
    c.autocommit = False
    try:
        append_line(store, name, extra_line)
        after = aud.audit(load_repertoire(store, name), depth, opponent, top=5)
    finally:
        c.rollback()
        c.autocommit = True
    def book(r):
        return sum(r["graph"]["cover_by_ply"])  # expected number of plies still inside your preparation

    return {
        "before": {"graph_exit": before["graph"]["exit"], "holes": before["graph_hole_count"], "book_plies": book(before), "cover": before["graph"]["cover_by_ply"]},
        "after": {"graph_exit": after["graph"]["exit"], "holes": after["graph_hole_count"], "book_plies": book(after), "cover": after["graph"]["cover_by_ply"]},
        "gain": before["graph"]["exit"] - after["graph"]["exit"],
        "book_plies_gain": book(after) - book(before),
        "rolled_back": True,
        "after_top_holes": after["holes"][:3],
    }
