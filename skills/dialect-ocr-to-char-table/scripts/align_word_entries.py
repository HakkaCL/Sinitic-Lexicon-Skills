#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""General single-char-seed -> iterative word-alignment -> vote-pruning character-table extractor.

Takes standardized extracted dictionary/gazetteer entries TSV (`word`, `syllables`, optional `source`,
`gloss`, `line_no`) and derives a clean character pronunciation table with:
  1. Single-character headwords as high-confidence seeds (filtering semantic domain brackets).
  2. Multi-round iterative alignment on multi-char words (`hits >= 1` and `mismatches <= 1`),
     blocking semantic glosses and synonym substitutions from polluting the table.
  3. Optional sister-dialect corroboration (`--sister-chars`) for multi-dialect aligned dictionaries.
  4. Vote-pruning of uncorroborated singleton multi-char polyphone readings (`--min-votes`).
  5. Declarative errata layer (`--word-fix`, `--loan`, `--drop`) with **mandatory hit-count assertion**
     so stale or mis-transcribed errata keys never fail silently.
  6. Automatic `~` example-word notes for all polyphonic characters + `_provenance.tsv` + `_todo.tsv`
     + high-frequency common-character coverage probe.

Usage:
  python3 align_word_entries.py --input entries.tsv --preset hakka_taiwan --out chars.tsv
