# Sinitic Dialect OCR Proofing Checklist

Practical post-OCR verification rules distilled from digitizing 9 Sinitic dialect dictionaries, gazetteers, and phonology papers, designed to complement page-level visual OCR proofreading.

## 1. Deterministic Phonetic Invariants

Run these deterministic checks before statistical auditing:
- **Checked-coda vs. tone legality**: In stop-coda dialects (Hakka, Cantonese, Minnan, Gan), syllables ending in `-p/-t/-k/-ʔ` (or `-b/-d/-g/-h`) MUST carry checked tones (`7/8`, `4/8`, or `1/3/6` in Jyutping). Any checked coda carrying a non-checked tone (e.g., `ab¹`, `zag⁴`) or open/nasal syllable carrying a checked tone (e.g., `fung⁵` in 6-tone Mainland Meixian notation where tones `5/6` mark checked tones) is almost certainly an OCR or print typo.
- **Dual-key verification (Pinyin + `[IPA]`)**: Whenever a dictionary prints both romanization and bracketed `[IPA]` side by side, cross-check both columns per entry. In practice this catches subtle print typos such as palatal/dental swaps (`ji/zi`, `qi/ci`, `xi/si`) and dropped diacritics.
- **Superscript & tone-bar confusion**:
  - Printed superscripts `¹/⁷`, `³/⁵`, `⁵/⁶` frequently confuse OCR engines.
  - Graphic five-level tone bars (as in 《方言》 papers) often confuse high-level `44` (`┐`) vs. low-level `11` (`┘`) at low DPI; crop & zoom before finalizing.
- **Aspiration marks**: Single quotes `'`, `‘`, `ʰ` are the #1 dropped character in IPA OCR. Always expect Tier 1A `送氣翻轉` hits.

## 2. Structural & Alignment Pitfalls

- **Multi-dialect aligned dictionaries (e.g., 《客家話通用詞典》)**: When a dialect column omits Hanzi, it may inherit either the primary headword OR an earlier sister dialect's parenthetical form, OR drop a suffix (`子`/`哩`/`欸`). Never blindly align to the primary headword—score candidate forms against a sister-dialect char table on **both initial class AND coda group** (stop vs. nasal vs. open), and also validate explicit parentheticals so Mandarin glosses (e.g., `(细绳)` next to `sog7 zai3`) are never mistaken for dialect headwords.
- **Same-line dialect blocks**: OCR sometimes merges a dialect sub-entry onto the end of a headword line instead of emitting a newline; scan for mid-line dialect markers when parsing raw OCR text rather than assuming every dialect entry starts at column 0.
- **Same-sound borrowed characters (`=` / `*` / `⁼`)**: Strip orthographic borrow markers from `#詞`/`#字` and record `同音借字` in `註釋` so lookup keys stay clean while scholarly provenance is preserved.

## 3. Visual Confusables (Tier 1B)

Common scan-induced CJK character swaps reliably caught by 28×28 Songti cosine similarity + missing-homophone lookup:
- `己 / 已 / 巳`, `未 / 末`, `戌 / 戊 / 戍`, `日 / 曰`, `土 / 士`, `大 / 太 / 犬`
- Radical drops/swaps in low-contrast scans: `襖 → 祆`, `杈 → 权`, `碑 → 碎`, `傢 → 像`, `艻 → 芳`
- Always verify Tier 1B suggestions against the original page image before editing—never auto-apply blind replacements.
