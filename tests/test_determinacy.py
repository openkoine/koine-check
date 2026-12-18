"""Repo determinacy — the blob-SHA space is LF, utf-8, no BOM.

Working-tree bytes equal blob bytes only while nothing is authored outside that
space. .gitattributes fixes the ending and .editorconfig keeps editors from opening
the leak; these are the detectors that prove neither has failed.

A BOM needs its own detector because nothing else catches it. PyYAML accepts a
BOM-prefixed document silently, so a BOM'd koine.yaml or schema.yaml loads with the
right values and a different blob SHA; Python 3 accepts BOM'd source; working.md
still parses every decision. The only observable effect is on the SHA — which is
what every downstream measurement is computed from.

The last classes bind koine_normalize to koine_lint: the corrector must clear exactly
the defects the detector names, and no more. Left to discipline, the two drift, and
the failure mode is a gate that passes on a tree the lint would fail.
"""
import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from _koine import ROOT  # noqa: E402

from koine_check import lint as koine_lint  # noqa: E402
from koine_check import normalize as koine_normalize  # noqa: E402

BOM = koine_lint.BOM

def git_init(root: Path) -> Path:
    """Make the fixture a real work tree.

    The scan enumerates through git, so a fixture that is not a repository exercises
    a code path the tool never takes. Nothing is staged: probe files are untracked and
    unignored, which is inside the scope on purpose — a defect should be caught before
    it is committed, not after.
    """
    subprocess.run(["git", "init", "-q", str(root)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return root


MANIFEST = (
    "format_version: 1\n"
    "id: becbb637-2b4e-44e8-aa7c-d2fe72591795\n"
    "slug: probe\n"
    'base_schema: "1.0.0"\n'
    "determinacy:\n  line_endings: {endings}\n  encoding: utf-8\n"
    "roots: []\nextensions: []\n"
)


class Determinacy(unittest.TestCase):
    def _hard(self, root):
        out = []
        koine_lint.lint_determinacy(root, out)
        return [f for f in out if f.hard]

    def _repo_with(self, td, name, data: bytes) -> Path:
        root = git_init(Path(td))
        (root / "lexicon").mkdir(exist_ok=True)
        (root / "lexicon" / name).write_bytes(data)
        return root

    def test_repo_is_determinate(self):
        self.assertEqual([f.line() for f in self._hard(ROOT)], [])

    def test_synthetic_CRLF_file_is_hard(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._repo_with(td, "X-1-crlf.md", b"one\r\ntwo\r\n")
            finds = self._hard(root)
            self.assertTrue(any(f.field == "determinacy" and "CRLF" in f.rule
                                and "X-1-crlf.md" in f.rule for f in finds))

    def test_synthetic_BOM_file_is_hard(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._repo_with(td, "X-2-bom.md", BOM + b"one\ntwo\n")
            finds = self._hard(root)
            self.assertTrue(any(f.field == "determinacy" and "BOM" in f.rule
                                and "X-2-bom.md" in f.rule for f in finds))

    def test_synthetic_bare_CR_file_is_hard(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._repo_with(td, "X-3-cr.md", b"one\rtwo\n")
            finds = self._hard(root)
            self.assertTrue(any(f.field == "determinacy" and "bare CR" in f.rule
                                for f in finds))

    def test_undecodable_file_is_hard_and_reported_once(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._repo_with(td, "X-4-latin1.md", b"caf\xe9\r\n")
            finds = self._hard(root)
            self.assertEqual(len(finds), 1)
            self.assertIn("does not decode", finds[0].rule)

    def test_synthetic_LF_file_is_clean(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._repo_with(td, "X-5-lf.md", b"one\ntwo\n")
            self.assertEqual(self._hard(root), [])


class NormalizeBindsToLint(unittest.TestCase):
    """koine_normalize clears exactly what koine_lint.determinacy_defects names."""

    CASES = [
        b"",
        b"clean\n",
        BOM,
        BOM + b"bom only\n",
        b"crlf\r\nlines\r\n",
        BOM + b"both\r\ndefects\r\n",
        b"bare\rcr\n",
        b"mixed\r\nand\rbare\n",
        b"\r\r\n",
        b"no trailing newline",
        "unicode \u2014 em dash\r\n".encode("utf-8"),
        BOM + "utf8 \u00e9\u00e8\r\nbody\r\n".encode("utf-8"),
    ]

    def test_normalize_clears_every_named_defect(self):
        for data in self.CASES:
            with self.subTest(data=data):
                self.assertEqual(
                    koine_lint.determinacy_defects(
                        koine_normalize.normalize_bytes(data)), [])

    def test_normalize_is_idempotent(self):
        for data in self.CASES:
            with self.subTest(data=data):
                once = koine_normalize.normalize_bytes(data)
                self.assertEqual(koine_normalize.normalize_bytes(once), once)

    def test_normalize_leaves_clean_bytes_untouched(self):
        for data in self.CASES:
            with self.subTest(data=data):
                if not koine_lint.determinacy_defects(data):
                    self.assertEqual(koine_normalize.normalize_bytes(data), data)

    def test_normalize_preserves_content_modulo_endings(self):
        """Correction changes endings and the BOM — never the text itself."""
        for data in self.CASES:
            with self.subTest(data=data):
                want = (data.decode("utf-8").lstrip("\ufeff")
                        .replace("\r\n", "\n").replace("\r", "\n"))
                self.assertEqual(
                    koine_normalize.normalize_bytes(data).decode("utf-8"), want)


class NormalizeEndToEnd(unittest.TestCase):
    """Exercises the CLI. Tool output is captured — the suite reports, not the tool."""

    def _run(self, *argv):
        buf, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            return koine_normalize._main(list(argv))

    def _probe(self, td, endings="unix"):
        root = Path(td) / "repo"
        (root / "lexicon").mkdir(parents=True)
        git_init(root)
        (root / "koine.yaml").write_text(
            MANIFEST.format(endings=endings), encoding="utf-8", newline="\n")
        return root

    def test_check_reports_without_writing_then_write_corrects(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._probe(td)
            target = root / "lexicon" / "X-6-dirty.md"
            target.write_bytes(BOM + b"one\r\ntwo\r\n")

            self.assertEqual(self._run(str(root)), 1)
            self.assertEqual(target.read_bytes(), BOM + b"one\r\ntwo\r\n")

            self.assertEqual(self._run(str(root), "--write"), 0)
            self.assertEqual(target.read_bytes(), b"one\ntwo\n")

            self.assertEqual(self._run(str(root)), 0)

    def test_undecodable_file_is_left_untouched_and_keeps_exit_nonzero(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._probe(td)
            bad = root / "lexicon" / "X-7-latin1.md"
            bad.write_bytes(b"caf\xe9\r\n")

            self.assertEqual(self._run(str(root), "--write"), 1)
            self.assertEqual(bad.read_bytes(), b"caf\xe9\r\n")

    def test_refuses_when_declaration_disagrees_with_enforcement(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._probe(td, endings="windows")
            target = root / "lexicon" / "X-8-dirty.md"
            target.write_bytes(b"one\r\ntwo\r\n")

            self.assertEqual(self._run(str(root), "--write"), 2)
            self.assertEqual(target.read_bytes(), b"one\r\ntwo\r\n")

    def test_missing_newline_is_reported_then_appended(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._probe(td)
            target = root / "lexicon" / "X-9-nonewline.md"
            target.write_bytes(b"one\ntwo")

            self.assertEqual(self._run(str(root)), 1)
            self.assertEqual(target.read_bytes(), b"one\ntwo")

            self.assertEqual(self._run(str(root), "--write"), 0)
            self.assertEqual(target.read_bytes(), b"one\ntwo\n")

            self.assertEqual(self._run(str(root)), 0)

    def test_both_classes_on_one_file_leave_exactly_one_newline(self):
        """The ordering trap: correct endings first, then append what is still owed."""
        with tempfile.TemporaryDirectory() as td:
            root = self._probe(td)
            crlf = root / "lexicon" / "X-10-crlf-nonewline.md"
            crlf.write_bytes(b"one\r\ntwo")
            cr = root / "lexicon" / "X-11-trailing-cr.md"
            cr.write_bytes(b"one\rtwo\r")

            self.assertEqual(self._run(str(root), "--write"), 0)
            self.assertEqual(crlf.read_bytes(), b"one\ntwo\n")
            self.assertEqual(cr.read_bytes(), b"one\ntwo\n")


class Scope(unittest.TestCase):
    """One scan scope, both checks — the hole that let .gitattributes drift."""

    def _probe(self, td) -> Path:
        root = Path(td) / "repo"
        root.mkdir(parents=True)
        return git_init(root)

    def test_dotfiles_are_covered(self):
        """The regression: the files declaring the rules were exempt from them.

        A suffix allowlist cannot see a file with no suffix, so .gitattributes,
        .editorconfig and .gitignore sat outside the scan that enforces what they say.
        """
        with tempfile.TemporaryDirectory() as td:
            root = self._probe(td)
            for name in (".gitattributes", ".editorconfig", ".gitignore"):
                (root / name).write_bytes(b"# probe\n")
            covered = {p.name for p in koine_lint._covered_files(root)}
            self.assertTrue({".gitattributes", ".editorconfig", ".gitignore"} <= covered)

    def test_binaries_are_excluded_by_attribute_not_extension(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._probe(td)
            (root / ".gitattributes").write_bytes(b"*.blob binary\n")
            payload = b"\x00\x01\x02"                    # no final newline, by design
            (root / "opaque.blob").write_bytes(payload)

            covered = {p.name for p in koine_lint._covered_files(root)}
            self.assertNotIn("opaque.blob", covered)
            self.assertIn(".gitattributes", covered)
            self.assertEqual((root / "opaque.blob").read_bytes(), payload)

    def test_ignored_paths_are_excluded(self):
        with tempfile.TemporaryDirectory() as td:
            root = self._probe(td)
            (root / ".gitignore").write_bytes(b"build/\n")
            (root / "build").mkdir()
            (root / "build" / "out.md").write_bytes(b"no newline")
            covered = {p.name for p in koine_lint._covered_files(root)}
            self.assertNotIn("out.md", covered)

    def test_outside_a_work_tree_nothing_is_covered(self):
        """An empty scope, never a partial one: a half-read tree reports a false clean."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "loose.md").write_bytes(b"no newline")
            self.assertEqual(koine_lint._covered_files(root), [])


class NormalizationBindsToLint(unittest.TestCase):
    """koine_normalize clears exactly what koine_lint.normalization_defects names."""

    def test_empty_file_is_exempt(self):
        self.assertEqual(koine_lint.normalization_defects(b""), [])

    def test_missing_final_newline_is_named(self):
        self.assertEqual(koine_lint.normalization_defects(b"no newline"),
                         ["missing final newline"])

    def test_final_newline_is_clean(self):
        self.assertEqual(koine_lint.normalization_defects(b"ends\n"), [])

    def test_trailing_bare_CR_is_not_owed_a_newline(self):
        """Determinacy correction supplies it; naming it here would be a phantom."""
        self.assertEqual(
            koine_lint.normalization_defects(
                koine_normalize.normalize_bytes(b"one\rtwo\r")), [])

    def test_appending_clears_the_named_defect_and_is_idempotent(self):
        for data in (b"a", b"a\n", b"", b"multi\nline\ntail"):
            with self.subTest(data=data):
                once = data + b"\n" if koine_lint.normalization_defects(data) else data
                self.assertEqual(koine_lint.normalization_defects(once), [])
                twice = once + b"\n" if koine_lint.normalization_defects(once) else once
                self.assertEqual(twice, once)

    def test_appending_never_disturbs_determinacy(self):
        """The two classes are independent: correcting one cannot reintroduce the other."""
        for data in (b"clean", "unicode — dash".encode("utf-8")):
            with self.subTest(data=data):
                self.assertEqual(koine_lint.determinacy_defects(data + b"\n"), [])


if __name__ == "__main__":
    unittest.main()
