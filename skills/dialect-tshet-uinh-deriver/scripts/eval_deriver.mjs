#!/usr/bin/env node
/**
 * Official TshetUinh (切韻) deriver verification & empirical benchmark harness.
 *
 * Checks:
 *   1. Option schema validation via tshet-uinh-deriver-tools
 *   2. Anti-hardcoding / parsimony audit (flags 字頭 lookups & inline Hanzi tables)
 *   3. Exhaustive runtime coverage across all 3,804 TshetUinh 音韻地位 (zero errors)
 *   4. Empirical accuracy against a dialect character table (all chars + strict 1-to-1
 *      Ini/Fin/Tone breakdown + per-16-攝 table + clustered systematic residuals)
 *
 * Usage:
 *   node eval_deriver.mjs --deriver path/to/dialect.js \
 *     [--chars path/to/chars.tsv] [--preset hpp] \
 *     [--options '{"文白讀":"文上白下"}'] [--out-exceptions exceptions.tsv]
 */

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import TshetUinh, { 資料 } from 'tshet-uinh';
import { 推導方案 } from 'tshet-uinh-deriver-tools';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, '..', '..', '..');
const PRESETS_DIR = path.join(REPO_ROOT, 'shared', 'presets');

const SHE_ORDER = ['通', '江', '止', '遇', '蟹', '臻', '山', '效', '果', '假', '宕', '梗', '曾', '流', '深', '咸'];
const TONE_TRAIL_RE = /\*?([0-9]+[a-z]?)(['\-=+*@?/\\]*(?:`[0-9]+)?)$/;

function parseArgs(argv) {
  const args = {
    deriver: null,
    chars: null,
    preset: 'ipa_generic',
    options: '{}',
    charCol: null,
    pronCol: null,
    includeSimplified: false,
    normPred: [],
    normGold: [],
    outExceptions: null,
    minResidual: 4,
    heldoutMod: 0,
    heldoutFold: 0,
    json: false,
  };
  const nextVal = (flag, idx) => {
    if (idx + 1 >= argv.length) {
      console.error(`[error] Missing value for ${flag}`);
      process.exit(2);
    }
    return argv[idx + 1];
  };
  for (let i = 2; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--deriver') { args.deriver = nextVal(a, i); i++; }
    else if (a === '--chars') { args.chars = nextVal(a, i); i++; }
    else if (a === '--preset') { args.preset = nextVal(a, i); i++; }
    else if (a === '--options') { args.options = nextVal(a, i); i++; }
    else if (a === '--char-col') { args.charCol = nextVal(a, i); i++; }
    else if (a === '--pron-col') { args.pronCol = nextVal(a, i); i++; }
    else if (a === '--include-simplified') args.includeSimplified = true;
    else if (a === '--norm-pred') { args.normPred.push(nextVal(a, i)); i++; }
    else if (a === '--norm-gold') { args.normGold.push(nextVal(a, i)); i++; }
    else if (a === '--out-exceptions') { args.outExceptions = nextVal(a, i); i++; }
    else if (a === '--min-residual') { args.minResidual = parseInt(nextVal(a, i), 10); i++; }
    else if (a === '--heldout-mod') { args.heldoutMod = parseInt(nextVal(a, i), 10); i++; }
    else if (a === '--heldout-fold') { args.heldoutFold = parseInt(nextVal(a, i), 10); i++; }
    else if (a === '--json') args.json = true;
    else if (a === '--help' || a === '-h') {
      console.log(`Usage: node eval_deriver.mjs --deriver <file.js> [--chars <table.tsv>] [--preset <name|json>] [--options '<json>'] [--out-exceptions <file.tsv>] [--min-residual 4] [--norm-pred 'regex=repl'] [--norm-gold 'regex=repl'] [--heldout-mod 5 --heldout-fold 0] [--json]`);
      process.exit(0);
    } else {
      console.error(`[error] Unknown argument: ${a}`);
      process.exit(2);
    }
  }
  if (!args.deriver) {
    console.error('[error] --deriver <path/to/deriver.js> is required.');
    process.exit(1);
  }
  if (Number.isNaN(args.minResidual) || Number.isNaN(args.heldoutMod) || Number.isNaN(args.heldoutFold)) {
    console.error('[error] --min-residual, --heldout-mod, and --heldout-fold must be integers.');
    process.exit(2);
  }
  if (args.heldoutMod > 1 && (args.heldoutFold < 0 || args.heldoutFold >= args.heldoutMod)) {
    console.error(`[error] --heldout-fold (${args.heldoutFold}) must satisfy 0 <= fold < heldout-mod (${args.heldoutMod}).`);
    process.exit(2);
  }
  return args;
}

function loadPreset(nameOrPath) {
  let p = nameOrPath;
  if (!fs.existsSync(p)) p = path.join(PRESETS_DIR, `${nameOrPath}.json`);
  if (!fs.existsSync(p)) {
    throw new Error(`Preset '${nameOrPath}' not found in ${PRESETS_DIR}`);
  }
  const data = JSON.parse(fs.readFileSync(p, 'utf8'));
  data._initialsSorted = [...(data.initials || [])].filter(Boolean).sort((a, b) => b.length - a.length);
  data._syllabic = new Set(data.syllabic_finals || []);
  return data;
}

function splitSyllable(syl, preset) {
  const s = (syl || '').trim();
  if (!s) return { ini: '', fin: '', tone: '' };
  const m = s.match(TONE_TRAIL_RE);
  const tone = m ? m[1] : '';
  const body = m ? s.slice(0, m.index) : s;
  if (preset._syllabic.has(body)) return { ini: '', fin: body, tone };
  for (const ini of preset._initialsSorted) {
    if (body.startsWith(ini) && body.length > ini.length) {
      return { ini, fin: body.slice(ini.length), tone };
    }
  }
  return { ini: '', fin: body, tone };
}

function buildNormalizer(specs) {
  const rules = specs.map(spec => {
    const idx = spec.indexOf('=');
    if (idx < 0) throw new Error(`Invalid regex spec '${spec}', expected 'pattern=replacement'`);
    return [new RegExp(spec.slice(0, idx), 'g'), spec.slice(idx + 1)];
  });
  return s => {
    let cur = s;
    for (const [re, rep] of rules) cur = cur.replace(re, rep);
    return cur;
  };
}

function stripJsComments(code) {
  return code
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/(^|[^:\\])\/\/.*$/gm, '$1');
}

function auditCodeHygiene(code) {
  const stripped = stripJsComments(code);
  const effectiveLines = stripped.split('\n').filter(l => l.trim().length > 0).length;
  const warnings = [];

  if (/(?<![\p{L}\p{N}_$])字頭(?![\p{L}\p{N}_$])/u.test(stripped)) {
    warnings.push('Code references `字頭` (character-level hardcoding violates pure phonological derivation).');
  }
  // Flag long inline Hanzi string literals that look like character exception tables
  const hanziStrings = stripped.match(/['"`][\u3400-\u9fff]{6,}['"`]/g) || [];
  const suspicious = hanziStrings.filter(s => !/[母組音攝韻等呼聲類平上去入清濁開口合讀調號值折線拼音方案國際標準表文白]/.test(s));
  if (suspicious.length > 0) {
    warnings.push(`Possible inline Hanzi exception table(s): ${suspicious.slice(0, 3).join(', ')}`);
  }
  return { effectiveLines, warnings };
}

function detectCol(headers, cands, required = true) {
  for (const c of cands) {
    const idx = headers.indexOf(c);
    if (idx >= 0) return idx;
  }
  if (required) throw new Error(`None of columns [${cands.join(', ')}] found in header [${headers.join(', ')}]`);
  return -1;
}

function loadCharTable(tsvPath, charCol, pronCol, includeSimplified) {
  const lines = fs.readFileSync(tsvPath, 'utf8').trim().split(/\r?\n/);
  const headers = lines[0].split('\t').map(s => s.trim());
  const ci = charCol ? detectCol(headers, [charCol]) : detectCol(headers, ['#字', '字', 'char', '#char']);
  const pi = pronCol ? detectCol(headers, [pronCol]) : detectCol(headers, ['客拼', '粵拼', '臺羅', '拼音', '讀音', '音標', 'pron', 'ipa']);
  const fi = detectCol(headers, ['字形', 'script'], false);
  const map = new Map();
  for (let i = 1; i < lines.length; i++) {
    if (!lines[i].trim()) continue;
    const cols = lines[i].split('\t');
    const ch = (cols[ci] || '').trim();
    const pron = (cols[pi] || '').trim();
    if (ch.length !== 1 || !pron) continue;
    if (!includeSimplified && fi >= 0 && (cols[fi] || '').trim() === '簡') continue;
    if (!map.has(ch)) map.set(ch, []);
    map.get(ch).push(pron);
  }
  return { map, pronColName: headers[pi] };
}

function stableHash(str) {
  let h = 2166136261;
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function main() {
  const args = parseArgs(process.argv);
  const code = fs.readFileSync(args.deriver, 'utf8');
  const opts = JSON.parse(args.options);
  const preset = loadPreset(args.preset);
  const normPred = buildNormalizer(args.normPred);
  const normGold = buildNormalizer(args.normGold);

  // 1. Code hygiene check
  const hygiene = auditCodeHygiene(code);

  // 2. Compile & validate option schema
  const rawFn = new Function('TshetUinh', '選項 = {}', '音韻地位', '字頭 = null', code).bind(undefined, TshetUinh);
  const scheme = new 推導方案(rawFn);
  const schemaCfg = scheme.方案設定();
  const optionList = schemaCfg.列表 || [];
  if (schemaCfg.解析錯誤 && schemaCfg.解析錯誤.length) {
    hygiene.warnings.push(`Option schema parse errors: ${JSON.stringify(schemaCfg.解析錯誤)}`);
  }
  const deriver = scheme(opts);

  // 3. Exhaustive 3,804-position coverage test
  let totalPos = 0;
  const posErrors = [];
  for (const pos of 資料.iter音韻地位()) {
    totalPos++;
    try {
      const out = deriver(pos);
      if (typeof out !== 'string' || !out.trim()) {
        posErrors.push(`${pos.描述}: empty/non-string output (${JSON.stringify(out)})`);
      }
    } catch (e) {
      posErrors.push(`${pos.描述}: ${e.message}`);
    }
  }

  const summary = {
    deriver: path.basename(args.deriver),
    effectiveLines: hygiene.effectiveLines,
    hygieneWarnings: hygiene.warnings,
    optionsCount: optionList.length,
    positionsTotal: totalPos,
    positionsPassed: totalPos - posErrors.length,
    positionsFailed: posErrors.length,
    samplePosErrors: posErrors.slice(0, 10),
  };

  if (!args.chars) {
    if (args.json) {
      console.log(JSON.stringify(summary, null, 2));
    } else {
      console.log(`=== Deriver Verification: ${summary.deriver} ===`);
      console.log(`Effective LOC: ${summary.effectiveLines} | Options declared: ${summary.optionsCount}`);
      console.log(`Exhaustive 音韻地位 test: ${summary.positionsPassed}/${summary.positionsTotal} OK (${summary.positionsFailed} errors)`);
      if (summary.hygieneWarnings.length) {
        console.log('Hygiene warnings:\n  - ' + summary.hygieneWarnings.join('\n  - '));
      }
      if (posErrors.length) {
        console.log('Position errors (first 10):\n  - ' + posErrors.slice(0, 10).join('\n  - '));
      }
    }
    process.exit(posErrors.length > 0 ? 1 : 0);
  }

  // 4. Empirical evaluation against dialect char table
  const { map: table, pronColName } = loadCharTable(args.chars, args.charCol, args.pronCol, args.includeSimplified);
  let allN = 0, allL1 = 0, allL2 = 0, allUnion = 0;
  let sN = 0, sL1 = 0, sUnion = 0, sIni = 0, sFin = 0, sTone = 0;
  const sheStats = new Map();
  const errIni = new Map();
  const errFin = new Map();
  const errTone = new Map();
  const exceptions = [];

  for (const [ch, rawGoldList] of table.entries()) {
    const entries = 資料.query字頭(ch);
    if (!entries.length) continue;
    if (args.heldoutMod > 1) {
      if ((stableHash(entries[0].音韻地位.描述) % args.heldoutMod) !== args.heldoutFold) continue;
    }

    allN++;
    const goldList = rawGoldList.map(normGold);
    const goldSet = new Set(goldList);
    const unionPreds = new Set();
    const l1Preds = new Set();
    const l2Preds = new Set();

    for (const e of entries) {
      const out = String(deriver(e.音韻地位, ch));
      const lines = out.split('\n').map(s => normPred(s.trim())).filter(Boolean);
      if (!lines.length) continue;
      for (const p of lines) unionPreds.add(p);
      l1Preds.add(lines[0]);
      l2Preds.add(lines[lines.length - 1]);
    }

    const hitL1 = [...l1Preds].some(p => goldSet.has(p));
    const hitL2 = [...l2Preds].some(p => goldSet.has(p));
    const hitU = [...unionPreds].some(p => goldSet.has(p));
    if (hitL1) allL1++;
    if (hitL2) allL2++;
    if (hitU) allUnion++;

    if (entries.length === 1 && goldList.length === 1) {
      const pos = entries[0].音韻地位;
      const gPron = goldList[0];
      const gParts = splitSyllable(gPron, preset);
      const pParts = [...unionPreds].map(p => splitSyllable(p, preset));

      sN++;
      if (hitL1) sL1++;
      if (hitU) sUnion++;
      const iOk = pParts.some(p => p.ini === gParts.ini);
      const fOk = pParts.some(p => p.fin === gParts.fin);
      const tOk = pParts.some(p => p.tone === gParts.tone);
      if (iOk) sIni++;
      if (fOk) sFin++;
      if (tOk) sTone++;

      const she = pos.攝;
      if (!sheStats.has(she)) sheStats.set(she, { n: 0, whole: 0, fin: 0 });
      const st = sheStats.get(she);
      st.n++;
      if (hitU) st.whole++;
      if (fOk) st.fin++;

      if (!hitU) {
        const diffTags = [];
        if (!iOk) {
          diffTags.push('聲');
          const pInis = [...new Set(pParts.map(x => x.ini || '∅'))].join('/');
          const k = `${pos.母}母(${pos.等}${pos.呼 || ''}): ${pInis} → ${gParts.ini || '∅'}`;
          errIni.set(k, (errIni.get(k) || 0) + 1);
        }
        if (!fOk) {
          diffTags.push('韻');
          const pFins = [...new Set(pParts.map(x => x.fin))].join('/');
          const zu = pos.組 ? `${pos.組}組` : `${pos.母}母`;
          const k = `${pos.攝}${pos.等}${pos.呼 || ''} ${pos.韻}韻 ${zu}: ${pFins} → ${gParts.fin}`;
          errFin.set(k, (errFin.get(k) || 0) + 1);
        }
        if (!tOk) {
          diffTags.push('調');
          const pTones = [...new Set(pParts.map(x => x.tone))].join('/');
          const k = `${pos.聲}聲 ${pos.清濁}: ${pTones} → ${gParts.tone}`;
          errTone.set(k, (errTone.get(k) || 0) + 1);
        }
        exceptions.push([ch, pos.描述, pos.攝, [...unionPreds].join(' / '), gPron, diffTags.join('+')]);
      }
    }
  }

  if (args.outExceptions) {
    fs.mkdirSync(path.dirname(path.resolve(args.outExceptions)), { recursive: true });
    const header = '#字\t音韻地位\t攝\t推導音\t詞典實讀\t差異類型\n';
    const body = exceptions.length ? exceptions.map(r => r.join('\t')).join('\n') + '\n' : '';
    fs.writeFileSync(args.outExceptions, header + body, 'utf8');
  }

  const pct = (a, b) => (b ? +(100 * a / b).toFixed(1) : 0);
  const topMap = (m, limit = 12) => [...m.entries()]
    .filter(([, v]) => v >= args.minResidual)
    .sort((a, b) => b[1] - a[1])
    .slice(0, limit);

  summary.eval = {
    table: path.basename(args.chars),
    pronCol: pronColName,
    heldout: args.heldoutMod > 1 ? `fold ${args.heldoutFold}/${args.heldoutMod}` : 'full',
    allChars: { n: allN, layer1Pct: pct(allL1, allN), layer2Pct: pct(allL2, allN), unionPct: pct(allUnion, allN) },
    strict1to1: {
      n: sN, layer1Pct: pct(sL1, sN), unionPct: pct(sUnion, sN),
      iniPct: pct(sIni, sN), finPct: pct(sFin, sN), tonePct: pct(sTone, sN),
    },
    perShe: SHE_ORDER.filter(s => sheStats.has(s)).map(s => ({
      she: s, n: sheStats.get(s).n,
      wholePct: pct(sheStats.get(s).whole, sheStats.get(s).n),
      finPct: pct(sheStats.get(s).fin, sheStats.get(s).n),
    })),
    topInitialResiduals: topMap(errIni, 12),
    topFinalResiduals: topMap(errFin, 15),
    topToneResiduals: topMap(errTone, 8),
  };

  if (args.json) {
    console.log(JSON.stringify(summary, null, 2));
  } else {
    console.log(`=== Deriver Evaluation: ${summary.deriver} vs ${summary.eval.table} (${summary.eval.heldout}) ===`);
    console.log(`Effective LOC: ${summary.effectiveLines} | Options: ${summary.optionsCount} | 音韻地位 coverage: ${summary.positionsPassed}/${summary.positionsTotal} (${summary.positionsFailed} errors)`);
    if (summary.hygieneWarnings.length) {
      console.log('⚠️ Hygiene warnings:\n  - ' + summary.hygieneWarnings.join('\n  - '));
    }
    if (posErrors.length) {
      console.log('❌ Position errors (first 10):\n  - ' + posErrors.slice(0, 10).join('\n  - '));
    }
    const a = summary.eval.allChars;
    const s = summary.eval.strict1to1;
    console.log(`\nAll chars (n=${a.n}): Layer1(文)=${a.layer1Pct}% | Layer2(白)=${a.layer2Pct}% | Union(文∪白)=${a.unionPct}%`);
    console.log(`Strict 1-to-1 (n=${s.n}): Layer1=${s.layer1Pct}% | Union=${s.unionPct}% (Ini: ${s.iniPct}%, Fin: ${s.finPct}%, Tone: ${s.tonePct}%)`);

    console.log('\nPer-16-攝 (strict 1-to-1, Fin% / Whole%):');
    const sheStr = summary.eval.perShe.map(x => `${x.she}(n=${x.n}): ${x.finPct}%/${x.wholePct}%`);
    for (let i = 0; i < sheStr.length; i += 4) {
      console.log('  ' + sheStr.slice(i, i + 4).join('  |  '));
    }

    const printRes = (title, list) => {
      console.log(`\n${title} (count >= ${args.minResidual}):`);
      if (!list.length) console.log('  (none)');
      else for (const [k, v] of list) console.log(`  [${String(v).padStart(3)}] ${k}`);
    };
    printRes('Top Systematic Initial Residuals', summary.eval.topInitialResiduals);
    printRes('Top Systematic Final Residuals', summary.eval.topFinalResiduals);
    printRes('Top Systematic Tone Residuals', summary.eval.topToneResiduals);
    if (args.outExceptions) {
      console.log(`\n[ok] Exported ${exceptions.length} strict 1-to-1 exceptions to ${args.outExceptions}`);
    }
  }

  process.exit(posErrors.length > 0 ? 1 : 0);
}

main();
