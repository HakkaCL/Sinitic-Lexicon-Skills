---
name: dialect-ocr-to-char-table
description: >-
  Extracts clean, verified Sinitic dialect character pronunciation tables (字音表) from
  OCR-digitized paper literature (homophone syllabaries, HTML phonology grids, single-dialect
  dictionaries/gazetteers, and multi-dialect aligned dictionaries). Covers structural source
  inspection, phonology normalization, seed-to-word alignment, declarative errata with hit-count
  assertions, MCPDict reference diagnostic diffing, and idempotent Traditional/Simplified
  dual-form expansion. Use whenever turning OCR Markdown/HTML of a Chinese dialect book into
  a structured character-table TSV.
---

# Dialect OCR-to-Character-Table Extraction (`dialect-ocr-to-char-table`)

Turn noisy OCR Markdown/HTML from paper dialect dictionaries, gazetteers, phonology papers, and homophone syllabaries into clean, reproducible, audit-ready character pronunciation tables (`字音表`).

## Prerequisites

Fetch open phonological, variant, and common-character reference tables (`廣韻.csv`, `STCharacters.txt`, `yitizi.txt`, `JihThex.csv`, `ThaJihThex.csv`, `common_chars.txt`):

```bash
python3 ../../shared/fetch_open_data.py
```

For Step 4 (`expand_glyph_forms.py`), ensure `opencc-python-reimplemented` is installed (`pip install -r ../../requirements.txt`).

## Workflow

### Step 1: Inspect the OCR source BEFORE writing any parser

Never start regex-hacking a raw OCR file blind. First run the structural & notation profiler:

```bash
python3 ./scripts/inspect_ocr_source.py \
  --input path/to/ocr_final.md \
  --out inspect_report.md
```

Review the report and resolve these four checks before coding:
1. **Literature archetype**: classify the book into one of four archetypes — Homophone Syllabary (同音字表), HTML Phonology Grid (聲韻調大表), Single-Dialect Dictionary/Gazetteer (方言詞典／方志), or Multi-Dialect Aligned Dictionary (多點合編詞典). See [references/source-archetypes.md](./references/source-archetypes.md).
2. **Structural invariants**: fix or log every HTML `<table>` `<td>` cell-count mismatch or `<br>` overflow, and inspect every short rhyme block or skipped non-empty line in homophone tables (often a missed right-hand column or truncated final scan page).
3. **Phonology contract**: inventory every IPA symbol, tone superscript, circled marker, borrow mark (`=`/`*`), and Pinyin-style `y-`/`w-` zero-initial glide. See [references/phon-normalization.md](./references/phon-normalization.md).
4. **Unicode boundaries**: check for CJK Ext-B..H (`\U00020000-\U000323AF`, must be included in character regexes), Kangxi Radicals (`U+2E80–U+2FDF`, must be excluded/normalized), and PUA (`U+E000–U+F8FF`, route to `□` + note or resolve).

### Step 2: Extract entries with a thin book adapter + general alignment engine

Keep book-specific Markdown/HTML layout parsing in a thin adapter, and delegate character extraction to the shared engine:

- **For Homophone Syllabaries & HTML Grids**:
  - Emit zero-silent-drop assertions: fail or log whenever `len(td) != header_cols`, `<br>` count `> len(row_initials)`, or a non-empty line inside a rhyme block fails to match.
  - Validate every emitted syllable against the dialect's phonology contract (legal initial/final/tone + checked-coda tone invariant).
  - Route `□`, circled placeholders, and homophone-only glosses to `<dialect>_有音無字.tsv` rather than silently discarding or stuffing them into the character table.
- **For Single-Dialect or Multi-Dialect Dictionaries/Gazetteers**:
  - Have the thin adapter emit a standardized entries TSV (`word`, `syllables`, optional `source`, `gloss`, `line_no`), filtering semantic domain brackets (`（火）烧` ≠ headword `火`), restoring sandhi base tones (`X（< Y）` → `Y`), and stripping toneless clitics.
  - Run the general seed → iterative word alignment → vote-pruning extractor:

```bash
python3 ./scripts/align_word_entries.py \
  --input extracted_entries.tsv \
  --preset hakka_taiwan \
  --out raw_chars.tsv \
  --prov raw_provenance.tsv \
  --todo raw_todo.tsv
```

Key options:
- `--sister-chars path/to/sister.tsv [--sister-preset ipa_generic]` — corroborates multi-char alignments against a sister dialect to block Mandarin synonym substitutions in multi-dialect dictionaries.
- `--word-fix fixes.tsv`, `--loan loans.tsv`, `--drop drops.tsv` — **immutable-source declarative errata**. Never edit a sealed OCR `final.md` (which breaks scan manifests/checksums); put scan-verified corrections in external TSV patches. The script enforces **mandatory hit-count assertions** and warns immediately on any 0-hit stale/mis-transcribed rule.
- `--min-votes 2` — prunes uncorroborated singleton multi-char polyphone readings while preserving single-char seeds and auto-generating `~` example-word notes for all polyphones.
- Automatically runs a `common_chars.txt` coverage probe to expose dropped pages or missing rhyme groups right away.

