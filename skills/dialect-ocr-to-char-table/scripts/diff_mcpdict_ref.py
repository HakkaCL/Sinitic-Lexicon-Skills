#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCPDict reference finder & unsupervised 3-bucket diagnostic diff for OCR char-table proofing.

IMPORTANT — COPYRIGHT & SCHOLARLY INTEGRITY:
  MCPDict tables are used STRICTLY as a diagnostic proofing oracle to surface potential OCR
  typos, dropped columns, or tone shifts in YOUR OWN primary-source transcription.
  NEVER copy readings from MCPDict into your table—always verify every flagged diff against
  your original 300 dpi page scans or field recordings!

Two modes:
  1. Search mode (`--search` / `--subgroup`):
     Search local MCPDict metadata (`_詳情.json` / `_詳情.*.json`) or fetch online from
     `osfans/MCPDict` (`--fetch-online`) to see whether an existing reference table already
     exists for your exact dialect / source book or sister subgroup.
  2. Diff mode (`--input` + `--ref`):
     Learns unsupervised initial / coda / tone correspondences between your extracted table
     and an MCPDict reference table (bridging notation differences like `ung` vs `oŋ`,
     romanization vs IPA, and Traditional/Simplified/variant forms via `yitizi`), then
     outputs a prioritized 3-bucket diagnostic report:
       - `MISMATCH_HIGH`  (同字異音：送氣/調類/聲母/韻尾不合 -> 核圖查 OCR 錯音)
       - `MISSING_IN_OURS` (對方有、我方無，並按參考表聲母／韻母聚合 -> 揪出漏欄、漏頁、解析截斷)
       - `EXTRA_IN_OURS`   (我方有、對方無 -> 揪出疑似 OCR 錯字或新版增收字)

Usage:
  # Search local or online MCPDict catalog
  python3 diff_mcpdict_ref.py --mcpdict-dir /path/to/mcpdict/data --search 興寧
  python3 diff_mcpdict_ref.py --fetch-online --search 長汀

  # Run 3-bucket diagnostic diff against a reference MCPDict TSV
  python3 diff_mcpdict_ref.py --input my_chars.tsv --ref mcpdict_ref.tsv \
    --preset hakka_taiwan --ref-preset ipa_generic --out mcpdict_diff.tsv
