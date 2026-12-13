"""Regression tests for silent-failure guards.

Run: python3 -m unittest discover -s tests -v
"""

import csv
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "skills" / "dialect-char-table-audit" / "scripts" / "audit_char_table.py"
DISAMBIG = ROOT / "skills" / "dialect-polyphone-disambig" / "scripts" / "disambig_words.py"
S2T = ROOT / "skills" / "dialect-lexicon-hygiene" / "scripts" / "s2t_phon.py"
EXPORT = ROOT / "skills" / "dialect-lexicon-hygiene" / "scripts" / "export_release.py"
ALIGN = ROOT / "skills" / "dialect-ocr-to-char-table" / "scripts" / "align_word_entries.py"
DIFF_REF = ROOT / "skills" / "dialect-ocr-to-char-table" / "scripts" / "diff_mcpdict_ref.py"
PROFILE_MC = ROOT / "skills" / "dialect-tshet-uinh-deriver" / "scripts" / "profile_mc_rules.py"
EVAL_DERIVER = ROOT / "skills" / "dialect-tshet-uinh-deriver" / "scripts" / "eval_deriver.mjs"
SAMPLE_CHARS = ROOT / "examples" / "sample_char_table.tsv"
SAMPLE_WORDS = ROOT / "examples" / "sample_raw_words.tsv"
SAMPLE_SIMP = ROOT / "examples" / "sample_simp_words.tsv"
SAMPLE_OCR = ROOT / "examples" / "sample_ocr_entries.tsv"
SAMPLE_REF = ROOT / "examples" / "sample_mcpdict_ref.tsv"


def run(script, *args):
    return subprocess.run(
        [sys.executable, str(script), *[str(a) for a in args]],
        capture_output=True, text=True, timeout=600,
    )


def strip_column(src: Path, dst: Path, drop: str) -> None:
    """Copy a TSV, dropping one column."""
    with src.open(encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f, delimiter="\t"))
    keep = [i for i, name in enumerate(rows[0]) if name != drop]
    with dst.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        for r in rows:
            w.writerow([r[i] for i in keep])


class AuditSilentHolesTest(unittest.TestCase):
    """--holes used to skip writing anything, silently, when --ref-dir was absent."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_holes_without_ref_dir_fails_loudly(self):
        holes = self.tmp / "holes.tsv"
        r = run(AUDIT, "--input", SAMPLE_CHARS, "--holes", holes, "--no-visual")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("--holes requires --ref-dir", r.stderr)
        self.assertFalse(holes.exists(), "no output file should be created on a refused run")

    def test_holes_with_empty_ref_dir_fails_loudly(self):
        empty = self.tmp / "refs"
        empty.mkdir()
        holes = self.tmp / "holes.tsv"
        r = run(AUDIT, "--input", SAMPLE_CHARS, "--ref-dir", empty, "--holes", holes, "--no-visual")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("no usable sister-dialect rows", r.stderr)
        self.assertFalse(holes.exists())

    def test_holes_with_ref_data_writes_file(self):
        # load_ref_dialects only counts a sister dialect that covers >= 300 chars,
        # so a synthetic table is needed here; the 24-char example is too small.
        refs = self.tmp / "refs"
        refs.mkdir()
        with (refs / "sister.tsv").open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter="\t", lineterminator="\n")
            for i in range(320):
                w.writerow([chr(0x4E00 + i), "su3"])
        holes = self.tmp / "holes.tsv"
        r = run(AUDIT, "--input", SAMPLE_CHARS, "--ref-dir", refs, "--holes", holes, "--no-visual")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(holes.exists(), "holes file must exist when the run succeeds")
        self.assertIn("缺字", holes.read_text(encoding="utf-8"))

    def test_audit_without_holes_still_runs(self):
        out = self.tmp / "audit.tsv"
        r = run(AUDIT, "--input", SAMPLE_CHARS, "--out", out, "--no-visual")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(out.exists())


class ExpandFreeVariantsTest(unittest.TestCase):
    """--expand-free-variants used to be a no-op when the 同形組 column was missing."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.no_hom = self.tmp / "chars_no_hom.tsv"
        strip_column(SAMPLE_CHARS, self.no_hom, "同形組")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_missing_homograph_column_fails_loudly(self):
        out = self.tmp / "out.tsv"
        r = run(DISAMBIG, "--chars", self.no_hom, "--words", SAMPLE_WORDS,
                "--expand-free-variants", "--out", out, "--engines", "E0")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("--expand-free-variants requires", r.stderr)
        self.assertFalse(out.exists())

    def test_missing_homograph_column_ok_without_flag(self):
        out = self.tmp / "out.tsv"
        r = run(DISAMBIG, "--chars", self.no_hom, "--words", SAMPLE_WORDS,
                "--out", out, "--engines", "E0")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(out.exists())

    def test_with_homograph_column_flag_accepted(self):
        out = self.tmp / "out.tsv"
        r = run(DISAMBIG, "--chars", SAMPLE_CHARS, "--words", SAMPLE_WORDS,
                "--expand-free-variants", "--out", out, "--engines", "E0")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(out.exists())


