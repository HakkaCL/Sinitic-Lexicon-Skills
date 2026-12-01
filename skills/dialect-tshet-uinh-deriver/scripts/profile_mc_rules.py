#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Middle Chinese -> Dialect phonology profiler for authoring nk2028 TshetUinh (切韻) derivers.

Aligns any Sinitic dialect character table against Guangyun (廣韻.csv) via 3-round EM,
detects surface phonotactic constraints (Stage 2 post-processing rules), and outputs a
structured Markdown report covering tones, initials, 16-she finals, and candidate 文/白 strata.

Usage:
  python3 profile_mc_rules.py --input dialect_chars.tsv --preset hakka_taiwan --out profile.md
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

SHE_ORDER = [
    "通", "江", "止", "遇", "蟹", "臻", "山", "效",
    "果", "假", "宕", "梗", "曾", "流", "深", "咸",
]

ZU_ORDER = ["幫", "端", "來", "知", "精", "莊", "章", "日", "見", "影", "以"]


def load_char_rows(path: Path, preset: dict, char_col: str = None, pron_col: str = None,
                   include_simplified: bool = False):
    rows = []
    with path.open(encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f, delimiter="\t")
        fns = rd.fieldnames or []
        c_col = pu.detect_column(fns, (char_col,)) if char_col else pu.detect_column(fns, ("#字", "字", "char", "#char"))
        p_col = pu.detect_column(fns, (pron_col,)) if pron_col else pu.detect_column(
            fns, ("客拼", "粵拼", "臺羅", "拼音", "讀音", "音標", "pron", "ipa")
        )
        form_col = pu.detect_column(fns, ("字形", "script"), required=False)
        ini_col = pu.detect_column(fns, ("聲母", "initial"), required=False)
        fin_col = pu.detect_column(fns, ("韻母", "final"), required=False)
        tone_col = pu.detect_column(fns, ("聲調", "tone"), required=False)

        use_explicit = bool(ini_col and fin_col and tone_col and p_col not in ("音標", "ipa"))

        for r in rd:
            ch = (r.get(c_col) or "").strip()
            pron = (r.get(p_col) or "").strip()
            if len(ch) != 1 or not pron:
                continue
            if not include_simplified and form_col and (r.get(form_col) or "").strip() == "簡":
                continue
            if use_explicit:
                ini = (r.get(ini_col) or "").strip()
                fin = (r.get(fin_col) or "").strip()
                tone = (r.get(tone_col) or "").strip()
                if not fin and not tone:
                    ini, fin, tone = pu.split_syllable(pron, preset)
            else:
                ini, fin, tone = pu.split_syllable(pron, preset)
            rows.append((ch, ini, fin, tone, pron))
    return rows, c_col, p_col


def em_align(rows, lookup_gy):
    """3-round unsupervised EM to align each (char, reading) to its best Guangyun 音韻地位."""
    items = []
    for ch, ini, fin, tone, pron in rows:
        entries, via_var = lookup_gy(ch)
        if not entries:
            continue
        # Deduplicate identical positions for the same char
        uniq = {}
        for e in entries:
            if e["pos"] not in uniq:
                uniq[e["pos"]] = e
        cands = list(uniq.values())
        items.append((ch, ini, fin, tone, pron, cands, via_var))

    if not items:
        return []

    weights = [[1.0 / len(it[5])] * len(it[5]) for it in items]
    for _ in range(3):
        ci, cf, ct = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
        for (_, ini, fin, tone, _, cands, _), ws in zip(items, weights):
            for e, w in zip(cands, ws):
                ci[e["ini_ctx"]][ini] += w
                cf[e["fin_ctx"]][fin] += w
                ct[e["tone_ctx"]][tone] += w
        new_weights = []
        for _, ini, fin, tone, _, cands, _ in items:
            ws = []
            for e in cands:
                ki, kf, kt = e["ini_ctx"], e["fin_ctx"], e["tone_ctx"]
                pi = (ci[ki][ini] + 0.1) / (sum(ci[ki].values()) + 2.0)
                pf = (cf[kf][fin] + 0.1) / (sum(cf[kf].values()) + 5.0)
                pt = (ct[kt][tone] + 0.1) / (sum(ct[kt].values()) + 1.0)
                ws.append(pi * pf * pt)
            tot = sum(ws) or 1.0
            new_weights.append([w / tot for w in ws])
        weights = new_weights

    aligned = []
    for (ch, ini, fin, tone, pron, cands, via_var), ws in zip(items, weights):
        best_idx = max(range(len(cands)), key=lambda i: ws[i])
        aligned.append((ch, ini, fin, tone, pron, cands[best_idx], len(cands) == 1))
    return aligned


