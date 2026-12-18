"""Repo genesis manifest — identity, the schema pin, and reachability.

koine.yaml says which repo this is; schema.yaml says what a well-formed entry is.
The manifest pins the schema version, names the sanctioned roots by bare handle, and
every entry must trace to one of them — the generalization of the old requirement
that the lexicon be a single connected component.
"""
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

from _koine import ROOT  # noqa: E402

from koine_check import lint as koine_lint  # noqa: E402
from koine_check.manifest import Manifest, ManifestError  # noqa: E402
from koine_check.parse import Entry, parse_lexicon  # noqa: E402
from koine_check.schema import Schema  # noqa: E402

MANIFEST = """\
format_version: 1
id: {id}
slug: koine-grammar
title: Koine Grammar
description: test
base_schema: "{base_schema}"
determinacy:
  line_endings: unix
  encoding: utf-8
roots:
{roots}
extensions: []
"""


def _entry(id, handle, relates=()):
    return Entry(
        handle=handle, id=id, kind="distinction", status="settled",
        enforcement=None, predicate=None, observation=None,
        relates=[dict(r) for r in relates], rationale=None,
        body="", path=ROOT / "lexicon" / f"{id}-x.md")


class ManifestLoad(unittest.TestCase):
    def test_repo_manifest_parses_and_roots_resolve(self):
        m = Manifest.load(ROOT)
        uuid.UUID(m.id)                                  # raises if not a uuid
        self.assertEqual(m.slug, "koine-grammar")
        self.assertEqual(m.base_schema, Schema.load(ROOT).version)
        entries, _ = parse_lexicon(ROOT)
        handles = {str(e.handle) for e in entries}
        self.assertTrue(m.roots)
        for h in m.roots:
            self.assertIn(h, handles)

    def test_missing_manifest_raises(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ManifestError):
                Manifest.load(Path(td))


class ManifestLint(unittest.TestCase):
    def setUp(self):
        self.schema = Schema.load(ROOT)

    def _hard(self, entries, roots, base_schema=None, id=None):
        base_schema = base_schema or self.schema.version
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            body = MANIFEST.format(
                id=id or str(uuid.uuid4()), base_schema=base_schema,
                roots="\n".join(f"  - {r}" for r in roots))
            (root / "koine.yaml").write_text(body, encoding="utf-8", newline="\n")
            out = []
            koine_lint.lint_manifest(entries, self.schema, root, out)
            self.assertEqual([f.line() for f in out if not f.hard], [])   # nothing soft hides here
            return [f for f in out if f.hard]

    def _only(self, finds):
        """The one finding a case expects — the fixture is otherwise clean, so any
        second finding is a defect in the fixture or the lint, and fails here."""
        self.assertEqual(len(finds), 1, [f.line() for f in finds])
        return finds[0].rule

    def test_base_schema_disagreeing_is_hard(self):
        e = _entry("D-1", "hA")
        self.assertIn("base_schema", self._only(self._hard([e], ["hA"], base_schema="9.9.9")))

    def test_unresolvable_root_handle_is_hard(self):
        e = _entry("D-1", "hA")
        self.assertIn("resolves to no lexicon entry", self._only(self._hard([e], ["no-such-handle"])))

    def test_unreachable_entry_is_hard(self):
        a = _entry("D-1", "hA")
        b = _entry("D-2", "hB")                          # no edge joining it to the root D-1
        rule = self._only(self._hard([a, b], ["hA"]))
        self.assertIn("unreachable from roots", rule)
        self.assertIn("D-2", rule)

    def test_joined_entry_is_reachable(self):
        a = _entry("D-1", "hA", relates=[{"to": "D-2", "as": "peer"}])
        b = _entry("D-2", "hB")
        self.assertEqual([f.line() for f in self._hard([a, b], ["hA"])], [])

    def test_single_root_manifest_is_clean(self):
        self.assertEqual([f.line() for f in self._hard([_entry("D-1", "hA")], ["hA"])], [])


if __name__ == "__main__":
    unittest.main()
