"""Authored keys survive to lint — an unrecognized key is rejected, never dropped.

The defect this pins: the lexicon parser built each Entry as a fixed
dataclass and lint rebuilt the key set from those same fields, so the check could
only ever hold keys the schema already admitted and never fired. The manifest
loader read a fixed key set and dropped the rest with no check at all. A human
could write an approver on an entry, or the seam's `derives_from` in the manifest,
and lose it silently. The working surface always retained its raw mapping; these
tests bind the other two to the same behaviour.
"""
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from _koine import ROOT  # noqa: E402

from koine_check import lint as koine_lint  # noqa: E402
from koine_check import manifest as koine_manifest  # noqa: E402
from koine_check import parse as koine_parse  # noqa: E402
from koine_check.schema import Schema  # noqa: E402

ENTRY = """\
---
handle: 9f1c0c2e-0000-4000-8000-000000000001
id: R-99
kind: rule
status: settled
enforcement: human
{extra}relates:
  - {{to: R-1, as: peer}}
---

# R-99 — Fixture
"""

# The entry R-99's edge points at, so the fixture is a whole two-node lexicon and lint
# has nothing to say about it beyond what a test puts there.
PEER = """\
---
handle: 9f1c0c2e-0000-4000-8000-000000000002
id: R-1
kind: rule
status: settled
enforcement: human
relates:
  - {to: R-99, as: peer}
---

# R-1 — Fixture peer
"""

MANIFEST = """\
format_version: 1
id: becbb637-2b4e-44e8-aa7c-d2fe72591795
slug: fixture
base_schema: "{version}"
determinacy:
  line_endings: unix
  encoding: utf-8
roots:
  - b50fa067-3ae6-489e-b47c-70072393bad3
extensions: []
"""


class LexiconAuthoredKeys(unittest.TestCase):
    def setUp(self):
        self.schema = Schema.load(ROOT)

    def _entry(self, tmp: Path, extra=""):
        (tmp / "lexicon").mkdir(parents=True, exist_ok=True)
        (tmp / "lexicon" / "R-99-fixture.md").write_text(
            ENTRY.format(extra=extra), encoding="utf-8", newline="\n")
        (tmp / "lexicon" / "R-1-fixture-peer.md").write_text(PEER, encoding="utf-8", newline="\n")
        entries, malformed = koine_parse.parse_lexicon(tmp)
        return entries, malformed

    def _findings(self, tmp: Path, extra=""):
        """Every finding lint_lexicon makes on the fixture, hard or soft, as lines."""
        entries, malformed = self._entry(tmp, extra)
        self.assertEqual(malformed, [])
        out = []
        koine_lint.lint_lexicon(entries, self.schema, tmp, out)
        return [("hard " if f.hard else "soft ") + f.line() for f in out]

    def test_raw_carries_the_authored_key(self):
        with tempfile.TemporaryDirectory() as d:
            entries, _ = self._entry(Path(d), "approver: brett wheeler\n")
            (fixture,) = [e for e in entries if e.id == "R-99"]
            self.assertEqual(fixture.raw.get("approver"), "brett wheeler")

    def test_unrecognized_entry_key_is_hard(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self._findings(Path(d), "sponsor: nobody\n"),
                             ["hard R-99 · sponsor · key not in entry schema"])

    def test_schema_keys_lint_clean(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self._findings(Path(d)), [])

    def test_admitted_optional_key_lints_clean(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self._findings(Path(d), "approver: brett wheeler\n"), [])

    def test_non_mapping_front_matter_is_malformed_not_a_crash(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d); (tmp / "lexicon").mkdir(parents=True)
            (tmp / "lexicon" / "R-98-scalar.md").write_text(
                "---\njust a string\n---\n\n# R-98\n", encoding="utf-8", newline="\n")
            entries, malformed = koine_parse.parse_lexicon(tmp)
            self.assertEqual(entries, [])
            self.assertEqual(len(malformed), 1)


class ManifestAuthoredKeys(unittest.TestCase):
    def setUp(self):
        self.schema = Schema.load(ROOT)

    def _load(self, tmp: Path, extra=""):
        (tmp / "koine.yaml").write_text(
            MANIFEST.format(version=self.schema.version) + extra,
            encoding="utf-8", newline="\n")
        return koine_manifest.Manifest.load(tmp)

    def test_unknown_key_is_reported_not_dropped(self):
        with tempfile.TemporaryDirectory() as d:
            m = self._load(Path(d), textwrap.dedent("""\
                derives_from:
                  - corpus: koine-grammar
                    pin: 3f47db0
                """))
            self.assertEqual(m.unknown_keys, ("derives_from",))

    def test_known_keys_only_is_clean(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self._load(Path(d)).unknown_keys, ())

    def test_every_known_key_is_one_the_loader_reads(self):
        m = koine_manifest.Manifest.load(ROOT)
        self.assertEqual(set(m.raw) - koine_manifest.KNOWN_KEYS, set())


if __name__ == "__main__":
    unittest.main()
