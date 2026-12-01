#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generalized 5-engine anomaly auditor for Sinitic dialect character tables.

Engines:
  1. Unsupervised 3-round Guangyun (Middle Chinese) EM -> P(initial|MC), P(final|MC), P(tone|MC)
     computing 3-dimensional Surprisal + same-xiaoyun consensus.
  2. Unsupervised cross-dialect alignment against sister TSVs / MCPDict tables (no hardcoded rules).
  3. Tier 1A: Single-step OCR phonetic transition detector (aspiration / tone / confusable edits).
  4. Tier 1B: 28x28 bitmap visual similarity x missing-homophone recall (catches OCR wrong Hanzi).
  5. Tier 2 (hapax high-surprisal) & Tier 3 (Guangyun + sister double-veto) + coverage holes.

Usage:
  python3 audit_char_table.py --input dialect.tsv --preset ipa_generic --out audit.tsv
"""

import argparse
import csv
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SKILL_DIR.parent.parent
sys.path.insert(0, str(REPO_ROOT / "shared"))
import phon_utils as pu

FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Songti.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "C:/Windows/Fonts/simsun.ttc",
]


def load_target_rows(path: Path, preset: dict, char_col=None, pron_col=None, form_col=None):
    rows = []
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        fns = reader.fieldnames or []
        c_col = pu.detect_column(fns, (char_col,)) if char_col else pu.detect_column(fns, ("#字", "字", "char", "hanzi", "#char"))
        p_col = pu.detect_column(fns, (pron_col,)) if pron_col else pu.detect_column(fns, ("客拼", "粵拼", "臺羅", "拼音", "讀音", "音標", "pron", "ipa", "reading"))
        fm_col = form_col or pu.detect_column(fns, ("字形", "script", "form"), required=False)
        src_col = pu.detect_column(fns, ("來源", "source"), required=False)
        note_col = pu.detect_column(fns, ("註釋", "注釋", "note"), required=False)

        for r in reader:
            ch = (r.get(c_col) or "").strip()
            pron = (r.get(p_col) or "").strip()
            if not ch or len(ch) != 1 or not pron:
                continue
            # If dual Traditional/Simplified table, audit Traditional/Common rows to avoid double counting
            if fm_col and r.get(fm_col) == "簡":
                continue
            ini, fin, tone = pu.split_syllable(pron, preset)
            rows.append({
                "char": ch, "pron": pron, "ini": ini, "fin": fin, "tone": tone,
                "coda": pu.coda_of(fin, preset),
                "source": (r.get(src_col) or "") if src_col else "",
                "note": (r.get(note_col) or "") if note_col else "",
            })
    return rows


def train_gy_em(rows: list, gy_lookup):
    """Unsupervised 3-round EM learning P(ini|MC), P(fin|MC), P(tone|MC) directly from the table."""
    linked = []
    for r in rows:
        gys, _ = gy_lookup(r["char"])
        if gys:
            linked.append((r, gys))
    if not linked:
        raise ValueError("No characters in input table matched Guangyun. Check encoding / Traditional Hanzi.")

    weights = [[1.0 / len(gys)] * len(gys) for _, gys in linked]
    for _ in range(3):
        c_ini_ctx, c_ini_mu = defaultdict(Counter), defaultdict(Counter)
        c_fin_ctx, c_fin_b1, c_fin_b2 = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
        c_tone = defaultdict(Counter)
        all_ini, all_fin, all_tone = Counter(), Counter(), Counter()

        for (r, gys), ws in zip(linked, weights):
            ini, fin, tone = r["ini"], r["fin"], r["tone"]
            for g, w in zip(gys, ws):
                c_ini_ctx[g["ini_ctx"]][ini] += w
                c_ini_mu[g["mu"]][ini] += w
                c_fin_ctx[g["fin_ctx"]][fin] += w
                c_fin_b1[g["fin_back"]][fin] += w
                c_fin_b2[g["fin_back2"]][fin] += w
                c_tone[g["tone_ctx"]][tone] += w
                all_ini[ini] += w
                all_fin[fin] += w
                all_tone[tone] += w

        n_ini_v = max(len(all_ini), 1)
        n_fin_v = max(len(all_fin), 1)
        n_tone_v = max(len(all_tone), 1)

        def p_ini(g, ini):
            tot1 = sum(c_ini_ctx[g["ini_ctx"]].values())
            p1 = (c_ini_ctx[g["ini_ctx"]][ini] + 0.05) / (tot1 + 0.05 * n_ini_v)
            tot2 = sum(c_ini_mu[g["mu"]].values())
            p2 = (c_ini_mu[g["mu"]][ini] + 0.05) / (tot2 + 0.05 * n_ini_v)
            lam = tot1 / (tot1 + 3.0)
            return lam * p1 + (1.0 - lam) * p2

        def p_fin(g, fin):
            tot1 = sum(c_fin_ctx[g["fin_ctx"]].values())
            p1 = (c_fin_ctx[g["fin_ctx"]][fin] + 0.03) / (tot1 + 0.03 * n_fin_v)
            tot2 = sum(c_fin_b1[g["fin_back"]].values())
            p2 = (c_fin_b1[g["fin_back"]][fin] + 0.03) / (tot2 + 0.03 * n_fin_v)
            tot3 = sum(c_fin_b2[g["fin_back2"]].values())
            p3 = (c_fin_b2[g["fin_back2"]][fin] + 0.03) / (tot3 + 0.03 * n_fin_v)
            l1, l2 = tot1 / (tot1 + 4.0), tot2 / (tot2 + 4.0)
            return l1 * p1 + (1.0 - l1) * (l2 * p2 + (1.0 - l2) * p3)

        def p_tone(g, tone):
            tot = sum(c_tone[g["tone_ctx"]].values())
            return (c_tone[g["tone_ctx"]][tone] + 0.05) / (tot + 0.05 * n_tone_v)

        new_weights = []
        for r, gys in linked:
            ps = [p_ini(g, r["ini"]) * p_fin(g, r["fin"]) * p_tone(g, r["tone"]) for g in gys]
            s = sum(ps) or 1e-30
            new_weights.append([x / s for x in ps])
        weights = new_weights

    return {
        "p_ini": p_ini, "p_fin": p_fin, "p_tone": p_tone,
        "inis": set(all_ini), "fins": set(all_fin), "tones": set(all_tone),
    }


def score_entry(model: dict, gys: list, ini: str, fin: str, tone: str):
    best = None
    for g in gys:
        si = -math.log(max(model["p_ini"](g, ini), 1e-12))
        sf = -math.log(max(model["p_fin"](g, fin), 1e-12))
        st = -math.log(max(model["p_tone"](g, tone), 1e-12))
        tot = si + sf + st
        if best is None or tot < best[0]:
            best = (tot, si, sf, st, g)
    return best


def load_ref_dialects(ref_dir: Path, ref_preset: dict, exclude_stem: str = ""):
    """Load sister dialect TSVs (2-column MCPDict style OR standard char tables) from ref_dir."""
    dialects, char_freq = {}, Counter()
    if not ref_dir or not ref_dir.exists():
        return dialects, char_freq
    for p in sorted(ref_dir.glob("*.tsv")):
        if p.stem.startswith("_") or p.stem == exclude_stem:
            continue
        d = defaultdict(list)
        lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
        if not lines:
            continue
        # Detect whether headered TSV or raw MCPDict 2-col TSV
        first = lines[0].split("\t")
        if any(k in first for k in ("#字", "字", "char")):
            with p.open(encoding="utf-8", newline="") as f:
                rd = csv.DictReader(f, delimiter="\t")
                c_col = pu.detect_column(rd.fieldnames, ("#字", "字", "char"))
                p_col = pu.detect_column(rd.fieldnames, ("音標", "客拼", "粵拼", "臺羅", "拼音", "pron", "ipa"))
                for r in rd:
                    ch, pr = (r.get(c_col) or "").strip(), (r.get(p_col) or "").strip()
                    if len(ch) == 1 and pr:
                        ini, fin, tone = pu.split_syllable(pr, ref_preset)
                        d[ch].append((ini, fin, pu.coda_of(fin, ref_preset), tone))
        else:
            for line in lines:
                if not line or line.startswith("#"):
                    continue
                parts = line.split("\t")
                if len(parts) < 2 or len(parts[0]) != 1 or parts[0] == "□":
                    continue
                ini, fin, tone = pu.split_syllable(parts[1], ref_preset)
                if tone or fin:
                    d[parts[0]].append((ini, fin, pu.coda_of(fin, ref_preset), tone))
        if len(d) >= 300:
            dialects[p.stem] = d
            for ch in d:
                char_freq[ch] += 1
    return dialects, char_freq


def build_ref_predictor(rows: list, ref_dialects: dict):
    tgt_by_char = defaultdict(list)
    for r in rows:
        tgt_by_char[r["char"]].append((r["ini"], r["coda"], r["tone"]))

    maps = {}
    for name, rdict in ref_dialects.items():
        ini_c, coda_c, tone_c = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
        shared = 0
        for ch, tlist in tgt_by_char.items():
            if ch in rdict and len(tlist) == 1 and len(rdict[ch]) == 1:
                shared += 1
                ti, tc, tt = tlist[0]
                ri, _, rc, rt = rdict[ch][0]
                ini_c[ri][ti] += 1
                coda_c[rc][tc] += 1
                tone_c[rt][tt] += 1
        if shared < 150:
            continue

        def to_plausible(cmap):
            out = {}
            for rk, ctr in cmap.items():
                tot = sum(ctr.values())
                if tot >= 5:
                    out[rk] = {tk: cnt / tot for tk, cnt in ctr.items() if cnt / tot >= 0.06 or cnt >= 12}
            return out

        maps[name] = (to_plausible(ini_c), to_plausible(coda_c), to_plausible(tone_c))

    def eval_char(ch, ti, tc, tt):
        n_ref = ini_ok = coda_ok = tone_ok = all_ok = 0
        for name, (im, cm, tm) in maps.items():
            rlist = ref_dialects[name].get(ch)
            if not rlist:
                continue
            n_ref += 1
            ini_ok += int(any(ti in im.get(ri, {}) for ri, _, _, _ in rlist))
            coda_ok += int(any(tc in cm.get(rc, {}) for _, _, rc, _ in rlist))
            tone_ok += int(any(tt in tm.get(rt, {}) for _, _, _, rt in rlist))
            all_ok += int(any((ti in im.get(ri, {})) and (tc in cm.get(rc, {})) and (tt in tm.get(rt, {}))
                              for ri, _, rc, rt in rlist))
        return n_ref, ini_ok, coda_ok, tone_ok, all_ok

    return len(maps), eval_char


def tone_coda_legal(fin, tone, preset):
    """Avoid suggesting phonotactically illegal tone transitions (e.g. checked tone on nasal/open coda)."""
    tr = preset.get("tone_rules", {})
    checked = set(tr.get("checked_tones", []))
    non_checked = set(
        tr.get("ping_yin", []) + tr.get("ping_yang", []) +
        tr.get("shang_yin", []) + tr.get("shang_yang", []) +
        tr.get("qu_yin", []) + tr.get("qu_yang", [])
    )
    # Only enforce when dialect separates checked tone numbers from non-checked ones (e.g. Hakka 7/8, Minnan 4/8)
    exclusive_checked = checked - non_checked
    if not exclusive_checked:
        return True
    is_stop = pu.coda_of(fin, preset).startswith("stop_")
    if is_stop and tone in non_checked and tone not in checked:
        return False
    if not is_stop and tone in exclusive_checked:
        return False
    return True


def confusable_edits(ini, fin, tone, valid_inis, valid_fins, valid_tones, preset):
    cands = []
    for a, b in preset.get("aspiration_pairs", []):
        if ini == a and b in valid_inis:
            cands.append(("送氣翻轉", b, fin, tone))
        elif ini == b and a in valid_inis:
            cands.append(("送氣翻轉", a, fin, tone))
    for t in sorted(valid_tones):
        if t != tone and tone_coda_legal(fin, t, preset):
            cands.append(("調類翻轉", ini, fin, t))
    for a, b in preset.get("confusable_initials", []):
        if ini == a and b in valid_inis:
            cands.append(("聲母形近", b, fin, tone))
        elif ini == b and a in valid_inis:
            cands.append(("聲母形近", a, fin, tone))
    for a, b in preset.get("confusable_codas", []):
        if fin.endswith(a):
            nf = fin[: -len(a)] + b
            if nf in valid_fins and tone_coda_legal(nf, tone, preset):
                cands.append(("韻尾形近", ini, nf, tone))
        if fin.endswith(b):
            nf = fin[: -len(b)] + a
            if nf in valid_fins and tone_coda_legal(nf, tone, preset):
                cands.append(("韻尾形近", ini, nf, tone))
    for a, b in preset.get("confusable_vowels", []):
        if a in fin and (nf := fin.replace(a, b, 1)) != fin and nf in valid_fins and tone_coda_legal(nf, tone, preset):
            cands.append(("韻腹形近", ini, nf, tone))
        if b in fin and (nf := fin.replace(b, a, 1)) != fin and nf in valid_fins and tone_coda_legal(nf, tone, preset):
            cands.append(("韻腹形近", ini, nf, tone))
    return cands


FONT_PROBE = "東國語音韻學廣韻方言"


def pick_face(path, np, Image, ImageDraw, ImageFont, max_faces=8):
    """Return the face that actually renders CJK glyphs, or None.

    .ttc collections expose several faces and index 0 is often one without CJK
    coverage: every bitmap comes out blank, every similarity collapses to 0.0,
    and Tier 1B silently never fires while still reporting visual=True.
    """
    best, best_hits, misses = None, 0, 0
    for idx in range(max_faces):
        try:
            font = ImageFont.truetype(str(path), 24, index=idx)
        except Exception:
            misses += 1
            if misses >= 2:
                break
            continue
        misses = 0
        hits = 0
        for ch in FONT_PROBE:
            img = Image.new("L", (28, 28), 0)
            ImageDraw.Draw(img).text((2, 1), ch, fill=255, font=font)
            if float(np.linalg.norm(np.asarray(img, dtype=np.float32) / 255.0)) >= 1e-6:
                hits += 1
        if hits > best_hits:
            best, best_hits = font, hits
        if hits == len(FONT_PROBE):
            break
    return best if best_hits >= max(2, len(FONT_PROBE) // 2) else None


class VisualMatcher:
    def __init__(self, enabled=True, font_path=None):
        self.enabled = False
        self.cache = {}
        if not enabled:
            return
        try:
            import numpy as np
            from PIL import Image, ImageDraw, ImageFont
            fp = font_path or next((p for p in FONT_CANDIDATES if Path(p).exists()), None)
            if not fp:
                return
            self.np = np
            self.Image, self.ImageDraw = Image, ImageDraw
            self.font = pick_face(fp, np, Image, ImageDraw, ImageFont)
            if self.font is None:
                return
            self.enabled = True
        except Exception:
            self.enabled = False

    def vec(self, ch):
        if ch in self.cache:
            return self.cache[ch]
        img = self.Image.new("L", (28, 28), 0)
        self.ImageDraw.Draw(img).text((2, 1), ch, fill=255, font=self.font)
        arr = self.np.asarray(img, dtype=self.np.float32) / 255.0
        norm = float(self.np.linalg.norm(arr))
        self.cache[ch] = None if norm < 1e-6 else (arr / norm)
        return self.cache[ch]

    def sim(self, c1, c2):
        if not self.enabled:
            return 0.0
        a, b = self.vec(c1), self.vec(c2)
        if a is None or b is None:
            return 0.0
        np = self.np
        best = float(np.sum(a * b))
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            s = float(np.sum(np.roll(np.roll(a, dx, axis=0), dy, axis=1) * b))
            if s > best:
                best = s
        return best


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True, type=Path, help="Input dialect character table TSV")
    ap.add_argument("--preset", default="ipa_generic", help="Built-in preset name or custom JSON path")
    ap.add_argument("--data-dir", type=Path, default=None, help="Directory with 廣韻.csv & yitizi.txt")
    ap.add_argument("--ref-dir", type=Path, default=None, help="Optional directory of sister dialect TSVs / MCPDict")
    ap.add_argument("--ref-preset", default="ipa_generic", help="Preset for sister dialect TSVs (default: ipa_generic)")
    ap.add_argument("--char-col", default=None, help="Override character column name")
    ap.add_argument("--pron-col", default=None, help="Override pronunciation column name")
    ap.add_argument("--out", type=Path, default=None, help="Output anomaly audit TSV")
    ap.add_argument("--holes", type=Path, default=None, help="Output coverage holes TSV (requires --ref-dir)")
    ap.add_argument("--no-visual", action="store_true", help="Disable 28x28 visual similarity engine")
    ap.add_argument("--font", type=Path, default=None, help="Custom CJK Songti/Ming font for Tier 1B visual recall")
    args = ap.parse_args()
    if args.holes and not args.ref_dir:
        ap.error(
            "--holes requires --ref-dir: coverage holes are computed from sister-dialect "
            "coverage, and no reference data is loaded without --ref-dir."
        )

    preset = pu.load_preset(args.preset)
    data_dir = pu.resolve_data_dir(args.data_dir)
    variants = pu.load_variants(data_dir)
    char_gy, gy_lookup = pu.load_guangyun(data_dir, variants)
    rows = load_target_rows(args.input, preset, args.char_col, args.pron_col)
    model = train_gy_em(rows, gy_lookup)

    ref_preset = pu.load_preset(args.ref_preset)
    ref_dialects, ref_char_freq = load_ref_dialects(args.ref_dir, ref_preset, exclude_stem=args.input.stem)
    if args.holes and not ref_char_freq:
        ap.error(
            f"--holes: no usable sister-dialect rows loaded from {args.ref_dir} "
            f"(expected 2-column MCPDict-style or standard character-table TSVs in that directory)."
        )
    n_ref_d, ref_eval = build_ref_predictor(rows, ref_dialects)
    vis = VisualMatcher(enabled=not args.no_visual, font_path=args.font)

    syl_cnt = Counter(r["pron"] for r in rows)
    present_pairs = {(r["char"], r["pron"]) for r in rows}
    present_chars = {r["char"] for r in rows}
    xy_readings = defaultdict(Counter)
    for r in rows:
        gys, _ = gy_lookup(r["char"])
        for g in gys:
            xy_readings[g["xy"]][r["pron"]] += 1

    # Candidate pool for Tier 1B visual homophone recall
    cand_pool = [ch for ch in char_gy if (not ref_char_freq or ref_char_freq[ch] >= 2)]
    if len(cand_pool) > 8000:
        cand_pool = sorted(cand_pool, key=lambda c: -ref_char_freq[c])[:8000]
    pron_cache = {}

    def missing_homophones(ini, fin, tone, pron):
        if pron in pron_cache:
            return pron_cache[pron]
        out = []
        for ch in cand_pool:
            if (ch, pron) in present_pairs:
                continue
            sc = score_entry(model, char_gy[ch], ini, fin, tone)
            if sc[0] <= 3.6 and sc[1] <= 1.8 and sc[2] <= 2.2 and sc[3] <= 1.2:
                out.append((sc[0], ch, sc[4]["pos"]))
        out.sort()
        pron_cache[pron] = out[:150]
        return pron_cache[pron]

    audit_rows = []
    counts = Counter()

    for r in rows:
        ch, pron, ini, fin, tone = r["char"], r["pron"], r["ini"], r["fin"], r["tone"]
        gys, _ = gy_lookup(ch)
        n_ref, i_ok, c_ok, t_ok, a_ok = ref_eval(ch, ini, r["coda"], tone)
        ref_str = f"{a_ok}/{n_ref} (i{i_ok} c{c_ok} t{t_ok})" if n_ref else "無參考"

        if not gys:
            if syl_cnt[pron] == 1 and n_ref >= 5 and a_ok == 0:
                counts["Tier2_孤島音節"] += 1
                audit_rows.append(("Tier2", "孤島音節", ch, pron, "", "非廣韻", "10.0", ref_str, r["source"], r["note"]))
            continue

        tot, si, sf, st, best_g = score_entry(model, gys, ini, fin, tone)

        # Tier 1A: Single-step OCR phonetic transition
        if tot >= 6.5:
            best_edit = None
            for kind, ni, nf, nt in confusable_edits(ini, fin, tone, model["inis"], model["fins"], model["tones"], preset):
                ntot, _, _, _, ng = score_entry(model, gys, ni, nf, nt)
                gain = tot - ntot
                if gain >= 4.5 and ntot <= 4.0:
                    nn_ref, _, _, _, na_ok = ref_eval(ch, ni, pu.coda_of(nf, preset), nt)
                    if nn_ref == 0 or (na_ok > a_ok and na_ok / nn_ref >= 0.4):
                        if best_edit is None or gain > best_edit[0]:
                            best_edit = (gain, kind, ni + nf + nt, ntot, f"{a_ok}->{na_ok}/{nn_ref}", ng["pos"])
            if best_edit:
                counts["Tier1A_OCR音標躍遷"] += 1
                audit_rows.append((
                    "Tier1A", f"OCR躍遷·{best_edit[1]}", ch, pron,
                    f"改音 {best_edit[2]} (Δ={best_edit[0]:.1f})", best_edit[5],
                    f"{tot:.1f}->{best_edit[3]:.1f}", best_edit[4], r["source"], r["note"],
                ))

        # Tier 1B: 28x28 visual similarity x missing homophone recall
        if vis.enabled and tot >= 9.0 and si >= 2.8 and sf >= 2.8 and (n_ref == 0 or a_ok / max(n_ref, 1) <= 0.1):
            best_vis = None
            for _, c_cand, c_pos in missing_homophones(ini, fin, tone, pron):
                if c_cand == ch:
                    continue
                vsim = vis.sim(ch, c_cand)
                if vsim >= 0.65 and (best_vis is None or vsim > best_vis[0]):
                    best_vis = (vsim, c_cand, c_pos)
            if best_vis:
                counts["Tier1B_視覺形近錯字"] += 1
                audit_rows.append((
                    "Tier1B", "視覺形近反查", ch, pron,
                    f"疑為「{best_vis[1]}」(sim={best_vis[0]:.2f}, {best_vis[2]})", best_g["pos"],
                    f"{tot:.1f}", ref_str, r["source"], r["note"],
                ))

        # Tier 2: Hapax high-surprisal syllable
        if syl_cnt[pron] == 1 and tot >= 7.5:
            counts["Tier2_孤島音節"] += 1
            audit_rows.append(("Tier2", "孤島音節", ch, pron, "", best_g["pos"], f"{tot:.1f}", ref_str, r["source"], r["note"]))
        elif tot >= 7.5:
            # Tier 2b: same surprisal bar, but the syllable is common enough that
            # Tier 2 skips it. Whole-syllable substitutions land here and were
            # previously dropped without a trace.
            counts["Tier2b_常見音節高驚奇"] += 1
            audit_rows.append(("Tier2b", "高驚奇·常見音節", ch, pron, "", best_g["pos"], f"{tot:.1f}", ref_str, r["source"], r["note"]))

        # Tier 3: Guangyun + sister double veto
        if tot >= 9.5 and n_ref >= 5 and a_ok == 0 and (i_ok / n_ref <= 0.15 or c_ok / n_ref <= 0.15):
            xy_top = xy_readings[best_g["xy"]].most_common(1)
            xy_note = f"同小韻主讀 {xy_top[0][0]}({xy_top[0][1]})" if xy_top and xy_top[0][0] != pron and xy_top[0][1] >= 2 else ""
            counts["Tier3_廣韻姊妹雙否"] += 1
            audit_rows.append((
                "Tier3", "廣韻+姊妹雙否", ch, pron, xy_note, best_g["pos"],
                f"{tot:.1f} (i{si:.1f}/f{sf:.1f}/t{st:.1f})", ref_str, r["source"], r["note"],
            ))

    tier_ord = {"Tier1A": 0, "Tier1B": 1, "Tier2": 2, "Tier2b": 3, "Tier3": 4}
    audit_rows.sort(key=lambda x: (tier_ord[x[0]], -float(x[6].split("-")[0].split()[0])))

    print(f"=== {args.input.name} ({len(rows):,} rows, preset={preset['name']}, refs={n_ref_d}, visual={vis.enabled}) ===")
    print(f"  Tier1A={counts['Tier1A_OCR音標躍遷']}  Tier1B={counts['Tier1B_視覺形近錯字']}  "
          f"Tier2={counts['Tier2_孤島音節']}  Tier2b={counts['Tier2b_常見音節高驚奇']}  "
          f"Tier3={counts['Tier3_廣韻姊妹雙否']}  Total={len(audit_rows)}")
    for row in audit_rows[:10]:
        print("  ", " | ".join(row[:7]))

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter="\t", lineterminator="\n")
            w.writerow(["等級", "引擎", "字", "原讀音", "建議", "廣韻地位", "驚奇度", "姊妹點佐證", "來源", "註釋"])
            w.writerows(audit_rows)
        print(f"Wrote {args.out}")

    if args.holes and ref_char_freq:
        thresh = max(3, int(len(ref_dialects) * 0.6))
        holes = sorted(
            (ref_char_freq[ch], ch) for ch in ref_char_freq
            if ref_char_freq[ch] >= thresh and ch not in present_chars
        )[::-1]
        args.holes.parent.mkdir(parents=True, exist_ok=True)
        with args.holes.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter="\t", lineterminator="\n")
            w.writerow(["缺字", "UCODE", "姊妹點覆蓋數"])
            for cnt, ch in holes:
                w.writerow([ch, f"U+{ord(ch):04X}", str(cnt)])
        print(f"Wrote {args.holes} ({len(holes)} coverage holes)")


if __name__ == "__main__":
    main()
