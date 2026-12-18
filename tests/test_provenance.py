"""R-17 — settled entries outside the seal manifest require an approver of record."""
import sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
import _koine  # noqa: E402,F401
from koine_check import lint as koine_lint  # noqa: E402

ENTRY = """---
handle: {handle}
id: D-99
kind: distinction
status: settled
{extra}relates:
  - {{to: D-1, as: peer}}
---

# D-99 — Probe

Body.
"""

SEAL = """# seal
```yaml
generation: 0
entries:
  - {id: D-98, handle: 00000000-0000-0000-0000-000000000098, provenance: ex-nihilo}
```
"""


class Provenance(unittest.TestCase):
    def _run(self, handle, extra="", seal=True):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "lexicon").mkdir(); (root / "generations").mkdir()
            (root / "lexicon" / "D-99-probe.md").write_text(ENTRY.format(handle=handle, extra=extra), encoding="utf-8")
            if seal:
                (root / "generations" / "gen-0.md").write_text(SEAL, encoding="utf-8")
            from koine_check import parse as koine_parse
            entries, _ = koine_parse.parse_lexicon(root)
            out = []
            koine_lint.lint_provenance(entries, None, root, out)
            return out

    def test_sealed_entry_needs_no_approver(self):
        self.assertEqual(self._run("00000000-0000-0000-0000-000000000098"), [])

    def test_unsealed_settled_entry_requires_approver(self):
        out = self._run("00000000-0000-0000-0000-000000000099")
        self.assertTrue(any(f.hard and f.field == "approver" for f in out))

    def test_unsealed_with_approver_is_clean(self):
        self.assertEqual(self._run("00000000-0000-0000-0000-000000000099", "approver: a human\n"), [])

    def test_missing_seal_is_soft(self):
        out = self._run("00000000-0000-0000-0000-000000000099", seal=False)
        self.assertTrue(out and not out[0].hard)


if __name__ == "__main__":
    unittest.main()
