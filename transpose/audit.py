"""Repertoire audit on a Relate position graph.

A repertoire is a set of opening lines for one colour.  We play the opponent's replies
according to the game statistics stored in Relate and ask: how often do we reach a
position we have no prepared move for?

Two audits run side by side on the same statistics:

* tree  - the way a PGN repertoire file is read: prepared only if the exact move order is in the file.
* graph - the way chess works: prepared if the *position* is covered, however it was reached.
"""
from __future__ import annotations

import io
import re
from collections import defaultdict
from dataclasses import dataclass, field

import chess
import chess.pgn
import relate

from .ingest import START_EPD, split_movetext

MAX_DEPTH = 14


# --------------------------------------------------------------------------- store access
@dataclass
class Edge:
    src: str
    dst: str
    san: str
    uci: str
    n: int
    w: int
    d: int
    b: int


class Store:
    """Thin read layer over the Relate store (Cypher in, plain objects out)."""

    def __init__(self, path: str, read_only: bool = True):
        self.path = path
        self.conn = relate.connect(path, read_only=read_only)
        self._out: dict[str, list[Edge]] = {}
        self._pos: dict[str, dict] = {}
        self._player_out: dict[tuple[str, str], list[tuple[str, int]]] = {}
        self._names: dict[str, str] | None = None

    def close(self):
        self.conn.close()

    def q(self, cypher: str, params: dict | None = None) -> list[dict]:
        return [dict(r) for r in self.conn.execute(cypher, params or {})]

    # -- positions / moves
    def position(self, epd: str) -> dict | None:
        if epd not in self._pos:
            rows = self.q("MATCH (p:Position {epd: $e}) RETURN p.epd AS epd, p.ply AS ply, p.n AS n, p.w AS w, p.d AS d, p.b AS b", {"e": epd})
            self._pos[epd] = rows[0] if rows else None
        return self._pos[epd]

    def out_edges_many(self, epds) -> dict[str, list[Edge]]:
        need = [e for e in epds if e not in self._out]
        if need:
            rows = self.q(
                "UNWIND $es AS e MATCH (a:Position {epd: e})-[r:PLAYED]->(b:Position) "
                "RETURN a.epd AS src, b.epd AS dst, r.san AS san, r.uci AS uci, r.n AS n, r.w AS w, r.d AS d, r.b AS b "
                "ORDER BY n DESC",
                {"es": need},
            )
            for e in need:
                self._out[e] = []
            for r in rows:
                self._out[r["src"]].append(Edge(r["src"], r["dst"], r["san"], r["uci"], r["n"], r["w"], r["d"], r["b"]))
        return {e: self._out[e] for e in epds}

    def player_moves(self, player: str, epds) -> dict[str, list[tuple[str, int]]]:
        """player's own recorded moves at the given positions: epd -> [(uci, n)]"""
        need = [e for e in epds if (player, e) not in self._player_out]
        if need:
            rows = self.q(
                "UNWIND $es AS e MATCH (a:Position {epd: e})-[r:PLAYER_MOVE {player: $p}]->(b) "
                "RETURN a.epd AS src, r.uci AS uci, r.n AS n",
                {"es": need, "p": player},
            )
            for e in need:
                self._player_out[(player, e)] = []
            for r in rows:
                self._player_out[(player, r["src"])].append((r["uci"], r["n"]))
        return {e: self._player_out[(player, e)] for e in epds}

    def players(self) -> list[dict]:
        return self.q(
            "MATCH ()-[r:PLAYER_MOVE]->() RETURN r.player AS name, sum(r.n) AS moves ORDER BY moves DESC"
        )

    def opening_names(self) -> dict[str, str]:
        """epd -> most specific opening name (longest line) at that position."""
        if self._names is None:
            rows = self.q("MATCH (o:Opening)-[:AT]->(p:Position) RETURN p.epd AS epd, o.name AS name, o.ply AS ply ORDER BY ply")
            self._names = {r["epd"]: r["name"] for r in rows}
        return self._names

    def find_openings(self, query: str, limit: int = 8) -> list[dict]:
        """Full-text search over opening names (Relate FULLTEXT index), with how often each is reached."""
        return self.q(
            "MATCH (o:Opening) SEARCH o IN (FULLTEXT INDEX opening_names FOR $q LIMIT $k) SCORE AS s "
            "MATCH (o)-[:AT]->(p:Position) "
            "RETURN o.name AS name, o.eco AS eco, o.pgn AS pgn, p.epd AS epd, p.n AS games, s AS score ORDER BY s DESC",
            {"q": query, "k": limit},
        )

    def move_orders(self, epd: str, limit: int = 60, mine: str | None = None, prepared: dict | None = None) -> list[dict]:
        """Every distinct move order in the store that reaches `epd`.

        `prob` is how often players reach it that way. With `mine` ("white"/"black") also `prob_you`:
        the same path when you always play your own moves (only the opponent's moves are probabilistic).
        """
        pos = self.position(epd)
        if not pos or pos["ply"] <= 0:
            return []
        rows = self.q(
            "MATCH path = (t:Position {epd: $e})<-[:PLAYED*1.." + str(pos["ply"]) + "]-(s:Position {ply: 0}) "
            "RETURN reverse([x IN relationships(path) | x.san]) AS moves, "
            "reverse([x IN relationships(path) | x.n * 1.0 / startNode(x).n]) AS steps, "
            "reverse([x IN relationships(path) | x.uci]) AS ucis, "
            "reverse([x IN relationships(path) | startNode(x).epd]) AS epds, "
            "reduce(k = 1000000000, x IN relationships(path) | CASE WHEN x.n < k THEN x.n ELSE k END) AS weakest "
            "ORDER BY weakest DESC LIMIT $lim",
            {"e": epd, "lim": limit * 4 if mine else limit},
        )
        out = []
        for r in rows:
            prob = 1.0
            you = 1.0
            yours = True
            for i, p in enumerate(r["steps"]):
                prob *= p
                my_ply = (i % 2 == 0) == (mine == "white")
                if not (mine and my_ply):
                    you *= p
                elif prepared is not None and r["ucis"][i] not in prepared.get(r["epds"][i], {}):
                    yours = False  # this order needs a move your repertoire would not play
            d = {"moves": r["moves"], "prob": prob, "weakest": r["weakest"]}
            if mine:
                d["prob_you"] = you if yours else 0.0
                d["yours"] = yours
            out.append(d)
        out.sort(key=lambda d: -(d.get("prob_you", d["prob"])))
        return out[:limit]

    def similar_structures(self, epd: str, k: int = 6) -> list[dict]:
        """Positions with the most similar pawn structure (vector search), joined to opening names."""
        rows = self.q("MATCH (p:Position {epd: $e}) RETURN p.pawns AS v", {"e": epd})
        if not rows or rows[0]["v"] is None:
            return []
        return self.q(
            "MATCH (p:Position) SEARCH p IN (VECTOR INDEX pawn_structure FOR $v LIMIT $k) SCORE AS s "
            "WHERE p.epd <> $e "
            "OPTIONAL MATCH (o:Opening)-[:AT]->(p) "
            "RETURN p.epd AS epd, p.ply AS ply, p.n AS n, s AS score, collect(DISTINCT o.name)[0] AS name "
            "ORDER BY s DESC",
            {"v": rows[0]["v"], "k": k + 1, "e": epd},
        )


