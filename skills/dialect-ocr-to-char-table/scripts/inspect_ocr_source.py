#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OCR Markdown source inspector & structural invariant checker for Sinitic dialect literature.

Run this BEFORE writing an extraction adapter on any OCR'd dialect dictionary,
gazetteer, homophone syllabary, or phonology paper. Automatically profiles:
  1. Literature archetype (homophone table / HTML grid / single-dialect dict / multi-dialect dict)
  2. HTML <table> column-count mismatches (catches silent <td> shifts per <tr>)
  3. Homophone table rhyme-block inventory, initial sequences, skipped lines, & truncation warnings
  4. Phonetic notation inventory (IPA symbols, superscripts, circled numbers, borrow marks, y-/w- glides)
  5. Unicode boundary audit (CJK Ext-A/B/C+, Kangxi Radicals U+2E80-2FDF, PUA U+E000-F8FF)

Usage:
  python3 inspect_ocr_source.py --input path/to/final.md [--out report.md]
"""

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

SUP_RE = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]+")
CIRC_RE = re.compile(r"[①-⑳㉑-㉟㊱-㊿⓪⊗◎]")
IPA_SPECIAL_RE = re.compile(r"[ɑɔɛəɿʅɨɯɤøœæɐɒʌŋɲȵɕʑʃʒʂʐʦʧʨʰʻ‘’ʼʔ∅Ø⊘̩̃̍̚˥˦˧˨˩]")
YW_SYL_RE = re.compile(r"\b([yw][a-zɑɔɛêôü]*[ɑɔɛêôü][a-zɑɔɛêôü]*[¹²³⁴⁵⁶⁷⁸⁹0-9]?|[yw][a-zɑɔɛêôü]+[¹²³⁴⁵⁶⁷⁸⁹0-9])\b")
EXT_HANZI_RE = re.compile(r"[\U00020000-\U000323af]")
EXT_A_RE = re.compile(r"[\u3400-\u4dbf]")
KANGXI_RE = re.compile(r"[\u2e80-\u2fdf]")
PUA_RE = re.compile(r"[\ue000-\uf8ff]")
RHYME_HDR_RE = re.compile(r"^###\s+([a-zA-Zɑɔɛəɿʅɨɯŋ̩̍\u0300-\u036f]{1,8})\s*$")
TONE_BUCKET_RE = re.compile(r"[\[［]([1-9])[\]］]")
HEAD_BRACKET_RE = re.compile(r"^【[^】]+】")
HEAD_PAREN_RE = re.compile(r"^[\u3400-\u9fff]{1,8}[（(][^）)]{1,40}[）)]")
PIPE_ROW_RE = re.compile(r"^\|.+\|$")


def inspect_html_tables(lines: list):
    """Check every HTML <table> for <tr> effective column-count mismatches (colspan/rowspan-aware)."""
    issues = []
    n_tables = 0
    i = 0
    while i < len(lines):
        if "<table" not in lines[i]:
            i += 1
            continue
        n_tables += 1
        blk = []
        while i < len(lines) and "</table>" not in lines[i]:
            blk.append((i + 1, lines[i]))
            i += 1
        if i < len(lines):
            blk.append((i + 1, lines[i]))

        # Walk every <tr> tracking colspan + active rowspan carry-overs
        active_rowspans = []  # list of [remaining_rows, col_span]
        row_info = []  # (ln, is_header, eff_cols, line)
        for ln, l in blk:
            cells = re.findall(r"<(th|td)([^>]*)>", l)
            if not cells:
                continue
            carried = sum(cs for _, cs in active_rowspans)
            next_spans = []
            for rem, cs in active_rowspans:
                if rem > 1:
                    next_spans.append([rem - 1, cs])
            own = 0
            for _, attr in cells:
                cm = re.search(r'colspan=["\']?(\d+)', attr)
                rm = re.search(r'rowspan=["\']?(\d+)', attr)
                cs = int(cm.group(1)) if cm else 1
                rs = int(rm.group(1)) if rm else 1
                own += cs
                if rs > 1:
                    next_spans.append([rs - 1, cs])
            active_rowspans = next_spans
            is_hdr = all(tag == "th" for tag, _ in cells)
            row_info.append((ln, is_hdr, carried + own, l))

        data_rows = [(ln, eff, l) for ln, is_hdr, eff, l in row_info if not is_hdr]
        hdr_rows = [eff for _, is_hdr, eff, _ in row_info if is_hdr]
        if data_rows:
            data_mode = Counter(eff for _, eff, _ in data_rows).most_common(1)[0][0]
            expected_cols = hdr_rows[-1] if (hdr_rows and hdr_rows[-1] >= 2) else data_mode
            for ln, eff, l in data_rows:
                if eff != expected_cols:
                    issues.append((n_tables, ln, f"{expected_cols} cols", f"{eff} cols", l.strip()[:90]))
                # Check <br> overflow against leading <th> initial count
                m_th = re.match(r".*?<th[^>]*>(.*?)</th>(.*)", l)
                if m_th:
                    n_inis = len(m_th.group(1).split("<br>"))
                    for ci, td in enumerate(re.findall(r"<td[^>]*>(.*?)</td>", m_th.group(2))):
                        n_br = len(td.split("<br>"))
                        if n_br > n_inis:
                            issues.append((n_tables, ln, f"<= {n_inis} <br>", f"{n_br} <br> @col {ci+1}", td[:60]))
        i += 1
    return n_tables, issues


def inspect_homophone_blocks(lines: list):
    """Inspect ### <rhyme> homophone syllabary blocks for skipped lines & short/truncated rhymes."""
    blocks = []
    cur = None
    skipped = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("<!--") or s.startswith(">"):
            continue
        hm = RHYME_HDR_RE.match(s)
        if hm:
            cur = {"rhyme": hm.group(1), "line": idx, "inis": [], "tone_lines": 0}
            blocks.append(cur)
            continue
        if cur is None:
            continue
        if s.startswith("#"):
            cur = None
            continue
        if TONE_BUCKET_RE.search(s):
            tok = s.split(None, 1)[0]
            if len(tok) <= 4:
                cur["inis"].append(tok)
                cur["tone_lines"] += 1
            else:
                skipped.append((idx, cur["rhyme"], s[:80]))
        else:
            skipped.append((idx, cur["rhyme"], s[:80]))
    if sum(b["tone_lines"] for b in blocks) == 0:
        return [], []
    return blocks, skipped


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", type=Path, required=True, help="OCR Markdown file (e.g., final.md)")
    ap.add_argument("--out", type=Path, help="Optional Markdown output path")
    args = ap.parse_args()

    text = args.input.read_text(encoding="utf-8")
    lines = text.splitlines()

    n_html_tables, html_issues = inspect_html_tables(lines)
    h_blocks, h_skipped = inspect_homophone_blocks(lines)
    n_head_bracket = sum(1 for l in lines if HEAD_BRACKET_RE.match(l))
    n_head_paren = sum(1 for l in lines if HEAD_PAREN_RE.match(l))
    n_pipe_rows = sum(1 for l in lines if PIPE_ROW_RE.match(l))

    # Archetype guess
    archetypes = []
    if len(h_blocks) >= 5 and sum(b["tone_lines"] for b in h_blocks) >= 30:
        archetypes.append("Homophone syllabary (同音字表型)")
    if n_html_tables >= 1:
        archetypes.append(f"HTML grid table ({n_html_tables} tables，聲韻調網格／方志表)")
    if n_head_bracket >= 20 or n_head_paren >= 20:
        archetypes.append("Dictionary entries (詞典詞條型)")
    if n_pipe_rows >= 20:
        archetypes.append("Markdown pipe vocabulary table (詞表型)")
    if not archetypes:
        archetypes.append("Unclassified / prose (需人工確認體例)")

    sup_tokens = Counter(SUP_RE.findall(text))
    circ_tokens = Counter(CIRC_RE.findall(text))
    ipa_chars = Counter(IPA_SPECIAL_RE.findall(text))
    yw_syls = Counter(m.group(1) for m in YW_SYL_RE.finditer(text))
    ext_b = set(EXT_HANZI_RE.findall(text))
    ext_a = set(EXT_A_RE.findall(text))
    kangxi = set(KANGXI_RE.findall(text))
    pua = set(PUA_RE.findall(text))

    out = []
    out.append(f"# OCR Source Inspection: `{args.input.name}`\n")
    out.append(f"- **Size**: {len(lines):,} lines, {len(text):,} chars")
    out.append(f"- **Detected archetype(s)**: {', '.join(archetypes)}")
    out.append(f"- **Pattern counts**: `【...】`={n_head_bracket:,} | `詞（音）`={n_head_paren:,} | pipe rows={n_pipe_rows:,} | HTML `<table>`={n_html_tables} | `### rhyme` blocks={len(h_blocks)}")

    out.append("\n## 1. Structural Invariant Checks")
    if n_html_tables:
        out.append(f"- **HTML table cell-count check**: {len(html_issues)} issue(s) across {n_html_tables} table(s)")
        for tno, ln, exp, act, prev in html_issues[:20]:
            out.append(f"  - ⚠️ Table #{tno} L{ln}: expected `{exp}`, found `{act}` — `{prev}`")
    if h_blocks:
        out.append(f"- **Homophone rhyme blocks**: {len(h_blocks)} rhymes, {len(h_skipped)} non-empty skipped line(s)")
        short_blocks = [b for b in h_blocks if len(b["inis"]) <= 3]
        if short_blocks:
            out.append("  - Short rhyme blocks (verify against scans for missing right columns): " +
                       ", ".join(f"`{b['rhyme']}`(L{b['line']}, {len(b['inis'])} inis)" for b in short_blocks[:15]))
        for ln, rh, prev in h_skipped[:15]:
            out.append(f"  - Skipped in `### {rh}` L{ln}: `{prev}`")

    out.append("\n## 2. Phonetic Notation & Orthography Traps")
    out.append(f"- **Superscript tone values** (top 15): " + (", ".join(f"`{k}`({v})" for k, v in sup_tokens.most_common(15)) or "none"))
    out.append(f"- **Circled / special markers** (top 15): " + (", ".join(f"`{k}`({v})" for k, v in circ_tokens.most_common(15)) or "none"))
    out.append(f"- **Special IPA symbols** ({len(ipa_chars)} distinct): " + (" ".join(k for k, _ in ipa_chars.most_common(40)) or "none"))
    if yw_syls:
        out.append(f"- ⚠️ **Orthographic `y-`/`w-` syllables detected** ({len(yw_syls)} distinct, top 15): " +
                   ", ".join(f"`{k}`({v})" for k, v in yw_syls.most_common(15)))
        out.append("  - *Warning*: If `y`/`w` are Pinyin-style zero-initial glide markers (not phonemic `/j/`), map them explicitly via `Y_MAP`/`W_MAP` to preserve `i-`/`u-` medials (`ye→ie`, `yeu→iu`, `yɑ→iɑ`, `we→ue`). Never strip `y`/`w` blindly.")

    out.append("\n## 3. Unicode & Character-Set Boundaries")
    out.append(f"- **CJK Ext-A (`U+3400–U+4DBF`)**: {len(ext_a)} distinct chars")
    out.append(f"- **CJK Ext-B..H (`U+20000–U+323AF`)**: {len(ext_b)} distinct chars" +
               (f" (sample: {''.join(sorted(ext_b)[:15])} — ensure regex includes `\\U00020000-\\U000323AF`!)" if ext_b else ""))
    if kangxi:
        out.append(f"- ⚠️ **Kangxi Radicals (`U+2E80–U+2FDF`)**: {len(kangxi)} distinct ({''.join(sorted(kangxi)[:15])}) — filter or normalize before indexing!")
    if pua:
        out.append(f"- ⚠️ **Private Use Area (`U+E000–U+F8FF`)**: {len(pua)} distinct — convert to `□` + note or resolve to standard Unicode.")

    report = "\n".join(out) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
        print(f"Wrote inspection report to {args.out}")
    else:
        print(report)


if __name__ == "__main__":
    main()
