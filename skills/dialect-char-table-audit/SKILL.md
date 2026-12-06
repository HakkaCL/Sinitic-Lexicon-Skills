---
name: dialect-char-table-audit
description: >-
  Audits Sinitic dialect character pronunciation tables (字音表) for OCR typos,
  misaligned transcriptions, visually confusable wrong characters, and coverage holes
  using unsupervised Guangyun EM, cross-dialect alignment, and 28x28 glyph visual similarity.
  Use when proofreading, validating, or cleaning any Chinese dialect character table
  (Hakka, Cantonese, Minnan, Wu, Gan, Xiang, Jin, or Mandarin dialects) in IPA or romanization.
---

# Dialect Character-Table Multi-Engine Audit (`dialect-char-table-audit`)

Systematically detect character–pronunciation errors in any Sinitic dialect character table without hand-coding dialect sound laws.

## Prerequisites

Ensure open phonological reference files (`廣韻.csv`, `yitizi.txt`) are available:

```bash
python3 ../../shared/fetch_open_data.py
```

(Or pass `--data-dir /path/to/nk2028` if you already have a local `nk2028/tshet-uinh-data` directory.)

## Workflow

### Step 1: Choose or author a phonological preset

Pick a built-in preset from `shared/presets/`:
- `ipa_generic` — works out-of-the-box for any Sinitic dialect written in IPA + tone digits.
- `hpp` — Hakka Pinyin Plus (擴展客家語拼音方案 / 擴展客拼，H++, 1–8 tones, pan-Hakka).
- `hakka_taiwan` — Taiwanese Hakka Romanization (臺灣客拼 / 教育部《客家語拼音方案》, 1–8 tones).
- `jpp` — Extended Jyutping Scheme (擴展粵拼方案，Jyutping++ / J++, pan-Yue with 7/8/9/10 checked tones).
- `jyutping` — LSHK Jyutping (粵拼, 1–6 / 7–9 tones).
- `tailo` — Taiwanese Minnan Tâi-lô (臺羅, 1–8 tones).

For another romanization scheme, copy one of the JSON presets and adjust `initials`, `aspiration_pairs`, `confusable_initials`, `stop_codas`, and `tone_rules`.

### Step 2: Run the 5-engine anomaly audit

```bash
python3 ./scripts/audit_char_table.py \
  --input path/to/dialect.tsv \
  --preset hpp \
  --out audit_report.tsv \
  --holes coverage_holes.tsv
```

Optional enhancements:
- **Cross-dialect corroboration**: pass `--ref-dir /path/to/sister_tsvs/` (or a folder of exported MCPDict / 漢字音典 TSV tables) so the script learns unsupervised initial/coda/tone correspondences against sister dialects and flags Tier 3 double-vetoes. For 1-to-1 same-dialect MCPDict catalog lookup and 3-bucket diagnostic diffing (surfacing truncated rhyme blocks and scan typos), use [`../dialect-ocr-to-char-table/scripts/diff_mcpdict_ref.py`](../dialect-ocr-to-char-table/scripts/diff_mcpdict_ref.py).
- **Skip visual rendering** (headless environments without Pillow/CJK fonts): add `--no-visual`.
- **Custom column names**: auto-detects `#字`/`字`/`char` and `客拼`/`拼音`/`音標`/`pron`/`ipa`, or override via `--char-col` / `--pron-col`.

### Step 3: Triage output tiers in priority order

Review `audit_report.tsv` strictly top-down:
1. **`Tier1A` (Single-step OCR phonetic transition)** — highest precision. Catches dropped aspiration (`p`/`pʰ`), adjacent tone misreads, checked-coda tone mismatches, and confusable initials/codas. Verify against source scan/page immediately.
2. **`Tier1B` (Visual similarity × homophone slot recall)** — catches visually confusable OCR character errors (e.g. `己/已/巳`, `未/末`, `戌/戊`) by rendering 28×28 Songti bitmaps and querying missing homophones from Guangyun.
3. **`Tier2` (Hapax high-surprisal syllable)** — syllables appearing only once in the entire table with high Middle Chinese surprisal; often OCR typos or corrupted finals.
4. **`Tier2b` (High surprisal on a common syllable)** — the same 7.5 surprisal bar as Tier2, but the syllable occurs elsewhere in the table, which Tier2 skips. Whole-syllable substitutions (one reading replaced by an unrelated one) land here. Low precision and high volume: expect roughly 1.5% of rows on a 4,000-row table. Treat as a review queue, never as a verdict.
5. **`Tier3` (Guangyun + sister-dialect double veto)** — flagged only when both Middle Chinese EM and ≥5 sister dialects reject the entry. Inspect for genuine colloquial/substratum readings before modifying.

### Step 4: Apply dictionary-specific OCR proofing checks

Before finalizing a digitized dialect dictionary or gazetteer, consult [references/ocr-checklist.md](./references/ocr-checklist.md) for:
- Dual-key verification (romanization vs. `[IPA]` column cross-check)
- Five-level tone-bar / superscript confusion checks
- Checked-coda vs. tone legality invariants
- Multi-dialect aligned dictionary inheritance validation

For mathematical formulas and threshold tuning, see [references/engine-design.md](./references/engine-design.md).

## Verification

After fixing verified OCR errors in your source/errata and rebuilding:
1. Re-run `audit_char_table.py` and confirm `Tier1A` drops to `0` (or only documented irregular colloquialisms).
2. Check `coverage_holes.tsv` to verify no high-frequency everyday characters were dropped during parsing.