### Step 3: Cross-check against MCPDict as a diagnostic proofing oracle

Check whether `osfans/MCPDict` already has a table for the same dialect/source book or a closely related sister point:

```bash
# Search local MCPDict mirror or online catalog (_詳情.json)
python3 ./scripts/diff_mcpdict_ref.py --mcpdict-dir /path/to/mcpdict/data --search 興寧
# Or online:
python3 ./scripts/diff_mcpdict_ref.py --fetch-online --search 興寧 --subgroup 梅惠
```

If a reference table exists, run the unsupervised 3-bucket diagnostic diff (automatically bridges IPA vs. romanization, `ung`/`oŋ` conventions, and Traditional/Simplified/variant forms via `yitizi`):

```bash
python3 ./scripts/diff_mcpdict_ref.py \
  --input raw_chars.tsv \
  --ref /path/to/mcpdict/興寧.tsv \
  --preset hakka_taiwan \
  --ref-preset ipa_generic \
  --out mcpdict_diff.tsv
```

Triage the three diagnostic buckets in order (see [references/errata-and-mcpdict.md](./references/errata-and-mcpdict.md)):
1. **`MISSING_IN_OURS` (grouped by ref rhyme & initial)** — a cluster of missing characters sharing one rhyme or initial exposes a dropped column, missed scan page, or truncated parser block.
2. **`MISMATCH_HIGH` / `MISMATCH_1DIM`** — same character, conflicting reading across 1–3 dimensions (aspiration, tone, initial, coda). Check your original page scan to catch OCR misreads.
3. **`EXTRA_IN_OURS`** — characters present in your table but absent in the reference; quickly surfaces visually confusable OCR wrong characters alongside genuinely newer entries.

> **STRICT SCHOLARLY & COPYRIGHT RULE**: MCPDict tables are used **strictly as a diagnostic oracle** to pinpoint suspicious rows for manual inspection. **NEVER** copy readings or missing entries from MCPDict into your table. Every correction must be verified against your own primary page scans or field recordings and recorded in your declarative errata layer.

### Step 4: Expand idempotent Traditional/Simplified dual forms (`繁`/`簡`/`通`)

If downstream consumers look up characters in both Traditional and Simplified scripts, run the idempotent dual-form expander:

```bash
python3 ./scripts/expand_glyph_forms.py \
  --input raw_chars.tsv \
  --out final_chars.tsv \
  --dual-chars 体,宁 \
  --mapping-out glyph_mapping.tsv \
  --pending-out glyph_pending.tsv
```

- Preserves 1-to-many distinctions (`乾 gon1` / `幹 gon5` → paired `簡` rows `干 gon1`, `干 gon5` without merging).
- Protects `--dual-chars` (characters like `体` and `宁` that have independent Traditional dialect readings, e.g., `体 bun5` ≠ `體`) as `通` so no bogus Traditional reading (`體 bun5`) is invented.
- Guaranteed **strictly idempotent**: re-running on `final_chars.tsv` produces byte-identical output.

### Step 5: Hand off to downstream quality gates

Before committing or releasing the extracted character table:
1. Run `dialect-char-table-audit` (`audit_char_table.py`) to catch residual single-step OCR phonetic errors (`Tier1A`), visually confusable wrong characters (`Tier1B`), and Guangyun coverage holes.
2. If you also maintain a paired word table, run `dialect-lexicon-hygiene` (`audit_word_char.py` + `export_release.py`) to cross-verify character–word consistency and export a clean release.

## Verification

Confirm all five invariants before declaring extraction complete:
1. `inspect_ocr_source.py` reports 0 unresolved HTML table cell-count shifts and 0 unexpected skipped lines inside homophone blocks.
2. All declarative errata rules (`--word-fix`, `--loan`, `--drop`) report hit count ≥ 1 (0 dead rules).
3. `diff_mcpdict_ref.py` (when a reference exists) shows no unexplained rhyme/initial truncation cluster in `MISSING_IN_OURS`, and every high-severity diff has been verified against primary scans.
4. `expand_glyph_forms.py` is byte-identical on a second pass, with 0 bogus expansions on `DUAL_CHARS`.
5. High-frequency `common_chars.txt` coverage probe shows no abnormal missing everyday characters, and `dialect-char-table-audit` `Tier1A` is `0` (or only documented irregular colloquialisms).
