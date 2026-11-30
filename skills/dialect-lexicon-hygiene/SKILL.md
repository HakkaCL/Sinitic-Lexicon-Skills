---
name: dialect-lexicon-hygiene
description: >-
  Handles Sinitic dialect lexicon engineering hygiene: phonology-assisted Simplified-to-Traditional
  word conversion (fixing OpenCC dialect errors), bidirectional word-to-character reverse auditing,
  polyphonic character example-word coverage checks, and copyright-clean Work-to-Release export.
  Use when normalizing scripts, validating char/word tables, or preparing public dialect datasets.
---

# Dialect Lexicon Hygiene & Release Pipeline (`dialect-lexicon-hygiene`)

Standardize script forms, cross-check character and word tables against each other, enforce polyphone annotation completeness, and separate private work artifacts from public copyright-clean releases.

## Workflow

### Step 1: Phonology-assisted Simplified → Traditional conversion

Naive OpenCC `s2t` frequently corrupts Sinitic dialect words (`面皮 → 麵皮`, `晒谷 → 曬谷` instead of `曬穀`, `发` / `只` / `干` / `里` mis-disambiguated). Use `./scripts/s2t_phon.py` to disambiguate 1-to-many Simplified characters using the **target dialect's own character pronunciation table** before falling back to OpenCC:

```bash
python3 ./scripts/s2t_phon.py \
  --input raw_simplified_words.tsv \
  --chars path/to/dialect_chars.tsv \
  --overrides path/to/overrides.tsv \
  --out traditional_words.tsv
```

Four-layer resolution priority:
1. Explicit word-level override TSV (`簡詞\t繁詞`).
2. Phonological disambiguation via target char table + `STCharacters.txt` (when a Simplified char maps to multiple Traditional candidates and only one matches the syllable at that position).
3. Dialect morpheme context protection (`面` face/surface vs. `麵` noodles; `穀` grain vs. `谷` valley; `乾` dry vs. `幹`; `麪→麵`, `牀→床`).
4. OpenCC `s2t` phrase conversion fallback.

### Step 2: Bidirectional Word ↔ Character audit & polyphone annotation check

Validate word-table formatting, reverse-check every syllable position against the character table, and verify 100% example-word coverage on polyphonic entries in the character table:

```bash
python3 ./scripts/audit_word_char.py \
  --chars path/to/dialect_chars.tsv \
  --words path/to/dialect_words.tsv \
  --preset hakka_taiwan \
  --out-audit word_char_audit.tsv
```

Audit outputs:
- **Word-table schema errors**: missing fields, `□` placeholders, `字數 != syllable count` (except marked `合音`), duplicate `(詞, 讀音)` keys.
- **Per-position char-table reverse lookup**: exact match rate, `調類異讀／變調` (sandhi), `聲韻不合`, `字表未收字`, `字數音節不符`.
- **Char-table polyphone note coverage**: flags any polyphonic character whose rows lack example-word annotations in `註釋`.

### Step 3: Copyright-clean Work → Release export

Keep private provenance (`_provenance.tsv`), audit logs (`_審計.tsv`), `_有音無字.tsv`, and `_待辦.tsv` strictly inside a **private working repository** (e.g., `*-Work`), and export only factual character/word–pronunciation tables to a **public release repository** using `./scripts/export_release.py`:

```bash
python3 ./scripts/export_release.py \
  --manifest release_manifest.json \
  --work-root /path/to/Work-Repo \
  --release-root /path/to/Public-Repo
```

The exporter automatically verifies:
- Zero `_*.tsv` work files copied into the public repo.
- Zero forbidden columns (`釋義`, `普通話`, `例句`, `definition`, `gloss`, `translation`) in any exported TSV.
- `NOTICE.md` and license file present at the release root.

See [references/copyright-boundary.md](./references/copyright-boundary.md) for the two-repo architecture & `NOTICE.md` template, and [references/schema-spec.md](./references/schema-spec.md) for canonical TSV schemas.
