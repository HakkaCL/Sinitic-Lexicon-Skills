#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Phonology-assisted Simplified -> Traditional word converter for Sinitic dialect lexicons.

Resolves 1-to-many Simplified characters using the target dialect's character table readings
(e.g., distinguishing 發 vs 髮, 乾 vs 幹, 隻 vs 只, 係 vs 系 by syllable) plus dialect
morpheme context protection, Unicode glyph normalization (麪->麵, 牀->床), and OpenCC fallback.

Usage:
  python3 s2t_phon.py --input simp_words.tsv --chars dialect_chars.tsv --out trad_words.tsv
"""

import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SKILL_DIR.parent.parent
sys.path.insert(0, str(REPO_ROOT / "shared"))
import phon_utils as pu

try:
    import opencc
    _S2T = opencc.OpenCC("s2t")
except Exception:
    _S2T = None

# Morpheme context whitelists where OpenCC s2t frequently errs in Chinese dialects
FACE_SUBSTRS = (
    "面皮", "厚面", "薄面", "脸面", "体面", "情面", "门面", "表面", "上面", "下面",
    "前面", "后面", "里面", "外面", "对面", "侧面", "反面", "正面", "背面", "书面",
    "方面", "局面", "场面", "画面", "桌面", "地面", "水面", "墙面", "路面", "屋面",
    "面子", "面色", "面相", "面孔", "面貌", "面容", "面目", "面红", "面白", "面黄",
    "面青", "面黑", "面熟", "面生", "面善", "面盆", "面帕", "面巾", "洗面", "抹面",
    "疤面", "麻面", "笑面", "冷面", "黑面", "红面",
)
GRAIN_SUBSTRS = (
    "撮谷", "派谷", "谷箩", "谷笪", "晒谷", "打谷", "谷芽", "谷壳", "谷种", "谷糠",
    "谷堆", "谷场", "谷草", "谷穗", "谷粒", "谷仓", "籴谷", "粜谷", "谷子", "稻谷",
    "早谷", "晚谷", "番谷", "新谷", "旧谷", "瘪谷", "湿谷", "干谷", "风谷", "扬谷",
    "舂谷", "砻谷", "筛谷", "量谷", "买谷", "卖谷", "收谷", "挑谷", "担谷", "割谷",
    "谷米", "谷桶", "谷箕",
)
DRY_SUBSTRS = (
    "菜脯干", "萝卜干", "笋干", "豆腐干", "肉脯干", "荔枝干", "鱼干", "晒干", "烘干",
    "风干", "阴干", "烤干", "吹干", "晾干", "揩干", "抹干", "擦干", "干杯", "干净",
    "干脆", "干饭", "干面", "干粉", "干菜", "干柴", "干草", "干粮", "干货", "干果",
    "干瘪", "干裂", "干渴", "干咳", "干洗", "干爽", "干涸", "干枯", "干湿", "干姜",
    "干妈", "干爹", "干贝", "干虾", "干鱿", "瓜干", "菜干", "豆干", "肉干", "梅干",
    "果干", "花干", "茶干", "薯干", "番薯干", "地瓜干", "茄子干",
)


def load_st_cands(data_dir: Path) -> dict:
    out = {}
    p = data_dir / "STCharacters.txt"
    if p.exists():
        for ln in p.read_text(encoding="utf-8").splitlines():
            if "\t" in ln:
                s, rest = ln.split("\t", 1)
                cands = rest.split()
                if cands:
                    out[s] = cands
    return out


def load_char_readings(path: Path) -> dict:
    readings = defaultdict(set)
    if not path or not path.exists():
        return readings
    with path.open(encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f, delimiter="\t")
        fns = rd.fieldnames or []
        c_col = pu.detect_column(fns, ("#字", "字", "char", "#char"))
        p_col = pu.detect_column(fns, ("客拼", "粵拼", "臺羅", "拼音", "讀音", "音標", "pron", "ipa"))
        for r in rd:
            ch, pr = (r.get(c_col) or "").strip(), (r.get(p_col) or "").strip()
            if len(ch) == 1 and pr:
                readings[ch].add(pr)
    return readings


def load_overrides(path: Path) -> dict:
    fixes = {}
    if not path or not path.exists():
        return fixes
    with path.open(encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f, delimiter="\t")
        fns = rd.fieldnames or []
        s_col = pu.detect_column(fns, ("簡詞", "#簡詞", "simp", "from"))
        t_col = pu.detect_column(fns, ("繁詞", "trad", "to"))
        for r in rd:
            if r.get(s_col) and r.get(t_col):
                fixes[r[s_col].strip()] = r[t_col].strip()
    return fixes


def apply_context_fixes(trad: str, orig: str) -> str:
    if len(trad) != len(orig):
        return trad
    chars = list(trad)
    for sub in FACE_SUBSTRS:
        start = 0
        while (idx := orig.find(sub, start)) != -1:
            for k, c in enumerate(sub):
                if c == "面":
                    chars[idx + k] = "面"
            start = idx + 1
    for sub in GRAIN_SUBSTRS:
        start = 0
        while (idx := orig.find(sub, start)) != -1:
            for k, c in enumerate(sub):
                if c == "谷":
                    chars[idx + k] = "穀"
            start = idx + 1
    for sub in DRY_SUBSTRS:
        start = 0
        while (idx := orig.find(sub, start)) != -1:
            for k, c in enumerate(sub):
                if c == "干":
                    chars[idx + k] = "乾"
            start = idx + 1
    return "".join(chars)


def convert_word(word: str, prons: list, char_readings: dict, st_cands: dict, overrides: dict) -> str:
    if word in overrides:
        return overrides[word]
    trad = _S2T.convert(word) if _S2T else word
    trad = trad.replace("麪", "麵").replace("牀", "床")
    trad = apply_context_fixes(trad, word)

    # Phonology-assisted disambiguation for 1-to-many Simplified chars
    hz_idxs = [i for i, c in enumerate(word) if pu.HANZI_RE.match(c)]
    if prons and len(prons) == len(hz_idxs) and len(trad) == len(word) and char_readings:
        out = list(trad)
        for pos, syl in zip(hz_idxs, prons):
            s_ch = word[pos]
            cands = st_cands.get(s_ch, [])
            if len(cands) <= 1:
                continue
            # Normalize OpenCC glyph variants in candidate list
            norm_cands = []
            for cand in cands:
                nc = cand.replace("麪", "麵").replace("牀", "床")
                if nc not in norm_cands:
                    norm_cands.append(nc)
            if len(norm_cands) <= 1:
                continue
            # If current OpenCC choice already matches the syllable, trust context;
            # if it does NOT match and exactly one alternative candidate matches, switch!
            cur = out[pos]
            if syl in char_readings.get(cur, set()):
                continue
            matching = [c for c in norm_cands if syl in char_readings.get(c, set())]
            if len(matching) == 1:
                out[pos] = matching[0]
        trad = "".join(out)
    return trad


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True, type=Path, help="Input simplified word TSV")
    ap.add_argument("--chars", type=Path, default=None, help="Target dialect Traditional char table TSV")
    ap.add_argument("--data-dir", type=Path, default=None, help="Directory with STCharacters.txt")
    ap.add_argument("--overrides", type=Path, default=None, help="Optional word-level override TSV (簡詞, 繁詞)")
    ap.add_argument("--out", required=True, type=Path, help="Output Traditional word TSV")
    args = ap.parse_args()

    if _S2T is None:
        ap.error(
            "opencc-python-reimplemented is required for s2t_phon.py "
            "(without it, Simplified characters are left unconverted). "
            "Install via `pip install opencc-python-reimplemented`."
        )
    if args.chars and not args.chars.exists():
        ap.error(f"--chars file not found: {args.chars}")
    if args.overrides and not args.overrides.exists():
        ap.error(f"--overrides file not found: {args.overrides}")
    if args.data_dir and not args.data_dir.exists():
        ap.error(f"--data-dir directory not found: {args.data_dir}")

    st_cands = {}
    if args.chars or args.data_dir:
        try:
            ddir = pu.resolve_data_dir(args.data_dir)
        except FileNotFoundError as exc:
            ap.error(str(exc))
        st_cands = load_st_cands(ddir)
        if not st_cands:
            ap.error(
                f"Missing or empty STCharacters.txt in {ddir}: phonology-assisted "
                f"disambiguation cannot run without it. Run `python3 shared/fetch_open_data.py`."
            )
    else:
        try:
            st_cands = load_st_cands(pu.resolve_data_dir(None))
        except FileNotFoundError:
            pass
    char_readings = load_char_readings(args.chars)
    overrides = load_overrides(args.overrides)

    with args.input.open(encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f, delimiter="\t")
        fns = rd.fieldnames or []
        w_col = pu.detect_column(fns, ("#詞", "詞", "word", "#word"))
        p_col = pu.detect_column(fns, ("客拼", "粵拼", "臺羅", "拼音", "讀音", "音標", "pron", "ipa"), required=False)
        rows = list(rd)

    if args.chars and p_col is None:
        print(
            f"[warn] --chars was supplied, but {args.input.name} has no recognized pronunciation "
            f"column in {fns}; phonological disambiguation is skipped (falling back to context/OpenCC).",
            file=sys.stderr,
        )

    changed = 0
    for r in rows:
        orig = (r.get(w_col) or "").strip()
        prons = (r.get(p_col) or "").strip().split() if p_col else []
        trad = convert_word(orig, prons, char_readings, st_cands, overrides)
        if trad != orig:
            changed += 1
        r[w_col] = trad

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=fns, delimiter="\t", lineterminator="\n")
        wr.writeheader()
        wr.writerows(rows)

    print(f"Converted {len(rows):,} rows ({changed:,} modified) -> {args.out}")


if __name__ == "__main__":
    main()
