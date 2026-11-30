# Sinitic Lexicon Skills

面向漢語方言計算語言學的通用 **Agent Skills ＋ 可執行 CLI 套件**（相容 Antigravity Plugin、Open Agent Skills、Claude Code、Codex 與獨立 Python 命令列）。

這套工具從建置 **9 點客家話字音表（59,067 條）** 與 **8 點客家話詞音表（116,963 條）** 的實戰中提煉並徹底通用化，核心演算法採**無監督《廣韻》EM、跨點無監督對齊與配置化音系預設（Preset）**，可直接套用於**粵語、閩語、客語、吳語、贛語、湘語、晉語與官話方言**的字表校勘與詞表建庫。

---

## 包含三個獨立 Skill

> 💡 **漢語方言學研究者請先點「原理與使用說明（人讀）」**：每個 Skill 都備有免寫程式、無須計算語言學背景即可看懂的白話原理頁；`SKILL.md` 則供 AI 助手載入執行。

| Skill | 定位 | 原理與使用說明（人讀） | AI 規範 | 核心腳本 |
|---|---|---|---|---|
| `dialect-zibiao-audit` | **方言字表多引擎審計與 OCR 校錯** | [研究者說明頁](skills/dialect-zibiao-audit/README.md) | [`SKILL.md`](skills/dialect-zibiao-audit/SKILL.md) | `audit_zibiao.py` |
| `dialect-polyphone-disambig` | **方言詞表多音字消歧與自由變體建庫** | [研究者說明頁](skills/dialect-polyphone-disambig/README.md) | [`SKILL.md`](skills/dialect-polyphone-disambig/SKILL.md) | `disambig_words.py`<br>`eval_ablation.py` |
| `dialect-lexicon-hygiene` | **簡繁詞級消歧、字詞互證與合規發佈** | [研究者說明頁](skills/dialect-lexicon-hygiene/README.md) | [`SKILL.md`](skills/dialect-lexicon-hygiene/SKILL.md) | `s2t_phon.py`<br>`audit_word_char.py`<br>`export_release.py` |

---

## 內建音系預設（Presets）

所有腳本透過 `--preset` 解耦音系記法，除內建四套預設外，亦支援傳入自訂 JSON 路徑：

| Preset | 檔案 | 適用範圍 |
|---|---|---|
| `ipa_generic` | [`shared/presets/ipa_generic.json`](shared/presets/ipa_generic.json) | **任意漢語方言**（國際音標 IPA＋調號） |
| `hakka_taiwan` | [`shared/presets/hakka_taiwan.json`](shared/presets/hakka_taiwan.json) | 臺灣客拼（1–8 調，含梅惠／汀州／寶安／香港新界） |
| `jyutping` | [`shared/presets/jyutping.json`](shared/presets/jyutping.json) | 粵拼 Jyutping（1–6 調，支援 7/8/9 入聲調） |
| `tailo` | [`shared/presets/tailo.json`](shared/presets/tailo.json) | 臺羅 Tâi-lô（1–8 調，含 `-h` 喉塞與 `-nn` 鼻化） |

---

## 實戰基準數據（Benchmarks）

在公開的 [`Hakka-Char-Tables`](https://github.com/HakkaCL/Hakka-Char-Tables)（9 點 59,067 條）與 [`Hakka-Word-Tables`](https://github.com/HakkaCL/Hakka-Word-Tables)（8 點 116,963 條）上的實證表現：

- **字表多引擎校錯（`dialect-zibiao-audit`）**：成功於多本 OCR 詞典／同音字表中自動揪出送氣漏標、入聲配舒聲調、形近錯字（如 `己/已/巳`、`碑/碎`、`襖/祆`）並將多點 Tier 1A 壓至 0。
- **多音字五引擎消歧盲測（`dialect-polyphone-disambig`，深圳寶安 15,017 處無偏跨條金標）**：
  - `E1` 七點客家詞表跨點投影：**94.1%**（2,726/2,896）
  - `E2a` 鎖定雙字子詞遷移：**96.7%**（1,802/1,863）
  - `E2b` 留一法全一致二元語素：**97.8%**（2,200/2,249）
  - `E3` 同義項 10:1 優勢先驗：**98.4%**（5,874/5,968）
  - `E4` 廣韻十六攝×普通話詞組破音橋：**90.9%+**
  - *(消融淘汰對照)* 文白語體硬規則僅 **55.7%–73.0%**，依實證結果明確剔除。
- **網頁內聯 SVG 造字確定性還原**：0 歧義還原 **207 個方言字**（4,110/4,346 次出現，**94.6%**）。

---

## 安裝與快速上手

### 1. 下載開源中古音與簡繁對照基準（CC0 / Apache-2.0）

```bash
python3 shared/fetch_open_data.py
# 可選：安裝進階依賴（視覺形近、OpenCC、普通話詞組橋）
pip install -r requirements.txt
```

### 2. 作為 AI Agent Plugin / Skills 使用

- **Antigravity Plugin**：將本倉庫複製或軟連結至 `~/.gemini/config/plugins/sinitic-lexicon-skills`（或工作區 `.agents/plugins/sinitic-lexicon-skills`）。
- **Open Agent Skills / Claude Code / Codex**：將 `skills/` 下任一或全部資料夾複製／連結至 `.agents/skills/` 或 `.claude/skills/` 即可按需載入。

### 3. 直接當 CLI 執行（附內建範例）

```bash
# 字表多引擎異常審計（支援任意 IPA 或預設方案）
python3 skills/dialect-zibiao-audit/scripts/audit_zibiao.py \
  --input examples/sample_char_table.tsv --preset hakka_taiwan --no-visual

# 多音字消歧＋自由變體兼收並蓄
python3 skills/dialect-polyphone-disambig/scripts/disambig_words.py \
  --chars examples/sample_char_table.tsv \
  --words examples/sample_raw_words.tsv \
  --preset hakka_taiwan --expand-free-variants \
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
  --preset hakka_taiwan
```

---

## 授權

本套件所有程式碼、預設配置與文件以 [MIT License](LICENSE) 開源；`shared/fetch_open_data.py` 所拉取之第三方開源基準（`nk2028/tshet-uinh-data`、`nk2028/yitizi`、`OpenCC`）依各上游專案之 CC0／Apache-2.0 授權使用。本倉庫**不含**任何受版權保護之詞典正文或母本數據。
