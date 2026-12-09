"""Reproducible evaluation. `python -m transpose.evalrun` writes docs/eval.json and docs/EVAL.md.

E1  Repertoire audit on the shipped presets: tree reading vs graph reading of the same file.
E2  Held-out next-move prediction (train: Jun+Jul 2013, test: Aug 2013): move-order key vs position key.
E3  Query latency inside Relate.
"""
from __future__ import annotations

import json
import random
import statistics as st
import time
from collections import Counter, defaultdict
from pathlib import Path

from .audit import Auditor, Store, parse_repertoire
from .build import MIN_ELO, read_games
from .ingest import parse_games
from .presets import PRESETS, preset_text
from .store import load_openings

ROOT = Path(__file__).resolve().parent.parent


def e1(store_path: str, depth: int = 10) -> dict:
    store = Store(store_path)
    aud = Auditor(store)
    rows = []
    for name, (color, pred) in PRESETS.items():
        rep = parse_repertoire(preset_text(name), color)
        r = aud.audit(rep, depth=depth, top=10)
        top_orders = sum(max(1, h["n_orders"]) for h in r["holes"])
        rows.append(
            {
                "preset": name,
                "color": color,
                "lines": r["lines"],
                "prepared_positions": r["prepared_positions"],
                "tree_holes": r["tree_hole_count"],
                "graph_holes": r["graph_hole_count"],
                "rescued_mass_pct": round(100 * r["rescued_mass"], 2),
                "tree_exit_pct": round(100 * r["tree"]["exit"], 2),
                "graph_exit_pct": round(100 * r["graph"]["exit"], 2),
                "top10_holes": len(r["holes"]),
                "lines_to_close_tree": top_orders,
                "moves_to_close_graph": len(r["holes"]),
            }
        )
    store.close()
    return {"depth": depth, "rows": rows}


def _counts(games):
    tree, pos = defaultdict(Counter), defaultdict(Counter)
    for path in games:
        seq = ()
        for src, san in path:
            tree[seq][san] += 1
            pos[src][san] += 1
            seq = seq + (san,)
    return tree, pos


def e2(train_files, test_files, seed=7, boots=200) -> dict:
    train = parse_games(read_games(train_files), keep_games=True)
    test = parse_games(read_games(test_files), keep_games=True)
    tree, pos = _counts(train.games)
    buckets = {"plies 2-5": (1, 5), "plies 6-9": (5, 9), "plies 10-14": (9, 14)}
    # per game, per bucket: hits and trials for both estimators
    per_game = []
    for path in test.games:
        rec = {b: [0, 0, 0, 0, 0, 0] for b in buckets}  # trials, tree top1, graph top1, tree seen, graph seen, graph top3
        seq = ()
        for i, (src, san) in enumerate(path):
            for b, (lo, hi) in buckets.items():
                if lo <= i < hi:
                    r = rec[b]
                    r[0] += 1
                    tc, pc = tree.get(seq), pos.get(src)
                    if tc:
                        r[3] += 1
                        if tc.most_common(1)[0][0] == san:
                            r[1] += 1
                    if pc:
                        r[4] += 1
                        mc = [m for m, _ in pc.most_common(3)]
                        if mc[0] == san:
                            r[2] += 1
                        if san in mc:
                            r[5] += 1
            seq = seq + (san,)
        per_game.append(rec)
    out = {"train_games": train.n_games, "test_games": test.n_games, "buckets": {}}
    rng = random.Random(seed)
    for b in buckets:
        tot = [sum(g[b][k] for g in per_game) for k in range(6)]
        def rate(idx, t=tot):
            return t[idx] / t[0] if t[0] else 0.0
        diffs = []
        n = len(per_game)
        for _ in range(boots):
            idxs = [rng.randrange(n) for _ in range(n)]
            t0 = sum(per_game[i][b][0] for i in idxs)
            if not t0:
                continue
            tt = sum(per_game[i][b][1] for i in idxs) / t0
            gg = sum(per_game[i][b][2] for i in idxs) / t0
            diffs.append(gg - tt)
        diffs.sort()
        out["buckets"][b] = {
            "moves_tested": tot[0],
            "tree_top1": round(rate(1), 4),
            "graph_top1": round(rate(2), 4),
            "graph_top3": round(rate(5), 4),
            "tree_position_seen": round(rate(3), 4),
            "graph_position_seen": round(rate(4), 4),
            "top1_gain_ci95": [round(diffs[int(0.025 * len(diffs))], 4), round(diffs[int(0.975 * len(diffs))], 4)],
        }
    return out


def e3(store_path: str) -> dict:
    store = Store(store_path)
    aud = Auditor(store)
    rep = parse_repertoire(preset_text("Queen's Gambit (White)"), "white")
    t = []
    for _ in range(5):
        t0 = time.perf_counter()
        aud.audit(rep, depth=10)
        t.append(time.perf_counter() - t0)
    aud2 = Auditor(Store(store_path))  # cold cache
    t0 = time.perf_counter()
    aud2.audit(rep, depth=10)
    cold = time.perf_counter() - t0
    orders = store.q("MATCH (a:Position)-[r:PLAYED]->(b:Position) WHERE b.ply = 8 AND b.n >= 200 WITH b, count(r) AS inc RETURN b.epd AS epd ORDER BY inc DESC LIMIT 1")[0]["epd"]
    t0 = time.perf_counter()
    mo = store.move_orders(orders, limit=200)
    mo_ms = (time.perf_counter() - t0) * 1000
    store.close()
    return {"audit_cold_ms": round(cold * 1000, 1), "audit_warm_ms": round(statistics_median(t) * 1000, 1), "move_orders_ms": round(mo_ms, 1), "move_orders_found": len(mo)}


def statistics_median(x):
    return st.median(x)


def main():
    store_path = str(ROOT / "store" / "transpose.rl")
    res = {"E1": e1(store_path)}
    res["E3"] = e3(store_path)
    train = [ROOT / "data" / f"games_{m}.parquet" for m in ("2013_06", "2013_07")]
    test = [ROOT / "data" / "games_2013_08.parquet"]
    res["E2"] = e2(train, test)
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "eval.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
