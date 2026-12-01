#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Idempotent Traditional/Simplified dual-form expansion (`繁`/`簡`/`通`) with DUAL_CHARS protection.

Expands a Sinitic dialect character table so every `(char, pron)` entry has both Traditional and
Simplified lookup rows without losing 1-to-many distinctions (`乾 gon1` / `幹 gon5` -> `干 gon1` & `干 gon5`):
  - `字形 = 繁`: Traditional form (`t2s(c) != c`), automatically generates a paired `簡` row.
  - `字形 = 簡`: Simplified form; if already paired with a same-reading `繁` row, keep as `簡`;
    otherwise if `c` is in `--dual-chars` (chars with independent traditional readings, e.g.,
    `宁` zhù / `体` bèn), mark as `通` and do NOT invent a bogus Traditional reading (`體 bun5`!).
    If not in `--dual-chars` and its Traditional candidate in `STCharacters.txt` is unique,
    back-fill the paired `繁` row; otherwise log to `--pending-out`.
  - `字形 = 通`: Script-invariant form (`t2s(c) == c` and not exclusively Simplified).

Guarantees strict idempotency: running twice on the same file produces byte-identical output.

Usage:
  python3 expand_glyph_forms.py --input chars.tsv --out chars_dual.tsv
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

DEFAULT_DUAL_CHARS = {"宁", "体"}


def load_st(data_dir: Path) -> dict:
    st_path = data_dir / "STCharacters.txt"
    if not st_path.exists():
        raise FileNotFoundError(f"Missing {st_path}. Run `python3 shared/fetch_open_data.py`.")
    st = {}
    for line in st_path.read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if len(parts) >= 2 and parts[1].strip():
            st.setdefault(parts[0], []).extend(parts[1].split())
    return st


