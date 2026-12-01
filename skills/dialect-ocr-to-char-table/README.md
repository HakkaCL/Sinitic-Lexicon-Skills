# 紙本文獻 OCR 轉方言字音表工作流

> AI Agent 執行規範見 [`SKILL.md`](SKILL.md)；四大文獻結構對策、音系轉換規範、勘誤與 MCPDict 比對細則見 [`references/`](references/)（英文）。

---

## 一、這個工具幫你解決什麼問題？

將紙本方言詞典、地方志、音韻論文或同音字表經過 OCR 掃描成 Markdown／HTML 後，要提煉出一份乾淨可靠的「單字字音表（`char-table`）」，往往遠比想像中險惡。實戰中最常踩到的坑包括：

- **版面默默錯位**：HTML 聲韻調大表只要有一列多出或少掉一個 `<td>`，整排韻母（例如 `ioŋ` 與 `uŋ`）就會悄悄集體右移；同音字表漏掃最後一頁或漏讀右半欄，整塊高頻字直接蒸發。
- **記音慣例藏雷**：把類漢語拼音的零聲母 `y-`/`w-` 粗暴剝除，會把 `yɑ`、`ye`、`we` 的 `i-`/`u-` 介音整批洗掉；變調標記 `X（< Y）` 沒還原成單字本調；輕聲助詞混進單字讀音。
- **詞典釋義與同義替換污染**：單字頭夾帶語義領域括號（如 `（火）烧` 被誤抽成字頭 `火`）；多點合編詞典裡，某地詞形用同義詞替代，硬做字音一一對齊就會生出一堆假讀音。
- **勘誤表靜默失效**：直接改動 OCR 原始檔會破壞掃描頁清單與校驗碼；寫成獨立勘誤規則時，只要音標寫差一個字元（如把 `ŋɔk7` 寫成 `ŋok7`），規則 0 命中卻毫無報警。
- **簡繁雙形展開造出假字音**：像 `体`（客語讀 `bun5`，與 `體` 無關）、`宁`（本字讀 `zhù`）這類兼具獨立繁體讀音的漢字，盲目簡轉繁會造出不存在的 `體 bun5`。

**本 Skill 把從「原始 OCR 文稿」到「可審計、可重複建置字音表」的完整流水線標準化**，並整合 **MCPDict（漢字音典）既有字表參照比對**，在進入下游音韻審計前就把結構漏字與掃描錯音擋在門外。

---

## 二、整體流程

```mermaid
flowchart TD
    A["紙本掃描 OCR 文稿<br/>（Markdown / HTML，保持唯讀不改）"] --> B["① 結構與符號體檢<br/>inspect_ocr_source.py"]
    B --> C{"判斷文獻體例"}
    C -->|"同音字表 / 聲韻調 HTML 網格"| D1["薄適配層解析<br/>（零靜默丟棄斷言＋音系合約檢查）"]
    C -->|"單點詞典 / 方志 / 多點合編詞典"| D2["薄適配層抽詞條<br/>→ align_word_entries.py<br/>（單字種子→多輪詞級對齊→投票剪枝＋宣告式勘誤）"]
    D1 --> E["初版字音表＋溯源表＋待核清單"]
    D2 --> E
    E --> F["② MCPDict 既有字表診斷比對（可選）<br/>diff_mcpdict_ref.py"]
    F -->|"僅作疑點雷達，嚴禁抄錄<br/>一律回核 300 dpi 原圖→補入宣告式勘誤"| D2
    E --> G["③ 冪等繁簡雙形展開<br/>expand_glyph_forms.py<br/>（保護 体／宁 等獨立繁體讀音字）"]
    G --> H["④ 交接下游質量閘門<br/>dialect-char-table-audit（廣韻 EM＋形近反查）"]
```

---

## 三、四大紙本文獻體例與核心防線

| 文獻體例 | 典型長相 | 最容易踩的坑 | 本工具的自動化防線 |
|---|---|---|---|
| **同音字表** | `### 韻母`＋聲母行＋`[1]`–`[8]` 調組 | 掃描漏右欄、漏末頁（如漏掉整塊入聲韻）、非空行正則漏配被靜默跳過 | `inspect_ocr_source.py` 列出所有被跳過的非空行與字數過少韻部；`common_chars.txt` 高頻常用字覆蓋探針 |
| **聲韻調 HTML 網格** | `<table>`（行首 `<th>` 聲母組 × 欄首 `<th>` 韻母 × `<br>` 分列） | 單列 `<td>` 欄數增減導致整行音節錯位；單格 `<br>` 行數超出聲母數 | `inspect_ocr_source.py` 逐表逐列強制比對 `<td>` 數量與 `<br>` 行數上限，抓出每一處錯欄 |
| **單點詞典／方志** | `【詞頭】音節 釋義` 或 `詞（音）` | 語義括號誤當字頭、變調未還原、連讀釋義對不齊、獨例誤配生出偽多音字 | `align_word_entries.py` 單字種子→多輪 `hits>=1 & mismatches<=1` 對齊→投票剪枝→自動產生 `~` 例詞註釋 |
| **多點合編詞典** | 一條普通話詞目下並排多地方言詞形與注音 | 異詞同義替換（字面字數巧合相等但非本字）、同行混排括號嵌套 | 支援 `--sister-chars` 姊妹點聲母／韻尾兼容度過濾，自動攔截跨方言同義替換污染 |

---

## 四、用 MCPDict（漢字音典）抓漏與校錯——怎麼用才合乎學術規範？

