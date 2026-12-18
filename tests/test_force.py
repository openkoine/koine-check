"""Lexicon lint — leaving force (R-3) and the edges that must follow it (R-9).

An entry that carries a superseded-by edge is marked superseded, and a superseded entry
carries exactly one. No entry in force still leans, by a peer or derives-from edge, on an
entry that has left force. The supersession pair itself is the record and is not looked at.
"""
import unittest

from _koine import ROOT  # noqa: E402

from koine_check import lint as koine_lint  # noqa: E402
from koine_check.parse import Entry  # noqa: E402
from koine_check.schema import Schema  # noqa: E402


def _entry(id, status="settled", relates=(), kind="distinction", predicate=None):
    return Entry(
        handle=f"h-{id}", id=id, kind=kind, status=status,
        enforcement=None, predicate=predicate, observation=None,
        relates=[{"to": to, "as": as_} for to, as_ in relates], rationale=None,
        body="", path=ROOT / "lexicon" / f"{id}-x.md")


class LeavingForce(unittest.TestCase):
    def setUp(self):
        self.schema = Schema.load(ROOT)

    def _hard(self, *entries):
        out = []
        koine_lint.lint_lexicon(list(entries), self.schema, ROOT, out)
        return [f for f in out if f.hard]

    def _pair(self, old_status="superseded", old_extra=(), predicate=None):
        """D-1 replaced by D-2, each carrying its half of the pair."""
        old = _entry("D-1", old_status, [("D-2", "superseded-by"), *old_extra], predicate=predicate)
        new = _entry("D-2", "settled", [("D-1", "supersedes")])
        return old, new

    def test_a_supersession_as_the_act_writes_it_lints_clean(self):
        self.assertEqual(self._hard(*self._pair()), [])

    def test_superseded_by_on_an_entry_not_marked_superseded_is_hard(self):
        for status in ("settled", "conditional", "provisional", "suspended", "cancelled"):
            with self.subTest(status=status):
                finds = self._hard(*self._pair(old_status=status, predicate="p" if status == "conditional" else None))
                hit = [f for f in finds if f.where == "D-1" and f.field == "status"]
                self.assertEqual(len(hit), 1, [f.line() for f in finds])
                self.assertIn("superseded-by edge to D-2", hit[0].rule)
                self.assertIn("R-3", hit[0].rule)

    def test_a_superseded_entry_with_no_successor_is_hard(self):
        old = _entry("D-1", "superseded", [("D-3", "peer")])
        finds = self._hard(old, _entry("D-3", "provisional", [("D-1", "peer")]))
        hit = [f for f in finds if f.where == "D-1" and "exactly one" in f.rule]
        self.assertEqual(len(hit), 1, [f.line() for f in finds])
        self.assertIn("carries none", hit[0].rule)

    def test_a_superseded_entry_with_two_successors_is_hard(self):
        old = _entry("D-1", "superseded", [("D-2", "superseded-by"), ("D-3", "superseded-by")])
        finds = self._hard(old, _entry("D-2", "settled", [("D-1", "supersedes")]),
                           _entry("D-3", "settled", [("D-1", "supersedes")]))
        hit = [f for f in finds if f.where == "D-1" and "exactly one" in f.rule]
        self.assertEqual(len(hit), 1, [f.line() for f in finds])
        self.assertIn("D-2, D-3", hit[0].rule)

    def test_an_entry_in_force_pointing_at_one_that_left_force_is_hard(self):
        for left in ("superseded", "cancelled"):
            for status, predicate in (("settled", None), ("conditional", "p")):
                for edge in ("peer", "derives-from"):
                    with self.subTest(left=left, status=status, edge=edge):
                        if left == "superseded":
                            others = list(self._pair())
                        else:
                            others = [_entry("D-1", "cancelled", [("D-4", "peer")]), _entry("D-4", "settled", [("D-9", "peer")]),
                                      _entry("D-9", "settled", [("D-4", "peer")])]
                        dependent = _entry("D-5", status, [("D-1", edge)], predicate=predicate)
                        finds = [f for f in self._hard(dependent, *others) if f.where == "D-5"]
                        self.assertEqual(len(finds), 1, [f.line() for f in finds])
                        self.assertIn(f"{edge} edge to D-1, which is {left}", finds[0].rule)
                        self.assertIn("R-9", finds[0].rule)

    def test_an_entry_out_of_force_keeps_its_edges(self):
        old, new = self._pair()
        for status in ("provisional", "suspended", "superseded", "cancelled"):
            with self.subTest(status=status):
                extra = [("D-6", "superseded-by")] if status == "superseded" else []
                dependent = _entry("D-5", status, [("D-1", "derives-from"), *extra])
                more = [_entry("D-6", "settled", [("D-5", "supersedes")])] if extra else []
                self.assertEqual([f for f in self._hard(dependent, old, new, *more) if f.where == "D-5"], [])

    def test_the_supersession_pair_is_not_a_dependency(self):
        # the successor is in force and points at the entry it replaced: that is the record
        old, new = self._pair()
        self.assertEqual([f for f in self._hard(old, new) if f.where == "D-2"], [])

    def test_a_conditional_entry_is_superseded_keeping_its_predicate(self):
        old, new = self._pair(predicate="the measure is retaken and differs")
        self.assertEqual(self._hard(old, new), [])


class TheKoineUnderTest(unittest.TestCase):
    def test_nothing_in_it_fails_these(self):
        entries, _, findings = koine_lint.run(ROOT)
        self.assertEqual([f.line() for f in findings if f.hard], [])


if __name__ == "__main__":
    unittest.main()
