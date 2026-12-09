import chess
import pytest

from transpose.audit import Auditor, Store, parse_repertoire
from transpose.ingest import parse_games
from transpose.repstore import list_repertoires, load_repertoire, save_repertoire, what_if
from transpose.store import build_store

# Two move orders (1.d4 d5 2.c4 e6 / 1.c4 e6 2.d4 d5) reach the SAME position.
GAMES = (
    [("1. d4 d5 2. c4 e6 3. Nc3 Nf6 1-0", "1-0", "a", "b")] * 30
    + [("1. c4 e6 2. d4 d5 3. Nc3 Nf6 1-0", "1-0", "a", "b")] * 30
    + [("1. d4 Nf6 2. c4 e6 3. Nc3 Bb4 0-1", "0-1", "a", "b")] * 20
    + [("1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 1/2-1/2", "1/2-1/2", "a", "b")] * 20
)


@pytest.fixture(scope="module")
def store_path(tmp_path_factory):
    g = parse_games(GAMES, max_ply=8, players={"a"}, keep_games=True)
    p = str(tmp_path_factory.mktemp("s") / "t.rl")
    build_store(g, [], p, min_n=1, vector_min_n=10_000, player_min_n=1)
    return p


def test_transpositions_merge(store_path):
    st = Store(store_path)
    epd = chess.Board()
    for s in "d4 d5 c4 e6".split():
        epd.push_san(s)
    orders = st.move_orders(epd.epd(), 10)
    assert len(orders) == 2
    st.close()


def test_repertoire_rejects_illegal_move():
    with pytest.raises(Exception):
        parse_repertoire("1. e4 e5 2. Ke4", "white")




def test_graph_vs_tree(store_path):
    st = Store(store_path)
    rep = parse_repertoire("1. d4 d5 2. c4 e6 3. Nc3 Nf6", "white")
    r = Auditor(st).audit(rep, depth=6)
    assert r["graph"]["exit"] <= r["tree"]["exit"] + 1e-9  # the graph never claims less coverage
    assert r["rescued_mass"] >= 0
    st.close()


def test_whatif_rolls_back(store_path, tmp_path):
    import shutil

    p = str(tmp_path / "w.rl")
    shutil.copy(store_path, p)
    st = Store(p, read_only=False)
    save_repertoire(st, "r", "white", "1. d4 d5 2. c4 e6 3. Nc3 Nf6")
    w = what_if(st, "r", "1. d4 Nf6 2. c4 e6 3. Nc3 Bb4")
    assert w["rolled_back"] and w["book_plies_gain"] > 0
    assert list_repertoires(st)[0]["lines"] == 1
    assert len(load_repertoire(st, "r").lines) == 1
    st.close()
