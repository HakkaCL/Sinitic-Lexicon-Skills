#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generalized 5-engine polyphone disambiguator & free-variant expander for Sinitic word tables.

Cascade order:
  E0  Deterministic locks (monophonic chars, explicit inline/locked positions, single-homograph free variants)
  E1  Sister-dialect word-table 3D phonological projection
  E2  Within-dialect locked 2-char subword & unanimous bigram bootstrap
  E4  Guangyun 16-she x Mandarin phrases_dict polyphone bridge (strict phrase-gated)
  E3  Dictionary homograph frequency dominance prior (>= 10:1)

Usage:
  python3 disambig_words.py --chars chars.tsv --words raw_words.tsv --preset hakka_taiwan \
      --sister-words hk.tsv meixian.tsv --expand-free-variants --out out.tsv --todo todo.tsv
"""

import argparse
import csv
import itertools
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SKILL_DIR.parent.parent
sys.path.insert(0, str(REPO_ROOT / "shared"))
import phon_utils as pu

try:
    import opencc
    _T2S = opencc.OpenCC("t2s")
except Exception:
    _T2S = None

try:
    from pypinyin.phrases_dict import phrases_dict as _MAND_PHRASES
except Exception:
    _MAND_PHRASES = None

MAX_FV_EXPANSIONS = 16
DEFAULT_E4_SKIP = set("倒其着得唔係嘅个個介了過幾乘")


def load_char_lexicon(path: Path):
    """Load char table with optional homograph_id (同形組) & word_count (收詞數) columns."""
    char_prons = defaultdict(list)          # ch -> ordered unique prons
    char_homs = defaultdict(lambda: defaultdict(list))  # ch -> hom_id -> ordered prons
    char_hom_wcnt = defaultdict(Counter)    # ch -> pron -> word_count

    with path.open(encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f, delimiter="\t")
        fns = rd.fieldnames or []
        c_col = pu.detect_column(fns, ("#字", "字", "char", "#char"))
        p_col = pu.detect_column(fns, ("客拼", "粵拼", "臺羅", "拼音", "讀音", "音標", "pron", "ipa"))
        fm_col = pu.detect_column(fns, ("字形", "script"), required=False)
        hom_col = pu.detect_column(fns, ("同形組", "homograph", "homograph_id", "義項組"), required=False)
        cnt_col = pu.detect_column(fns, ("收詞數", "word_count", "freq", "詞頻"), required=False)

        for idx, r in enumerate(rd):
            ch = (r.get(c_col) or "").strip()
            pr = (r.get(p_col) or "").strip()
            if len(ch) != 1 or not pr:
                continue
            if fm_col and r.get(fm_col) == "簡":
                continue
            if pr not in char_prons[ch]:
                char_prons[ch].append(pr)
            hid = (r.get(hom_col) or "").strip() if hom_col else f"h{idx}"
            if pr not in char_homs[ch][hid]:
                char_homs[ch][hid].append(pr)
            if cnt_col and (r.get(cnt_col) or "").strip().isdigit():
                char_hom_wcnt[ch][pr] += int(r[cnt_col].strip())

    char_hom_lists = {ch: list(hmap.values()) for ch, hmap in char_homs.items()}
    char_cat = {}
    for ch, ps in char_prons.items():
        if len(ps) <= 1:
            char_cat[ch] = "mono"
        elif len(char_hom_lists[ch]) == 1:
            char_cat[ch] = "free_var"
        else:
            char_cat[ch] = "true_poly"
    return char_prons, char_hom_lists, char_cat, char_hom_wcnt, hom_col is not None


def load_sister_word_tables(paths: list, preset: dict):
    sister = defaultdict(list)
    for i, p in enumerate(paths or []):
        wt = max(0.5, 1.0 - 0.08 * i)
        with Path(p).open(encoding="utf-8", newline="") as f:
            rd = csv.DictReader(f, delimiter="\t")
            fns = rd.fieldnames or []
            w_col = pu.detect_column(fns, ("#詞", "詞", "word", "#word"))
            p_col = pu.detect_column(fns, ("客拼", "粵拼", "臺羅", "拼音", "讀音", "音標", "pron", "ipa"))
            for r in rd:
                w = (r.get(w_col) or "").strip()
                pr = (r.get(p_col) or "").strip()
                syls = pr.split()
                hz = pu.HANZI_RE.findall(w)
                if hz and len(hz) == len(syls):
                    sister["".join(hz)].append((Path(p).stem, wt, syls))
    return sister


def expand_free_variants(hanzi_chars: list, pos_options: list):
    """Expand Cartesian product of free-variant lists while synchronizing repeated characters."""
    groups, seen = [], {}
    for idx, (ch, opts) in enumerate(zip(hanzi_chars, pos_options)):
        key = (ch, tuple(opts))
        if len(opts) > 1 and key in seen:
            groups[seen[key]][0].append(idx)
        else:
            if len(opts) > 1:
                seen[key] = len(groups)
            groups.append(([idx], list(opts)))

    prod = 1
    for _, opts in groups:
        prod *= len(opts)

    n = len(hanzi_chars)
    out = []
    if prod <= MAX_FV_EXPANSIONS:
        for choice in itertools.product(*(opts for _, opts in groups)):
            arr, is_prim = [""] * n, True
            for (idxs, opts), val in zip(groups, choice):
                if val != opts[0]:
                    is_prim = False
                for i in idxs:
                    arr[i] = val
            out.append((tuple(arr), is_prim))
    else:
        base = [""] * n
        for idxs, opts in groups:
            for i in idxs:
                base[i] = opts[0]
        out.append((tuple(base), True))
        for idxs, opts in groups:
            for val in opts[1:]:
                arr = list(base)
                for i in idxs:
                    arr[i] = val
                out.append((tuple(arr), False))
    return out


class PolyphoneDisambiguator:
    def __init__(self, preset, char_prons, char_hom_lists, char_cat, char_hom_wcnt,
                 sister_words=None, gy_lookup=None, prior_ratio=10.0, e4_skip=None):
        self.preset = preset
        self.char_prons = char_prons
        self.char_hom_lists = char_hom_lists
        self.char_cat = char_cat
        self.char_hom_wcnt = char_hom_wcnt
        self.sister_words = sister_words or {}
        self.gy_lookup = gy_lookup
        self.prior_ratio = prior_ratio
        self.e4_skip = e4_skip if e4_skip is not None else DEFAULT_E4_SKIP
        self.locked_2char = defaultdict(set)
        self.bigram_L = defaultdict(Counter)
        self.bigram_R = defaultdict(Counter)

    def fit_e2_bootstrap(self, locked_items):
        """Learn 2-char subword & bigram collocations from E0-locked positions: iterable of (w_clean, idx, char, pron)."""
        for w_clean, idx, ch, pr in locked_items:
            if self.char_cat.get(ch) != "true_poly" or pr not in self.char_prons.get(ch, []):
                continue
            if len(w_clean) == 2:
                self.locked_2char[(w_clean, idx)].add(pr)
            if idx > 0:
                self.bigram_L[(w_clean[idx - 1], ch)][pr] += 1
            if idx + 1 < len(w_clean):
                self.bigram_R[(ch, w_clean[idx + 1])][pr] += 1

    def run_e1(self, w_clean: str, idx: int, cands: list):
        entries = self.sister_words.get(w_clean)
        if not entries:
            return None
        tot = defaultdict(float)
        for _, wt, syls in entries:
            if idx >= len(syls):
                continue
            for c in cands:
                tot[c] += wt * pu.phon_sim(c, syls[idx], self.preset)
        if not tot:
            return None
        ranked = sorted(tot.items(), key=lambda kv: -kv[1])
        if len(ranked) == 1 or (ranked[0][1] > 0 and ranked[0][1] - ranked[1][1] >= 1.5):
            return ranked[0][0]
        return None

    def run_e2(self, w_clean: str, idx: int, ch: str, exclude_self_pron: str = None):
        if len(w_clean) >= 3:
            preds = set()
            if idx > 0:
                s = self.locked_2char.get((w_clean[idx - 1:idx + 1], 1), set())
                if len(s) == 1:
                    preds.update(s)
            if idx + 1 < len(w_clean):
                s = self.locked_2char.get((w_clean[idx:idx + 2], 0), set())
                if len(s) == 1:
                    preds.update(s)
            if len(preds) == 1:
                return next(iter(preds)), "E2a_sub"

        votes = Counter()
        if idx > 0:
            cnt = self.bigram_L[(w_clean[idx - 1], ch)].copy()
            if exclude_self_pron and cnt[exclude_self_pron] > 0:
                cnt[exclude_self_pron] -= 1
                cnt = +cnt
            if len(cnt) == 1 and sum(cnt.values()) >= 2:
                votes[next(iter(cnt))] += sum(cnt.values())
        if idx + 1 < len(w_clean):
            cnt = self.bigram_R[(ch, w_clean[idx + 1])].copy()
            if exclude_self_pron and cnt[exclude_self_pron] > 0:
                cnt[exclude_self_pron] -= 1
                cnt = +cnt
            if len(cnt) == 1 and sum(cnt.values()) >= 2:
                votes[next(iter(cnt))] += sum(cnt.values())
        if len(votes) == 1:
            return next(iter(votes)), "E2b_bi"
        return None, ""

    def _mand_phrase_pron(self, w_clean: str, idx: int):
        if _MAND_PHRASES is None:
            return None
        ws = _T2S.convert(w_clean) if _T2S else w_clean
        if len(ws) != len(w_clean):
            return None
        if ws in _MAND_PHRASES:
            return pu.mark_to_tone3(_MAND_PHRASES[ws][idx][0])
        n = len(ws)
        for L in (4, 3, 2):
            if L >= n:
                continue
            for start in range(max(0, idx - L + 1), min(idx + 1, n - L + 1)):
                sub = ws[start:start + L]
                if sub in _MAND_PHRASES:
                    return pu.mark_to_tone3(_MAND_PHRASES[sub][idx - start][0])
        return None

    def run_e4(self, w_clean: str, idx: int, ch: str, cands: list):
        if not self.gy_lookup or ch in self.e4_skip:
            return None
        m_py = self._mand_phrase_pron(w_clean, idx)
        if not m_py:
            return None
        gys, _ = self.gy_lookup(ch)
        if not gys or len(gys) < 2:
            return None
        gy_m = [(pu.mand_to_mc_score(m_py, g), g) for g in gys]
        best_m = max(s for s, _ in gy_m)
        if best_m < 2.5:
            return None
        top_gys = [g for s, g in gy_m if s >= best_m - 0.8]
        other_gys = [g for s, g in gy_m if s < best_m - 1.5]
        if not other_gys:
            return None
        cand_top = {c: max(pu.dialect_to_mc_score(c, g, self.preset) for g in top_gys) for c in cands}
        ranked = sorted(cand_top.items(), key=lambda kv: -kv[1])
        if len(ranked) >= 2 and ranked[0][1] >= 3.5 and ranked[0][1] - ranked[1][1] >= 2.0:
            loser = ranked[1][0]
            loser_other = max(pu.dialect_to_mc_score(loser, g, self.preset) for g in other_gys)
            if loser_other >= ranked[1][1] + 1.2:
                return ranked[0][0]
        return None

    def run_e3(self, ch: str, cands: list):
        cnt = self.char_hom_wcnt.get(ch)
        if not cnt:
            return None
        ranked = sorted([(cnt.get(c, 0), c) for c in cands], reverse=True)
        if ranked[0][0] >= 10 and (ranked[1][0] == 0 or ranked[0][0] / ranked[1][0] >= self.prior_ratio):
            return ranked[0][1]
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--chars", required=True, type=Path, help="Dialect character table TSV")
    ap.add_argument("--words", required=True, type=Path, help="Raw word list TSV (#詞 + optional 鎖定讀音, 語體, 來源)")
    ap.add_argument("--preset", default="ipa_generic", help="Built-in preset name or JSON path")
    ap.add_argument("--data-dir", type=Path, default=None, help="Directory containing 廣韻.csv & yitizi.txt (for E4)")
    ap.add_argument("--sister-words", nargs="*", type=Path, default=[], help="Sister dialect word table TSVs (for E1)")
    ap.add_argument("--engines", default="E1,E2,E4,E3", help="Comma-separated ordered engines to enable (default: E1,E2,E4,E3)")
    ap.add_argument("--expand-free-variants", action="store_true", help="Expand single-homograph free variants into 又讀 rows")
    ap.add_argument("--prior-ratio", type=float, default=10.0, help="Min homograph frequency ratio for E3 (default: 10.0)")
    ap.add_argument("--out", required=True, type=Path, help="Output disambiguated word table TSV")
    ap.add_argument("--todo", type=Path, default=None, help="Output unresolved polyphonic words TSV")
    ap.add_argument("--prov", type=Path, default=None, help="Output engine provenance TSV")
    args = ap.parse_args()

    preset = pu.load_preset(args.preset)
    engines = [e.strip().upper() for e in args.engines.split(",") if e.strip()]
    valid_engines = {"E0", "E1", "E2", "E3", "E4"}
    unknown_engines = [e for e in engines if e not in valid_engines]
    if unknown_engines:
        ap.error(f"Unknown engine(s) in --engines: {unknown_engines}. Valid values: {sorted(valid_engines)}")
    if args.data_dir and not args.data_dir.exists():
        ap.error(f"--data-dir directory not found: {args.data_dir}")
    for sp in args.sister_words or []:
        if not sp.exists():
            ap.error(f"--sister-words file not found: {sp}")
    char_prons, char_hom_lists, char_cat, char_hom_wcnt, has_hom_col = load_char_lexicon(args.chars)
    if args.expand_free_variants and not has_hom_col:
        ap.error(
            "--expand-free-variants requires a 同形組 (homograph) column in --chars. "
            "Without it every reading is treated as its own homograph, no character can be "
            "classified as a free variant, and the flag silently does nothing. "
            "Add a 同形組 column, or drop --expand-free-variants."
        )
    sister_words = load_sister_word_tables(args.sister_words, preset) if "E1" in engines else {}

    gy_lookup = None
    if "E4" in engines:
        if _MAND_PHRASES is None:
            print("[warn] Skipping E4: pypinyin is not installed (`pip install pypinyin`).", file=sys.stderr)
        else:
            try:
                ddir = pu.resolve_data_dir(args.data_dir)
                _, gy_lookup = pu.load_guangyun(ddir, pu.load_variants(ddir))
            except FileNotFoundError as exc:
                print(f"[warn] Skipping E4: {exc}", file=sys.stderr)

    dis = PolyphoneDisambiguator(
        preset, char_prons, char_hom_lists, char_cat, char_hom_wcnt,
        sister_words=sister_words, gy_lookup=gy_lookup, prior_ratio=args.prior_ratio,
    )

    # Load raw words
    raw_entries = []
    locked_for_e2 = []
    bad_lock_rows = []
    with args.words.open(encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f, delimiter="\t")
        fns = rd.fieldnames or []
        w_col = pu.detect_column(fns, ("#詞", "詞", "word", "#word"))
        lk_col = pu.detect_column(fns, ("鎖定讀音", "locked_prons", "inline_prons", "夾注"), required=False)
        reg_col = pu.detect_column(fns, ("語體", "register"), required=False)
        src_col = pu.detect_column(fns, ("來源", "source"), required=False)
        for r in rd:
            w = (r.get(w_col) or "").strip()
            hz = pu.HANZI_RE.findall(w)
            if len(hz) < 2:
                continue
            w_clean = "".join(hz)
            locks = {}
            if lk_col and (r.get(lk_col) or "").strip():
                toks = r[lk_col].strip().split()
                if len(toks) == len(hz):
                    for i, tk in enumerate(toks):
                        if tk not in ("_", "?", "-"):
                            opts = [x for x in tk.split("/") if x]
                            locks[i] = opts
                            if len(opts) == 1:
                                locked_for_e2.append((w_clean, i, hz[i], opts[0]))
                else:
                    bad_lock_rows.append((w, r[lk_col].strip()))
            raw_entries.append((w, hz, w_clean, locks, (r.get(reg_col) or "").strip() if reg_col else "",
                                (r.get(src_col) or "詞表").strip() if src_col else "詞表"))
    if bad_lock_rows:
        sample = ", ".join(f"{w} ({lk})" for w, lk in bad_lock_rows[:5])
        print(
            f"[warn] Ignored {len(bad_lock_rows)} row(s) with mismatched 鎖定讀音 syllable count: {sample}",
            file=sys.stderr,
        )

    if "E2" in engines:
        dis.fit_e2_bootstrap(locked_for_e2)

    out_rows, prov_rows, todo_rows = [], [], []
    eng_cnt = Counter()
    seen_pairs = set()

    for w, hz, w_clean, locks, reg, base_src in raw_entries:
        pos_opts, pos_engs, unresolved = [], [], []
        for i, ch in enumerate(hz):
            if i in locks:
                pos_opts.append(locks[i])
                pos_engs.append("E0_lock")
                continue
            cands = char_prons.get(ch, [])
            if not cands:
                unresolved.append((i, ch, ["<OOV>"]))
                continue
            if len(cands) == 1:
                pos_opts.append(cands)
                pos_engs.append("E0_mono")
                continue
            if char_cat.get(ch) == "free_var":
                opts = list(char_hom_lists[ch][0]) if args.expand_free_variants else [char_hom_lists[ch][0][0]]
                pos_opts.append(opts)
                pos_engs.append("E0_fv")
                continue

            solved = None
            for eng in engines:
                if eng == "E1":
                    p = dis.run_e1(w_clean, i, cands)
                    if p:
                        solved = (p, "E1_sister"); break
                elif eng == "E2":
                    p, tag = dis.run_e2(w_clean, i, ch)
                    if p:
                        solved = (p, tag); break
                elif eng == "E4":
                    p = dis.run_e4(w_clean, i, ch, cands)
                    if p:
                        solved = (p, "E4_gy_mand"); break
                elif eng == "E3":
                    p = dis.run_e3(ch, cands)
                    if p:
                        solved = (p, "E3_prior"); break
            if solved:
                pos_opts.append([solved[0]])
                pos_engs.append(solved[1])
                eng_cnt[solved[1]] += 1
            else:
                unresolved.append((i, ch, cands))

        if unresolved:
            detail = "；".join(f"位{i+1}:{ch}({'/'.join(cs)})" for i, ch, cs in unresolved)
            todo_rows.append({"#詞": w, "語體": reg, "未決明細": detail, "來源": base_src})
            continue

        used_disamb = any(e.startswith(("E1", "E2", "E3", "E4")) for e in pos_engs)
        src_label = f"{base_src}·消歧" if used_disamb else f"{base_src}·確定"
        eng_summary = " ".join(f"{i+1}:{e}" for i, e in enumerate(pos_engs) if e != "E0_mono") or "E0_mono"

        for roma_tup, is_prim in expand_free_variants(hz, pos_opts):
            pron_str = " ".join(roma_tup)
            if (w, pron_str) in seen_pairs:
                continue
            seen_pairs.add((w, pron_str))
            notes = []
            if reg == "書面":
                notes.append("書面")
            if not is_prim:
                notes.append("又讀")
            out_rows.append({
                "#詞": w, "讀音": pron_str, "字數": str(len(hz)),
                "來源": src_label, "註釋": "；".join(notes),
            })
            prov_rows.append({
                "#詞": w, "讀音": pron_str, "語體": reg, "引擎軌跡": eng_summary, "來源": src_label,
            })

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=["#詞", "讀音", "字數", "來源", "註釋"], delimiter="\t", lineterminator="\n")
        wr.writeheader()
        wr.writerows(out_rows)

    if args.todo:
        args.todo.parent.mkdir(parents=True, exist_ok=True)
        with args.todo.open("w", encoding="utf-8", newline="") as f:
            wr = csv.DictWriter(f, fieldnames=["#詞", "語體", "未決明細", "來源"], delimiter="\t", lineterminator="\n")
            wr.writeheader()
            wr.writerows(todo_rows)

    if args.prov:
        args.prov.parent.mkdir(parents=True, exist_ok=True)
        with args.prov.open("w", encoding="utf-8", newline="") as f:
            wr = csv.DictWriter(f, fieldnames=["#詞", "讀音", "語體", "引擎軌跡", "來源"], delimiter="\t", lineterminator="\n")
            wr.writeheader()
            wr.writerows(prov_rows)

    uniq_w = len({r["#詞"] for r in out_rows})
    print(f"Disambiguated {len(out_rows):,} rows / {uniq_w:,} unique words; unresolved todo: {len(todo_rows):,}")
    print(f"  Engine disambiguated positions: {dict(eng_cnt)}")
    print(f"  -> {args.out}")


if __name__ == "__main__":
    main()