# --------------------------------------------------------------------------- repertoire
@dataclass
class Repertoire:
    color: str  # "white" | "black"
    graph_map: dict[str, dict[str, str]] = field(default_factory=dict)  # epd -> {uci: san}, first = primary
    tree_map: dict[tuple[str, ...], str] = field(default_factory=dict)  # seq of ucis -> my uci
    first_seq: dict[str, list[str]] = field(default_factory=dict)  # epd -> SANs of the first file line reaching it
    conflicts: list[dict] = field(default_factory=list)
    lines: list[list[str]] = field(default_factory=list)  # SAN lines as given

    @property
    def mine_turn(self) -> str:
        return "w" if self.color == "white" else "b"


def _line_sans(text: str) -> list[list[str]]:
    """Accept PGN (with variations) or one line of movetext per row."""
    out: list[list[str]] = []
    if "[Event" in text or "[White" in text or re.search(r"\(\s*\d+\.", text):
        stream = io.StringIO(text)
        while True:
            game = chess.pgn.read_game(stream)
            if game is None:
                break

            def walk(node, acc):
                if not node.variations:
                    if acc:
                        out.append(list(acc))
                    return
                for child in node.variations:
                    walk(child, acc + [node.board().san(child.move)])

            walk(game, [])
        return out
    for raw in text.splitlines():
        raw = raw.strip()
        if not raw or raw.startswith("#"):
            continue
        toks = split_movetext(raw, max_ply=200)
        if toks:
            out.append(toks)
    return out