class FontFaceTest(unittest.TestCase):
    """A .ttc face without CJK coverage made every bitmap blank, silently killing Tier1B."""

    def test_picker_selects_a_face_that_renders_cjk(self):
        sys.path.insert(0, str(ROOT / "shared"))
        sys.path.insert(0, str(AUDIT.parent))
        try:
            import audit_char_table as A
        except Exception as exc:  # numpy/Pillow missing
            self.skipTest(f"visual engine deps unavailable: {exc}")
        vm = A.VisualMatcher(enabled=True)
        if not vm.enabled:
            self.skipTest("no CJK font available on this machine")
        for ch in "東國五華":
            self.assertIsNotNone(vm.vec(ch), f"{ch} rendered blank")
        self.assertGreater(vm.sim("己", "已"), 0.65)


class Tier2bTest(unittest.TestCase):
    """High-surprisal readings on common syllables used to be dropped without a trace."""

    def test_report_header_exposes_tier2b(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "audit.tsv"
            r = run(AUDIT, "--input", SAMPLE_CHARS, "--out", out, "--no-visual")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Tier2b=", r.stdout)


class SharedDataDirTest(unittest.TestCase):
    """Explicit nonexistent --data-dir used to silently fall back to shared/cache."""

    def test_explicit_missing_data_dir_raises(self):
        sys.path.insert(0, str(ROOT / "shared"))
        import phon_utils as pu
        with self.assertRaises(FileNotFoundError):
            pu.resolve_data_dir(Path("/nonexistent/sinitic_data_dir_xyz"))


class S2tPhonGuardsTest(unittest.TestCase):
    """Missing --chars/--overrides/STCharacters or missing pron column used to fail silently."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_missing_chars_file_fails_loudly(self):
        r = run(S2T, "--input", SAMPLE_SIMP, "--chars", self.tmp / "nope.tsv", "--out", self.tmp / "o.tsv")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("--chars file not found", r.stderr)

    def test_missing_overrides_file_fails_loudly(self):
        r = run(S2T, "--input", SAMPLE_SIMP, "--overrides", self.tmp / "nope.tsv", "--out", self.tmp / "o.tsv")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("--overrides file not found", r.stderr)

    def test_missing_stcharacters_with_chars_fails_loudly(self):
        empty_data = self.tmp / "empty_data"
        empty_data.mkdir()
        r = run(S2T, "--input", SAMPLE_SIMP, "--chars", SAMPLE_CHARS,
                "--data-dir", empty_data, "--out", self.tmp / "o.tsv")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("STCharacters.txt", r.stderr)

    def test_valid_s2t_phon_conversion(self):
        out = self.tmp / "trad.tsv"
        r = run(S2T, "--input", SAMPLE_SIMP, "--chars", SAMPLE_CHARS, "--out", out)
        self.assertEqual(r.returncode, 0, r.stderr)
        txt = out.read_text(encoding="utf-8")
        self.assertIn("頭髮", txt)
        self.assertIn("面皮", txt)
        self.assertIn("曬穀", txt)

    def test_missing_pron_col_with_chars_warns(self):
        no_pron = self.tmp / "no_pron.tsv"
        no_pron.write_text("#詞\n面皮\n", encoding="utf-8")
        out = self.tmp / "out.tsv"
        r = run(S2T, "--input", no_pron, "--chars", SAMPLE_CHARS, "--out", out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no recognized pronunciation column", r.stderr)
        self.assertIn("面皮", out.read_text(encoding="utf-8"))


class ExportReleaseGuardsTest(unittest.TestCase):
    """export_release.py used to crash on empty TSV and miss pre-existing _* leaks in --dry-run."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.work = self.tmp / "work"
        self.rel = self.tmp / "rel"
        (self.work / "data").mkdir(parents=True)
        (self.rel / "data").mkdir(parents=True)
        (self.work / "NOTICE.md").write_text("# NOTICE\n", encoding="utf-8")
        (self.work / "LICENSE").write_text("CC BY 4.0\n", encoding="utf-8")
        (self.work / "data" / "chars.tsv").write_text("#字\t客拼\n東\tdung1\n", encoding="utf-8")
        (self.rel / "data" / "old.tsv").write_text("#字\t客拼\n舊\tkiu5\n", encoding="utf-8")
        self.manifest = self.tmp / "manifest.json"
        import json
        self.manifest.write_text(json.dumps({
            "clean_dirs": ["data"],
            "files": [
                {"src": "data/chars.tsv", "dst": "data/chars.tsv"},
                {"src": "NOTICE.md", "dst": "NOTICE.md"},
                {"src": "LICENSE", "dst": "LICENSE"},
            ],
        }), encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_empty_tsv_fails_cleanly_without_traceback(self):
        (self.work / "data" / "chars.tsv").write_text("", encoding="utf-8")
        r = run(EXPORT, "--manifest", self.manifest, "--work-root", self.work, "--release-root", self.rel, "--dry-run")
        self.assertEqual(r.returncode, 1)
        self.assertIn("Empty TSV file", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_dry_run_catches_stray_underscore_file_before_rmtree(self):
        (self.rel / "_draft.tsv").write_text("secret\n", encoding="utf-8")
        r = run(EXPORT, "--manifest", self.manifest, "--work-root", self.work, "--release-root", self.rel, "--dry-run")
        self.assertEqual(r.returncode, 1)
        self.assertIn("_draft.tsv", r.stderr)
        self.assertTrue((self.rel / "data" / "old.tsv").exists(), "dry-run must not mutate release-root")

    def test_dry_run_reports_clean_dir_deletion_without_deleting(self):
        r = run(EXPORT, "--manifest", self.manifest, "--work-root", self.work, "--release-root", self.rel, "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Would delete clean_dir 'data'", r.stdout)
        self.assertTrue((self.rel / "data" / "old.tsv").exists())


class AlignAndDiffGuardsTest(unittest.TestCase):
    """align_word_entries.py and diff_mcpdict_ref.py silent-failure guards."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_align_missing_drop_file_fails_loudly(self):
        r = run(ALIGN, "--input", SAMPLE_OCR, "--drop", self.tmp / "nope.tsv", "--out", self.tmp / "o.tsv")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("--drop path not found", r.stderr)

    def test_align_two_column_drop_tsv_is_applied(self):
        inp = self.tmp / "entries.tsv"
        inp.write_text("#詞\t音節\n東\tdung1\n西\tsi1\n", encoding="utf-8")
        drop = self.tmp / "drop.tsv"
        drop.write_text("字\t讀音\n東\tdung1\n", encoding="utf-8")
        out = self.tmp / "chars.tsv"
        r = run(ALIGN, "--input", inp, "--preset", "hakka_taiwan", "--drop", drop, "--out", out)
        self.assertEqual(r.returncode, 0, r.stderr)
        txt = out.read_text(encoding="utf-8")
        self.assertNotIn("東\t", txt)
        self.assertIn("西\t", txt)
        self.assertNotIn("matched 0 times", r.stderr)

    def test_diff_ref_missing_data_dir_fails_loudly(self):
        r = run(DIFF_REF, "--input", SAMPLE_CHARS, "--ref", SAMPLE_REF,
                "--data-dir", self.tmp / "nope", "--out", self.tmp / "d.tsv")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("--data-dir directory not found", r.stderr)

    def test_diff_ref_headered_ref_not_misparsed_and_low_cal_warns(self):
        ours = self.tmp / "ours.tsv"
        ours.write_text("#字\t客拼\n東\tdung1\n", encoding="utf-8")
        ref = self.tmp / "ref.tsv"
        ref.write_text("字\t客拼\n東\ttung2\n", encoding="utf-8")
        out = self.tmp / "diff.tsv"
        r = run(DIFF_REF, "--input", ours, "--ref", ref, "--preset", "hakka_taiwan",
                "--ref-preset", "hakka_taiwan", "--out", out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Too few shared monophonic calibration chars", r.stderr)
        data_lines = out.read_text(encoding="utf-8").splitlines()[1:]
        self.assertEqual(data_lines, [], f"Header row should not be misparsed as a character: {data_lines}")


class DisambigAndColumnGuardsTest(unittest.TestCase):
    """disambig_words.py engine/lock guards & explicit column validation."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_disambig_unknown_engine_fails_loudly(self):
        r = run(DISAMBIG, "--chars", SAMPLE_CHARS, "--words", SAMPLE_WORDS,
                "--engines", "E1,E9", "--out", self.tmp / "o.tsv")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("Unknown engine", r.stderr)

    def test_disambig_bad_lock_syllable_count_warns(self):
        words = self.tmp / "words.tsv"
        words.write_text("#詞\t鎖定讀音\n長短\tcong2\n", encoding="utf-8")
        r = run(DISAMBIG, "--chars", SAMPLE_CHARS, "--words", words,
                "--engines", "E0", "--out", self.tmp / "o.tsv")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("mismatched 鎖定讀音 syllable count", r.stderr)

    def test_audit_explicit_bad_pron_col_fails_loudly(self):
        r = run(AUDIT, "--input", SAMPLE_CHARS, "--pron-col", "NO_SUCH_COL", "--no-visual")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("NO_SUCH_COL", r.stderr)

    def test_profile_mc_explicit_bad_pron_col_fails_loudly(self):
        r = run(PROFILE_MC, "--input", SAMPLE_CHARS, "--pron-col", "NO_SUCH_COL")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("NO_SUCH_COL", r.stderr)


class EvalDeriverGuardsTest(unittest.TestCase):
    """eval_deriver.mjs used to silently ignore unknown flags, bad column names, and OOB folds."""

    def setUp(self):
        if shutil.which("node") is None or not (EVAL_DERIVER.parent.parent / "node_modules").exists():
            self.skipTest("node or tshet-uinh node_modules unavailable")
        self.tmp = Path(tempfile.mkdtemp())
        self.deriver = self.tmp / "dummy.js"
        self.deriver.write_text("return 'dung1';\n", encoding="utf-8")

    def tearDown(self):
        if hasattr(self, "tmp"):
            shutil.rmtree(self.tmp, ignore_errors=True)

    def run_node(self, *args):
        return subprocess.run(
            ["node", str(EVAL_DERIVER), *[str(a) for a in args]],
            capture_output=True, text=True, timeout=60,
        )

    def test_unknown_flag_fails_loudly(self):
        r = self.run_node("--deriver", self.deriver, "--char", SAMPLE_CHARS)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("Unknown argument: --char", r.stderr)

    def test_out_of_range_heldout_fold_fails_loudly(self):
        r = self.run_node("--deriver", self.deriver, "--heldout-mod", "5", "--heldout-fold", "5")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("--heldout-fold", r.stderr)

    def test_explicit_bad_pron_col_fails_loudly(self):
        r = self.run_node("--deriver", self.deriver, "--chars", SAMPLE_CHARS, "--pron-col", "NO_SUCH_COL")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("NO_SUCH_COL", r.stderr)

    def test_eval_deriver_accepts_hpp_preset(self):
        out = self.tmp / "exc.tsv"
        r = self.run_node(
            "--deriver", self.deriver, "--chars", SAMPLE_CHARS,
            "--preset", "hpp", "--out-exceptions", out, "--json"
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(out.exists())


class HakkaPresetsTest(unittest.TestCase):
    """H++ (hpp) and Taiwanese Hakka (hakka_taiwan) preset parsing and coda classification."""

    def test_hpp_syllable_splitting_and_codas(self):
        sys.path.insert(0, str(ROOT / "shared"))
        import phon_utils as pu
        hpp = pu.load_preset("hpp")
        cases = [
            ("id7", ("", "id", "7"), "stop_t"),
            ("'iu1", ("'", "iu", "1"), "open"),
            ("ye3", ("", "ye", "3"), "open"),
            ("jyn1", ("j", "yn", "1"), "nas_n"),
            ("zhye3", ("zh", "ye", "3"), "open"),
            ("bban3", ("bb", "an", "3"), "nas_n"),
            ("ddong2", ("dd", "ong", "2"), "nas_ng"),
            ("slam1", ("sl", "am", "1"), "nas_m"),
            ("njin2", ("nj", "in", "2"), "nas_n"),
            ("ra2", ("r", "a", "2"), "open"),
            ("gha2", ("gh", "a", "2"), "open"),
            ("v3", ("", "v", "3"), "syl_v"),
            ("dung1", ("d", "ung", "1"), "nas_ng"),
            ("gug7", ("g", "ug", "7"), "stop_k"),
            ("jih7", ("j", "ih", "7"), "stop_q"),
            ("tiann1", ("t", "iann", "1"), "nas_v"),
            ("uadnn8", ("", "uadnn", "8"), "stop_t"),
            ("hiunnh7", ("h", "iunnh", "7"), "stop_q"),
            ("liu01", ("l", "iu", "01"), "open"),
            ("sa1*", ("s", "a", "1"), "open"),
            ("ha5*", ("h", "a", "5"), "open"),
            ("san1*2", ("s", "an", "1"), "nas_n"),
            ("ngai53", ("ng", "ai", "53"), "open"),
        ]
        for syl, expected_split, expected_coda in cases:
            parts = pu.split_syllable(syl, hpp)
            self.assertEqual(parts, expected_split, f"hpp split failed for {syl}")
            self.assertEqual(pu.coda_of(parts[1], hpp), expected_coda, f"hpp coda failed for {syl}")

    def test_hakka_taiwan_syllable_splitting_and_codas(self):
        sys.path.insert(0, str(ROOT / "shared"))
        import phon_utils as pu
        tw = pu.load_preset("hakka_taiwan")
        cases = [
            ("bbui3", ("bb", "ui", "3"), "open"),
            ("ra2", ("r", "a", "2"), "open"),
            ("rhin2", ("rh", "in", "2"), "nas_n"),
            ("ye3", ("", "ye", "3"), "open"),
            ("dung1", ("d", "ung", "1"), "nas_ng"),
            ("gug7", ("g", "ug", "7"), "stop_k"),
            ("tiann1", ("t", "iann", "1"), "nas_v"),
            ("liu01", ("l", "iu", "01"), "open"),
            ("san1*2", ("s", "an", "1"), "nas_n"),
        ]
        for syl, expected_split, expected_coda in cases:
            parts = pu.split_syllable(syl, tw)
            self.assertEqual(parts, expected_split, f"hakka_taiwan split failed for {syl}")
            self.assertEqual(pu.coda_of(parts[1], tw), expected_coda, f"hakka_taiwan coda failed for {syl}")

    def test_cli_tools_accept_hpp_and_hakka_taiwan(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            for preset_name in ("hpp", "hakka_taiwan"):
                out_audit = tmp / f"audit_{preset_name}.tsv"
                r1 = run(AUDIT, "--input", SAMPLE_CHARS, "--preset", preset_name, "--out", out_audit, "--no-visual")
                self.assertEqual(r1.returncode, 0, r1.stderr)
                self.assertTrue(out_audit.exists())

                out_dis = tmp / f"dis_{preset_name}.tsv"
                r2 = run(DISAMBIG, "--chars", SAMPLE_CHARS, "--words", SAMPLE_WORDS,
                         "--preset", preset_name, "--expand-free-variants", "--out", out_dis)
                self.assertEqual(r2.returncode, 0, r2.stderr)
                self.assertTrue(out_dis.exists())

                out_prof = tmp / f"prof_{preset_name}.md"
                r3 = run(PROFILE_MC, "--input", SAMPLE_CHARS, "--preset", preset_name, "--out", out_prof)
                self.assertEqual(r3.returncode, 0, r3.stderr)
                self.assertTrue(out_prof.exists())


class JyutpingPresetsTest(unittest.TestCase):
    """Jyutping++ (jpp) and standard Jyutping (jyutping) preset parsing and coda/tone handling."""

    def test_jpp_syllable_splitting_codas_and_tones(self):
        sys.path.insert(0, str(ROOT / "shared"))
        import phon_utils as pu
        jpp = pu.load_preset("jpp")
        cases = [
            ("gwong2", ("gw", "ong", "2"), "nas_ng"),
            ("ngwaa1", ("ngw", "aa", "1"), "open"),
            ("slam1", ("sl", "am", "1"), "nas_m"),
            ("zlaa1", ("zl", "aa", "1"), "open"),
            ("thaa1", ("th", "aa", "1"), "open"),
            ("ztaa1", ("zt", "aa", "1"), "open"),
            ("sjaa1", ("sj", "aa", "1"), "open"),
            ("njin2", ("nj", "in", "2"), "nas_n"),
            ("bban3", ("bb", "an", "3"), "nas_n"),
            ("ddong4", ("dd", "ong", "4"), "nas_ng"),
            ("mbat7", ("mb", "at", "7"), "stop_t"),
            ("ndaa1", ("nd", "aa", "1"), "open"),
            ("nggo3", ("ngg", "o", "3"), "open"),
            ("qa1", ("q", "a", "1"), "open"),
            ("vaa1", ("v", "aa", "1"), "open"),
            ("rbaa2", ("rb", "aa", "2"), "open"),
            ("braa2", ("br", "aa", "2"), "open"),
            ("hma1", ("hm", "a", "1"), "open"),
            ("hm5", ("", "hm", "5"), "syl_hm"),
            ("hng5", ("", "hng", "5"), "syl_hng"),
            ("hlaa1", ("hl", "aa", "1"), "open"),
            ("khaa1", ("kh", "aa", "1"), "open"),
            ("phaa1", ("ph", "aa", "1"), "open"),
            ("ih7", ("", "ih", "7"), "stop_q"),
            ("ann1", ("", "ann", "1"), "nas_v"),
            ("bign4", ("b", "ign", "4"), "nas_gn"),
            ("gwok10", ("gw", "ok", "10"), "stop_k"),
            ("caang*2", ("c", "aang", "2"), "nas_ng"),
            ("caang2*", ("c", "aang", "2"), "nas_ng"),
            ("si1'", ("s", "i", "1"), "open"),
            ("zung1`55", ("z", "ung", "1"), "nas_ng"),
        ]
        for syl, expected_split, expected_coda in cases:
            parts = pu.split_syllable(syl, jpp)
            self.assertEqual(parts, expected_split, f"jpp split failed for {syl}")
            self.assertEqual(pu.coda_of(parts[1], jpp), expected_coda, f"jpp coda failed for {syl}")

    def test_jpp_and_jyutping_cli_tools(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            tsv = tmp / "yue.tsv"
            tsv.write_text(
                "#字\t粵拼\n東\tdung1\n西\tsai1\n三\tslam1\n你\tnjin5\n國\tgwok10\n",
                encoding="utf-8",
            )
            for preset_name in ("jpp", "jyutping"):
                out_audit = tmp / f"audit_{preset_name}.tsv"
                r1 = run(AUDIT, "--input", tsv, "--preset", preset_name, "--out", out_audit, "--no-visual")
                self.assertEqual(r1.returncode, 0, r1.stderr)
                self.assertTrue(out_audit.exists())


if __name__ == "__main__":
    unittest.main()
