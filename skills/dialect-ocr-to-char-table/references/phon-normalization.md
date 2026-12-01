# Phonology Contract & Normalization Guide

Before converting a single entry, write down the dialect's explicit **Phonology Contract** — the closed inventory of legal initials, finals, and tone numbers (plus checked-coda tone constraints) — and validate 100% of normalized syllables against it.

---

## 1. The `y-` / `w-` Zero-Initial Glide Trap

Many Chinese dialect dictionaries and monographs adopt a Pinyin-style romanization where zero-initial syllables beginning with `/i-/` or `/u-/` are spelled with orthographic `y-` or `w-` (e.g., `yɑ`, `ye`, `yeu`, `yeng`, `yo`, `yong`, `yông`, `wɑ`, `we`, `weng`, `wɑng`).

- **NEVER strip `y-` or `w-` blindly** with a regex like `re.sub(r"^[yw]", "", syl)`:
  - Stripping `y` from `yɑ`, `ye`, `yɑo`, `yɑng` erases the phonemic `/i-/` medial, collapsing distinct rhymes (`iɑ` → `ɑ`, `ie` → `e`, `iɑng` → `ɑng`)!
  - Worse, if a syllable like `yeu` represents `/iu/`, stripping `y` produces an illegal final `eu` that your table validator either drops or corrupts.
- **Always define an explicit `Y_MAP` / `W_MAP`** verified against the book's *Phonology Introduction (音系說明)*:

```python
# Illustrative explicit mapping (always derive from the target book's own rhyme table!)
Y_MAP = {
    "yi": "i",   "yin": "in",  "ying": "ing",
    "yɑ": "iɑ",  "ye": "ie",   "yeu": "iu",
    "yɑo": "iɑo", "yɑng": "iɑng", "yeng": "ieng",
    "yo": "io",  "yong": "iong",
}
W_MAP = {
    "wu": "u",   "wɑ": "uɑ",   "we": "ue",
    "wɑng": "uɑng", "weng": "ueng",
}
```

- Assert that **zero** unmapped `y-` / `w-` syllables survive normalization (unless `/j/` or `/w/` is genuinely a phonemic initial in your chosen target romanization).

---

## 2. Dual-Key Verification (Romanization + `[IPA]`)

When a dictionary prints both a local romanization and an IPA transcription (e.g., `bag⁷ [pak⁵]` or `fung⁵ [fuŋ⁵³]`):
1. Build a deterministic mapping from the book's IPA to your target romanization.
2. Parse **both** fields and cross-check every single entry.
3. Disagreements immediately expose two high-value error classes without touching any external database:
   - **Typo in the romanization** (e.g., `ab¹` alongside `[ap¹]` — checked coda `-b` with open-syllable tone `1` instead of `7`/`8`, or `fung⁵` alongside `[fuŋ⁵³]` where tone value `53` maps to tone `4`, not `5`).
   - **OCR misread in IPA** (e.g., dropped aspiration `ʰ` or `ʻ`, or `ŋ` OCR'd as `n`/`g`).

---

## 3. Sandhi Restoration, Toneless Clitics, and Variant Readings

| Raw Book Notation | What It Means | Required Handling |
|---|---|---|
| `tiang²⁴（< tiang⁵³）` or `X（原調 Y）` | Tone sandhi / derived reading (`<` points to underlying citation tone) | **Restore citation reading `Y`** for the character table; keep sandhi note only if relevant to word tables |
| `ge⁰`, `la⁰`, `e·`, neutral/unmarked tone | Toneless grammatical particle / suffix / weak-stress clitic | **Do not emit** a toneless reading into the citation character table (log to `_todo.tsv` unless the dialect canonically has a neutral-tone headword) |
| `paŋ² / pʰaŋ²` or `白讀：... 文讀：...` | Co-existing readings or literary/colloquial strata | Split into separate `(char, pron)` rows and preserve the stratum label (`文` / `白` / `又`) in `註釋` |
| `ŋ̍²`, `m̩¹`, `n̩²` | Syllabic nasals | Normalize combining vertical line (`U+030D`/`U+0329`) consistently before splitting initial vs. final |
| Five-level tone letters (`˥˦˧˨˩`) or Chao digits (`44`, `11`, `31`, `53`, `1`, `5`) | Pitch contour notation | Map via an explicit `(pitch_value, is_checked_coda) -> tone_category` table; **never** map pitch `5` (checked high) and `55` (open high) through the same regex without checking the coda! |

---

## 4. Mandatory Syllable Legality Gate

Before writing any row to the output TSV, assert all four invariants:
1. `initial in LEGAL_INITIALS`
2. `final in LEGAL_FINALS`
3. `tone in LEGAL_TONES`
4. **Checked-coda ↔ tone invariant**:
   - If `final` ends in a stop coda (`-p/-t/-k/-ʔ/-h` or romanized `-b/-d/-g`), assert `tone in CHECKED_TONES`.
   - If `final` is open or nasal, assert `tone in OPEN_TONES`.
   - Any violation must be routed to `_todo.tsv` (never silently coerced), because checked/open conflicts are one of the highest-precision indicators of OCR tone misreads (`1` vs `7`, `4` vs `8`) or OCR coda swaps (`-n`/`-t`, `-ng`/`-g`).
