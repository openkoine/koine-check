"""Schema authority — the reserved matter namespace.

matter_prefix is a required schema key and must be disjoint from the kind set, so
that "any non-kind initial is a matter" is provable at load rather than conventional.
"""
import sys
import tempfile
import unittest
from pathlib import Path

from _koine import ROOT  # noqa: E402

from koine_check.schema import Schema, SchemaError  # noqa: E402


class MatterPrefix(unittest.TestCase):
    def test_loads_as_M(self):
        self.assertEqual(Schema.load(ROOT).matter_prefix, "M")

    def test_prefix_colliding_with_kind_raises(self):
        # An otherwise-valid schema whose matter_prefix is also a kind initial must
        # fail loudly at load — for every tool, not just the linter.
        text = (ROOT / "schema.yaml").read_text(encoding="utf-8")
        collided = text.replace("matter_prefix: M", "matter_prefix: R")
        self.assertIn("matter_prefix: R", collided)  # the swap actually landed
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "schema.yaml").write_text(collided, encoding="utf-8")
            with self.assertRaises(SchemaError):
                Schema.load(Path(tmp))


if __name__ == "__main__":
    unittest.main()
