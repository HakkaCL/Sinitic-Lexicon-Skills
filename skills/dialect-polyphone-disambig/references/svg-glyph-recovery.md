# Deterministic Inline SVG Glyph Recovery for Web Dialect Dictionaries

Many legacy Chinese dialect web dictionaries render rare CJK Extension B/C dialect characters (e.g., `𠊎`, `𢆡`, `𠽓`, `𤸁`, `𡳞`, `䟘`)—and occasionally BMP characters missing from legacy fonts—as inline `<img src="data:image/svg+xml;utf8,...">` images without `alt` text.

## Deterministic Proof Rule

In a character-indexed dictionary where every word example under headword character $X$ must contain $X$:

1. Hash each inline `<svg>...</svg>` markup payload to a canonical key $H = \text{md5}(\text{svg})$.
2. For every word example under headword $X$:
   - If the example contains **exactly one distinct SVG hash** $H$, AND literal character $X$ does **not** appear anywhere in the example text, record one vote $H \to X$.
3. As a secondary fallback, check the full definition body of headword $X$ when literal $X$ never appears in the HTML.
4. Accept mapping $H \mapsto X$ **only** when votes are unanimous (or top vote $\ge 3 \times$ runner-up). Leave any unresolved rare SVG as `□` and log it in a separate unresolved-glyph file (e.g., `_有音無字.tsv`) for manual review.

## Empirical Case Study (71k-Entry Web Hakka Dictionary)
- Distinct inline SVGs in 71,258 word items: **271**
- Deterministically decoded: **207 characters (0 ambiguous conflicts)**
- Total occurrences recovered losslessly: **4,110 / 4,346 (94.6%)**, recovering thousands of colloquial Hakka words (`𠊎`, `𢆡`, `𠽓`, `𤸁`, `𡳞`, `䟘`, etc.).
