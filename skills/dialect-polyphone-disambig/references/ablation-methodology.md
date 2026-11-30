# Empirical Blind Ablation Methodology (Case Study)

Before enabling any automatic polyphone disambiguation engine on a new dialect, construct two complementary held-out gold sets directly from the source lexicon:

1. **Unbiased Cross-Entry Gold Set**: Words appearing under a polyphonic character's own specific `homograph` entry—mask the headword lock and test whether each engine predicts the attested reading. Covers both colloquial and literary registers without selection bias.
2. **Adversarial Masked-Inline Gold Set**: Words where the lexicographer explicitly wrote an inline pronunciation annotation—mask the inline note. These are systematically harder because editors disproportionately annotate non-default readings.

## Real Benchmark Results (Shenzhen Bao'an Hakka, 59k words)

Evaluated on **15,017 unbiased gold positions** and **7,741 adversarial masked-inline positions**:

| Engine | Unbiased Precision | Adversarial Precision | Decision |
|---|---:|---:|---|
| **E1** Sister-dialect word-table 3D projection (7 Hakka dialects) | **94.1%** (2,726/2,896) | **93.5%** (1,385/1,481) | **Keep** |
| **E2a** Locked 2-char subword → 3+ char compound | **96.7%** (1,802/1,863) | — | **Keep** |
| **E2b** Leave-one-out unanimous bigram (`count >= 2`) | **97.8%** (2,200/2,249) | — | **Keep** |
| **E3** Dictionary homograph `>= 10:1` dominance prior | **98.4%** (5,874/5,968) | **94.7%** (2,396/2,530) | **Keep (last in cascade)** |
| **E4** Guangyun 16-she × `pypinyin.phrases_dict` bridge | **90.9%+** (after 16-she 入/去 fix) | **88.5%+** | **Keep (run before E3)** |
| *(Rejected)* Hard register rule (`〔書面〕→文讀`, `〈口語〉→白讀`) | **73.0% / 55.7%** | 64.0% | **Rejected** |

### Why Register-Based 文白 Hard Rules Failed (Key Dialectology Lesson)
Even when a dictionary explicitly marks colloquial `〈〉` vs. literary `〔〕` registers AND Middle Chinese rule engines cleanly separate literary vs. colloquial reflexes, forcing `〔書面〕→文讀` only achieved 73% precision because:
1. Many 2-reading pairs that look like 文/白 splits (e.g. `上 song3/song1`, `刺 ci5/ciug7`) are actually **syntactic/semantic splits** (verb vs. locative).
2. Everyday colloquial compounds frequently borrow literary morphemes (`學生`, `衛生`, `醫生`) while idiomatic phrases preserve colloquial readings.
3. **E1 (sister word tables)** and **E2 (within-dialect collocation bootstrap)** solve Hakka-specific 文/白 strata far more accurately (94%–98%) without register guesswork.

### Why Engine Order Matters (`E0 → E1 → E2 → E4 → E3`)
Always place frequency fallback **E3** *after* phrase-sensitive **E4**. Otherwise a `10:1` dominant reading (e.g., `彈 tan2` vs. `tan3`) overrides genuine attested minority-reading compounds (`彈藥`).
