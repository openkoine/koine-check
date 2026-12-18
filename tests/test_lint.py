"""Working-surface lint — matter addressing in the reserved M- namespace.

A matter id must begin with the reserved prefix and be unique among decisions; a
well-formed matter lints clean.

A record under Rejected carries the predicate that would reopen it (D-15), and a record's
status is that of the section it stands under.
"""
import sys
import unittest
from pathlib import Path

from _koine import ROOT  # noqa: E402

from koine_check import lint as koine_lint  # noqa: E402
from koine_check.parse import Decision  # noqa: E402
from koine_check.schema import Schema  # noqa: E402


def _decision(**data):
    return Decision(dict(data), "Rejected", ROOT / "working.md")


class MatterAddressing(unittest.TestCase):
    def setUp(self):
        self.schema = Schema.load(ROOT)

    def _hard(self, decisions):
        out = []
        koine_lint.lint_working(decisions, self.schema, [], ROOT, out)
        return [f for f in out if f.hard]

    def test_non_M_prefix_is_hard(self):
        d = _decision(handle="h1", id="D-9", statement="x", status="rejected")
        finds = self._hard([d])
        self.assertTrue(any(f.field == "id" and "must begin with M-" in f.rule for f in finds))

    def test_duplicate_id_is_hard(self):
        a = _decision(handle="h1", id="M-1", statement="x", status="rejected")
        b = _decision(handle="h2", id="M-1", statement="y", status="rejected")
        finds = self._hard([a, b])
        self.assertTrue(any(f.field == "id" and f.rule == "duplicate id" for f in finds))

    def test_clean_matter_lints_clean(self):
        d = _decision(handle="h1", id="M-1", statement="x", status="rejected", predicate="p")
        self.assertEqual(self._hard([d]), [])


class Standing(unittest.TestCase):
    """What `hold` and `reject` leave on the working surface, held whoever wrote it."""

    def setUp(self):
        self.schema = Schema.load(ROOT)

    def _hard(self, section, **data):
        base = dict(handle="h1", id="M-1", statement="x", owner="A Person")
        out = []
        koine_lint.lint_working([Decision({**base, **data}, section, ROOT / "working.md")], self.schema, [], ROOT, out)
        return [f for f in out if f.hard]

    def test_a_rejected_record_without_its_predicate_is_hard(self):
        finds = self._hard("Rejected", status="rejected")
        self.assertEqual([(f.where, f.field) for f in finds], [("M-1", "predicate")])
        self.assertIn("D-15", finds[0].rule)

    def test_a_rejected_record_with_its_predicate_lints_clean(self):
        self.assertEqual(self._hard("Rejected", status="rejected", predicate="the measure is retaken"), [])

    def test_a_status_that_is_not_its_sections_is_hard(self):
        for section, status in (("Open", "conditional"), ("Open", "rejected"), ("Conditional", "open"),
                                ("Conditional", "rejected"), ("Rejected", "open"), ("Rejected", "conditional")):
            with self.subTest(section=section, status=status):
                finds = [f for f in self._hard(section, status=status, predicate="p") if f.field == "status"]
                self.assertEqual(len(finds), 1)
                self.assertIn(f"stands under {section}", finds[0].rule)

    def test_each_section_takes_its_own_status(self):
        for section, status in (("Open", "open"), ("Conditional", "conditional"), ("Rejected", "rejected")):
            with self.subTest(section=section):
                self.assertEqual(self._hard(section, status=status, predicate="p"), [])

    def test_a_predicate_is_not_asked_of_an_open_record(self):
        self.assertEqual(self._hard("Open", status="open"), [])


if __name__ == "__main__":
    unittest.main()
