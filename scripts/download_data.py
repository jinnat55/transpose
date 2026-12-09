"""Download the open data used to build the store (≈260 MB, no keys needed).

* Lichess standard rated games, Jun-Aug 2013 (CC0)  -> data/games_YYYY_MM.parquet
* lichess-org/chess-openings TSVs (CC0)             -> data/{a..e}.tsv
"""
import argparse
import urllib.request
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
DATA.mkdir(exist_ok=True)
HF = "https://huggingface.co/datasets/Lichess/standard-chess-games/resolve/main/data/year%3D{y}/month%3D{m}/train-00000-of-00001.parquet"
GH = "https://raw.githubusercontent.com/lichess-org/chess-openings/master/{x}.tsv"


def get(url: str, dest: Path):
    if dest.exists() and dest.stat().st_size > 0:
        print("have", dest.name)
        return
    print("get ", dest.name)
    urllib.request.urlretrieve(url, dest)


for x in "abcde":
    get(GH.format(x=x), DATA / f"{x}.tsv")
ap = argparse.ArgumentParser()
ap.add_argument("--year", default="2013")
ap.add_argument("--months", nargs="+", default=["06", "07", "08"])
a = ap.parse_args()
for m in a.months:
    get(HF.format(y=a.year, m=m), DATA / f"games_{a.year}_{m}.parquet")