很多漢語方言（或其同片姊妹點）在開源的 [`osfans/MCPDict`](https://github.com/osfans/MCPDict) 裡已經有同書或鄰近文獻的整理成果。`diff_mcpdict_ref.py` 提供兩階段輔助：

1. **檢索同點或同片參考表**：搜尋本地 MCPDict 鏡像或直接線上拉取 `_詳情.json`，看看有沒有同方言點、同參考文獻或同分區的既有字表。
2. **無監督三桶診斷比對**：就算兩張表一個用國際音標、一個用拼音方案，一個用繁體、一個用簡體／異體字，程式也會透過共有單音字自動學習聲母、韻尾與調類的對應關係，並透過 `nk2028/yitizi` 橋接異體字，輸出三桶高價值疑點：

| 輸出分類 | 含義 | 最擅長揪出什麼錯誤？ |
|---|---|---|
| `MISSING_IN_OURS` | 參考表有收、我方沒收（自動按參考表**韻母**與**聲母**聚合統計） | 若缺字集中在某 1–2 個韻母或聲母，幾乎必是**漏掃描頁、漏右欄或解析截斷**！ |
| `MISMATCH_HIGH` / `MISMATCH_1DIM` | 同字不同音（標出差異維度：聲母／韻尾／調類） | 精準定位送氣漏標、調號誤認、音標看走眼等 OCR 錯音 |
| `EXTRA_IN_OURS` | 我方多出、參考表沒收 | 快速篩出掃描認錯的形近錯字（以及新版詞典實際增收的新字） |

> ⚠️ **嚴格學術與版權紅線**：MCPDict 僅作「**疑點雷達（Diagnostic Oracle）**」，**嚴禁直接把 MCPDict 的讀音或漏字抄進自己的字表**。每一條比對出來的差異，都必須回到**你自己的 300 dpi 原書掃描頁或田調錄音**核實，確認是原書漏錄／OCR 誤識後，再寫入獨立的宣告式勘誤表（`--word-fix` / `--loan` / `--drop`）。

---

## 五、不可變原稿 ＋ 帶命中斷言的宣告式勘誤 ＋ 冪等雙形展開

1. **永不手改封存的 OCR 原稿**：已校驗過的 `final.md`（連同掃描頁清單與 sha256 收據）應保持唯讀；所有確認後的修訂集中在外部宣告式勘誤檔（詞形修訂、借字還原、錯讀剔除）。
2. **強制命中計數斷言**：`align_word_entries.py` 執行結束時會檢查每一條勘誤規則是否真的被觸發；若有規則「0 命中」（例如音標拼錯、上游修訂後失效），立刻在終端發出警告，杜絕勘誤表靜默失效。
3. **冪等簡繁雙形展開（`expand_glyph_forms.py`）**：
   - 自動區分 `繁`、`簡`、`通`，既保留一簡對多繁的音義區分（如 `乾 gon1`／`幹 gon5` 對應兩條 `簡` 行 `干 gon1`、`干 gon5`），又保護 `--dual-chars`（預設 `体,宁`）不致捏造出不存在的繁體讀音（如 `體 bun5`）。
   - 嚴格保證**冪等性**：對輸出檔再跑一次，結果與前一次逐位元組完全一致，放心放進自動化建置腳本。

---

## 六、怎麼開始使用？

### 方式一：透過 AI 助手執行
安裝本套件為 Skill／Plugin 後，直接把 OCR Markdown 路徑交給 AI 助手：
> 「請用 `dialect-ocr-to-char-table` 先體檢 `ocr/final.md`，判斷文獻體例並檢查有沒有錯欄、漏行或 `y-`/`w-` 介音陷阱，然後幫我寫一個薄適配層接上 `align_word_entries.py` 抽字表，並上 MCPDict 查有沒有同點參考表可做診斷比對。」

### 方式二：終端機直接執行

```bash
# 0. 下載《廣韻》、異體字表與常用漢字覆蓋探針基準
python3 shared/fetch_open_data.py

# 1. 體檢 OCR 原稿結構、HTML 欄數、音標符號與 Unicode 邊界
python3 skills/dialect-ocr-to-char-table/scripts/inspect_ocr_source.py \
  --input 你的OCR原稿.md --out /tmp/inspect.md

# 2. 從標準化詞條抽取單字字音表（附自帶範例）
python3 skills/dialect-ocr-to-char-table/scripts/align_word_entries.py \
  --input examples/sample_ocr_entries.tsv \
  --preset hakka_taiwan \
  --out /tmp/raw_chars.tsv \
  --prov /tmp/raw_prov.tsv \
  --todo /tmp/raw_todo.tsv

# 3. 查詢 MCPDict 目錄，並做無監督三桶診斷比對（僅供回核原圖）
python3 skills/dialect-ocr-to-char-table/scripts/diff_mcpdict_ref.py \
  --fetch-online --search 興寧

python3 skills/dialect-ocr-to-char-table/scripts/diff_mcpdict_ref.py \
  --input examples/sample_char_table.tsv \
  --ref examples/sample_mcpdict_ref.tsv \
  --preset hakka_taiwan --ref-preset ipa_generic \
  --out /tmp/mcpdict_diff.tsv

# 4. 冪等展開繁簡雙形（保護 体／宁 等獨立繁體讀音字）
python3 skills/dialect-ocr-to-char-table/scripts/expand_glyph_forms.py \
  --input /tmp/raw_chars.tsv \
  --out /tmp/final_chars.tsv \
  --dual-chars 体,宁
```

完成抽取後，建議接續執行 [`dialect-char-table-audit`](../dialect-char-table-audit/README.md) 進行《廣韻》EM 與視覺形近錯字審計，將高置信度殘留錯誤壓至 0。
