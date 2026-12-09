"""Ready-made repertoires, derived from the Lichess opening book (no hand-typed theory).

A preset keeps every book line whose name matches, but only lines that do not contradict
a move already chosen for the same position, so each preset is a conflict-free repertoire.
"""
from __future__ import annotations

from pathlib import Path

import chess

from .store import load_openings

def slug(name: str) -> str:
    return "".join(ch.lower() if ch.isalnum() else "-" for ch in name).strip("-")


def preset_text(name: str, root: Path | None = None) -> str:
    root = root or Path(__file__).resolve().parent.parent / "presets"
    color = PRESETS[name][0]
    return "\n".join((root / f"{slug(name)}.{color}.pgn").read_text().splitlines()[1:])


PRESETS = {
    # name: (colour, predicate on opening dict)
    "London System": ("white", lambda o: "London System" in o["name"] and o["pgn"].startswith("1. d4")),
    "Queen's Gambit (White)": ("white", lambda o: o["family"] == "Queen's Gambit Declined" or o["family"] == "Queen's Gambit Accepted"),
    "Ruy Lopez (White)": ("white", lambda o: o["family"] == "Ruy Lopez"),
    "Italian Game (White)": ("white", lambda o: o["family"] == "Italian Game"),
    "Sicilian Najdorf (Black)": ("black", lambda o: "Najdorf" in o["name"]),
    "Caro-Kann (Black)": ("black", lambda o: o["family"] == "Caro-Kann Defense"),
    "French Defense (Black)": ("black", lambda o: o["family"] == "French Defense"),
    "King's Indian (Black)": ("black", lambda o: o["family"] == "King's Indian Defense"),
    "Slav Defense (Black)": ("black", lambda o: o["family"] == "Slav Defense"),
    "Scandinavian (Black)": ("black", lambda o: o["family"] == "Scandinavian Defense"),
}


def build_preset(openings: list[dict], color: str, pred, popularity=None) -> str:
    """Keep book lines matching `pred`; at each of my positions use the book move players choose most."""
    mine = "w" if color == "white" else "b"
    cands = []
    options: dict[str, dict[str, int]] = {}
    for o in sorted((o for o in openings if pred(o)), key=lambda o: (o["ply"], o["pgn"])):
        b = chess.Board()
        sans = [t for t in o["pgn"].replace(".", ". ").split() if not t[0].isdigit()]
        plan = []
        for san in sans:
            mv = b.parse_san(san)
            epd = b.epd()
            if epd.split()[1] == mine:
                plan.append((epd, mv.uci()))
                options.setdefault(epd, {})[mv.uci()] = 0
            b.push(mv)
        cands.append((sans, plan))
    chosen = {}
    for epd, ucis in options.items():
        pop = popularity(epd) if popularity else {}
        chosen[epd] = max(ucis, key=lambda u: (pop.get(u, 0), u))
    lines = []
    for sans, plan in cands:
        if all(chosen[e] == u for e, u in plan):
            lines.append(" ".join(sans_with_numbers(sans)))
    return "\n".join(lines)


def sans_with_numbers(sans):
    out = []
    for i, s in enumerate(sans):
        out.append(f"{i // 2 + 1}. {s}" if i % 2 == 0 else s)
    return out


def write_presets(data_dir: str | Path, out_dir: str | Path, store_path: str | None = None):
    from .audit import Store

    st = Store(store_path or str(Path(data_dir).parent / "store" / "transpose.rl"))

    def popularity(epd):
        rows = st.q("MATCH (:Position {epd: $e})-[r:PLAYED]->() RETURN r.uci AS u, r.n AS n", {"e": epd})
        return {r["u"]: r["n"] for r in rows}

    openings = load_openings(data_dir)
    out_dir = Path(out_dir)
    out_dir.mkdir(exist_ok=True)
    for name, (color, pred) in PRESETS.items():
        text = build_preset(openings, color, pred, popularity)
        (out_dir / f"{slug(name)}.{color}.pgn").write_text(f"# {name} ({color}) - derived from the Lichess opening book\n{text}\n")
        print(name, color, len(text.splitlines()), "lines")
    st.close()


if __name__ == "__main__":
    write_presets(Path(__file__).resolve().parent.parent / "data", Path(__file__).resolve().parent.parent / "presets")
