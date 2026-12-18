"""Lexicon lint — the empirical kind and its two conditional keys.

An empirical entry carries the measurement that would revoke it, and settles only
against a cited observation; neither key belongs on an entry of any other kind. The
kind set itself carries E and no longer carries S.
"""
import sys
import unittest
from pathlib import Path

from _koine import ROOT  # noqa: E402

from koine_check import lint as koine_lint  # noqa: E402
from koine_check.parse import Entry  # noqa: E402
from koine_check.schema import Schema  # noqa: E402

ANCHOR = "D-0"


def _entry(id, kind, status, enforcement=None, predicate=None, observation=None):
    # the anchor edge keeps the island and dangling-edge rules from masking the assertion
    return Entry(
        handle=f"h-{id}", id=id, kind=kind, status=status,
        enforcement=enforcement, predicate=predicate, observation=observation,
        relates=[{"to": ANCHOR, "as": "derives-from"}], rationale=None,
        body="", path=ROOT / "lexicon" / f"{id}-x.md")


def _anchor(target):
    return Entry(
        handle="h-anchor", id=ANCHOR, kind="distinction", status="settled",
        enforcement=None, predicate=None, observation=None,
        relates=[{"to": target, "as": "peer"}], rationale=None,
        body="", path=ROOT / "lexicon" / f"{ANCHOR}-x.md")


class EmpiricalKind(unittest.TestCase):
    def setUp(self):
        self.schema = Schema.load(ROOT)

    def _hard(self, entry):
        out = []
        koine_lint.lint_lexicon([entry, _anchor(entry.id)], self.schema, ROOT, out)
        return [f for f in out if f.hard and f.where == str(entry.id)]

    def test_empirical_without_predicate_is_hard(self):
        finds = self._hard(_entry("E-1", "empirical", "provisional"))
        self.assertTrue(any(f.field == "predicate" and f.rule == "empirical requires predicate" for f in finds))

    def test_settled_empirical_without_observation_is_hard(self):
        finds = self._hard(_entry("E-1", "empirical", "settled", predicate="p"))
        self.assertTrue(any(f.field == "observation" and f.rule == "settled empirical requires observation" for f in finds))

    def test_provisional_empirical_with_predicate_lints_clean(self):
        self.assertEqual(self._hard(_entry("E-1", "empirical", "provisional", predicate="p")), [])

    def test_settled_empirical_with_both_lints_clean(self):
        self.assertEqual(self._hard(_entry("E-1", "empirical", "settled", predicate="p", observation="o")), [])

    def test_predicate_on_a_tenet_is_hard(self):
        finds = self._hard(_entry("R-1", "rule", "settled", enforcement="human", predicate="p"))
        self.assertTrue(any(f.field == "predicate" and "non-empirical, non-conditional" in f.rule for f in finds))

    def test_kind_set_carries_E_not_S(self):
        kinds = Schema.load(ROOT).kinds
        self.assertEqual(kinds.get("E"), "empirical")
        self.assertNotIn("S", kinds)


if __name__ == "__main__":
    unittest.main()