def detect_stop_to_nasal_map(aligned, preset):
    """Detect whether checked-tone finals pair systematically with nasal codas (e.g., b/d/g -> m/n/ng)."""
    stop_counts = Counter()
    nas_counts = Counter()
    # Match longest coda across both stop & nasal sets so '-ng' is never miscounted as stop '-g'
    all_codas = [(c, "nas") for c in preset["_nasal_codas"]] + [(c, "stop") for c in preset["_stop_codas"]]
    all_codas.sort(key=lambda x: len(x[0]), reverse=True)
    for _, _, fin, _, _, e, _ in aligned:
        if fin in preset["_syllabic"]:
            continue
        for c, kind in all_codas:
            if fin.endswith(c) and len(fin) > len(c):
                if kind == "nas":
                    nas_counts[c] += 1
                else:
                    stop_counts[c] += 1
                break

    if sum(stop_counts.values()) < 30:
        return {}, stop_counts, nas_counts

    # Build canonical mapping from observed stop codas to observed nasal codas
    nas_set = set(nas_counts.keys())
    velar_nas = "ŋ" if ("ŋ" in nas_set and "ng" not in nas_set) else "ng"
    cand_map = {
        "b": "m", "p": "m", "p̚": "m",
        "d": "n", "t": "n", "t̚": "n",
        "g": velar_nas, "k": velar_nas, "k̚": velar_nas,
    }
    mapping = {}
    for sc, cnt in stop_counts.items():
        if cnt < 5:
            continue
        target = cand_map.get(sc)
        if target and target in nas_set:
            mapping[sc] = target
    return mapping, stop_counts, nas_counts


def normalize_checked_final(fin: str, diao: str, stop_map: dict, nasal_codas: list) -> str:
    if diao != "入" or not stop_map:
        return fin
    for nc in nasal_codas:
        if fin.endswith(nc) and len(fin) > len(nc):
            return fin
    for sc in sorted(stop_map.keys(), key=len, reverse=True):
        if fin.endswith(sc) and len(fin) > len(sc):
            return fin[:-len(sc)] + stop_map[sc]
    return fin


def fmt_dist(counter: Counter, top_k: int = 3) -> str:
    tot = sum(counter.values())
    parts = []
    for val, n in counter.most_common(top_k):
        disp = val if val != "" else "∅"
        pct = 100.0 * n / tot if tot else 0.0
        parts.append(f"`{disp}` {n} ({pct:.0f}%)")
    return ", ".join(parts)


