# Sinitic Lexicon Skills

面向漢語方言計算語言學的通用 **Agent Skills ＋ 可執行 CLI 套件**（相容 Antigravity Plugin、Open Agent Skills、Claude Code、Codex 與獨立 Python 命令列）。

這套工具從建置 **10 點客家話字音表（64,855 條）** 與 **9 點客家話詞音表（120,189 條）** 的實戰中提煉並徹底通用化，核心演算法採**無監督《廣韻》EM、跨點無監督對齊與配置化音系預設（Preset）**，可直接套用於**粵語、閩語、客語、吳語、贛語、湘語、晉語與官話方言**的字表校勘與詞表建庫。

---

## 包含五個獨立 Skill

每個 Skill 均附有中文原理與使用說明（`README.md`），以及供 AI Agent 載入的執行規範（`SKILL.md`）：

| Skill | 定位 | 說明文件 | Agent 規範 | 核心腳本 |
|---|---|---|---|---|
| `dialect-ocr-to-char-table` | **紙本文獻 OCR 轉方言字音表（含 MCPDict 診斷比對）** | [原理與使用說明](skills/dialect-ocr-to-char-table/README.md) | [`SKILL.md`](skills/dialect-ocr-to-char-table/SKILL.md) | `inspect_ocr_source.py`<br>`align_word_entries.py`<br>`diff_mcpdict_ref.py`<br>`expand_glyph_forms.py` |
| `dialect-char-table-audit` | **方言字表多引擎審計與 OCR 校錯** | [原理與使用說明](skills/dialect-char-table-audit/README.md) | [`SKILL.md`](skills/dialect-char-table-audit/SKILL.md) | `audit_char_table.py` |
| `dialect-polyphone-disambig` | **方言詞表多音字消歧與自由變體建庫** | [原理與使用說明](skills/dialect-polyphone-disambig/README.md) | [`SKILL.md`](skills/dialect-polyphone-disambig/SKILL.md) | `disambig_words.py`<br>`eval_ablation.py` |
| `dialect-lexicon-hygiene` | **簡繁詞級消歧與字詞互證校驗** | [原理與使用說明](skills/dialect-lexicon-hygiene/README.md) | [`SKILL.md`](skills/dialect-lexicon-hygiene/SKILL.md) | `s2t_phon.py`<br>`audit_word_char.py`<br>`export_release.py` |
| `dialect-tshet-uinh-deriver` | **方言《切韻》推導器構建與驗證** | [原理與使用說明](skills/dialect-tshet-uinh-deriver/README.md) | [`SKILL.md`](skills/dialect-tshet-uinh-deriver/SKILL.md) | `profile_mc_rules.py`<br>`eval_deriver.mjs` |

---

## 內建音系預設（Presets）

所有腳本透過 `--preset` 解耦音系記法，除內建六套預設外，亦支援傳入自訂 JSON 路徑：

| Preset | 檔案 | 適用範圍 |
|---|---|---|
| `ipa_generic` | [`shared/presets/ipa_generic.json`](shared/presets/ipa_generic.json) | **任意漢語方言**（國際音標 IPA＋調號） |
| `hpp` | [`shared/presets/hpp.json`](shared/presets/hpp.json) | 擴展客家語拼音方案（擴展客拼，H++，1–8 調，泛客語全音系） |
| `hakka_taiwan` | [`shared/presets/hakka_taiwan.json`](shared/presets/hakka_taiwan.json) | 臺灣客拼（教育部《客家語拼音方案》，1–8 調，四縣／海陸／大埔／饒平／詔安／南四縣） |
| `jpp` | [`shared/presets/jpp.json`](shared/presets/jpp.json) | 擴展粵拼方案（Jyutping++，J++，1–6 調＋7/8/9/10 入聲，泛粵全音系） |
| `jyutping` | [`shared/presets/jyutping.json`](shared/presets/jyutping.json) | 粵拼 Jyutping（1–6 調，支援 7/8/9 入聲調） |
| `tailo` | [`shared/presets/tailo.json`](shared/presets/tailo.json) | 臺羅 Tâi-lô（1–8 調，含 `-h` 喉塞與 `-nn` 鼻化） |

---

## 實戰基準數據（Benchmarks）

