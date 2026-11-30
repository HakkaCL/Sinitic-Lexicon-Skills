# TshetUinh (`tshet-uinh`) Deriver Authoring Specification

Concise reference for writing modern Sinitic dialect derivers compatible with `tshet-uinh` (≥ 0.15), `tshet-uinh-deriver-tools` (≥ 0.2), the web Autoderiver, and `nk2028/tshet-uinh-examples`.

---

## 1. Execution Contract & Option Schema

A deriver file is the **function body** evaluated with implicit parameters `(TshetUinh, 選項 = {}, 音韻地位, 字頭 = null)`:

```js
/** @type { 音韻地位['屬於'] } */
const is = (...x) => 音韻地位.屬於(...x);
/** @type { 音韻地位['判斷'] } */
const when = (...x) => 音韻地位.判斷(...x);

// 1. When called without 音韻地位, return the option schema array
if (!音韻地位) return [
  ['文白讀', [1, '文上白下', '僅白讀', '僅文讀']],
  ['音標', [1, '拼音方案', '國際音標 (IPA)']],
  ['標調方式', [1, '數字調號', '數字調值', '折線調值']],
];
```

- Dropdown option format: `['選項名', [defaultIndex1Based, '選項1', '選項2', ...]]`
- Boolean option format: `['選項名', defaultBool]` (or `['選項名', defaultBool, { text: '顯示文案', hidden: cond }]`)
- When outputting both literary (`文讀`) and colloquial (`白讀`) forms (`文上白下`), deduplicate when identical and join distinct forms with `'\n'`.

---

## 2. `音韻地位` Query DSL (`屬於` / `判斷`)

### Available Predicates
- **Six core elements**:
  - `……母` (38 initials: `幫滂並明 端透定泥 知徹澄孃 精清從心邪 莊初崇生俟 章昌常書船 日 見溪羣疑 影曉匣云以 來`)
  - `呼`: `開口`, `合口`, `開合中立`
  - `……等` (`一`, `二`, `三`, `四`; combinable, e.g., `一二等`, `三四等`)
  - `類`: `A類`, `B類`, `C類`, `不分類` (combinable, e.g., `AC類`)
  - `……韻` (58 flat-tone rhymes, plus `祭泰夬廢`; combinable, e.g., `東模韻`, `支脂之韻`)
  - `……聲` (`平聲`, `上聲`, `去聲`, `入聲`, `舒聲`, `仄聲`)
- **Extended attributes**:
  - `……組` (`幫`, `端`, `知`, `精`, `莊`, `章`, `見`, `影` — combinable, e.g., `知莊章組`, `見影組`)
  - `……音` (`脣音`, `舌音`, `齒音`, `牙音`, `喉音`; combinable, e.g., `舌齒音`, `牙喉音`)
  - `……攝` (16 攝: `通江止遇蟹臻山效果假宕梗曾流深咸`; combinable, e.g., `宕江攝`, `梗曾攝`)
  - `清濁`: `全清`, `次清`, `全濁`, `次濁`, `清音`, `濁音`
  - `韻別`: `陰聲韻`, `陽聲韻`, `入聲韻`
  - `鈍音` (`幫見影組`) / `銳音` (non-`鈍音`)
- **Boolean operators** (must be space-separated):
  - AND: whitespace (implicit), `且`, `&&`
  - OR: `或`, `||`
  - NOT: `非`, `!`
  - Grouping: `( ... )`

### `音韻地位.判斷(rules, errorMsg)` Rules
- Evaluates `[condition, result]` pairs top-to-bottom; first match wins.
- `result` can be a nested rule array.
- Use `''` (empty string) or `true` as the catch-all fallback in the final entry.
- Pass a non-empty error string (e.g., `'無聲母規則'`) as the second argument so any uncovered `音韻地位` throws loudly during exhaustive testing.
- Dynamic condition trick for strata: `[!白讀 && '幫滂並母 C類', 'f']` (when `白讀 === true`, the condition evaluates to `false` and is skipped cleanly).

---

## 3. Common Traps to Avoid

1. **Labials (`脣音`) have NO `開口`/`合口` distinction (`呼 === null`, i.e., `開合中立`)**:
   - Writing `'合口'` will **NOT** match `幫組` entries (including `凡韻`, `微韻`, `文韻`, `虞韻`, `灰韻`, `魂韻`, `元韻`!).
   - Always include `脣音` explicitly or match the rhyme directly (e.g., `'脣音 或 合口'`, `'凡韻'`, `'文韻 脣音'`).
2. **Open/closed-neutral rhymes (`開合中立韻`: `東冬鍾江模尤侯`)**:
   - Like labials, `模韻` and `東韻` have `呼 === null`. If you want velars/laryngeals to labialize before `模`/`東` (e.g., `匣母 → f/w`), write `'合口 或 東模韻'`, not `'合口'` alone.
3. **`來`, `日`, `以` have `組 === null`**:
   - `來母` belongs to `舌音` (`組 = null`), `日母` belongs to `齒音` (`組 = null`), and `以母` belongs to `喉音` (`組 = null`, NOT `影組`!).
   - `曉`, `匣`, `影`, `云` are all `影組`.
   - Always list `來母`, `日母`, `以母` explicitly rather than assuming `端組`/`章組`/`影組` covers them.
4. **C-class (`C類`) rhymes for labiodentalization (`輕脣化`)**:
   - Exact 16 rhymes carrying `類 === 'C'`: `東(三) 鍾 之 嚴 微 魚 虞 文 殷 元 歌(三) 陽 蒸 尤 凡 廢`.
   - `幫滂並母 C類` cleanly captures traditional 非敷奉母; `明母 C類` captures 微母.
5. **Rare marginal positions (like `端四麻平`「爹」)**:
   - Every `when([...])` block must include a safe fallback branch so all **3,804** `音韻地位` in `資料.iter音韻地位()` succeed without throwing.

---

## 4. Recommended Two-Stage Skeleton

```js
function 聲母規則(白讀) {
  return when([
    [!白讀 && '幫滂並母 C類', 'f'],
    ['幫母', 'b'],
    // ... group cleanly by 幫 / 端來 / 精莊 / 知章 / 見 / 影以日
  ], '無聲母規則');
}

function 韻母規則(白讀) {
  return when([
    ['通攝', [ /* ... */ ]],
    // ... cover all 16 攝 explicitly, with fallback '' inside each 攝
  ], '無韻母規則');
}

function 聲調規則(白讀) {
  return when([
    ['平聲', [['清音', '1'], ['濁音', '2']]],
    ['上聲', [ /* ... */ ]],
    ['去聲', [ /* ... */ ]],
    ['入聲', [ /* ... */ ]],
  ], '無聲調規則');
}

function 推導(白讀) {
  let 聲母 = 聲母規則(白讀);
  let 韻母 = 韻母規則(白讀);
  const 聲調 = 聲調規則(白讀);

  // Stage 2: Surface phonotactic post-processing
  if (is`入聲`) {
    // e.g. -m/-n/-ng -> -b/-d/-g (or -p/-t/-k)
  }
  // e.g. medial loss after retroflexes/labiodentals, palatalization, apical vowels, syllabic nasals

  return { 聲母, 韻母, 聲調 };
}
```
