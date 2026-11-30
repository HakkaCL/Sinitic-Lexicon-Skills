# Canonical Sinitic Lexicon TSV Schemas

All files use UTF-8 (no BOM), LF line endings, tab-delimited fields, with `#` prefix on the first header column.

## 1. Character Pronunciation Table (字音表)

| Column | Description | Example |
|---|---|---|
| `#字` | Single Hanzi | 東 |
| `字形` | `繁` / `簡` / `通` (optional if Traditional-only) | 繁 |
| `UCODE` | Unicode codepoint | `U+6771` |
| `讀音` / `拼音` (e.g., `客拼`, `粵拼`, `臺羅`) | Romanization + tone digit | `dung1` |
| `聲母` / `韻母` / `聲調` | Split components (empty initial for zero-initial / syllabic nasals) | `d` / `ung` / `1` |
| `音標` | IPA + tone class digit | `tuŋ1` |
| `來源` | Source label(s), joined by `、` | `詞典、母語者表` |
| `註釋` | **Mandatory for polyphonic chars**: example words (`~` replaces head char) | `~風、~邊` |

**Polyphone annotation rule**: Every character with $\ge 2$ readings MUST carry a distinguishing example word in `註釋` for every reading so downstream users and G2P tools can tell the readings apart without guessing.

## 2. Word Pronunciation Table (詞音表)

Traditional Hanzi is recommended for public multi-dialect releases to avoid Simplified 1-to-many mergers (`發/髮`, `乾/幹`, `隻/只`, `面/麵`).

| Column | Description | Example |
|---|---|---|
| `#詞` | Multi-char word/idiom/proverb/frame | `一下`, `……倒來` |
| `讀音` / `拼音` (e.g., `客拼`, `粵拼`, `臺羅`) | Space-separated syllables | `id7 ha5` |
| `音標` | Space-separated IPA + tone digits | `it7 ha5` |
| `字數` | Count of Hanzi characters (excludes punctuation / `……`) | `2` |
| `類型` | `詞` / `熟語` / `諺語` / `歇後語` / `框式` | `詞` |
| `來源` | Clearly separate first-hand vs. disambiguated tiers (`·確定` / `·消歧`) | `寶安腔辭典·確定` |
| `註釋` | Objective linguistic tags only (`本音：…`, `又讀`, `書面`, `合音`, `同音借字`, `原書作「…」`) | `本音：gim1 ha5` |
