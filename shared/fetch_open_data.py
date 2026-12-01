#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Download open-source phonological reference datasets (CC0 / MIT / Apache-2.0) into shared/cache/.

Datasets:
  1. nk2028/tshet-uinh-data  -> 廣韻.csv (Middle Chinese rime dictionary, CC0)
  2. nk2028/yitizi           -> yitizi.txt, JihThex.csv, ThaJihThex.csv (CJK variant mappings, CC0)
  3. nk2028/commonly-used    -> common_chars.txt (4,159 common Hanzi for coverage probes, CC0)
  4. OpenCC                  -> STCharacters.txt (Simplified->Traditional candidates, Apache-2.0)

Usage:
  python3 shared/fetch_open_data.py [--out DIR] [--force]
"""

import argparse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_CACHE = HERE / "cache"

SOURCES = {
    "廣韻.csv": "https://raw.githubusercontent.com/nk2028/tshet-uinh-data/main/%E9%9F%BB%E6%9B%B8/%E5%BB%A3%E9%9F%BB.csv",
    "yitizi.txt": "https://raw.githubusercontent.com/nk2028/yitizi/main/data/yitizi.txt",
    "JihThex.csv": "https://raw.githubusercontent.com/nk2028/yitizi/main/data/ytenx/JihThex.csv",
    "ThaJihThex.csv": "https://raw.githubusercontent.com/nk2028/yitizi/main/data/ytenx/ThaJihThex.csv",
    "common_chars.txt": "https://raw.githubusercontent.com/nk2028/commonly-used-chinese-characters-and-words/main/char.txt",
    "STCharacters.txt": "https://raw.githubusercontent.com/BYVoid/OpenCC/master/data/dictionary/STCharacters.txt",
}


def download(url: str, dest: Path, force: bool = False) -> None:
    if dest.exists() and not force:
        print(f"[skip] {dest.name} already exists ({dest.stat().st_size:,} bytes)")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"[fetch] {dest.name} <- {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "sinitic-lexicon-skills/0.1"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = resp.read()
    dest.write_bytes(data)
    print(f"[ok]   {dest} ({len(data):,} bytes)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=DEFAULT_CACHE, help="Destination directory (default: shared/cache)")
    ap.add_argument("--force", action="store_true", help="Re-download existing files")
    args = ap.parse_args()
    for fname, url in SOURCES.items():
        download(url, args.out / fname, force=args.force)


if __name__ == "__main__":
    main()
