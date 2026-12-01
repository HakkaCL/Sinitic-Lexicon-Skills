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
SAMPLE_CHARS = ROOT / "examples" / "sample_char_table.tsv"
SAMPLE_WORDS = ROOT / "examples" / "sample_raw_words.tsv"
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


if __name__ == "__main__":
    unittest.main()