def parse_repertoire(text: str, color: str) -> Repertoire:
    color = color.lower()
    if color not in ("white", "black"):
        raise ValueError("color must be 'white' or 'black'")
    rep = Repertoire(color=color)
    mine = "w" if color == "white" else "b"
    for line_no, sans in enumerate(_line_sans(text), start=1):
        board = chess.Board()
        seq: list[str] = []
        done: list[str] = []
        for san in sans:
            try:
                mv = board.parse_san(san)
            except ValueError as e:
                raise ValueError(f"line {line_no}: illegal move '{san}' after {' '.join(done) or 'start'}") from e
            epd = board.epd()
            uci = mv.uci()
            rep.first_seq.setdefault(epd, list(done))
            if epd.split()[1] == mine:
                key = tuple(seq)
                rep.tree_map.setdefault(key, uci)
                cur = rep.graph_map.setdefault(epd, {})
                if uci not in cur:
                    if cur:
                        rep.conflicts.append(
                            {"epd": epd, "kept": next(iter(cur.values())), "other": san, "line": line_no, "after": list(done)}
                        )
                    cur[uci] = san
            board.push(mv)
            seq.append(uci)
            done.append(san)
        rep.lines.append(sans)
    return rep


# --------------------------------------------------------------------------- audit engine
@dataclass
class Hole:
    epd: str
    ply: int
    mass: float
    name: str | None
    orders: list[list[str]]
    n_orders: int
    suggestions: list[dict]
    rescued_by_graph: bool = False
    prepared_elsewhere: list[str] | None = None


def _transition(edges: list[Edge], n_total: int, prior: dict[str, float] | None = None, k: float = 0.0):
    """List of (edge, probability) plus the probability of unlisted ('rare') replies."""
    if not edges or n_total <= 0:
        return [], 1.0
    probs = [(e, e.n / n_total) for e in edges]
    rare = max(0.0, 1.0 - sum(p for _, p in probs))
    return probs, rare


