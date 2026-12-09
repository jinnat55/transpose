"""Web UI: `python -m transpose.web.app` then open http://127.0.0.1:8765"""
from __future__ import annotations

import shutil
import tempfile
import threading
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from ..audit import Auditor, Store, parse_repertoire
from ..cli import DEFAULT_STORE, ROOT
from ..repstore import save_repertoire, what_if

HERE = Path(__file__).resolve().parent
app = Flask(__name__, static_folder=str(HERE / "static"), static_url_path="/static")
_write_lock = threading.Lock()
_work_path = str(Path(tempfile.gettempdir()) / "transpose_work.rl")

CYPHER_ORDERS = (
    "MATCH path = (t:Position {epd: $e})<-[:PLAYED*1..N]-(s:Position {ply: 0})\n"
    "RETURN reverse([x IN relationships(path) | x.san]) AS moves,\n"
    "       reverse([x IN relationships(path) | x.n * 1.0 / startNode(x).n]) AS steps\n"
    "ORDER BY reduce(k = 1000000000, x IN relationships(path) | CASE WHEN x.n < k THEN x.n ELSE k END) DESC"
)


def _presets():
    out = []
    for f in sorted((ROOT / "presets").glob("*.pgn")):
        first, *rest = f.read_text().splitlines()
        title = first.lstrip("# ").split(" - ")[0]
        color = "white" if ".white." in f.name else "black"
        out.append({"id": f.name, "title": title, "color": color, "text": "\n".join(rest)})
    return out


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/api/meta")
def meta():
    st = Store(DEFAULT_STORE)
    try:
        m = st.q("MATCH (m:Meta) RETURN m LIMIT 1")
        counts = {
            "positions": st.q("MATCH (p:Position) RETURN count(p) AS c")[0]["c"],
            "edges": st.q("MATCH ()-[r:PLAYED]->() RETURN count(r) AS c")[0]["c"],
            "openings": st.q("MATCH (o:Opening) RETURN count(o) AS c")[0]["c"],
        }
        return jsonify({"presets": _presets(), "players": st.players(), "counts": counts})
    finally:
        st.close()


@app.post("/api/audit")
def audit():
    b = request.get_json(force=True)
    st = Store(DEFAULT_STORE)
    try:
        rep = parse_repertoire(b["text"], b["color"])
        r = Auditor(st).audit(rep, int(b.get("depth", 10)), b.get("opponent") or None, 12)
        return jsonify({"ok": True, "result": r})
    except Exception as e:  # noqa: BLE001
        return jsonify({"ok": False, "error": f"{type(e).__name__}: {e}"}), 400
    finally:
        st.close()


@app.get("/api/openings")
def openings():
    st = Store(DEFAULT_STORE)
    try:
        return jsonify(st.find_openings(request.args.get("q", ""), 8))
    except Exception:  # noqa: BLE001
        return jsonify([])
    finally:
        st.close()


@app.post("/api/orders")
def orders():
    b = request.get_json(force=True)
    st = Store(DEFAULT_STORE)
    try:
        epd = b["epd"]
        rep = parse_repertoire(b["text"], b["color"])
        return jsonify({"orders": st.move_orders(epd, 12, b["color"], rep.graph_map), "similar": st.similar_structures(epd, 4), "cypher": CYPHER_ORDERS})
    finally:
        st.close()


@app.post("/api/whatif")
def whatif():
    b = request.get_json(force=True)
    with _write_lock:
        if not Path(_work_path).exists():
            shutil.copy(DEFAULT_STORE, _work_path)
        st = Store(_work_path, read_only=False)
        try:
            save_repertoire(st, "ui", b["color"], b["text"])
            w = what_if(st, "ui", b["line"], int(b.get("depth", 10)), b.get("opponent") or None)
            return jsonify({"ok": True, "result": w})
        except Exception as e:  # noqa: BLE001
            return jsonify({"ok": False, "error": f"{type(e).__name__}: {e}"}), 400
        finally:
            st.close()


def main():
    app.run(host="127.0.0.1", port=8765, threaded=True)


if __name__ == "__main__":
    main()