"""

import argparse
import csv
import json
import sys
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SKILL_DIR.parent.parent
sys.path.insert(0, str(REPO_ROOT / "shared"))
import phon_utils as pu

MCPDICT_META_URL = "https://raw.githubusercontent.com/osfans/MCPDict/master/tools/tables/output/_%E8%A9%B3%E6%83%85.json"


def load_mcpdict_meta(mcpdict_dir: Path = None, fetch_online: bool = False) -> dict:
    if mcpdict_dir and mcpdict_dir.exists():
        for cand in ("_詳情.json", "_詳情.客家.json"):
            p = mcpdict_dir / cand
            if p.exists():
                return json.loads(p.read_text(encoding="utf-8"))
        for p in sorted(mcpdict_dir.glob("_詳情*.json")):
            return json.loads(p.read_text(encoding="utf-8"))
    if fetch_online:
        print(f"[fetch] {MCPDICT_META_URL}", file=sys.stderr)
        req = urllib.request.Request(MCPDICT_META_URL, headers={"User-Agent": "sinitic-lexicon-skills/0.3"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    raise FileNotFoundError("Provide --mcpdict-dir containing `_詳情*.json`, or pass --fetch-online.")


def search_catalog(meta: dict, query: str = "", subgroup: str = ""):
    hits = []
    for key, info in meta.items():
        hay = " ".join(str(info.get(k) or "") for k in ("簡稱", "語言", "地點", "省", "市", "縣", "鎮", "地圖集二分區", "陳邡分區", "字表來源", "參考文獻"))
        if query and query not in key and query not in hay:
            continue
        if subgroup and subgroup not in (info.get("地圖集二分區") or "") and subgroup not in (info.get("陳邡分區") or ""):
            continue
        hits.append((
            key,
            info.get("地圖集二分區") or "",
            info.get("地點") or "",
            (info.get("字表來源") or info.get("參考文獻") or "")[:60],
        ))
    print(f"Matched {len(hits)} MCPDict dialect(s) (query={query!r}, subgroup={subgroup!r}):")
    for k, sub, loc, ref in hits[:50]:
        print(f"  {k:16s} | {sub:26s} | {loc:18s} | {ref}")
    if len(hits) > 50:
        print(f"  ... ({len(hits) - 50} more)")


def load_char_readings(path: Path, preset: dict, is_mcpdict: bool = False):
    """Load char -> list of (pron, ini, fin, coda, tone, note).

    In MCPDict mode, auto-detects whether the TSV has a standard header row (`#字`/`字`/`char`)
    or is a raw 2-column MCPDict export so header rows are never misparsed as characters.
    """
    out = defaultdict(list)
    if is_mcpdict:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        if not lines:
            return out
        first_cols = lines[0].split("\t")
        if any(k in first_cols for k in ("#字", "字", "char", "hanzi")):
            is_mcpdict = False
    with path.open(encoding="utf-8", newline="") as f:
        if is_mcpdict:
            for line in f:
                if not line.strip() or line.startswith("#"):
                    continue
                parts = line.rstrip("\n").split("\t")
                if len(parts) < 2 or len(parts[0]) != 1 or parts[0] == "□":
                    continue
                ch, pron = parts[0], parts[1].strip()
                note = parts[2].strip() if len(parts) > 2 else ""
                ini, fin, tone = pu.split_syllable(pron, preset)
                if not fin and not ini:
                    continue
                out[ch].append((pron, ini, fin, pu.coda_of(fin, preset), tone, note))
        else:
            reader = csv.DictReader(f, delimiter="\t")
            fns = reader.fieldnames or []
            c_col = pu.detect_column(fns, ("#字", "字", "char", "hanzi"))
            p_col = pu.detect_column(fns, ("客拼", "粵拼", "臺羅", "拼音", "讀音", "音標", "pron", "ipa"))
            fm_col = pu.detect_column(fns, ("字形", "script", "form"), required=False)
            note_col = pu.detect_column(fns, ("註釋", "注釋", "note"), required=False)
            for r in reader:
                if fm_col and r.get(fm_col) == "簡":
                    continue
                ch = (r.get(c_col) or "").strip()
                pron = (r.get(p_col) or "").strip()
                if len(ch) != 1 or not pron:
                    continue
                ini, fin, tone = pu.split_syllable(pron, preset)
                note = (r.get(note_col) or "").strip() if note_col else ""
                out[ch].append((pron, ini, fin, pu.coda_of(fin, preset), tone, note))
    return out


def learn_correspondence(ours: dict, ref: dict):
    """Unsupervised learning of (ref_feat -> plausible our_feats) from shared monophonic chars."""
    ini_c, coda_c, tone_c = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    shared = 0
    for ch, olist in ours.items():
        rlist = ref.get(ch)
        if not rlist or len(olist) != 1 or len(rlist) != 1:
            continue
        shared += 1
        _, oi, _, oc, ot, _ = olist[0]
        _, ri, _, rc, rt, _ = rlist[0]
        ini_c[ri][oi] += 1
        coda_c[rc][oc] += 1
        tone_c[rt][ot] += 1

    def to_map(cmap):
        m = {}
        for rk, ctr in cmap.items():
            tot = sum(ctr.values())
            if tot >= 3:
                m[rk] = {ok: cnt / tot for ok, cnt in ctr.items() if cnt / tot >= 0.08 or cnt >= 8}
        return m

    return shared, to_map(ini_c), to_map(coda_c), to_map(tone_c)


def run_diff(args):
    our_preset = pu.load_preset(args.preset)
    ref_preset = pu.load_preset(args.ref_preset)
    data_dir = args.data_dir or (pu.DEFAULT_CACHE if pu.DEFAULT_CACHE.exists() else None)
    variants = pu.load_variants(data_dir) if data_dir else {}
    common_chars = set()
    if data_dir and (data_dir / "common_chars.txt").exists():
        common_chars = {x.strip() for x in (data_dir / "common_chars.txt").read_text(encoding="utf-8").splitlines() if len(x.strip()) == 1}

    ours = load_char_readings(args.input, our_preset, is_mcpdict=False)
    ref = load_char_readings(args.ref, ref_preset, is_mcpdict=True)

    # Variant-aware lookup helper
    def find_in(table, ch):
        if ch in table:
            return ch, table[ch]
        for v in variants.get(ch, ()):
            if v in table:
                return v, table[v]
        return None, None

    shared_n, ini_map, coda_map, tone_map = learn_correspondence(ours, ref)
    if not ini_map and not coda_map and not tone_map:
        print(
            f"[warn] Too few shared monophonic calibration chars (shared={shared_n}) to learn "
            f"initial/coda/tone correspondences; MISMATCH_HIGH/1DIM counts will stay 0.",
            file=sys.stderr,
        )
    asp_pairs = {frozenset(p) for p in our_preset.get("aspiration_pairs", [])}

    mismatches = []
    missing_ours = []
    extra_ours = []

    matched_ref_chars = set()
    for ch, olist in sorted(ours.items(), key=lambda x: ord(x[0])):
        rch, rlist = find_in(ref, ch)
        if not rlist:
            extra_ours.append((
                "EXTRA_IN_OURS", ch, "、".join(x[0] for x in olist), "",
                "我方獨有" + ("（常用字）" if ch in common_chars else ""),
                "；".join(x[5] for x in olist if x[5])[:40],
            ))
            continue
        matched_ref_chars.add(rch)
        per_reading = []
        any_matched = False
        for opron, oi, ofin, oc, ot, onote in olist:
            # Check if ANY reference reading maps compatibly to this reading
            best_ok = -1
            best_reason = ""
            best_rpron = ""
            for rpron, ri, rfin, rc, rt, rnote in rlist:
                i_ok = (oi in ini_map.get(ri, {})) if ri in ini_map else True
                c_ok = (oc in coda_map.get(rc, {})) if rc in coda_map else True
                t_ok = (ot in tone_map.get(rt, {})) if rt in tone_map else True
                score = int(i_ok) + int(c_ok) + int(t_ok)
                if score > best_ok:
                    best_ok = score
                    best_rpron = rpron
                    diffs = []
                    if not i_ok:
                        top_exp = max(ini_map.get(ri, {"": 0}).items(), key=lambda x: x[1])[0] if ri in ini_map else ""
                        diffs.append("送氣差異" if frozenset((oi, top_exp)) in asp_pairs else "聲母差異")
                    if not c_ok:
                        diffs.append("韻尾差異")
                    if not t_ok:
                        diffs.append("調類差異")
                    best_reason = "+".join(diffs)
            if best_ok == 3:
                any_matched = True
            else:
                per_reading.append((best_ok, opron, best_rpron, best_reason, onote[:40]))

        for best_ok, opron, best_rpron, best_reason, onote in per_reading:
            if any_matched:
                sev = "EXTRA_READING"
            else:
                sev = "MISMATCH_HIGH" if best_ok <= 1 else "MISMATCH_1DIM"
            mismatches.append((sev, ch, opron, best_rpron, best_reason, onote))

    # Missing in ours (present in MCPDict ref, absent in ours even via variants)
    missing_by_rhyme = Counter()
    missing_by_ini = Counter()
    for rch, rlist in sorted(ref.items(), key=lambda x: ord(x[0])):
        if rch in matched_ref_chars:
            continue
        och, _ = find_in(ours, rch)
        if och is not None:
            continue
        rpron, ri, rfin, _, _, rnote = rlist[0]
        missing_by_rhyme[rfin] += 1
        missing_by_ini[ri or "∅"] += 1
        is_comm = "常用字" if rch in common_chars else ""
        missing_ours.append(("MISSING_IN_OURS", rch, "", "、".join(x[0] for x in rlist), is_comm, rnote[:40]))

    # Sort mismatches: MISMATCH_HIGH -> MISMATCH_1DIM -> EXTRA_READING
    sev_rank = {"MISMATCH_HIGH": 0, "MISMATCH_1DIM": 1, "EXTRA_READING": 2}
    mismatches.sort(key=lambda x: (sev_rank.get(x[0], 9), ord(x[1])))
    missing_ours.sort(key=lambda x: (0 if x[4] == "常用字" else 1, ord(x[1])))

    print(f"=== MCPDict Reference Diagnostic Diff ({args.input.name} vs {args.ref.name}) ===")
    print(f"Shared monophonic calibration chars: {shared_n:,}")
    print(f"  MISMATCH_HIGH (total conflict, 2-3 dims): {sum(1 for x in mismatches if x[0] == 'MISMATCH_HIGH'):,}")
    print(f"  MISMATCH_1DIM (total conflict, 1 dim)   : {sum(1 for x in mismatches if x[0] == 'MISMATCH_1DIM'):,}")
    print(f"  EXTRA_READING (polyphone alt reading)   : {sum(1 for x in mismatches if x[0] == 'EXTRA_READING'):,}")
    print(f"  MISSING_IN_OURS (in ref, not ours)      : {len(missing_ours):,} (common={sum(1 for x in missing_ours if x[4]=='常用字'):,})")
    print(f"  EXTRA_IN_OURS   (in ours, not ref)      : {len(extra_ours):,}")
    if missing_ours:
        print("  Top missing rhymes in ref (check for truncated rhyme blocks!): " +
              ", ".join(f"{k}({v})" for k, v in missing_by_rhyme.most_common(10)))
        print("  Top missing initials in ref (check for dropped columns!):      " +
              ", ".join(f"{k}({v})" for k, v in missing_by_ini.most_common(10)))
    print("  ⚠️ REMINDER: Verify every flagged diff against YOUR OWN scans/recordings; never copy readings from MCPDict.")

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter="\t", lineterminator="\n")
            w.writerow(["類別", "字", "我方讀音", "參考表讀音", "差異說明", "註釋"])
            w.writerows(mismatches)
            w.writerows(missing_ours)
            w.writerows(extra_ours)
        print(f"Wrote diagnostic diff report to {args.out}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mcpdict-dir", type=Path, help="Local MCPDict output directory containing _詳情*.json")
    ap.add_argument("--fetch-online", action="store_true", help="Fetch _詳情.json online from osfans/MCPDict")
    ap.add_argument("--search", default="", help="Search keyword in MCPDict dialect catalog")
    ap.add_argument("--subgroup", default="", help="Filter MCPDict catalog by subgroup (e.g., 梅惠, 汀州, 廣府)")
    ap.add_argument("--input", type=Path, help="Your extracted character table TSV (for diff mode)")
    ap.add_argument("--ref", type=Path, help="Reference MCPDict TSV file (for diff mode)")
    ap.add_argument("--preset", default="ipa_generic", help="Preset for --input")
    ap.add_argument("--ref-preset", default="ipa_generic", help="Preset for --ref (default: ipa_generic)")
    ap.add_argument("--data-dir", type=Path, help="Open data dir with yitizi / common_chars.txt")
    ap.add_argument("--out", type=Path, help="Output 3-bucket diff TSV")
    args = ap.parse_args()

    if args.mcpdict_dir and not args.mcpdict_dir.exists():
        ap.error(f"--mcpdict-dir directory not found: {args.mcpdict_dir}")
    if args.data_dir and not args.data_dir.exists():
        ap.error(f"--data-dir directory not found: {args.data_dir}")

    if args.search or args.subgroup:
        meta = load_mcpdict_meta(args.mcpdict_dir, args.fetch_online)
        search_catalog(meta, args.search, args.subgroup)
    elif args.input and args.ref:
        run_diff(args)
    else:
        ap.error("Specify either (--search / --subgroup) to search MCPDict, or (--input and --ref) to run a diff.")


if __name__ == "__main__":
    main()
