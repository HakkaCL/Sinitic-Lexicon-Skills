# Declarative Errata, MCPDict Diagnostic Diffing & Dual-Form Expansion

---

## 1. Immutable OCR Sources & Declarative Errata with Hit-Count Assertions

### Why sealed OCR files must stay read-only
When an OCR pipeline outputs a sealed `final.md` accompanied by a `page-manifest.json` or cryptographic checksum receipt, **never hand-edit `final.md`** to patch typos:
- Editing the source breaks provenance checksums and makes it impossible to distinguish raw OCR artifacts from scholarly editorial decisions.
- Re-running an upgraded OCR model overwrites manual inline edits.

### Three declarative errata tables
Store all scan-verified editorial corrections in version-controlled external TSV files passed to `align_word_entries.py`:

| File Flag | Columns | Purpose |
|---|---|---|
| `--word-fix` | `原詞` `\t` `改詞` `\t` `註釋` | Fix OCR-misread compound headwords before alignment (e.g. `掃把` OCR'd as `歸把`) |
| `--loan` | `原字` `\t` `本字` `\t` `註釋` | Map book-internal phonetic loan characters or consistent OCR glyph errors to the standard headword |
| `--drop` | `字` `\t` `讀音` `\t` `原因` | Suppress verified bogus alignments or dictionary print typos with an audit trail |

### Mandatory hit-count assertions (preventing silent dead rules)
A notorious bug in long-lived errata files is a **stale or mistyped rule key** — for example writing `("傻", "ŋok7")` when the normalized syllable is actually `ŋɔk7`. Without hit-count verification, the script runs cleanly while the error quietly remains in the published table.

`align_word_entries.py` tracks execution counts for every entry in `--word-fix`, `--loan`, and `--drop`, and prints a `[WARN] Dead rules (0 hits)` alert at exit. Treat any dead rule as a build failure to investigate immediately.

### Provenance (`_provenance.tsv`), Todo (`_todo.tsv`), and `~` polyphone notes
- Always emit `--prov` (recording whether each `(char, pron)` came from a single-char seed or multi-char alignment, vote count, and example words) and `--todo` (all unaligned/rejected entries and `□` morphemes).
- Whenever a character has ≥2 readings in the output table, automatically attach `~` example-word notes (e.g., `~水；~茶`) during extraction so downstream disambiguators (`dialect-polyphone-disambig`) and human proofreaders can immediately distinguish each reading.

---

## 2. MCPDict Reference Lookup & 3-Bucket Diagnostic Diff

### Copyright & scholarly integrity boundary (NON-NEGOTIABLE)
[`osfans/MCPDict`](https://github.com/osfans/MCPDict) aggregates character tables contributed from diverse surveys and published dictionaries, each carrying its own copyright and editorial history.

- **PERMITTED**: Use `diff_mcpdict_ref.py` strictly as a **diagnostic proofing oracle** to locate candidate OCR typos, dropped columns, missed scan pages, or parsing bugs in your own primary-source transcription.
- **PROHIBITED**: Never copy pronunciations, glosses, or missing entries from MCPDict into your character table. Every single discrepancy flagged by the diff must be verified against **your own primary page scans or field recordings**, and any verified fix must cite your primary source.

### How the unsupervised bridge works
Even when your extracted table and the MCPDict reference use different transcription schemes (e.g., Taiwanese Hakka Romanization vs. IPA, `ung` vs. `oŋ`, Simplified vs. Traditional/variant glyphs):
1. `diff_mcpdict_ref.py` first resolves Traditional/Simplified and variant-character equivalences using `nk2028/yitizi` (`yitizi.txt`, `JihThex.csv`, `ThaJihThex.csv`).
2. On all shared monophonic characters, it learns the empirical correspondence distributions for **initials**, **coda categories**, and **tone categories** (`p >= 0.08` or top-1 mapping).
3. It then classifies every entry into three actionable diagnostic buckets:

| Bucket | Meaning | Primary Diagnostic Action |
|---|---|---|
| `MISSING_IN_OURS` | Present in MCPDict ref, absent in ours (even across `yitizi` variants). Summarized by **top missing ref rhymes** and **top missing ref initials** | Look for concentration! If 30 missing characters share one rhyme (e.g., `ip`/`iəp`) or one initial, inspect your OCR scans and parser for a **missing page, dropped column, or truncated rhyme block**. |
| `MISMATCH_HIGH` / `MISMATCH_1DIM` | Same character (or variant), conflicting reading on 2–3 dimensions (`HIGH`) or 1 dimension (`1DIM`, e.g., tone or aspiration only) | Pull up the primary 300 dpi scan for each `MISMATCH_HIGH` entry first. Often catches silent OCR errors (`p` vs `pʰ`, `1` vs `7`, shifted grid cells) that even Guangyun EM cannot catch when the wrong reading happens to be another valid reflex! |
| `EXTRA_IN_OURS` | Present in ours, absent in MCPDict ref | Scan for visually confusable OCR wrong characters (`抻` for `抨`, `祆` for `襖`) vs. genuinely newly added characters in a newer edition or dialect point. |

---

## 3. Idempotent Traditional/Simplified Dual-Form Expansion (`繁`/`簡`/`通`)

Downstream applications (dictionaries, IMEs, cross-dialect alignment) often need to query a character table in both Traditional and Simplified scripts without losing 1-to-many historical distinctions:
- `乾 gon1` (`繁`) → generates paired `干 gon1` (`簡`)
- `幹 gon5` (`繁`) → generates paired `干 gon5` (`簡`)

### Protecting `DUAL_CHARS` (characters with independent Traditional readings)
Some Simplified-looking characters are **also independent Traditional characters** with completely unrelated dialect readings:
- `体` (independent Traditional character *bèn* = 粗劣／身體俗寫, e.g., Hakka `体 bun5`, NOT `體 ti3`!)
- `宁` (independent Traditional character *zhù* = 佇立／門屏之間, NOT `寧 nen2`!)

In `expand_glyph_forms.py`:
- Any character in `--dual-chars` (default `体,宁`) that does not already pair with an existing same-reading `繁` row is classified as `通` and **never** expanded into a bogus Traditional row (`體 bun5` or `寧 zhù`).
- Ambiguous Simplified characters with multiple Traditional candidates in OpenCC `STCharacters.txt` are never guessed blindly — they are logged to `--pending-out` for manual or phonology-assisted review (`dialect-lexicon-hygiene/scripts/s2t_phon.py`).
- **Strict idempotency**: Re-running `expand_glyph_forms.py` on its own output produces byte-identical TSV output, making it safe to include inside automated `make.sh` pipelines.
