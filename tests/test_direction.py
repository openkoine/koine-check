"""R-24 — no forward references; R-9 — island counts inbound edges."""
import sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
from _koine import ROOT  # noqa: E402
from koine_check import lint as koine_lint, parse as koine_parse  # noqa: E402
from koine_check.schema import Schema  # noqa: E402

ENTRY = """---
handle: {handle}
id: {id}
kind: {kind}
status: settled
{extra}relates:
{relates}---

# {id} — Probe

Body.
"""


def _write(root, id, kind, relates, extra=""):
    rel = "".join(f"  - {{to: {to}, as: {as_}}}\n" for to, as_ in relates)
    (root / "lexicon" / f"{id}-probe.md").write_text(
        ENTRY.format(handle=f"00000000-0000-0000-0000-{abs(hash(id)) % 10**12:012d}", id=id, kind=kind,
                     relates=rel, extra=extra), encoding="utf-8", newline="\n")


class Direction(unittest.TestCase):
    def setUp(self):
        self.schema = Schema.load(ROOT)

    def _lint(self, build):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); (root / "lexicon").mkdir()
            build(root)
            entries, _ = koine_parse.parse_lexicon(root)
            out = []
            koine_lint.lint_lexicon(entries, self.schema, root, out)
            return [f for f in out if f.hard]

    def test_same_layer_derives_from_is_allowed(self):
        def b(root):
            _write(root, "R-90", "rule", [], "enforcement: human\n")
            _write(root, "R-91", "rule", [("R-90", "derives-from")], "enforcement: human\n")
        out = self._lint(b)
        self.assertFalse(any("R-24" in f.rule for f in out))

    def test_derives_from_cycle_is_hard(self):
        def b(root):
            _write(root, "R-90", "rule", [("R-92", "derives-from")], "enforcement: human\n")
            _write(root, "R-91", "rule", [("R-90", "derives-from")], "enforcement: human\n")
            _write(root, "R-92", "rule", [("R-91", "derives-from")], "enforcement: human\n")
        out = self._lint(b)
        cyc = [f for f in out if "derives-from cycle" in f.rule]
        self.assertEqual(len(cyc), 1)
        self.assertIn("R-24", cyc[0].rule)

    def test_invariant_pointing_at_rule_is_hard(self):
        def b(root):
            _write(root, "I-90", "invariant", [("R-90", "peer")])
            _write(root, "R-90", "rule", [("I-90", "derives-from")], "enforcement: human\n")
        out = self._lint(b)
        self.assertTrue(any(f.where == "I-90" and "forward reference" in f.rule for f in out))

    def test_rule_deriving_from_invariant_is_clean(self):
        def b(root):
            _write(root, "I-90", "invariant", [])
            _write(root, "R-90", "rule", [("I-90", "derives-from")], "enforcement: human\n")
        self.assertEqual(self._lint(b), [])

    def test_cross_layer_peer_is_hard(self):
        def b(root):
            _write(root, "D-90", "distinction", [])
            _write(root, "R-90", "rule", [("D-90", "peer")], "enforcement: human\n")
        out = self._lint(b)
        self.assertTrue(any("crosses layers" in f.rule for f in out))

    def test_invariant_with_only_inbound_edges_is_not_an_island(self):
        def b(root):
            _write(root, "I-90", "invariant", [])
            _write(root, "D-90", "distinction", [("I-90", "derives-from")])
        out = self._lint(b)
        self.assertFalse(any("island" in f.rule for f in out))

    def test_true_island_is_hard(self):
        def b(root):
            _write(root, "I-90", "invariant", [])
            _write(root, "I-91", "invariant", [])
        out = self._lint(b)
        self.assertTrue(any("island" in f.rule for f in out))


if __name__ == "__main__":
    unittest.main()
