# Copyright Boundary & Two-Repository Architecture

Digitizing in-copyright dialect dictionaries requires a strict separation between **research work artifacts** and **factual public linguistic datasets**.

## Two-Repository Separation

| Repository | Visibility | Allowed Contents |
|---|---|---|
| Working repo (e.g., `*-Work`) | **Private** | OCR transcriptions, builder scripts, `_provenance.tsv` (line numbers & short gloss summaries used for s2t/polyphone disambiguation), `_審計.tsv`, `_有音無字.tsv`, `_待辦.tsv`, external reference snapshots |
| Public Release | **Public** (CC BY 4.0) | Final character/word–pronunciation TSVs ONLY, `docs/schema.md`, per-dialect `README.md`, `NOTICE.md`, `LICENSE-DATA` |

## What Must NEVER Enter the Public Release

1. Dictionary definitions, Mandarin translations, or usage glosses.
2. Full illustrative example sentences (distinguish true proverbs/idioms from editorial usage examples).
3. Scanned page images or original layout/pagination reproductions.
4. Internal `_provenance.tsv` / `_審計.tsv` / `_待辦.tsv` files.

## Recommended `NOTICE.md` Template

```markdown
# NOTICE

本庫僅收錄字／詞形與讀音對應（事實性語言學資料），不含母本釋義、普通話對譯、例句、書頁影像或版面編排。

## 母本
| 方言點 | 母本 | 說明 |
|---|---|---|
| <點名> | <作者《書名》，出版社，年份> | <抽取範圍與換算說明> |

## 權利與使用限制
上述母本（開源授權來源除外）仍在版權期內，權利屬原作者、編者與出版社。本庫整理成果以 CC BY 4.0 發佈，供方言學研究、教學與檢索使用，不得再分發母本內容。如權利人認為本庫內容不當，請開 issue，會即時移除。
```
