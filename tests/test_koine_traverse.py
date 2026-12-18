"""Tests for koine_traverse — the walk and its two renderers (R-7).

The core guarantee: prose and --json describe the *same* traversal because both
render one `walk()` result. These tests pin the JSON contract byte-for-byte on a
fixed fixture, prove the two modes agree, and check the bound/edge/purity cases.

Requires PyYAML (a stated toolchain dependency), because importing the tool pulls
in koine_parse. Run from the repo root:

    python -m unittest discover -s tests
"""
import io
import json
import sys
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

from _koine import ROOT  # noqa: E402

from koine_check import traverse as koine_traverse  # noqa: E402
from koine_check import build as koine_build      # noqa: E402
from koine_check import parse as koine_parse      # noqa: E402


def _node(nid, title):
    return {"handle": nid.lower(), "kind": "rule", "status": "settled", "title": title}


# A fixed subgraph, independent of the live corpus so goldens never drift:
#
#   R-1 --peer--------> R-2 --peer--> R-4 --peer--> R-5
#     \                              /
#      --derives-from--> R-3 --peer-
#
#   R-6 is isolated (no edges).
FIXTURE = {
    "nodes": {
        "R-1": _node("R-1", "R-1 — Alpha"),
        "R-2": _node("R-2", "R-2 — Bravo"),
        "R-3": _node("R-3", "R-3 — Charlie"),
        "R-4": _node("R-4", "R-4 — Delta"),
        "R-5": _node("R-5", "R-5 — Echo"),
        "R-6": _node("R-6", "R-6 — Foxtrot"),
    },
    "edges": [
        {"from": "R-1", "to": "R-2", "as": "peer"},
        {"from": "R-1", "to": "R-3", "as": "derives-from"},
        {"from": "R-2", "to": "R-4", "as": "peer"},
        {"from": "R-3", "to": "R-4", "as": "peer"},
        {"from": "R-4", "to": "R-5", "as": "peer"},
    ],
}

# What --json MUST emit for `koine_traverse R-1 2` over FIXTURE. R-4 sits two hops out
# via both R-2 and R-3; its puller is the smaller-id frontier node, R-2. R-5 is one
# hop past the degree-2 bound, so budget_exhausted is true.
GOLDEN_T1_DEG2 = """{
  "seeds": [
    "R-1"
  ],
  "degree": 2,
  "budget": null,
  "budget_exhausted": true,
  "pulled": [
    {
      "id": "R-1",
      "depth": 0,
      "pulled_by": null
    },
    {
      "id": "R-2",
      "depth": 1,
      "pulled_by": {
        "from": "R-1",
        "as": "peer"
      }
    },
    {
      "id": "R-3",
      "depth": 1,
      "pulled_by": {
        "from": "R-1",
        "as": "derives-from"
      }
    },
    {
      "id": "R-4",
      "depth": 2,
      "pulled_by": {
        "from": "R-2",
        "as": "peer"
      }
    }
  ]
}"""


class GoldenAndDeterminism(unittest.TestCase):
    def test_golden_byte_identical(self):
        tr = koine_traverse.walk(FIXTURE, ["R-1"], 2)
        self.assertEqual(koine_traverse.render_json(tr), GOLDEN_T1_DEG2)

    def test_deterministic_across_runs(self):
        a = koine_traverse.render_json(koine_traverse.walk(FIXTURE, ["R-1"], 2))
        b = koine_traverse.render_json(koine_traverse.walk(FIXTURE, ["R-1"], 2))
        self.assertEqual(a, b)

    def test_seed_is_depth0_with_null_puller(self):
        tr = koine_traverse.walk(FIXTURE, ["R-1"], 2)
        seed = tr.pulled[0]
        self.assertEqual(seed["id"], "R-1")
        self.assertEqual(seed["depth"], 0)
        self.assertIsNone(seed["pulled_by"])

    def test_pulled_ids_are_graph_keys(self):
        # Every emitted id must be a key of the graph's node map (graph.json's key).
        tr = koine_traverse.walk(FIXTURE, ["R-1"], 2)
        for rec in tr.pulled:
            self.assertIn(rec["id"], FIXTURE["nodes"])


