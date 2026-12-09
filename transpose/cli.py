"""Command line: every command prints one JSON envelope {ok, data|error}."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .audit import Auditor, Store, parse_repertoire
from .repstore import what_if

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STORE = str(ROOT / "store" / "transpose.rl")


def ensure_store() -> None:
    """The repo ships store/transpose.rl.gz.part1/2 (7 MB total); join and unpack on first use."""
    p = Path(DEFAULT_STORE)
    if p.exists():
        return
    import gzip
    import shutil

    gz = p.with_suffix(".rl.gz")
    parts = sorted(p.parent.glob("transpose.rl.gz.part*"))
    if not gz.exists() and parts:
        with open(gz, "wb") as dst:
            for part in parts:
                dst.write(part.read_bytes())
    if gz.exists():
        with gzip.open(gz, "rb") as src, open(p, "wb") as dst:
            shutil.copyfileobj(src, dst)


ensure_store()


def _read(arg: str) -> str:
    p = Path(arg)
    return p.read_text() if p.exists() else arg


def run(argv=None) -> dict:
    ap = argparse.ArgumentParser(prog="transpose")
    ap.add_argument("--store", default=DEFAULT_STORE)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("audit", help="audit a repertoire file or inline PGN")
    a.add_argument("repertoire")
    a.add_argument("--color", choices=["white", "black"], required=True)
    a.add_argument("--depth", type=int, default=10)
    a.add_argument("--opponent")
    a.add_argument("--top", type=int, default=10)
    o = sub.add_parser("orders", help="all move orders reaching a position (EPD)")
    o.add_argument("epd")
    o.add_argument("--limit", type=int, default=20)
    sub.add_parser("players", help="players with prep data")
    args = ap.parse_args(argv)
    try:
        st = Store(args.store)
        try:
            if args.cmd == "audit":
                rep = parse_repertoire(_read(args.repertoire), args.color)
                data = Auditor(st).audit(rep, args.depth, args.opponent, args.top)
            elif args.cmd == "orders":
                data = st.move_orders(args.epd, args.limit)
            else:
                data = st.players()
        finally:
            st.close()
        return {"ok": True, "data": data}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def main():
    out = run()
    print(json.dumps(out, default=str))
    sys.exit(0 if out["ok"] else 1)


if __name__ == "__main__":
    main()