def merge_note(a: str, b: str) -> str:
    if not a:
        return b
    if not b or b in a:
        return a
    for sep in ("：", ":"):
        if sep in a and sep in b:
            ha, ta = a.split(sep, 1)
            hb, tb = b.split(sep, 1)
            if ha == hb:
                return f"{ha}{sep}{ta}；{tb}"
    return f"{a}；{b}"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", type=Path, required=True, help="Input char table TSV")
    ap.add_argument("--out", type=Path, required=True, help="Output dual-form char table TSV")
    ap.add_argument("--data-dir", type=Path, help="Reference dir containing STCharacters.txt")
    ap.add_argument("--dual-chars", default=",".join(sorted(DEFAULT_DUAL_CHARS)),
                    help="Comma-separated chars with independent traditional readings (default: 体,宁)")
    ap.add_argument("--reclassify", action="store_true", help="Recompute `字形` column even if present")
    ap.add_argument("--mapping-out", type=Path, help="Optional TSV recording every Trad<->Simp link")
    ap.add_argument("--pending-out", type=Path, help="Optional TSV for ambiguous Simplified headwords")
    args = ap.parse_args()

    try:
        import opencc
    except ImportError as exc:
        raise SystemExit("opencc-python-reimplemented is required: `pip install opencc-python-reimplemented`") from exc

    t2s = opencc.OpenCC("t2s")
    data_dir = pu.resolve_data_dir(args.data_dir)
    st = load_st(data_dir)
    dual_chars = {c.strip() for c in args.dual_chars.split(",") if len(c.strip()) == 1}

    def trad_candidates(ch: str) -> list:
        return [x for x in st.get(ch, []) if x != ch and t2s.convert(x) == ch]

    def glyph_of(ch: str) -> str:
        if t2s.convert(ch) != ch:
            return "繁"
        cands = st.get(ch)
        if cands and ch not in cands and trad_candidates(ch):
            return "簡"
        return "通"

    with args.input.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        in_fields = list(reader.fieldnames or [])
        rows = [dict(r) for r in reader]

    c_col = pu.detect_column(in_fields, ("#字", "字", "char", "hanzi"))
    p_col = pu.detect_column(in_fields, ("客拼", "粵拼", "臺羅", "拼音", "讀音", "音標", "pron", "ipa"))
    u_col = pu.detect_column(in_fields, ("UCODE", "ucode"), required=False)
    src_col = pu.detect_column(in_fields, ("來源", "source"), required=False)
    note_col = pu.detect_column(in_fields, ("註釋", "注釋", "note"), required=False)

    if "字形" not in in_fields:
        out_fields = [c_col, "字形"] + [f for f in in_fields if f != c_col]
    else:
        out_fields = in_fields

    for r in rows:
        if args.reclassify or not r.get("字形"):
            r["字形"] = glyph_of(r[c_col])

    seen = {(r[c_col], r[p_col]) for r in rows}
    trad_at = {(t2s.convert(r[c_col]), r[p_col]) for r in rows if r["字形"] == "繁"}
    last_idx = {r[c_col]: i for i, r in enumerate(rows)}

    added, mapping, pending = [], [], []
    per_source, pos = defaultdict(list), {}
    for r in rows:
        c, g, pron = r[c_col], r["字形"], r[p_col]
        if g == "繁":
            partner, new_g, kind = t2s.convert(c), "簡", "繁→簡"
            if partner == c:
                continue
        elif g == "簡":
            if (c, pron) in trad_at:
                continue
            if c in dual_chars:
                r["字形"] = "通"
                continue
            cands = trad_candidates(c)
            if len(cands) != 1:
                pending.append((c, "/".join(cands) or "（無）", pron, "繁體候選不唯一"))
                continue
            partner, new_g, kind = cands[0], "繁", "簡→繁"
        else:
            continue

        key = (partner, pron)
        if key in seen:
            mapping.append((kind, c, partner, pron))
            continue
        seen.add(key)
        nr = dict(r)
        nr[c_col] = partner
        nr["字形"] = new_g
        if u_col:
            nr[u_col] = f"U+{ord(partner):04X}"
        added.append(nr)
        per_source[c].append(nr)
        pos[c] = last_idx[c]
        mapping.append((kind, c, partner, pron))

    # Preserve codepoint ordering if input was sorted by codepoint, else insert right after source char
    codes = [ord(r[c_col]) for r in rows if len(r[c_col]) == 1]
    if codes == sorted(codes):
        merged = rows + added
        merged.sort(key=lambda r: ord(r[c_col]))
    else:
        after = defaultdict(list)
        for c, items in per_source.items():
            after[pos[c]].extend(items)
        merged = []
        for i, r in enumerate(rows):
            merged.append(r)
            merged.extend(after.get(i, ()))

    # Dedupe (char, pron) merging sources & notes
    final_rows, idx_map = [], {}
    for r in merged:
        key = (r[c_col], r[p_col])
        keep = idx_map.get(key)
        if keep is None:
            idx_map[key] = r
            final_rows.append(r)
            continue
        if src_col:
            srcs = [s for s in keep[src_col].split("、") if s]
            for s in r[src_col].split("、"):
                if s and s not in srcs:
                    srcs.append(s)
            keep[src_col] = "、".join(srcs)
        if note_col:
            keep[note_col] = merge_note(keep[note_col], r[note_col])

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(out_fields)
        for r in final_rows:
            w.writerow([r.get(k, "") for k in out_fields])

    if args.mapping_out:
        args.mapping_out.parent.mkdir(parents=True, exist_ok=True)
        with args.mapping_out.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter="\t", lineterminator="\n")
            w.writerow(["方向", "來源字", "對應字", "讀音"])
            w.writerows(mapping)

    if args.pending_out:
        args.pending_out.parent.mkdir(parents=True, exist_ok=True)
        with args.pending_out.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter="\t", lineterminator="\n")
            w.writerow(["簡體", "繁體候選", "讀音", "說明"])
            w.writerows(pending)

    glyph_c = Counter(r["字形"] for r in final_rows)
    print(f"Expanded {len(rows):,} -> {len(final_rows):,} rows (+{len(added):,}) | "
          f"繁={glyph_c['繁']} 簡={glyph_c['簡']} 通={glyph_c['通']} | pending={len(pending)}")


if __name__ == "__main__":
    main()