class ProseJsonEquivalence(unittest.TestCase):
    def test_same_node_set(self):
        # Guards the structural promise: one walk, two renderers, identical nodes.
        tr = koine_traverse.walk(FIXTURE, ["R-1"], 2)
        json_ids = {rec["id"] for rec in json.loads(koine_traverse.render_json(tr))["pulled"]}
        prose = koine_traverse.render_prose(FIXTURE, tr)
        prose_ids = {line.split("]", 1)[1].split()[0]
                     for line in prose.splitlines() if line.startswith("  [")}
        self.assertEqual(json_ids, prose_ids)
        self.assertEqual(json_ids, {"R-1", "R-2", "R-3", "R-4"})


class BudgetExhaustion(unittest.TestCase):
    def test_true_when_bound_cuts(self):
        self.assertTrue(koine_traverse.walk(FIXTURE, ["R-1"], 1).budget_exhausted)
        self.assertTrue(koine_traverse.walk(FIXTURE, ["R-1"], 2).budget_exhausted)

    def test_false_when_component_covered(self):
        # Degree 3 reaches R-5, the far end; nothing is left beyond the frontier.
        self.assertFalse(koine_traverse.walk(FIXTURE, ["R-1"], 3).budget_exhausted)
        self.assertFalse(koine_traverse.walk(FIXTURE, ["R-1"], 9).budget_exhausted)


class EdgeCases(unittest.TestCase):
    def test_isolated_seed_pulls_only_itself(self):
        tr = koine_traverse.walk(FIXTURE, ["R-6"], 3)
        self.assertEqual([r["id"] for r in tr.pulled], ["R-6"])
        self.assertFalse(tr.budget_exhausted)

    def test_unknown_seed_raises(self):
        with self.assertRaises(KeyError):
            koine_traverse.walk(FIXTURE, ["ZZ-999"], 1)


class CliBehaviour(unittest.TestCase):
    """Integration over the live corpus: exit codes, output purity. Uses a real id
    read from the built graph so it survives lexicon growth."""

    @classmethod
    def setUpClass(cls):
        entries, _ = koine_parse.parse_lexicon(ROOT)
        cls.real_seed = sorted(koine_build.build_graph(entries)["nodes"])[0]

    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = koine_traverse._main(list(argv) + ["--root", str(ROOT)])
        return rc, out.getvalue(), err.getvalue()

    def test_json_stdout_is_pure(self):
        rc, out, err = self._run([self.real_seed, "1", "--json"])
        self.assertEqual(rc, 0)
        # Nothing before or after the object: the stripped text starts { and ends }.
        stripped = out.strip()
        self.assertTrue(stripped.startswith("{") and stripped.endswith("}"))
        obj = json.loads(out)  # parses the whole stream, no leading/trailing noise
        self.assertEqual(set(obj), {"seeds", "degree", "budget", "budget_exhausted", "pulled"})
        self.assertEqual(obj["seeds"], [self.real_seed])

    def test_prose_is_default(self):
        rc, out, err = self._run([self.real_seed, "1"])
        self.assertEqual(rc, 0)
        self.assertTrue(out.startswith("subgraph of "))
        with self.assertRaises(json.JSONDecodeError):
            json.loads(out)

    def test_unknown_seed_exit_code_matches_across_modes(self):
        prose_rc, prose_out, prose_err = self._run(["ZZ-999-nope", "1"])
        json_rc, json_out, json_err = self._run(["ZZ-999-nope", "1", "--json"])
        self.assertEqual(prose_rc, 1)
        self.assertEqual(json_rc, 1)          # exit code unchanged from prose
        self.assertEqual(prose_out, "")       # error path writes nothing to stdout
        self.assertEqual(json_out, "")
        self.assertIn("not in lexicon", json_err)


if __name__ == "__main__":
    unittest.main()