class Auditor:
    def __init__(self, store: Store):
        self.s = store

    def _opp_dist(self, epd, edges, opponent):
        pos = self.s.position(epd)
        n_total = pos["n"] if pos else 0
        base, rare = _transition(edges, n_total)
        if not opponent:
            return base, rare
        # opponent-specific: Dirichlet-style blend of the player's own history with the population
        mv = self.s.player_moves(opponent, [epd])[epd]
        n_p = sum(n for _, n in mv)
        if n_p == 0:
            return base, rare
        k = 4.0
        pc = {u: n for u, n in mv}
        out = []
        for e, p in base:
            out.append((e, (pc.get(e.uci, 0) + k * p) / (n_p + k)))
        rare = max(0.0, 1.0 - sum(p for _, p in out))
        return out, rare

    # ---- graph mode: prepared = position is covered
    def run(self, rep: Repertoire, depth: int = 10, opponent: str | None = None, mode: str = "graph") -> dict:
        depth = max(2, min(depth, MAX_DEPTH))
        tree = mode == "tree"
        root = START_EPD
        frontier: dict = {((root, ()) if tree else root): 1.0}
        contrib: list[dict] = []
        npaths: dict = {(root, ()) if tree else root: 1}
        holes: dict[str, dict] = {}
        rare_by_ply = defaultdict(float)
        beyond = 0.0
        hole_keys = 0
        exit_by_ply = defaultdict(float)
        cover_by_ply = {}
        for ply in range(depth + 1):
            epds = {(k[0] if tree else k) for k in frontier}
            edges_map = self.s.out_edges_many(epds) if ply < depth else {}
            nxt: dict = defaultdict(float)
            cmap: dict = defaultdict(lambda: defaultdict(float))
            for key, m in frontier.items():
                epd, seq = (key if tree else (key, None))
                mine = epd.split()[1] == rep.mine_turn
                if mine:
                    if tree:
                        uci = rep.tree_map.get(seq)
                        choice = (uci, None) if uci else None
                    else:
                        d = rep.graph_map.get(epd)
                        choice = next(iter(d.items())) if d else None
                        if choice:
                            choice = (choice[0], choice[1])
                    if choice is None:
                        h = holes.setdefault(epd, {"mass": 0.0, "ply": ply, "from": defaultdict(float)})
                        h["mass"] += m
                        hole_keys += 1
                        exit_by_ply[ply] += m
                        for pk, pm in (contrib[ply - 1].get(key, {}) if ply else {}).items():
                            h["from"][pk] += pm
                        continue
                    if ply >= depth:
                        nxt[key] += m
                        continue
                    edge = next((e for e in edges_map[epd] if e.uci == choice[0]), None)
                    if edge is None:
                        beyond += m
                        continue
                    ck = (edge.dst, seq + (edge.uci,)) if tree else edge.dst
                    nxt[ck] += m
                    cmap[ck][(epd, edge.san)] += m
                else:
                    if ply >= depth:
                        nxt[key] += m
                        continue
                    dist, rare = self._opp_dist(epd, edges_map[epd], opponent)
                    rare_by_ply[ply] += m * rare
                    for e, p in dist:
                        ck = (e.dst, seq + (e.uci,)) if tree else e.dst
                        nxt[ck] += m * p
                        cmap[ck][(epd, e.san)] += m * p
            contrib.append(cmap)
            if ply < depth:
                frontier = nxt
                # rebuild per-ply parent contributions keyed by this ply's frontier keys
                contrib[-1] = cmap
                # shift: contrib[ply] maps child(ply+1) -> parents, so hole lookup uses contrib[ply-1] on key at ply
            else:
                frontier = nxt
        survive = sum(frontier.values())
        total_exit = sum(exit_by_ply.values())
        rare = sum(rare_by_ply.values())
        cum = 0.0
        cover = []
        for ply in range(depth + 1):
            cum += exit_by_ply.get(ply, 0.0)
            cover.append(round(1.0 - cum, 6))
        return {
            "mode": mode,
            "depth": depth,
            "exit": total_exit,
            "rare": rare,
            "beyond": beyond,
            "survive": survive,
            "cover_by_ply": cover,
            "holes": holes,
            "hole_keys": hole_keys,
            "contrib": contrib,
        }

    # ---- reporting
    def audit(self, rep: Repertoire, depth: int = 10, opponent: str | None = None, top: int = 12) -> dict:
        g = self.run(rep, depth, opponent, "graph")
        t = self.run(rep, depth, opponent, "tree")
        names = self.s.opening_names()
        # tree holes aggregated by position: positions the file has no move for *by that order*
        # but that the graph knows are prepared (rescued by transposition)
        rescued_mass = 0.0
        rescued: dict[str, float] = {}
        for epd, h in t["holes"].items():
            if epd in rep.graph_map:
                rescued_mass += h["mass"]
                rescued[epd] = h["mass"]
        holes = []
        for epd, h in sorted(g["holes"].items(), key=lambda kv: -kv[1]["mass"])[:top]:
            orders = self._backtrack(g, epd, h)
            holes.append(self._hole(epd, h, orders, rep, names))
        rescue_list = []
        for epd, m in sorted(rescued.items(), key=lambda kv: -kv[1])[:6]:
            orders = self._backtrack(t, epd, t["holes"][epd])
            rescue_list.append(
                {
                    "epd": epd,
                    "mass": m,
                    "name": self._name_near(epd, names, orders),
                    "reached_by": orders[0] if orders else [],
                    "in_your_file_as": rep.first_seq.get(epd, []),
                }
            )
        pos_n = self.s.q("MATCH (p:Position) RETURN count(p) AS n")[0]["n"]
        return {
            "color": rep.color,
            "depth": g["depth"],
            "opponent": opponent,
            "lines": len(rep.lines),
            "prepared_positions": len(rep.graph_map),
            "conflicts": rep.conflicts,
            "graph": {k: g[k] for k in ("exit", "rare", "beyond", "survive", "cover_by_ply")},
            "tree": {k: t[k] for k in ("exit", "rare", "beyond", "survive", "cover_by_ply")},
            "false_alarm_mass": max(0.0, t["exit"] - g["exit"]),
            "rescued_mass": rescued_mass,
            "holes": holes,
            "rescued": rescue_list,
            "tree_hole_count": t["hole_keys"],
            "graph_hole_count": g["hole_keys"],
            "store_positions": pos_n,
        }

    def _backtrack(self, run: dict, epd: str, hole: dict, max_paths: int = 3) -> list[list[str]]:
        """Most probable move orders (SAN lists) that reach a hole, found by greedy back-tracking of the DP."""
        # `from` holds parent contributions for the hole at its ply: {(parent_epd, san): mass}
        out = []
        parents = sorted(hole["from"].items(), key=lambda kv: -kv[1])[:max_paths]
        for (p_epd, san), _ in parents:
            seq = [san]
            cur, ply = p_epd, hole["ply"] - 1
            while ply > 0:
                best, best_m = None, -1.0
                for key, parents_map in run["contrib"][ply - 1].items():
                    k_epd = key[0] if isinstance(key, tuple) else key
                    if k_epd == cur:
                        cand = max(parents_map.items(), key=lambda kv: kv[1])
                        if cand[1] > best_m:
                            best, best_m = cand[0], cand[1]
                if best is None:
                    break
                seq.append(best[1])
                cur = best[0]
                ply -= 1
            out.append(list(reversed(seq)))
        return out

    def _name_near(self, epd, names, orders) -> str | None:
        if epd in names:
            return names[epd]
        for order in orders[:1]:
            b = chess.Board()
            seen = None
            for san in order:
                try:
                    b.push_san(san)
                except ValueError:
                    break
                seen = names.get(b.epd(), seen)
            if seen:
                return seen
        return None

    def _hole(self, epd, h, orders, rep, names) -> dict:
        pos = self.s.position(epd) or {}
        edges = self.s.out_edges_many([epd])[epd]
        score = lambda e: ((e.w if rep.color == "white" else e.b) + 0.5 * e.d) / max(e.n, 1)
        sugg = []
        for e in sorted(edges, key=lambda e: -e.n)[:3]:
            sugg.append({"san": e.san, "uci": e.uci, "n": e.n, "score": round(score(e), 3)})
        try:
            n_orders = len(self.s.move_orders(epd, limit=200))
        except Exception:
            n_orders = len(orders)
        return {
            "epd": epd,
            "ply": h["ply"],
            "mass": h["mass"],
            "n_games": pos.get("n", 0),
            "name": self._name_near(epd, names, orders),
            "orders": orders,
            "n_orders": n_orders,
            "suggestions": sugg,
        }
