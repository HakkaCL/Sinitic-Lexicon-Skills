#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Blind ablation evaluator for Sinitic polyphone disambiguation engines.

Takes a character table and a gold word table (with known pronunciations), masks every
multi-homograph polyphonic position, and reports precision & coverage for E1, E2 (leave-one-out),
E4 (Guangyun x Mandarin phrases_dict), and E3 (homograph frequency prior).

Usage:
  python3 eval_ablation.py --chars chars.tsv --gold gold_words.tsv --preset hakka_taiwan \
      --sister-words sister1.tsv
"""

import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent.parent
sys.path.insert(0, str(REPO_ROOT / "shared"))
sys.path.insert(0, str(HERE))
import phon_utils as pu
import disambig_words as dw


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--chars", required=True, type=Path, help="Dialect character table TSV")
    ap.add_argument("--gold", required=True, type=Path, help="Gold word table TSV (#詞 + 讀音/客拼/音標)")
    ap.add_argument("--preset", default="ipa_generic", help="Preset name or custom JSON path")
    ap.add_argument("--data-dir", type=Path, default=None, help="Directory with 廣韻.csv & yitizi.txt")
    ap.add_argument("--sister-words", nargs="*", type=Path, default=[], help="Sister word tables for E1")
    ap.add_argument("--prior-ratio", type=float, default=10.0, help="Ratio threshold for E3 (default: 10.0)")
    args = ap.parse_args()

    if args.data_dir and not args.data_dir.exists():
        ap.error(f"--data-dir directory not found: {args.data_dir}")
    for sp in args.sister_words or []:
        if not sp.exists():
            ap.error(f"--sister-words file not found: {sp}")

    preset = pu.load_preset(args.preset)
    char_prons, char_hom_lists, char_cat, char_hom_wcnt, _ = dw.load_char_lexicon(args.chars)
    sister_words = dw.load_sister_word_tables(args.sister_words, preset)

    gy_lookup = None
    if dw._MAND_PHRASES is None:
        print("[warn] Skipping E4 in ablation: pypinyin is not installed (`pip install pypinyin`).", file=sys.stderr)
    else:
        try:
            ddir = pu.resolve_data_dir(args.data_dir)
            _, gy_lookup = pu.load_guangyun(ddir, pu.load_variants(ddir))
        except FileNotFoundError as exc:
            print(f"[warn] Skipping E4 in ablation: {exc}", file=sys.stderr)

    dis = dw.PolyphoneDisambiguator(
        preset, char_prons, char_hom_lists, char_cat, char_hom_wcnt,
        sister_words=sister_words, gy_lookup=gy_lookup, prior_ratio=args.prior_ratio,
    )

    gold_cases = []
    all_locked = []
    with args.gold.open(encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f, delimiter="\t")
        fns = rd.fieldnames or []
        w_col = pu.detect_column(fns, ("#詞", "詞", "word", "#word"))
        p_col = pu.detect_column(fns, ("客拼", "粵拼", "臺羅", "拼音", "讀音", "音標", "pron", "ipa"))
        for r in rd:
            w = (r.get(w_col) or "").strip()
            syls = (r.get(p_col) or "").strip().split()
            hz = pu.HANZI_RE.findall(w)
            if len(hz) < 2 or len(hz) != len(syls):
                continue
            w_clean = "".join(hz)
            for i, (ch, gr) in enumerate(zip(hz, syls)):
                if char_cat.get(ch) == "true_poly" and gr in char_prons.get(ch, []):
                    all_locked.append((w_clean, i, ch, gr))
                    gold_cases.append((w_clean, i, ch, gr, char_prons[ch]))

    dis.fit_e2_bootstrap(all_locked)

    stats = defaultdict(lambda: [0, 0])  # eng -> [correct, predicted]
    errs = defaultdict(list)

    for w_clean, idx, ch, gr, cands in gold_cases:
        p1 = dis.run_e1(w_clean, idx, cands)
        if p1:
            stats["E1_sister"][1] += 1
            if p1 == gr:
                stats["E1_sister"][0] += 1
            elif len(errs["E1_sister"]) < 5:
                errs["E1_sister"].append((w_clean, ch, p1, gr))

        p2, _ = dis.run_e2(w_clean, idx, ch, exclude_self_pron=gr)
        if p2:
            stats["E2_bootstrap"][1] += 1
            if p2 == gr:
                stats["E2_bootstrap"][0] += 1
            elif len(errs["E2_bootstrap"]) < 5:
                errs["E2_bootstrap"].append((w_clean, ch, p2, gr))

        p4 = dis.run_e4(w_clean, idx, ch, cands)
        if p4:
            stats["E4_gy_mand"][1] += 1
            if p4 == gr:
                stats["E4_gy_mand"][0] += 1
            elif len(errs["E4_gy_mand"]) < 5:
                errs["E4_gy_mand"].append((w_clean, ch, p4, gr))

        p3 = dis.run_e3(ch, cands)
        if p3:
            stats["E3_prior"][1] += 1
            if p3 == gr:
                stats["E3_prior"][0] += 1
            elif len(errs["E3_prior"]) < 5:
                errs["E3_prior"].append((w_clean, ch, p3, gr))

    print(f"=== Blind Ablation Report (true_poly gold positions: {len(gold_cases):,}) ===")
    for k in ("E1_sister", "E2_bootstrap", "E4_gy_mand", "E3_prior"):
        ok, pred = stats[k]
        if pred:
            print(f"  {k:14s}: pred={pred:5d}/{len(gold_cases)} ({pred/len(gold_cases)*100:4.1f}%), "
                  f"PRECISION={ok/pred*100:5.1f}% ({ok}/{pred})")
            if errs[k]:
                print(f"    sample errs: {errs[k]}")
        else:
            print(f"  {k:14s}: pred=    0")


if __name__ == "__main__":
    main()
