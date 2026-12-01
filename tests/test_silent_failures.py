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


if __name__ == "__main__":
    unittest.main()