def build_report(aligned, total_rows: int, preset: dict, source_name: str,
                 pron_col: str, min_cell: int, strata_ratio: float, min_sec: int) -> str:
    out = []
    n_aligned = len(aligned)
    uniq_chars = len({x[0] for x in aligned})
    strict_1to1 = [x for x in aligned if x[6]]

    # Oracle ceiling by exact 音韻地位
    pos_dist = defaultdict(Counter)
    for _, ini, fin, tone, _, e, _ in aligned:
        pos_dist[e["pos"]][(ini, fin, tone)] += 1
    oracle1 = 100.0 * sum(c.most_common(1)[0][1] for c in pos_dist.values()) / n_aligned
    oracle2 = 100.0 * sum(sum(v for _, v in c.most_common(2)) for c in pos_dist.values()) / n_aligned

    # Tone majority regularity
    tone_by_ctx = defaultdict(Counter)
    for _, _, _, tone, _, e, _ in aligned:
        tone_by_ctx[(e["diao"], e["qz"])][tone] += 1
    tone_reg = 100.0 * sum(c.most_common(1)[0][1] for c in tone_by_ctx.values()) / n_aligned

    initials = sorted({x[1] for x in aligned})
    finals = sorted({x[2] for x in aligned})
    tones = sorted({x[3] for x in aligned})
    stop_map, stop_counts, nas_counts = detect_stop_to_nasal_map(aligned, preset)

    out.append(f"# Middle Chinese → Dialect Phonology Profile: `{source_name}`\n")
    out.append("## 0. Inventory & Data Regularity\n")
    out.append(f"- **Pronunciation column / preset**: `{pron_col}` / `{preset['name']}`")
    out.append(f"- **Rows loaded**: {total_rows:,} | **EM-aligned to Guangyun**: {n_aligned:,} ({uniq_chars:,} unique chars, {len(pos_dist):,} distinct `音韻地位`)")
    out.append(f"- **Theoretical `音韻地位` Oracle Ceiling**: Top-1 = **{oracle1:.1f}%**, Top-2 = **{oracle2:.1f}%** | **Tone regularity (`聲×清濁`)**: **{tone_reg:.1f}%**")
    if uniq_chars < 3000:
        out.append(f"- **Data warning**: Only {uniq_chars:,} Guangyun-matched characters (<3,000). Low-count cells should be cross-checked against phonological descriptions before adding rules.")
    if tone_reg < 75.0:
        out.append(f"- **Regularity warning**: Tone regularity is {tone_reg:.1f}% (<75%), suggesting heavy colloquial/borrowed strata or dictionary skew; verify major rules carefully.")
    out.append(f"- **Initials ({len(initials)})**: " + ", ".join(f"`{i or '∅'}`" for i in initials))
    out.append(f"- **Tones ({len(tones)})**: " + ", ".join(f"`{t}`" for t in tones))
    out.append(f"- **Finals ({len(finals)})**: " + ", ".join(f"`{f}`" for f in finals))
    out.append(f"- **Nasal codas**: {dict(nas_counts)} | **Stop codas**: {dict(stop_counts)}")
    if stop_map:
        pairs = ", ".join(f"`-{k}`→`-{v}`" for k, v in stop_map.items())
        out.append(f"- **Detected checked-coda pairing**: {pairs} (Section 4 normalizes checked finals back to nasal finals; apply reverse conversion for ``is`入聲` `` in Stage 2).")
    else:
        out.append("- **Detected checked-coda pairing**: None (stop codas absent or unpaired; checked tones kept distinct where needed).")

    # Section 1: Surface phonotactic hints (Stage 2 candidates)
    out.append("\n## 1. Surface Phonotactic Hints (Stage 2 Post-Processing Candidates)\n")
    fin_by_ini = defaultdict(Counter)
    ini_by_fin = defaultdict(Counter)
    ini_totals = Counter()
    for _, ini, fin, _, _, _, _ in aligned:
        fin_by_ini[ini][fin] += 1
        ini_by_fin[fin][ini] += 1
        ini_totals[ini] += 1

    # 1a. Finals restricted to a small subset of initials
    restricted_fins = []
    for fin, icnt in sorted(ini_by_fin.items()):
        tot = sum(icnt.values())
        if tot < 12:
            continue
        top4 = icnt.most_common(4)
        top4_share = sum(v for _, v in top4) / tot
        if len(icnt) <= 5 and top4_share >= 0.90:
            desc = ", ".join(f"`{k or '∅'}`:{v}" for k, v in icnt.most_common(5))
            restricted_fins.append(f"- Final `{fin}` (n={tot}): restricted almost entirely to {desc}")
    if restricted_fins:
        out.append("### Restricted-Distribution Finals")
        out.extend(restricted_fins)

    # 1b. Initials that disallow i- or u- medials
    no_i_med, no_u_med = [], []
    for ini, tot in sorted(ini_totals.items()):
        if tot < 30 or not ini:
            continue
        i_med = sum(v for f, v in fin_by_ini[ini].items() if re.match(r"^i[aeou]", f))
        u_med = sum(v for f, v in fin_by_ini[ini].items() if re.match(r"^u[aeio]", f))
        if i_med / tot < 0.02:
            no_i_med.append(f"`{ini}` ({i_med}/{tot})")
        if u_med / tot < 0.01:
            no_u_med.append(f"`{ini}` ({u_med}/{tot})")
    out.append("\n### Medial Compatibility Hints")
    if no_i_med:
        out.append("- **Initials rarely/never taking `iV` medials** (<2%): " + ", ".join(no_i_med))
    if no_u_med:
        out.append("- **Initials rarely/never taking `uV` medials** (<1%): " + ", ".join(no_u_med))

    # 1c. Syllabic nasals
    syl_pos = defaultdict(Counter)
    for _, ini, fin, _, _, e, _ in aligned:
        if fin in preset["_syllabic"]:
            syl_pos[fin][(e["mu"], e["deng"], e["yun"], e["diao"])] += 1
    if syl_pos:
        out.append("\n### Syllabic Nasals")
        for fin, pc in sorted(syl_pos.items()):
            top_p = ", ".join(f"{m}{d}{y}{t}:{n}" for (m, d, y, t), n in pc.most_common(5))
            out.append(f"- `{fin}` (n={sum(pc.values())}): {top_p}")

    # Collect candidate 文白 splits across all sections
    strata_candidates = []

    def check_stratum(kind: str, label: str, cnt: Counter):
        tot = sum(cnt.values())
        mc = cnt.most_common(2)
        if len(mc) >= 2 and mc[1][1] >= min_sec and (mc[1][1] / tot) >= strata_ratio:
            v1, n1 = mc[0]
            v2, n2 = mc[1]
            strata_candidates.append((n2, kind, label, f"`{v1 or '∅'}` {n1} ({100*n1/tot:.0f}%) vs `{v2 or '∅'}` {n2} ({100*n2/tot:.0f}%)"))

    # Section 2: Tones
    out.append("\n## 2. Tone Evolution (`聲 × 清濁`)\n")
    out.append("| 聲 | 清濁 | n | Distribution |")
    out.append("|---|---|---:|---|")
    for diao in ("平", "上", "去", "入"):
        for qz in ("全清", "次清", "全濁", "次濁"):
            cnt = tone_by_ctx.get((diao, qz))
            if not cnt:
                continue
            tot = sum(cnt.values())
            out.append(f"| {diao} | {qz} | {tot} | {fmt_dist(cnt)} |")
            check_stratum("聲調", f"{diao}聲 {qz}", cnt)

    # Section 3: Initials
    out.append("\n## 3. Initial Evolution (`組 × 母 × Key Context`)\n")
    out.append("| 組 | 母 | Context | n | Distribution |")
    out.append("|---|---|---|---:|---|")
    ini_tbl = defaultdict(Counter)
    for _, ini, _, _, _, e, _ in aligned:
        zu_lbl = e["zu"] or e["mu"]
        mu = e["mu"]
        if e["yin"] == "脣":
            ctx = "C類" if e["lei"] == "C" else "非C類"
        elif zu_lbl in ("見", "影"):
            hu_ch = e["hu"] or "中"
            ctx = f"{hu_ch}{e['deng']}"
        elif zu_lbl in ("知", "端") and mu in ("知", "徹", "澄", "泥", "孃"):
            ctx = f"{e['deng']}等"
        elif mu in ("來", "日", "以"):
            ctx = "三四等" if e["deng"] in ("三", "四") else "一二等"
        else:
            ctx = "all"
        ini_tbl[(zu_lbl, mu, ctx)][ini] += 1

    zu_rank = {z: i for i, z in enumerate(ZU_ORDER)}
    for (zu_lbl, mu, ctx) in sorted(ini_tbl.keys(), key=lambda k: (zu_rank.get(k[0], 99), k[1], k[2])):
        cnt = ini_tbl[(zu_lbl, mu, ctx)]
        tot = sum(cnt.values())
        if tot < min_cell:
            continue
        zu_disp = f"{zu_lbl}(組=null)" if zu_lbl in ("來", "日", "以") else f"{zu_lbl}組"
        out.append(f"| {zu_disp} | {mu}母 | {ctx} | {tot} | {fmt_dist(cnt)} |")
        check_stratum("聲母", f"{mu}母 {ctx}", cnt)

    # Section 4: Finals by 16 攝
    out.append("\n## 4. Final Evolution by 16 攝\n")
    if stop_map:
        out.append("_Checked-tone codas normalized back to their nasal counterparts (`-b/-d/-g` → `-m/-n/-ng` or `-p/-t/-k` → `-m/-n/-ng`)._\n")

    def group_initial_cat(e):
        if e["yin"] == "脣":
            return "脣音"
        if e["zu"] in ("知", "莊", "章"):
            return "知莊章"
        if e["zu"] in ("見", "影"):
            return "見影組"
        return "端精來泥日以"

    fin_cells = defaultdict(Counter)
    fin_by_yun = defaultdict(lambda: defaultdict(Counter))
    fin_by_shuru = defaultdict(lambda: defaultdict(Counter))
    for _, _, fin, _, _, e, _ in aligned:
        she = e["she"] or "?"
        nf = normalize_checked_final(fin, e["diao"], stop_map, preset["_nasal_codas"])
        hu = e["hu"] or "中立"
        gcat = group_initial_cat(e)
        key = (she, e["deng"], hu, gcat)
        fin_cells[key][nf] += 1
        fin_by_yun[key][e["yun"]][nf] += 1
        fin_by_shuru[key]["入" if e["diao"] == "入" else "舒"][nf] += 1

    for she in SHE_ORDER:
        keys = [k for k in sorted(fin_cells.keys()) if k[0] == she]
        if not keys:
            continue
        out.append(f"### {she}攝\n")
        out.append("| 等 | 呼 | 聲母類 | n | Distribution |")
        out.append("|---|---|---|---:|---|")
        for k in keys:
            _, deng, hu, gcat = k
            cnt = fin_cells[k]
            tot = sum(cnt.values())
            if tot < min_cell:
                continue
            out.append(f"| {deng}等 | {hu} | {gcat} | {tot} | {fmt_dist(cnt)} |")
            check_stratum("韻母", f"{she}攝 {deng}等 {hu} {gcat}", cnt)

            # Auto-subdivide by 韻 if mixed cell splits cleanly by rhyme
            top1_share = cnt.most_common(1)[0][1] / tot
            if tot >= 12 and top1_share < 0.78 and len(fin_by_yun[k]) > 1:
                yun_purity = sum(vc.most_common(1)[0][1] for vc in fin_by_yun[k].values()) / tot
                if yun_purity - top1_share >= 0.12:
                    for yun, vc in sorted(fin_by_yun[k].items()):
                        if sum(vc.values()) >= min_cell:
                            out.append(f"| ↳ `{yun}韻` | {hu} | {gcat} | {sum(vc.values())} | {fmt_dist(vc, 2)} |")

            # If coda-less dialect, also show 舒 vs 入 split when informative
            if not stop_map and tot >= 12 and len(fin_by_shuru[k]) == 2:
                sr_purity = sum(vc.most_common(1)[0][1] for vc in fin_by_shuru[k].values()) / tot
                if sr_purity - top1_share >= 0.12:
                    for sr, vc in sorted(fin_by_shuru[k].items()):
                        if sum(vc.values()) >= min_cell:
                            out.append(f"| ↳ `{sr}聲` | {hu} | {gcat} | {sum(vc.values())} | {fmt_dist(vc, 2)} |")
        out.append("")

    # Section 5: Candidate 文白雙層 splits
    out.append("## 5. Candidate Systematic 文/白 Strata Splits\n")
    out.append(f"Cells where the 2nd reading has count ≥ {min_sec} and share ≥ {100*strata_ratio:.0f}% (candidates for `文讀` vs `白讀` options):\n")
    out.append("| Dim | Phonological Context | Top-1 vs Top-2 |")
    out.append("|---|---|---|")
    for _, kind, label, desc in sorted(strata_candidates, key=lambda x: -x[0])[:35]:
        out.append(f"| {kind} | {label} | {desc} |")

    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", type=Path, required=True, help="Dialect character pronunciation table TSV")
    ap.add_argument("--preset", default="ipa_generic", help="Preset name or path to preset JSON")
    ap.add_argument("--data-dir", type=Path, default=None, help="Directory with 廣韻.csv & yitizi.txt")
    ap.add_argument("--char-col", default=None, help="Override character column name")
    ap.add_argument("--pron-col", default=None, help="Override pronunciation column name")
    ap.add_argument("--include-simplified", action="store_true", help="Include rows marked 字形=簡")
    ap.add_argument("--min-cell", type=int, default=3, help="Minimum tokens to show a table cell (default: 3)")
    ap.add_argument("--strata-ratio", type=float, default=0.22, help="Min secondary share to flag 文/白 split (default: 0.22)")
    ap.add_argument("--min-sec", type=int, default=6, help="Min secondary token count to flag 文/白 split (default: 6)")
    ap.add_argument("--out", type=Path, default=None, help="Output Markdown path (prints to stdout if omitted)")
    args = ap.parse_args()

    preset = pu.load_preset(args.preset)
    data_dir = pu.resolve_data_dir(args.data_dir)
    variants = pu.load_variants(data_dir)
    _, lookup_gy = pu.load_guangyun(data_dir, variants)

    rows, _, p_col = load_char_rows(
        args.input, preset, args.char_col, args.pron_col, args.include_simplified
    )
    aligned = em_align(rows, lookup_gy)
    if not aligned:
        print("[error] Zero rows matched Guangyun entries.", file=sys.stderr)
        sys.exit(1)

    report = build_report(
        aligned, len(rows), preset, args.input.name, p_col,
        args.min_cell, args.strata_ratio, args.min_sec
    )
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
        print(f"[ok] Wrote phonology profile to {args.out} ({len(aligned):,} EM-aligned rows)")
    else:
        print(report)


if __name__ == "__main__":
    main()
