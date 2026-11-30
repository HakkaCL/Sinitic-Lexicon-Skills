---
name: dialect-polyphone-disambig
description: >-
  Derives full-word pronunciations for Sinitic dialect word lists from a character
  pronunciation table using a 5-engine polyphone disambiguation cascade, free-variant
  expansion, and mandatory blind ablation evaluation. Use when building a dialect word
  table (詞音表) or G2P lexicon from single-character dictionaries, partially annotated
  word lists, or web dictionaries containing polyphonic characters or inline SVG glyphs.
---

# Dialect Polyphone Disambiguation & Word-Table Builder (`dialect-polyphone-disambig`)

Build high-precision dialect word tables from a character pronunciation table + raw word list while keeping **first-hand**, **deterministic (`確定`)**, and **disambiguated (`消歧`)** rows strictly separated in provenance.

## Prerequisites

1. Download open Guangyun reference data (required for Engine 4):
   ```bash
   python3 ../../shared/fetch_open_data.py
   ```
2. Optional Python packages for Engine 4: `pip install opencc-python-reimplemented pypinyin`.

## Core Principle: Always Ablate Before Enabling

Never blindly turn on heuristic rules (such as literary/colloquial register assumptions). Always evaluate each engine independently on a **held-out gold set** from the target dialect first using `./scripts/eval_ablation.py`, and enable only engines exceeding your precision bar (recommended: `>= 90%`). See [references/ablation-methodology.md](./references/ablation-methodology.md) for the empirical case study (15,017 unbiased gold positions).

## Workflow

### Step 1: Prepare standardized input TSVs

- **Character table** (`chars.tsv`): columns `#字`, `客拼`/`讀音`/`音標`, plus optional `同形組` (`homograph_id` to separate single-homograph free variants like `手: su3/siu3` from multi-homograph semantic polyphones like `長: cong2/zong3`) and `收詞數` (homograph word count for Engine 3).
- **Raw word list** (`raw_words.tsv`): columns `#詞`, plus optional `鎖定讀音` (space-separated syllables with `_` for unknown positions, e.g. `_ liong3 _ _`), `語體` (`口語`/`書面`), `來源`.

If your source is a web dictionary with inline `<svg>` dialect glyphs, first apply the deterministic SVG-to-Unicode proof described in [references/svg-glyph-recovery.md](./references/svg-glyph-recovery.md).

### Step 2: Run blind ablation benchmark

Evaluate every engine independently on held-out gold words (e.g., words with known ground-truth readings or masked cross-entry locks):

```bash
python3 ./scripts/eval_ablation.py \
  --chars path/to/chars.tsv \
  --gold path/to/gold_words.tsv \
  --preset hakka_taiwan \
  --sister-words path/to/sister1.tsv path/to/sister2.tsv
```

Inspect precision and coverage per engine:
- `E1` — Sister-dialect word-table 3D phonological projection
- `E2` — Within-dialect locked 2-char subword & unanimous bigram propagation
- `E4` — Guangyun 16-she × Mandarin `pypinyin.phrases_dict` bridge (gated strictly on attested phrases; auto-skips literary/colloquial splits where Mandarin has no distinction)
- `E3` — Dictionary homograph frequency dominance prior (`>= 10:1` ratio)

### Step 3: Run full disambiguation & free-variant expansion

Cascade order is strictly **`E0 → E1 → E2 → E4 → E3`** (running phrase-specific `E4` *before* frequency fallback `E3` prevents dominant priors from overwriting genuine rare-reading phrases like `彈藥` or `大乘`):

```bash
python3 ./scripts/disambig_words.py \
  --chars path/to/chars.tsv \
  --words path/to/raw_words.tsv \
  --preset hakka_taiwan \
  --sister-words path/to/sister1.tsv \
  --engines E1,E2,E4,E3 \
  --expand-free-variants \
  --out words_out.tsv \
  --todo words_todo.tsv \
  --prov words_provenance.tsv
```

Key guarantees:
- **Free-variant expansion (`--expand-free-variants`)**: expands single-homograph free variants (e.g., `手: su3/siu3`) into separate rows, tagging non-primary rows as `又讀`, while **synchronizing reduplicated characters** (e.g. `一手交錢、一手交貨` expands to `su3...su3` and `siu3...siu3`, never mixed `su3...siu3`) and capping explosion on ultra-long proverbs.
- **Explicit tier labeling**: outputs `確定` vs. `消歧` in the `來源` column so downstream TTS/IME users can filter by confidence tier.
- **Honest abstention**: unresolved true polyphones are never guessed; they are written to `--todo` with exact ambiguous positions and candidate readings.

## Verification

1. Check `eval_ablation.py` precision per enabled engine (`>= 90%`).
2. Inspect `--prov` to spot-check 10–20 predictions from each engine (`E1`, `E2`, `E4`, `E3`).
3. Verify `--todo` contains only genuine unresolved polyphones or OOV characters, and zero rows in `--out` contain missing syllables or `□`.
