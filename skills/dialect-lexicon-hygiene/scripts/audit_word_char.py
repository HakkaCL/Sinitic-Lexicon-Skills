#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bidirectional Word <-> Character table validator, reverse-lookup auditor, and polyphone note checker.

Checks:
  1. Word-table schema hygiene: non-empty fields, no □, char count == syllable count (unless 合音),
     no duplicate (word, pron) keys.
  2. Word -> Char reverse lookup: categorizes every syllable mismatch as 調類異讀／變調,
     聲韻不合, 字表未收字, or 字數音節不符.
  3. Char-table polyphone note coverage: verifies every polyphonic character carries example-word
     annotations in 註釋.

Usage:
  python3 audit_word_char.py --chars dialect_chars.tsv --words dialect_words.tsv \
      --preset hakka_taiwan --out-audit audit.tsv
"""

import argparse
import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SKILL_DIR.parent.parent
sys.path.insert(0, str(REPO_ROOT / "shared"))
import phon_utils as pu


def strip_tone(syl: str, preset: dict) -> str:
    ini, fin, _ = pu.split_syllable(syl, preset)
    return ini + fin


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--chars", required=True, type=Path, help="Character table TSV")
    ap.add_argument("--words", type=Path, default=None, help="Word table TSV (optional)")
    ap.add_argument("--preset", default="ipa_generic", help="Preset name or JSON path")
    ap.add_argument("--out-audit", type=Path, default=None, help="Output reverse-audit TSV")
    args = ap.parse_args()

    preset = pu.load_preset(args.preset)

    # 1. Load char table & check polyphone annotation coverage
    char_readings = defaultdict(set)
    char_rows = defaultdict(list)
    with args.chars.open(encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f, delimiter="\t")
        fns = rd.fieldnames or []
        c_col = pu.detect_column(fns, ("#字", "字", "char", "#char"))
        p_col = pu.detect_column(fns, ("客拼", "粵拼", "臺羅", "拼音", "讀音", "音標", "pron", "ipa"))
        fm_col = pu.detect_column(fns, ("字形", "script"), required=False)
        nt_col = pu.detect_column(fns, ("註釋", "注釋", "note"), required=False)
        for r in rd:
            ch, pr = (r.get(c_col) or "").strip(), (r.get(p_col) or "").strip()
            if len(ch) != 1 or not pr:
                continue
            char_readings[ch].add(pr)
            if not fm_col or r.get(fm_col) != "簡":
                char_rows[ch].append((pr, (r.get(nt_col) or "").strip() if nt_col else ""))

    poly_total = poly_noted = 0
    missing_poly_notes = []
    for ch, items in char_rows.items():
        if len(items) >= 2:
            for pr, nt in items:
                poly_total += 1
                if nt:
                    poly_noted += 1
                else:
                    missing_poly_notes.append((ch, pr))

    print(f"=== Char Table ({args.chars.name}): {len(char_readings):,} chars ===")
    if poly_total:
        print(f"  Polyphonic rows with 註釋: {poly_noted:,}/{poly_total:,} ({poly_noted/poly_total*100:.1f}%)")
        if missing_poly_notes:
            print(f"  Sample missing polyphone notes: {missing_poly_notes[:8]}")

    if not args.words:
        return

    # 2. Validate word table & reverse lookup against char table
    errs = Counter()
    stats = Counter()
    audits = []
    seen = set()

    with args.words.open(encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f, delimiter="\t")
        fns = rd.fieldnames or []
        w_col = pu.detect_column(fns, ("#詞", "詞", "word", "#word"))
        p_col = pu.detect_column(fns, ("客拼", "粵拼", "臺羅", "拼音", "讀音", "音標", "pron", "ipa"))
        ipa_col = pu.detect_column(fns, ("音標", "ipa"), required=False)
        len_col = pu.detect_column(fns, ("字數", "len", "length"), required=False)
        src_col = pu.detect_column(fns, ("來源", "source"), required=False)
        nt_col = pu.detect_column(fns, ("註釋", "注釋", "note"), required=False)

        for r in rd:
            w = (r.get(w_col) or "").strip()
            pr = (r.get(p_col) or "").strip()
            src = (r.get(src_col) or "").strip() if src_col else ""
            note = (r.get(nt_col) or "").strip() if nt_col else ""
            if not w or not pr:
                errs["空欄"] += 1
                continue
            if "□" in w:
                errs["含□缺字"] += 1
            if (w, pr) in seen:
                errs["同詞同讀重出"] += 1
            seen.add((w, pr))

            hz = pu.HANZI_RE.findall(w)
            syls = pr.split()
            if len_col and str(len(hz)) != (r.get(len_col) or "").strip():
                errs["字數欄不符"] += 1
            if ipa_col and ipa_col != p_col:
                ipa_syls = (r.get(ipa_col) or "").strip().split()
                if len(ipa_syls) != len(syls):
                    errs["拼音與音標音節數不符"] += 1

            stats["詞條數"] += 1
            if len(hz) != len(syls):
                stats["字數音節不符"] += 1
                if "合音" not in note:
                    errs["非合音字音數不符"] += 1
                audits.append(("字數音節不符", w, pr, "", "", "", "", src, note))
                continue

            word_ok = True
            for i, (ch, syl) in enumerate(zip(hz, syls), 1):
                stats["總字位"] += 1
                cands = char_readings.get(ch, set())
                if syl in cands:
                    stats["精確命中"] += 1
                    continue
                word_ok = False
                if not cands:
                    cat = "字表未收字"
                elif any(strip_tone(syl, preset) == strip_tone(c, preset) for c in cands):
                    cat = "調類異讀／變調"
                else:
                    cat = "聲韻不合"
                stats[cat] += 1
                audits.append((cat, w, pr, str(i), ch, syl, "/".join(sorted(cands)), src, note))
            if word_ok:
                stats["全詞精確命中"] += 1

    hit_pos = stats["精確命中"] * 100 / max(stats["總字位"], 1)
    hit_w = stats["全詞精確命中"] * 100 / max(stats["詞條數"], 1)
    print(f"\n=== Word Table ({args.words.name}): {stats['詞條數']:,} rows ===")
    print(f"  Schema errors: {dict(errs) if errs else 'NONE'}")
    print(f"  Char-table reverse lookup: pos {stats['精確命中']:,}/{stats['總字位']:,} ({hit_pos:.1f}%), "
          f"full-word {stats['全詞精確命中']:,}/{stats['詞條數']:,} ({hit_w:.1f}%)")
    print(f"  Breakdown: 調類異讀／變調={stats['調類異讀／變調']}  聲韻不合={stats['聲韻不合']}  "
          f"字表未收字={stats['字表未收字']}  字數音節不符={stats['字數音節不符']}")

    if args.out_audit:
        args.out_audit.parent.mkdir(parents=True, exist_ok=True)
        with args.out_audit.open("w", encoding="utf-8", newline="") as f:
            wr = csv.writer(f, delimiter="\t", lineterminator="\n")
            wr.writerow(["類別", "詞", "讀音", "位置", "字", "詞內讀音", "字表讀音", "來源", "說明"])
            wr.writerows(audits)
        print(f"  Wrote {args.out_audit} ({len(audits):,} audit rows)")

    if errs:
        sys.exit(1)


if __name__ == "__main__":
    main()
