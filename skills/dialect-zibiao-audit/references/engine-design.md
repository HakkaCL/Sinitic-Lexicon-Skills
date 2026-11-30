# Mathematical Specification of the 5-Engine Character-Table Auditor

## 1. Unsupervised 3-Round Guangyun EM

Given a character table $D = \{(c_i, \text{ini}_i, \text{fin}_i, \text{tone}_i)\}$ and Middle Chinese entries $\mathcal{G}(c_i)$ from `廣韻.csv` (expanded through `yitizi.txt` variants when $c_i$ is absent):

1. Initialize posterior responsibilities uniformly across all Guangyun readings of each character:
   $$w_{i,g}^{(0)} = \frac{1}{|\mathcal{G}(c_i)|}$$
2. **M-step** (smoothed backoff probabilities):
   - Initial probability interpolates `(母, 三/非三, 開合)` with `(母)`:
     $$P(\text{ini} \mid g) = \lambda_1 P(\text{ini} \mid \text{ini\_ctx}_g) + (1 - \lambda_1) P(\text{ini} \mid \mu_g), \quad \lambda_1 = \frac{N_1}{N_1 + 3}$$
   - Final probability interpolates 3 levels: `(開合, 等, 韻, 舒入, 發音部位)` → `(開合, 等, 韻, 舒入)` → `(韻, 舒入)`.
   - Tone probability conditions on `(清濁, 古四聲)`.
3. **E-step**: re-weight $w_{i,g}^{(t)} \propto P(\text{ini}_i \mid g)\,P(\text{fin}_i \mid g)\,P(\text{tone}_i \mid g)$ for 3 iterations.
4. **3-Dimensional Surprisal**:
   $$S(i) = \min_{g \in \mathcal{G}(c_i)} \big(-\ln P(\text{ini}_i \mid g) - \ln P(\text{fin}_i \mid g) - \ln P(\text{tone}_i \mid g)\big)$$

Because every probability table is estimated from the target dialect itself, the model automatically adapts to Hakka (all-voiced → aspirated), Cantonese (yin/yang split), Minnan (b/g/l reflexes), Wu (voiced obstruents preserved), or Mandarin (lost checked codas) with zero manual sound-change rules.

## 2. Unsupervised Cross-Dialect Alignment

For each sister dialect $R$ sharing $\ge 150$ unambiguous monophonic characters with target $T$, the script builds empirical conditional distributions $P(f_T \mid f_R)$ separately for initial, normalized coda, and tone. A reading is corroborated by $R$ if its feature has empirical support $\ge 6\%$ (or $\ge 12$ shared characters).

## 3. Triage Tier Thresholds

| Tier | Trigger Condition | Typical Precision |
|---|---|---|
| `Tier1A` | $S \ge 6.5$, single confusable edit yields $\Delta S \ge 4.5$ and $S' \le 4.0$, plus non-decreasing sister support | Very high (true OCR/print typos) |
| `Tier1B` | $S \ge 9.0$ with $S_{\text{ini}} \ge 2.8, S_{\text{fin}} \ge 2.8$, sister match $\le 10\%$, and a missing Guangyun homophone has 28×28 shift-tolerant cosine similarity $\ge 0.65$ | High (wrong Hanzi OCR swaps) |
| `Tier2` | Syllable appears once in table (`hapax`) and $S \ge 7.5$ | Medium–High |
| `Tier3` | $S \ge 9.5$ AND $\ge 5$ sister dialects with 0 full matches ($\le 15\%$ initial or coda agreement) | Medium (mix of errors + true substratum words) |