"""

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SKILL_DIR.parent.parent
sys.path.insert(0, str(REPO_ROOT / "shared"))
import phon_utils as pu

KANGXI_OR_PUA = re.compile(r"[\u2e80-\u2fdf\ue000-\uf8ff]")


def load_kv_tsv(path: Path, key_cols: int = 1, require_val: bool = True):
    """Load a declarative TSV patch table (ignoring blank/# comment lines)."""
    out = {}
    if not path or not path.exists():
        return out
    min_cols = key_cols + (1 if require_val else 0)
    with path.open(encoding="utf-8", newline="") as f:
        for idx, row in enumerate(csv.reader(f, delimiter="\t")):
            if not row or row[0].strip().startswith("#"):
                continue
            if idx == 0 and row[0].strip() in ("原詞", "原字", "字", "old", "char", "word"):
                continue
            if len(row) < min_cols:
                continue
            key = tuple(x.strip() for x in row[:key_cols]) if key_cols > 1 else row[0].strip()
            val = tuple(x.strip() for x in row[key_cols:])
            out[key] = val
    return out


def load_sister_profiles(path: Path, preset: dict):
    """Load sister-dialect char table -> char -> set of (initial_class, coda_category)."""
    out = defaultdict(set)
    if not path or not path.exists():
        return out
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        fns = reader.fieldnames or []
        c_col = pu.detect_column(fns, ("#字", "字", "char", "hanzi"))
        p_col = pu.detect_column(fns, ("客拼", "粵拼", "臺羅", "拼音", "讀音", "音標", "pron", "ipa"))
        for r in reader:
            ch = (r.get(c_col) or "").strip()
            pr = (r.get(p_col) or "").strip()
            if len(ch) == 1 and pr:
                ini, fin, _ = pu.split_syllable(pr, preset)
                ic = preset["initial_classes"].get(ini, ini)
                coda = pu.coda_of(fin, preset)
                out[ch].add((ic, coda))
    return out


def sister_compatible(ch: str, syl: str, preset: dict, sister_prof: dict) -> bool:
    """Check whether (ch, syl) matches sister dialect on initial class and coda group."""
    if ch not in sister_prof:
        return True  # No sister evidence -> do not reject
    ini, fin, _ = pu.split_syllable(syl, preset)
    ic = preset["initial_classes"].get(ini, ini)
    coda = pu.coda_of(fin, preset)
    for sic, scoda in sister_prof[ch]:
        ini_ok = (ic == sic) or ({ic, sic} in ({"N", "L"}, {"Z", "ZH"}, {"S", "SH"}, {"NG", "Z"}, {"H", "F"}))
        coda_ok = (coda == scoda) or (coda[:3] == scoda[:3] and coda[:3] in ("sto", "nas"))
        if ini_ok and coda_ok:
            return True
    return False


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", type=Path, required=True, help="Extracted entries TSV (`word`, `syllables`, ...)")
    ap.add_argument("--preset", default="ipa_generic", help="Phonological preset name or JSON path")
    ap.add_argument("--sister-chars", type=Path, help="Optional sister-dialect char table for synonym-substitution filtering")
    ap.add_argument("--sister-preset", help="Preset for --sister-chars (defaults to --preset)")
    ap.add_argument("--word-fix", type=Path, help="Declarative word-fix TSV (`原詞\\t改詞\\t註釋`)")
    ap.add_argument("--loan", type=Path, help="Declarative char-loan/typo TSV (`原字\\t本字\\t註釋`)")
    ap.add_argument("--drop", type=Path, help="Declarative drop blacklist TSV (`字\\t讀音\\t原因`)")
    ap.add_argument("--min-votes", type=int, default=2, help="Min multi-char alignment votes for non-seed polyphone readings (default: 2)")
    ap.add_argument("--data-dir", type=Path, help="Optional reference dir with common_chars.txt for coverage probe")
    ap.add_argument("--out", type=Path, required=True, help="Output char table TSV")
    ap.add_argument("--prov", type=Path, help="Output provenance TSV")
    ap.add_argument("--todo", type=Path, help="Output rejected / unaligned todo TSV")
    args = ap.parse_args()

    for flag, path in (
        ("--sister-chars", args.sister_chars),
        ("--word-fix", args.word_fix),
        ("--loan", args.loan),
        ("--drop", args.drop),
        ("--data-dir", args.data_dir),
    ):
        if path and not path.exists():
            ap.error(f"{flag} path not found: {path}")

    preset = pu.load_preset(args.preset)
    sister_preset = pu.load_preset(args.sister_preset) if args.sister_preset else preset
    sister_prof = load_sister_profiles(args.sister_chars, sister_preset) if args.sister_chars else {}

    word_fix = load_kv_tsv(args.word_fix, key_cols=1)
    loan_map = load_kv_tsv(args.loan, key_cols=1)
    drop_map = load_kv_tsv(args.drop, key_cols=2, require_val=False)
    hit_word_fix, hit_loan, hit_drop = Counter(), Counter(), Counter()
    extra_notes = {}

    entries = []
    todo_rows = []
    with args.input.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        fns = reader.fieldnames or []
        w_col = pu.detect_column(fns, ("#詞", "詞", "詞頭", "word", "headword"))
        s_col = pu.detect_column(fns, ("音節", "讀音", "syllables", "pron", "ipa"))
        src_col = pu.detect_column(fns, ("來源", "source"), required=False)
        ln_col = pu.detect_column(fns, ("行號", "line", "line_no"), required=False)
        gloss_col = pu.detect_column(fns, ("釋義", "gloss", "note"), required=False)

        for idx, r in enumerate(reader, 2):
            raw_word = (r.get(w_col) or "").strip()
            raw_syls = (r.get(s_col) or "").strip()
            src = (r.get(src_col) or "詞典").strip() if src_col else "詞典"
            line_no = (r.get(ln_col) or str(idx)).strip() if ln_col else str(idx)
            gloss = (r.get(gloss_col) or "").strip() if gloss_col else ""

            if not raw_word or not raw_syls:
                continue
            word = raw_word
            if word in word_fix:
                hit_word_fix[word] += 1
                new_w = word_fix[word][0]
                if len(word_fix[word]) > 1 and word_fix[word][1]:
                    for c_old, c_new in zip(word, new_w):
                        if c_old != c_new:
                            extra_notes[c_new] = word_fix[word][1]
                word = new_w

            # Apply single-char loan/typo fixes
            chars = []
            for ch in pu.HANZI_RE.findall(word):
                if KANGXI_OR_PUA.match(ch):
                    continue
                if ch in loan_map:
                    hit_loan[ch] += 1
                    new_c = loan_map[ch][0]
                    if len(loan_map[ch]) > 1 and loan_map[ch][1]:
                        extra_notes[new_c] = loan_map[ch][1]
                    ch = new_c
                chars.append(ch)
            word_clean = "".join(chars)
            syls = [s for s in re.split(r"\s+", raw_syls) if s]

            if "□" in raw_word:
                todo_rows.append(("有音無字", raw_word, raw_syls, line_no, gloss))
                continue
            if not chars or len(chars) != len(syls):
                todo_rows.append(("字數音節不符", raw_word, raw_syls, line_no, gloss))
                continue
            entries.append((chars, syls, word_clean, src, line_no, gloss))

    # Stage 1: Single-char headwords -> seed readings
    known = defaultdict(set)
    sources = defaultdict(set)
    votes = Counter()
    examples = defaultdict(Counter)
    line_refs = defaultdict(list)

    single = [e for e in entries if len(e[0]) == 1]
    multi = [e for e in entries if len(e[0]) > 1]

    for chars, syls, word_clean, src, line_no, gloss in single:
        ch, syl = chars[0], syls[0]
        if (ch, syl) in drop_map:
            hit_drop[(ch, syl)] += 1
            reason = drop_map[(ch, syl)][0] if drop_map[(ch, syl)] else ""
            todo_rows.append(("黑名單剔除", ch, syl, line_no, reason))
            continue
        known[ch].add(syl)
        sources[(ch, syl)].add("單字詞條")
        votes[(ch, syl)] += 1
        line_refs[(ch, syl)].append(line_no)

    # Stage 2: Multi-round iterative alignment on multi-char entries
    pending = list(multi)
    rounds = 0
    while pending:
        rounds += 1
        nxt = []
        added_this_round = 0
        for item in pending:
            chars, syls, word_clean, src, line_no, gloss = item
            # Optional sister-dialect guard
            if sister_prof:
                compat = [sister_compatible(c, s, preset, sister_prof) for c, s in zip(chars, syls)]
                if not any(compat):
                    todo_rows.append(("全數不合旁證", word_clean, " ".join(syls), line_no, gloss))
                    continue
                if not all(compat):
                    # Keep only sister-compatible positions when partially matching
                    for c, s, ok in zip(chars, syls, compat):
                        if not ok:
                            continue
                        if (c, s) in drop_map:
                            hit_drop[(c, s)] += 1
                            continue
                        known[c].add(s)
                        sources[(c, s)].add("多字詞·旁證部分")
                        votes[(c, s)] += 1
                        examples[(c, s)][word_clean] += 1
                        line_refs[(c, s)].append(line_no)
                    todo_rows.append(("部分不合旁證", word_clean, " ".join(syls), line_no, gloss))
                    continue

            hits = sum(1 for c, s in zip(chars, syls) if s in known[c])
            mismatches = sum(1 for c, s in zip(chars, syls) if known[c] and s not in known[c])
            # Accept when at least 1 char confirms a known seed and at most 1 char introduces a new reading
            # (or when sister_prof confirmed 100% of positions)
            if (hits >= 1 and mismatches <= 1) or (sister_prof and all(sister_compatible(c, s, preset, sister_prof) for c, s in zip(chars, syls))):
                for c, s in zip(chars, syls):
                    if (c, s) in drop_map:
                        hit_drop[(c, s)] += 1
                        continue
                    votes[(c, s)] += 1
                    examples[(c, s)][word_clean] += 1
                    line_refs[(c, s)].append(line_no)
                    if s not in known[c]:
                        known[c].add(s)
                        sources[(c, s)].add("多字詞對齊")
                        added_this_round += 1
                    elif "單字詞條" not in sources[(c, s)]:
                        sources[(c, s)].add("多字詞對齊")
            else:
                nxt.append(item)
        pending = nxt
        if added_this_round == 0:
            break

    for chars, syls, word_clean, src, line_no, gloss in pending:
        todo_rows.append(("未通過迭代對齊", word_clean, " ".join(syls), line_no, gloss))

    # Stage 3: Prune uncorroborated singleton multi-char polyphone readings
    pruned = 0
    for ch in list(known.keys()):
        if len(known[ch]) <= 1:
            continue
        for syl in list(known[ch]):
            if "單字詞條" not in sources[(ch, syl)] and votes[(ch, syl)] < args.min_votes:
                known[ch].discard(syl)
                todo_rows.append(("低票孤證剔除", ch, syl, ",".join(line_refs[(ch, syl)][:3]),
                                  "、".join(w for w, _ in examples[(ch, syl)].most_common(2))))
                pruned += 1

    # Stage 4: Hit-count assertion on declarative errata (prevent silent key-mismatch bugs!)
    dead_rules = []
    for k in word_fix:
        if hit_word_fix[k] == 0:
            dead_rules.append(f"WORD_FIX `{k}`")
    for k in loan_map:
        if hit_loan[k] == 0:
            dead_rules.append(f"LOAN `{k}`")
    for k in drop_map:
        if hit_drop[k] == 0:
            dead_rules.append(f"DROP `{k}`")
    if dead_rules:
        print(f"⚠️ WARNING: {len(dead_rules)} declarative errata rule(s) matched 0 times (check IPA/spelling!): " +
              ", ".join(dead_rules[:10]), file=sys.stderr)

    # Stage 5: Build output rows with automatic `~` example-word notes on polyphones
    poly_chars = {ch for ch, syls in known.items() if len(syls) > 1}
    records = []
    for ch in sorted(known.keys(), key=ord):
        for syl in sorted(known[ch]):
            ini, fin, tone = pu.split_syllable(syl, preset)
            ex_words = [w.replace(ch, "~") for w, _ in examples[(ch, syl)].most_common(3)]
            note_parts = []
            if ch in extra_notes:
                note_parts.append(extra_notes[ch])
            if (ch in poly_chars or ex_words) and ex_words:
                note_parts.append("、".join(ex_words))
            src_str = "、".join(sorted(sources[(ch, syl)]))
            records.append((ch, f"U+{ord(ch):04X}", syl, ini, fin, tone, src_str, "；".join(note_parts)))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["#字", "UCODE", "讀音", "聲母", "韻母", "聲調", "來源", "註釋"])
        w.writerows(records)

    if args.prov:
        args.prov.parent.mkdir(parents=True, exist_ok=True)
        with args.prov.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter="\t", lineterminator="\n")
            w.writerow(["#字", "讀音", "來源", "票數", "例詞", "原文行號"])
            for r in records:
                ch, syl = r[0], r[2]
                ex = "、".join(w_ for w_, _ in examples[(ch, syl)].most_common(5))
                lns = ",".join(line_refs[(ch, syl)][:5])
                w.writerow([ch, syl, r[6], votes[(ch, syl)], ex, lns])

    if args.todo:
        args.todo.parent.mkdir(parents=True, exist_ok=True)
        with args.todo.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter="\t", lineterminator="\n")
            w.writerow(["類別", "詞／字", "音節", "行號", "說明"])
            w.writerows(todo_rows)

    missing_poly_notes = sum(1 for r in records if r[0] in poly_chars and not r[7])
    print(f"Input entries: {len(entries):,} (single={len(single):,}, multi={len(multi):,}) | rounds={rounds} | pruned={pruned}")
    print(f"Output char table: {len(records):,} rows / {len(known):,} chars | polyphones={len(poly_chars):,} (missing note={missing_poly_notes})")
    print(f"Todo / rejected: {len(todo_rows):,} -> {args.todo or '(not written)'}")

    # Stage 6: Common-character coverage probe (if common_chars.txt is available)
    data_dir = args.data_dir or pu.DEFAULT_CACHE
    cc_path = data_dir / "common_chars.txt"
    if cc_path.exists():
        common = [x.strip() for x in cc_path.read_text(encoding="utf-8").splitlines() if len(x.strip()) == 1]
        core500 = [c for c in common[:500] if c not in known]
        print(f"Coverage probe (common_chars.txt): {sum(1 for c in common if c in known)}/{len(common)} covered; "
              f"missing in first 500: {len(core500)}" + (f" ({''.join(core500[:25])}...)" if core500 else ""))


if __name__ == "__main__":
    main()
