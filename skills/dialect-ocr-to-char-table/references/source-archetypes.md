# OCR Literature Archetypes & Structural Invariants

Before writing an extraction script for an OCR'd Chinese dialect publication, classify the book into one of four structural archetypes. Each archetype has distinct failure modes and mandatory structural assertions.

---

## 1. The Four Literature Archetypes

| Archetype | Typical OCR Layout | Primary Extraction Strategy | Top Silent-Failure Modes |
|---|---|---|---|
| **1. Homophone Syllabary** (同音字表) | `### <rhyme>` headings, rows prefixed by initial, tone buckets `[1]`–`[8]` or superscript tones followed by character strings + inline glosses | Direct deterministic parser (initial + rhyme + tone bucket → char list); keep glosses as `註釋` | 1. Missed right-hand page column during OCR<br>2. Truncated final scan page (e.g., an entire checked-tone rhyme missing)<br>3. Non-empty lines silently skipped by an overly strict regex<br>4. Glosses or `又讀` annotations mistakenly parsed as headword characters |
| **2. HTML Phonology Grid** (聲韻調大表) | `<table>` where `<thead>` lists finals (often multi-row with `colspan`), leading `<th>` lists initials separated by `<br>`, and each `<td>` lists characters per initial separated by `<br>` | Parse header column spans, then zip `<th>` initials against `<br>`-split lines inside each `<td>` | 1. A single missing or extra `<td>` shifts every subsequent rhyme column in that row (e.g., `ioŋ` cells landing under `uŋ`)<br>2. An extra `<br>` inside one `<td>` shifts every remaining initial row in that cell downward |
| **3. Single-Dialect Dictionary / Gazetteer** (單點方言詞典／方志) | `【headword】 pron gloss` or `word（pron）` or pipe table; mix of single-char entries and multi-char compound words | Thin adapter extracts standardized `(word, syllables, source, gloss, line_no)` TSV → `align_word_entries.py` (single-char seeds → iterative multi-char alignment → vote pruning) | 1. Semantic domain parentheses (`（火）烧` = "burn (of fire)") misread as headword character `火`<br>2. Sandhi forms not restored to citation tones<br>3. Singleton misalignments on idiomatic compounds inventing fake polyphone readings |
| **4. Multi-Dialect Aligned Dictionary** (多點合編方言詞典) | Standard Mandarin entry followed by multiple dialect sub-blocks on the same or indented lines (`甲地：... 乙地：...`) | Thin adapter masks nested brackets/parentheses, splits sibling dialect blocks safely, extracts target dialect `(word, syllables)` → `align_word_entries.py --sister-chars <sister.tsv>` | 1. **Synonym substitution**: dialect B uses a semantically equivalent word with the same character count as the Mandarin headword, corrupting 1-to-1 char-syllable alignment unless filtered by `--sister-chars`<br>2. Adjacent dialect block spilling across an unclosed parenthesis or colon |

---

## 2. Zero-Silent-Drop Structural Assertions

Every thin book adapter must obey the **Zero-Silent-Drop Principle**:

1. **HTML Tables**:
   - Assert `len(td_cells) == expected_header_cols` on every `<tr>`. Never pad or truncate silently—raise or report the exact table index and line number.
   - Assert `len(td.split("<br>")) <= len(row_th.split("<br>"))` on every cell.
2. **Homophone Syllabaries**:
   - Count every non-empty, non-comment line inside a rhyme block that fails to match your line pattern. Print all skipped lines with line numbers; target `0` unexpected skips.
   - Flag unusually sparse rhyme blocks (`<= 3` initials) and verify against original scans to rule out dropped columns or cut-off pages.
3. **High-Frequency Coverage Probe**:
   - Immediately check the extracted character set against `common_chars.txt` (`nk2028/commonly-used-chinese-characters-and-words`). Missing core everyday characters (e.g. `十`, `吃`, `紅`, `水`) almost always point to a parser truncation or skipped scan page rather than a genuine dialect gap.

---

## 3. Pseudo-Headword, `□`, and Unicode Boundaries

### Filtering pseudo-headwords & notes
- **Semantic domain prefixes**: In dictionary entries like `（火）烧` or `〔衣〕领`, the bracketed character clarifies usage and is NOT pronounced by the syllable list. Strip bracketed domain qualifiers before counting headword length.
- **Alternative-character markers**: Entries like `甲（乙）` or `甲/乙` must be split carefully; do not concatenate both characters against a single syllable.
- **Borrow / loan markers**: Footnote symbols (`=`, `*`, `⁼`, `△`, `○`) indicate phonetic loan characters (同音假借) or colloquial readings; strip them from the headword/syllable and record them in `註釋`.
- **Characterless morphemes (`□`, `①`, `②`)**: Route them to a companion `<dialect>_有音無字.tsv` with their pronunciation and gloss. Never drop them without trace and never leave `□` inside the main character table.

### Unicode character-class hygiene
When matching Hanzi in regexes, enforce exact Unicode plane boundaries:

```python
# INCLUDE: CJK Unified Ideographs + Ext-A + Compatibility Ideographs + Ext-B..H
HANZI_RE = r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]"

# EXCLUDE / AUDIT:
#   - Kangxi Radicals & CJK Radicals Supplement: U+2E80–U+2FDF (OCR often confuses e.g. ⺅, ⻌, ⾁ with Hanzi)
#   - Private Use Area (PUA): U+E000–U+F8FF (custom font glyphs from PDFs; must resolve to standard Unicode or □)
```

Dialect dictionaries frequently contain genuine CJK Ext-B..H dialect characters (e.g., `𢰊`, `𠢠`, `𠊎`, `𡢃`). A naive `[\u4e00-\u9fff]` regex will silently drop them and cause off-by-one syllable alignment errors on every word containing them.
