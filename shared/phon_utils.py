#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared phonological utilities for Sinitic dialect lexicon skills.

Provides preset-driven syllable parsing, Guangyun (Middle Chinese) lookup,
16-she rhyme group mapping, cross-dialect phonological similarity, and flexible
TSV column auto-detection. Zero hardcoded dialect or local path dependencies.
"""

import csv
import json
import re
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRESETS_DIR = HERE / "presets"
DEFAULT_CACHE = HERE / "cache"

HANZI_RE = re.compile(r"[\u3400-\u9fff\U00020000-\U000323af]")
TONE_TRAIL_RE = re.compile(r"(?:\*([0-9]+)|([0-9]+[a-z]?)(?:\*[0-9]*)?)(['\-=+*@?/\\]*(?:`[0-9]+)?)$")

QINGZHUO = {}
for _m in "幫端知精莊章見影心生書曉":
    QINGZHUO[_m] = "全清"
for _m in "滂透徹清初昌溪":
    QINGZHUO[_m] = "次清"
for _m in "並定澄從邪崇俟常船羣匣":
    QINGZHUO[_m] = "全濁"
for _m in "明泥孃來日疑云以":
    QINGZHUO[_m] = "次濁"

PLACE_GRP = {}
for _m in "幫滂並明":
    PLACE_GRP[_m] = "唇"
for _m in "見溪羣疑影曉匣云以":
    PLACE_GRP[_m] = "牙喉"
for _m in "端透定泥知徹澄孃精清從心邪莊初崇生俟章昌常書船日來":
    PLACE_GRP[_m] = "舌齒"

POS_RE = re.compile(
    r"^([幫滂並明端透定泥知徹澄孃精清從心邪莊初崇生俟章昌常書船日見溪羣疑影曉匣云以來])"
    r"([開合])?([一二三四])([ABC])?(.+)([平上去入])$"
)

MU_TO_ZU = {
    "幫": "幫", "滂": "幫", "並": "幫", "明": "幫",
    "端": "端", "透": "端", "定": "端", "泥": "端",
    "知": "知", "徹": "知", "澄": "知", "孃": "知",
    "精": "精", "清": "精", "從": "精", "心": "精", "邪": "精",
    "莊": "莊", "初": "莊", "崇": "莊", "生": "莊", "俟": "莊",
    "章": "章", "昌": "章", "常": "章", "書": "章", "船": "章",
    "見": "見", "溪": "見", "羣": "見", "疑": "見",
    "影": "影", "曉": "影", "匣": "影", "云": "影",
    "來": None, "日": None, "以": None,
}

MU_TO_YIN = {
    **{m: "脣" for m in "幫滂並明"},
    **{m: "舌" for m in "端透定泥知徹澄孃來"},
    **{m: "齒" for m in "精清從心邪莊初崇生俟章昌常書船日"},
    **{m: "牙" for m in "見溪羣疑"},
    **{m: "喉" for m in "影曉匣云以"},
}

YUN_TO_SHE = {}
for _she, _yuns in {
    "通": "東冬鍾屋沃燭董腫送宋用",
    "江": "江講絳覺",
    "止": "支脂之微紙旨止尾寘至志未",
    "遇": "魚虞模語麌姥御遇暮",
    "蟹": "齊祭泰佳皆夬灰咍廢薺駭賄海霽卦怪代隊",
    "臻": "真諄臻文殷欣魂痕軫準吻隱混很震稕問焮慁恨質術櫛物迄沒",
    "山": "寒桓刪山先仙元旱緩潸產銑獮阮翰換諫襉霰線願曷末黠鎋屑薛月",
    "效": "豪肴宵蕭皓巧小篠號效笑嘯",
    "果": "歌戈哿果箇過",
    "假": "麻馬禡",
    "宕": "陽唐養蕩漾宕藥鐸",
    "梗": "庚耕清青梗耿靜迥映諍勁徑陌麥昔錫",
    "曾": "蒸登拯等證嶝職德",
    "流": "尤侯幽有厚黝宥候幼",
    "深": "侵寢沁緝",
    "咸": "覃談鹽添咸銜嚴凡感敢琰忝豏檻儼范勘闞豔㮇陷鑑釅梵合盍葉怗洽狎業乏",
}.items():
    for _y in _yuns:
        YUN_TO_SHE[_y] = _she

TONE_MARK_MAP = {
    "ā": ("a", "1"), "á": ("a", "2"), "ǎ": ("a", "3"), "à": ("a", "4"),
    "ē": ("e", "1"), "é": ("e", "2"), "ě": ("e", "3"), "è": ("e", "4"),
    "ī": ("i", "1"), "í": ("i", "2"), "ǐ": ("i", "3"), "ì": ("i", "4"),
    "ō": ("o", "1"), "ó": ("o", "2"), "ǒ": ("o", "3"), "ò": ("o", "4"),
    "ū": ("u", "1"), "ú": ("u", "2"), "ǔ": ("u", "3"), "ù": ("u", "4"),
    "ǖ": ("v", "1"), "ǘ": ("v", "2"), "ǚ": ("v", "3"), "ǜ": ("v", "4"), "ü": ("v", ""),
}


def load_preset(name_or_path: str) -> dict:
    """Load a phonological preset by built-in name (e.g. 'ipa_generic', 'hpp', 'hakka_taiwan', 'jpp', 'jyutping', 'tailo') or JSON path."""
    p = Path(name_or_path)
    if not p.exists():
        p = PRESETS_DIR / f"{name_or_path}.json"
    if not p.exists():
        avail = sorted(x.stem for x in PRESETS_DIR.glob("*.json"))
        raise FileNotFoundError(f"Preset '{name_or_path}' not found. Available: {avail}")
    data = json.loads(p.read_text(encoding="utf-8"))
    # Sort initials and codas longest-first for greedy matching
    data["_initials_sorted"] = sorted(data.get("initials", []), key=len, reverse=True)
    data["_stop_codas"] = sorted(data.get("stop_codas", []), key=len, reverse=True)
    data["_nasal_codas"] = sorted(data.get("nasal_codas", []), key=len, reverse=True)
    codas = [("stop", c) for c in data.get("stop_codas", [])] + [
        ("nas", c) for c in data.get("nasal_codas", [])
    ]
    data["_codas_sorted"] = sorted(codas, key=lambda x: len(x[1]), reverse=True)
    data["_syllabic"] = set(data.get("syllabic_finals", []))
    data["_tone_pairs"] = {frozenset(pair) for pair in data.get("cross_dialect_tone_pairs", [])}
    return data


def split_syllable(syl: str, preset: dict):
    """Split a syllable string into (initial, final, tone) using the preset."""
    s = syl.strip()
    if not s:
        return "", "", ""
    m = TONE_TRAIL_RE.search(s)
    if m:
        tone, body = (m.group(1) or m.group(2)), s[: m.start()]
    else:
        tone, body = "", s
    if body in preset["_syllabic"]:
        return "", body, tone
    for ini in preset["_initials_sorted"]:
        if ini and body.startswith(ini) and len(body) > len(ini):
            return ini, body[len(ini):], tone
    return "", body, tone


def coda_of(fin: str, preset: dict) -> str:
    """Normalize final coda into canonical categories (stop_p/t/k/q, nas_m/n/ng, syl_*, open)."""
    if fin in preset["_syllabic"]:
        return "syl_" + fin
    # Handle H++ checked nasalized finals (-bnn/-dnn/-gnn) before matching -nn
    target = fin
    if "nn" in preset["_nasal_codas"] and fin.endswith("nn") and len(fin) > 3:
        stem = fin[:-2]
        if any(stem.endswith(c) and len(stem) > len(c) for c in preset["_stop_codas"]):
            target = stem
    for kind, c in preset.get("_codas_sorted", []):
        if target.endswith(c) and len(target) > len(c):
            if kind == "stop":
                norm = {"b": "p", "d": "t", "g": "k", "h": "q", "ʔ": "q", "p̚": "p", "t̚": "t", "k̚": "k"}.get(c, c)
                return "stop_" + norm
            norm = {"ŋ": "ng", "nn": "nas_v"}.get(c, c)
            return "nas_" + norm if not norm.startswith("nas_") else norm
    if "̃" in fin:
        return "nas_v"
    return "open"


def phon_sim(r1: str, r2: str, preset: dict, r2_preset: dict = None) -> float:
    """Three-dimensional phonological similarity between two syllables (initial class + coda + vowel + tone)."""
    if r1 == r2 and (r2_preset is None or r2_preset["name"] == preset["name"]):
        return 10.0
    p2 = r2_preset or preset
    i1, f1, t1 = split_syllable(r1, preset)
    i2, f2, t2 = split_syllable(r2, p2)
    ic1 = preset["initial_classes"].get(i1, i1)
    ic2 = p2["initial_classes"].get(i2, i2)
    score = 0.0
    if i1 == i2 and ic1 == ic2:
        score += 3.0
    elif ic1 == ic2:
        score += 2.0
    elif {ic1, ic2} in ({"NG", "Z"}, {"NG", "N"}, {"H", "F"}):
        score += 0.5
    else:
        score -= 3.0

    c1, c2 = coda_of(f1, preset), coda_of(f2, p2)
    if c1 == c2:
        score += 2.5
    elif c1.startswith("stop_") and c2.startswith("stop_"):
        score += 0.5
    elif c1.startswith("nas_") and c2.startswith("nas_"):
        score += 0.5
    else:
        score -= 2.5

    v1 = re.sub(r"(?:[bdg]nn|nnh|ng|nn|gn|[bdgmnptkŋʔh])$", "", f1).lstrip("iu") or f1
    v2 = re.sub(r"(?:[bdg]nn|nnh|ng|nn|gn|[bdgmnptkŋʔh])$", "", f2).lstrip("iu") or f2
    if f1 == f2:
        score += 2.5
    elif v1 == v2:
        score += 1.5
    else:
        score += 0.0

    if t1 and t2:
        if t1 == t2:
            score += 2.5
        elif frozenset((t1, t2)) in preset["_tone_pairs"]:
            score += 1.8
        else:
            score -= 2.0
    return score


def resolve_data_dir(user_dir: Path = None) -> Path:
    """Locate open phonological data directory (廣韻.csv, yitizi.txt, STCharacters.txt)."""
    if user_dir is not None:
        if not user_dir.exists():
            raise FileNotFoundError(f"Specified --data-dir does not exist: {user_dir}")
        return user_dir
    if DEFAULT_CACHE.exists():
        return DEFAULT_CACHE
    raise FileNotFoundError(
        f"Reference data directory not found at {DEFAULT_CACHE}. "
        f"Run `python3 shared/fetch_open_data.py` or pass `--data-dir /path/to/nk2028`."
    )


def load_variants(data_dir: Path) -> dict:
    adj = defaultdict(set)
    p0 = data_dir / "yitizi.txt"
    if p0.exists():
        for line in p0.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s or s.startswith("#") or ">" in s:
                continue
            chars = s.lstrip("=")
            for c in chars:
                adj[c].update(chars)
    for fname in ("JihThex.csv", "ThaJihThex.csv"):
        pf = data_dir / fname
        if not pf.exists():
            continue
        for line in pf.read_text(encoding="utf-8").splitlines():
            if not line or line.startswith("#"):
                continue
            cols = line.split(",")
            if len(cols) >= 2 and len(cols[0]) == 1:
                c0 = cols[0]
                for cell in cols[1:]:
                    for v in cell:
                        if HANZI_RE.match(v):
                            adj[c0].add(v)
                            adj[v].add(c0)
    return adj


def load_guangyun(data_dir: Path, variants: dict = None):
    """Load Guangyun Middle Chinese table; returns (char_gy dict, lookup_fn(ch) -> (entries, via_variant))."""
    gy_path = data_dir / "廣韻.csv"
    if not gy_path.exists():
        raise FileNotFoundError(f"Missing {gy_path}. Run `python3 shared/fetch_open_data.py`.")
    variants = variants or {}
    char_gy = defaultdict(list)
    with gy_path.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            ch = (r.get("字頭") or "").strip()
            pos = (r.get("音韻地位") or "").strip()
            xy = (r.get("小韻號") or "").strip()
            if not ch or len(ch) != 1:
                continue
            m = POS_RE.match(pos)
            if not m:
                continue
            mu, hu, deng, lei, yun, diao = m.groups()
            hu = hu or ""
            lei = lei or ""
            is_ru = "入" if diao == "入" else "舒"
            char_gy[ch].append({
                "xy": xy, "pos": pos, "mu": mu, "zu": MU_TO_ZU.get(mu), "yin": MU_TO_YIN.get(mu, ""),
                "qz": QINGZHUO[mu], "hu": hu, "deng": deng, "lei": lei,
                "yun": yun, "diao": diao, "she": YUN_TO_SHE.get(yun[:1], ""),
                "ini_ctx": (mu, "三" if deng == "三" else "非三", hu if mu in "見溪羣疑影曉匣" else ""),
                "fin_ctx": (hu, deng, yun, is_ru, PLACE_GRP[mu]),
                "fin_back": (hu, deng, yun, is_ru),
                "fin_back2": (yun, is_ru),
                "tone_ctx": (QINGZHUO[mu], diao),
            })

    def lookup(ch: str):
        if ch in char_gy:
            return char_gy[ch], False
        out = []
        for v in variants.get(ch, ()):
            if v in char_gy:
                out.extend(char_gy[v])
        return out, True

    return char_gy, lookup


def dialect_to_mc_score(syl: str, gy: dict, preset: dict) -> float:
    """Score how well a modern dialect syllable fits a Middle Chinese Guangyun entry using preset rules."""
    ini, fin, tone = split_syllable(syl, preset)
    mu, diao = gy["mu"], gy["diao"]
    qz = QINGZHUO.get(mu, "")
    pl = PLACE_GRP.get(mu, "")
    tr = preset.get("tone_rules", {})
    score = 0.0

    # 1. Tone correspondence
    if diao == "平":
        if qz in ("全清", "次清") and tone in tr.get("ping_yin", []):
            score += 3.0
        elif qz in ("全濁", "次濁") and tone in tr.get("ping_yang", []):
            score += 3.0
        elif tone in tr.get("ping_yin", []) + tr.get("ping_yang", []):
            score += 1.0
        else:
            score -= 3.0
    elif diao == "上":
        if qz in ("全清", "次清") and tone in tr.get("shang_yin", []):
            score += 3.0
        elif qz in ("全濁", "次濁") and tone in tr.get("shang_yang", []):
            score += 2.5
        else:
            score -= 2.5
    elif diao == "去":
        if qz in ("全清", "次清") and tone in tr.get("qu_yin", []):
            score += 3.0
        elif qz in ("全濁", "次濁") and tone in tr.get("qu_yang", []):
            score += 2.5
        else:
            score -= 2.5
    elif diao == "入":
        is_checked = coda_of(fin, preset).startswith("stop_") or tone in tr.get("checked_tones", [])
        if is_checked:
            if qz in ("全清", "次清") and tone in tr.get("ru_yin", []):
                score += 3.0
            elif qz in ("全濁", "次濁") and tone in tr.get("ru_yang", []):
                score += 3.0
            else:
                score += 1.5
        else:
            score -= 4.0

    # 2. Place of articulation
    d_pl = preset.get("place_of_articulation", {}).get(ini, "舌齒")
    score += 2.0 if d_pl == pl else -2.5

    # 3. Phonation / aspiration
    asp = set(preset.get("aspirated_initials", []))
    son = set(preset.get("sonorant_initials", []))
    voi = set(preset.get("voiced_initials", []))
    if qz == "全清" and ini not in asp and ini not in voi:
        score += 1.0
    elif qz == "次清" and ini in asp:
        score += 1.0
    elif qz == "全濁" and (ini in asp or ini in voi):
        score += 0.8
    elif qz == "次濁" and ini in son:
        score += 1.0
    return score


def mark_to_tone3(s: str) -> str:
    out, tn = [], ""
    for ch in s:
        if ch in TONE_MARK_MAP:
            b, t = TONE_MARK_MAP[ch]
            out.append(b)
            if t:
                tn = t
        else:
            out.append(ch)
    return "".join(out) + tn


def mand_she_compat(body: str, diao: str, she: str) -> float:
    m = re.match(r"^(zh|ch|sh|[bpmfdtnlgkhjqxrzcsyw])?(.*)$", body)
    ini, fin = (m.group(1) or ""), m.group(2)
    if ini == "y":
        fin = "i" + fin if not fin.startswith(("i", "u", "v")) else fin
    if ini == "w":
        fin = "u" + fin if not fin.startswith("u") else fin
    if not she:
        return 0.0
    if diao == "入":
        if she in ("遇", "蟹"):
            return -2.0
        if she == "宕" and fin in ("e", "o", "uo", "ue", "ve", "ao", "iao"):
            return 2.0
        if she == "江" and fin in ("o", "uo", "ue", "ve", "iao", "ao", "u"):
            return 2.0
        if she == "曾" and fin in ("e", "i", "ei", "o", "uo", "u", "ai"):
            return 1.5
        if she == "梗" and fin in ("e", "i", "ei", "ai", "o", "uo", "ie"):
            return 1.5
        if she == "通" and fin in ("u", "ou", "iu", "v"):
            return 1.5
        if she in ("臻", "山", "深", "咸") and not fin.endswith(("n", "ng")):
            return 1.0
        if fin.endswith(("n", "ng")):
            return -2.5
        return 0.0
    if she in ("宕", "江"):
        return 2.0 if fin.endswith("ang") else -2.0
    if she == "通":
        return 2.0 if fin in ("ong", "iong", "eng") else -2.0
    if she in ("梗", "曾"):
        return 2.0 if fin.endswith(("eng", "ing")) else -2.0
    if she in ("山", "臻", "深", "咸"):
        return 2.0 if (fin.endswith("n") and not fin.endswith("ng")) else -2.0
    if she == "效":
        return 2.0 if fin in ("ao", "iao") else -2.0
    if she == "流":
        return 2.0 if (fin in ("ou", "iu") or (fin == "u" and ini in ("f", "m"))) else -2.0
    if she == "蟹":
        return 2.0 if fin in ("ai", "uai", "ei", "ui", "i", "ie") else -2.0
    if she == "遇":
        return 2.0 if fin in ("u", "v") else -2.0
    if she == "果":
        return 2.0 if fin in ("e", "o", "uo", "a") else -2.0
    if she == "假":
        return 2.0 if fin in ("a", "ia", "ua", "e", "ie") else -2.0
    if she == "止":
        return 2.0 if fin in ("i", "ei", "ui", "er") else -2.0
    return 0.0


def mand_to_mc_score(m_py: str, gy: dict) -> float:
    """Score how well a Mandarin TONE3 syllable fits a Middle Chinese Guangyun entry (with 16-she & 入/去 check)."""
    m = re.match(r"^([a-züv]+)([1-5]?)$", m_py)
    if not m:
        return 0.0
    body, mt = m.group(1), m.group(2)
    mu, diao, she = gy["mu"], gy["diao"], gy.get("she", "")
    qz = QINGZHUO.get(mu, "")
    pl = PLACE_GRP.get(mu, "")
    score = 0.0
    if diao == "平":
        if qz in ("全清", "次清") and mt == "1":
            score += 3.0
        elif qz in ("全濁", "次濁") and mt == "2":
            score += 3.0
        else:
            score -= 2.5
    elif diao == "上":
        if qz in ("全清", "次清", "次濁") and mt == "3":
            score += 3.0
        elif qz == "全濁" and mt == "4":
            score += 2.5
        else:
            score -= 2.5
    elif diao == "去":
        score += 3.0 if mt == "4" else -2.5
    elif diao == "入":
        if qz == "全濁" and mt == "2":
            score += 2.5
        elif qz == "次濁" and mt == "4":
            score += 2.5
        elif mt in ("1", "2", "3", "4"):
            score += 1.5

    m_ini = re.match(r"^(zh|ch|sh|[bpmfdtnlgkhjqxrzcsyw])?", body).group(1) or ""
    if m_ini in ("b", "p", "m", "f"):
        m_pl = {"唇"}
    elif m_ini in ("g", "k", "h", "y", "w", ""):
        m_pl = {"牙喉"}
    elif m_ini in ("j", "q", "x"):
        m_pl = {"牙喉", "舌齒"}
    else:
        m_pl = {"舌齒"}
    score += 2.0 if pl in m_pl else -2.5
    score += mand_she_compat(body, diao, she)
    return score


def detect_column(fieldnames: list, candidates: tuple, required: bool = True):
    """Auto-detect a column name from a TSV header given candidate aliases."""
    for c in candidates:
        if c in fieldnames:
            return c
    if required:
        raise KeyError(f"Could not find any of {candidates} in TSV header {fieldnames}")
    return None


def char_count(text: str) -> int:
    return len(HANZI_RE.findall(text))
