---
name: dialect-tshet-uinh-deriver
description: >-
  Synthesizes and verifies nk2028 TshetUinh (切韻音系自動推導器) JavaScript derivation
  schemas from a Sinitic dialect character pronunciation table. Uses 3-round Guangyun EM
  phonology profiling, two-stage rule authoring (Middle Chinese rules + surface phonotactic
  post-processing), exhaustive 3,804-position TshetUinh runtime testing, and systematic
  residual diagnosis. Use when creating a new dialect deriver for TshetUinh / nk2028
  tshet-uinh-examples or evaluating an existing deriver against a character table.
---

# Dialect TshetUinh Deriver Builder & Verifier (`dialect-tshet-uinh-deriver`)

Build concise, human-readable, zero-lookup `nk2028/tshet-uinh` JavaScript derivation scripts directly from a Sinitic dialect character table, and verify them against all 3,804 `音韻地位` and attested dialect readings.

## Prerequisites

1. Download open Guangyun reference data (used by the Python profiler):
   ```bash
   python3 ../../shared/fetch_open_data.py
   ```
2. Install official Node verification packages once inside this skill directory (requires Node.js ≥ 18):
   ```bash
   npm install
   ```

## Core Discipline: Pure Phonological Rules, Never Lookup Tables

A `tshet-uinh` deriver models **historical sound laws**, not a memorized character dictionary. Strictly enforce these constraints:

1. **No character hardcoding**: Never branch on `字頭` or embed Hanzi exception lists (`'...'.includes(字頭)`). Lexical exceptions belong in an external exception report (`--out-exceptions`), not in the deriver.
2. **Two-stage decomposition**: Factor surface phonotactics out of the Middle Chinese lookup tables:
   - **Stage 1 (`聲母規則`, `韻母規則`, `聲調規則`)**: Clean `音韻地位.判斷(...)` rules grouped by `組` / 16 `攝` / `聲 × 清濁`, optionally parameterized by `白讀` (for systematic 文/白 strata).
   - **Stage 2 (Surface post-processing)**: Regular phonological/orthographic adjustments conditioned on derived `(聲母, 韻母)` — e.g., checked coda conversion (`-m/-n/-ng → -b/-d/-g` or `-p/-t/-k`), medial `i`/`u` loss after retroflexes or labiodentals, palatalization, apical vowels (`ɿ`/`ʅ`), syllabic nasals, and zero-initial glides.
3. **Parsimony & generalization**: Keep core rule logic compact (~150–400 effective LOC). Only add a rule branch during refinement when a systematic phonological cluster shows clear support (typically ≥ 5 characters sharing a clean Middle Chinese condition).

## Workflow

### Step 1: Profile Middle Chinese → Dialect correspondences

Run `./scripts/profile_mc_rules.py` on the target dialect's character table (ideally ≥ 3,000 Guangyun-matched characters; pair with a phonology overview doc if smaller):

```bash
python3 ./scripts/profile_mc_rules.py \
  --input path/to/dialect_chars.tsv \
  --preset hakka_taiwan \
  --out /tmp/dialect_profile.md
```

Inspect the generated profile in order:
- **Section 0 (Inventory & Regularity)**: Check `Oracle Ceiling` (theoretical upper bound for pure `音韻地位` prediction), tone regularity, and detected checked-coda pairing.
- **Section 1 (Surface Phonotactic Hints)**: Identify Stage-2 rules first (restricted finals, medial-dropping initials, syllabic nasals) before writing Stage-1 tables.
- **Sections 2–4 (Tone / Initial / 16-攝 Final Tables)**: Read the primary reflex per phonological cell (and auto-subdivided `韻` / `舒入` splits).
- **Section 5 (Candidate 文/白 Strata Splits)**: Decide whether the dialect warrants a `文白讀` (`文上白下` / `僅白讀` / `僅文讀`) option. For dialects with complex strata or regional sub-variants (e.g., Minnan or Wu), confirm the desired option switches with the user before coding.

### Step 2: Author the `tshet-uinh` JavaScript deriver

Consult [references/tshet-uinh-spec.md](./references/tshet-uinh-spec.md) for the exact `音韻地位.屬於` / `音韻地位.判斷` DSL, option schema format, and common traps (e.g., labials have `呼 = null` / `開合中立`, never match `合口`; `來`/`日`/`以` have `組 = null`).

Write a clean standalone `.js` deriver following the two-stage architecture (plus optional IPA conversion and tone-marking options if requested).

### Step 3: Exhaustive verification & residual-driven refinement

Run `./scripts/eval_deriver.mjs` to test all 3,804 `音韻地位`, audit code hygiene, score empirical accuracy, and cluster systematic residuals:

```bash
node ./scripts/eval_deriver.mjs \
  --deriver path/to/dialect.js \
  --chars path/to/dialect_chars.tsv \
  --preset hakka_taiwan \
  --options '{"文白讀":"文上白下"}' \
  --out-exceptions /tmp/dialect_exceptions.tsv
```

Iterate 1–3 rounds:
1. Fix any failed `音韻地位` immediately until coverage reaches **`3804/3804 (0 errors)`**.
2. Review **Per-16-攝 accuracy** and **Top Systematic Residuals** (`Initial` / `Final` / `Tone`).
3. Add only genuine phonological rules (never per-character hacks), and verify on a held-out `音韻地位` slice (`--heldout-mod 5 --heldout-fold 0`) that out-of-sample accuracy improves or stays stable.
4. Stop once residuals are predominantly lexical exceptions (typical modern dialect benchmark: ~63–66% single-layer, ~69–73% 文∪白 union, ~85–90% per-dimension Initial/Final/Tone).

## Verification

1. `eval_deriver.mjs` exits `0` with `3804/3804` positions passing and zero hygiene warnings (`字頭` hardcoding = none).
2. Spot-check representative characters across all 16 攝 and both `文讀` / `白讀` options (plus IPA / tone-marking options if implemented).
3. Deliver both the runnable `.js` deriver and the `--out-exceptions` TSV documenting lexical exceptions outside regular sound laws.
