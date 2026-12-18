"""The package itself: it reads a koine at a path, defaults to the current directory, says
which base schemas it reads, refuses any other, and reports its version.
"""
import contextlib
import io
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from _koine import ROOT  # noqa: E402

import koine_check  # noqa: E402
from koine_check import build, gate, lint, manifest, normalize, parse, schema, traverse  # noqa: E402

AUTHORED = ("koine.yaml", "schema.yaml", "lexicon", "working.md", "generations", "graph.json", "lexicon.md")


def _copy(dest: Path) -> Path:
    """The koine under test, copied to a folder that is no part of any checkout."""
    dest.mkdir(parents=True)
    for name in AUTHORED:
        src = ROOT / name
        if src.is_dir():
            shutil.copytree(src, dest / name)
        elif src.is_file():
            shutil.copy2(src, dest / name)
    return dest


def _run(main, argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            rc = main(list(argv))
        except SystemExit as exc:           # argparse's --version
            rc = exc.code
    return rc, out.getvalue(), err.getvalue()


class Copied(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.koine = _copy(Path(self.tmp.name) / "a-koine")
        self.seed = sorted(build.build_graph(parse.parse_lexicon(self.koine)[0])["nodes"])[0]


class ReadsAKoineAtAPath(Copied):
    def test_nothing_assumes_the_checker_sits_in_the_koine(self):
        self.assertNotIn(self.koine, Path(koine_check.__file__).resolve().parents)
        for main, argv in ((lint._main, []), (build._main, ["--check"]), (gate._main, []), (traverse._main, [self.seed, "1"])):
            with self.subTest(tool=main.__module__):
                rc, out, err = _run(main, [*argv, "--root", str(self.koine)])
                self.assertEqual(rc, 0, out + err)

    def test_the_root_defaults_to_the_current_directory(self):
        before = Path.cwd()
        os.chdir(self.koine)
        try:
            self.assertEqual(schema.Schema.load().version, schema.Schema.load(self.koine).version)
            self.assertEqual(manifest.Manifest.load().id, manifest.Manifest.load(self.koine).id)
            self.assertEqual(len(parse.parse_lexicon()[0]), len(parse.parse_lexicon(self.koine)[0]))
            self.assertEqual(len(parse.parse_working()), len(parse.parse_working(self.koine)))
            for main, argv in ((lint._main, []), (build._main, ["--check"]), (gate._main, []), (traverse._main, [self.seed, "1"])):
                with self.subTest(tool=main.__module__):
                    rc, out, err = _run(main, argv)
                    self.assertEqual(rc, 0, out + err)
        finally:
            os.chdir(before)

    def test_the_root_is_taken_bare_where_it_always_was(self):
        for main in (lint._main, gate._main):
            with self.subTest(tool=main.__module__):
                self.assertEqual(_run(main, [str(self.koine)])[0], 0)

    def test_an_empty_folder_is_not_read_as_some_other_koine(self):
        empty = Path(self.tmp.name) / "empty"
        empty.mkdir()
        with self.assertRaises(schema.SchemaError):
            schema.Schema.load(empty)
        with self.assertRaises(manifest.ManifestError):
            manifest.Manifest.load(empty)
        self.assertEqual(parse.parse_lexicon(empty), ([], []))
        self.assertEqual(parse.parse_working(empty), [])


class SchemaVersions(Copied):
    def _pin(self, version):
        path = self.koine / "koine.yaml"
        text = path.read_text(encoding="utf-8")
        self.assertIn('base_schema: "1.0.0"', text)
        path.write_bytes(text.replace('base_schema: "1.0.0"', f'base_schema: "{version}"').encode("utf-8"))

    def test_the_list_is_in_one_place_and_holds_what_the_grammar_pins(self):
        self.assertEqual(koine_check.SCHEMA_VERSIONS, ("1.0.0",))
        self.assertIn(manifest.Manifest.load(ROOT).base_schema, koine_check.SCHEMA_VERSIONS)
        self.assertIsNone(koine_check.refusal(ROOT))
        koine_check.require_readable(ROOT)

    def test_a_base_schema_off_the_list_is_refused_by_every_entry_point(self):
        self._pin("2.0.0")
        why = koine_check.refusal(self.koine)
        self.assertIn("'2.0.0'", why)
        self.assertIn("reads 1.0.0", why)
        with self.assertRaises(koine_check.UnreadSchema):
            koine_check.require_readable(self.koine)
        root = str(self.koine)
        for main, argv in ((lint._main, ["--root", root]), (build._main, ["--check", "--root", root]),
                           (build._main, ["--root", root]), (gate._main, ["--root", root]),
                           (traverse._main, [self.seed, "1", "--root", root]), (normalize._main, [root])):
            with self.subTest(tool=main.__module__, argv=argv[:1]):
                rc, out, err = _run(main, argv)
                self.assertEqual(rc, 2)
                self.assertEqual(out, "")
                self.assertIn("reads 1.0.0 and no other", err)

    def test_a_koine_with_no_readable_manifest_is_left_to_the_linter(self):
        (self.koine / "koine.yaml").unlink()
        self.assertIsNone(koine_check.refusal(self.koine))
        rc, out, _ = _run(lint._main, ["--root", str(self.koine)])
        self.assertEqual(rc, 1)
        self.assertIn("missing manifest", out)


class Version(unittest.TestCase):
    def test_every_entry_point_reports_it(self):
        for main in (lint._main, build._main, gate._main, traverse._main, normalize._main):
            with self.subTest(tool=main.__module__):
                rc, out, _ = _run(main, ["--version"])
                self.assertEqual(rc, 0)
                self.assertIn(f"(koine-check) {koine_check.__version__}", out)

    def test_each_tool_has_its_console_entry(self):
        for tool in (lint, build, gate, traverse, normalize):
            with self.subTest(tool=tool.__name__):
                self.assertTrue(callable(tool.main))


if __name__ == "__main__":
    unittest.main()