在公開的 [`Hakka-Char-Tables`](https://github.com/HakkaCL/Hakka-Char-Tables)（10 點 64,855 條）與 [`Hakka-Word-Tables`](https://github.com/HakkaCL/Hakka-Word-Tables)（9 點 120,189 條）上的實證表現：

- **紙本 OCR 轉字音表與 MCPDict 診斷比對（`dialect-ocr-to-char-table`）**：覆蓋同音字表、HTML 聲韻調大表、單點詞典與多點合編詞典四大文獻體例，內建 HTML 錯欄檢測、`y-`/`w-` 介音防線、帶命中斷言的宣告式勘誤、MCPDict 無監督三桶診斷比對與保護 `体`/`宁` 的冪等繁簡雙形展開。
- **字表多引擎校錯（`dialect-char-table-audit`）**：於多本 OCR 詞典／同音字表中自動揪出送氣漏標、入聲配舒聲調、形近錯字（如 `己/已/巳`、`碑/碎`、`襖/祆`），並將高置信度單步音標錯漏（Tier 1A）壓至 0。
- **多音字五引擎消歧盲測（`dialect-polyphone-disambig`，深圳寶安 15,017 處無偏跨條金標）**：
  - `E1` 七點客家詞表跨點投影：**94.1%**（2,726/2,896）
  - `E2a` 鎖定雙字子詞遷移：**96.7%**（1,802/1,863）
  - `E2b` 留一法全一致二元語素：**97.8%**（2,200/2,249）
  - `E4` 廣韻十六攝×普通話詞組破音橋：**90.9%**
  - `E3` 同義項 10:1 優勢先驗：**98.4%**（5,874/5,968）
  - 對照基準：依書面／口語標籤硬派文白讀僅達 **55.7%–73.0%**，故套件不採用語體硬規則。
- **網頁內聯 SVG 造字確定性還原**：0 歧義還原 **207 個方言字**（4,110/4,346 次出現，**94.6%**）。
- **方言《切韻》推導器構建與驗證（`dialect-tshet-uinh-deriver`）**：以興寧話（5,213 切韻字）首輪產出 189 行標準 `tshet-uinh` JS 推導器，全量 **3,804/3,804** 音韻地位 0 報錯，文讀 **65.0%**／文∪白 **70.9%**（對照 `nk2028` 人工編寫的大埔百侯 `taibu.js` 70.4%、香港客家 `hionggong.js` 70.7%）。

---

## 安裝與快速上手

### 1. 下載開源中古音與簡繁對照基準

```bash
python3 shared/fetch_open_data.py
# 可選：安裝進階依賴（視覺形近、OpenCC、普通話詞組橋）
pip install -r requirements.txt
# 可選：安裝切韻推導器 Node 驗證依賴（需 Node.js >= 18）
npm --prefix skills/dialect-tshet-uinh-deriver install
```

### 2. 作為 AI Agent Plugin / Skills 使用

- **Antigravity Plugin**：將本倉庫複製或軟連結至 `~/.gemini/config/plugins/sinitic-lexicon-skills`（或工作區 `.agents/plugins/sinitic-lexicon-skills`）。
- **Open Agent Skills / Claude Code / Codex**：將 `skills/` 下任一或全部資料夾複製／連結至 `.agents/skills/` 或 `.claude/skills/` 即可按需載入。

### 3. 直接當 CLI 執行（附內建範例）

```bash
# OCR 原稿結構體檢與詞條對齊抽取字音表
python3 skills/dialect-ocr-to-char-table/scripts/align_word_entries.py \
  --input examples/sample_ocr_entries.tsv --preset hpp \
  --out /tmp/raw_chars.tsv --prov /tmp/raw_prov.tsv --todo /tmp/raw_todo.tsv

# 與 MCPDict 既有參考表做無監督三桶診斷比對（僅供回核原圖）
python3 skills/dialect-ocr-to-char-table/scripts/diff_mcpdict_ref.py \
  --input examples/sample_char_table.tsv --ref examples/sample_mcpdict_ref.tsv \
  --preset hpp --ref-preset ipa_generic --out /tmp/mcpdict_diff.tsv

# 冪等繁簡雙形展開（保護 体／宁 等獨立繁體讀音字）
python3 skills/dialect-ocr-to-char-table/scripts/expand_glyph_forms.py \
  --input /tmp/raw_chars.tsv --out /tmp/final_chars.tsv --dual-chars 体,宁

# 字表多引擎異常審計（支援任意 IPA 或預設方案）
python3 skills/dialect-char-table-audit/scripts/audit_char_table.py \
  --input examples/sample_char_table.tsv --preset hpp --no-visual

# 多音字消歧＋自由變體兼收並蓄
python3 skills/dialect-polyphone-disambig/scripts/disambig_words.py \
  --chars examples/sample_char_table.tsv \
  --words examples/sample_raw_words.tsv \
  --preset hpp --expand-free-variants \
  --out /tmp/disambig_out.tsv --todo /tmp/disambig_todo.tsv

# 音韻輔助簡轉繁
python3 skills/dialect-lexicon-hygiene/scripts/s2t_phon.py \
  --input examples/sample_simp_words.tsv \
  --chars examples/sample_char_table.tsv \
  --out /tmp/trad_out.tsv

# 詞表↔字表雙向反查與多音字註釋覆蓋率檢查
python3 skills/dialect-lexicon-hygiene/scripts/audit_word_char.py \
  --chars examples/sample_char_table.tsv \
  --words examples/sample_word_table.tsv \
  --preset hpp

# 產出中古音 → 方言音韻畫像（供編寫 nk2028 tshet-uinh 推導器）
python3 skills/dialect-tshet-uinh-deriver/scripts/profile_mc_rules.py \
  --input examples/sample_char_table.tsv \
  --preset hpp
```

---

## 授權

本套件所有程式碼、預設配置與文件以 [MIT License](LICENSE) 開源；`shared/fetch_open_data.py` 所拉取之第三方開源基準（`nk2028/tshet-uinh-data`、`nk2028/yitizi`、`nk2028/commonly-used-chinese-characters-and-words`、`OpenCC`）依各上游專案之 CC0／Apache-2.0 授權使用。本倉庫**不含**任何受版權保護之詞典正文或母本數據。
