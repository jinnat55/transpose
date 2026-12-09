"""Build the committed store: python -m transpose.build [--train 2013_06 2013_07]"""
from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from pathlib import Path

import duckdb

from .ingest import parse_games
from .store import build_store, load_openings

ROOT = Path(__file__).resolve().parent.parent
MIN_ELO = 1400


def read_games(files, con=None):
    con = con or duckdb.connect()
    out = []
    for f in files:
        out += con.execute(
            "select movetext, Result, White, Black from read_parquet(?) "
            "where WhiteElo >= ? and BlackElo >= ? and Event not like '%Bullet%'",
            [str(f), MIN_ELO, MIN_ELO],
        ).fetchall()
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", nargs="+", default=["2013_06", "2013_07"])
    ap.add_argument("--out", default=str(ROOT / "store" / "transpose.rl"))
    ap.add_argument("--min-n", type=int, default=5)
    ap.add_argument("--top-players", type=int, default=12)
    a = ap.parse_args(argv)
    files = [ROOT / "data" / f"games_{t}.parquet" for t in a.train]
    t0 = time.time()
    rows = read_games(files)
    # most active players (games in the training months) get their own move table
    c = Counter()
    for _, _, w, b in rows:
        c[w] += 1
        c[b] += 1
    players = {p for p, _ in c.most_common(a.top_players)}
    g = parse_games(rows, players=players)
    print(f"parsed {g.n_games} games, {len(g.ply)} positions in {time.time()-t0:.0f}s", flush=True)
    summary = build_store(g, load_openings(ROOT / "data"), a.out, min_n=a.min_n)
    summary["train_months"] = a.train
    summary["top_players"] = sorted(players)
    print(json.dumps(summary, indent=2))
    (ROOT / "store" / "build_summary.json").write_text(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
