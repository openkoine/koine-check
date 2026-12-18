"""koine_gate — the close gate (R-2), with a human trigger (R-23).

A human seat has no compaction boundary, so it runs this at a fixed cadence and
as a standing last-call. The gate is mechanical: it verifies changed state has
reached disk cleanly, then walks the checklist a human confirms. It captures
unsettled state honestly (R-14); it does not manufacture closure.

Automated checks (block on failure):
  · lint clean          schema + graph + provenance (koine_lint)
  · derived fresh        graph.json / lexicon.md and the blocks schema.yaml declares
                         under derived_blocks not stale (koine_build --check)

Checklist (human confirms each; the gate names them, the human answers):
  state-change to disk · new framework has status/enforcement · drift routed ·
  dissent carried as predicate or lacuna · undeliberated matter in suspense ·
  open questions left as open matters · approver of record on any graduation.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import _cli
from . import build as koine_build
from . import lint as koine_lint
from . import parse as koine_parse
from .schema import Schema

CHECKLIST = [
    "state-change: every change is on disk (graduated / conditional-with-predicate / recorded)",
    "new framework: status set; a rule's enforcement set; stated-but-unenforced marked a drift surface",
    "drift: every caught contradiction routed, never silently resolved (R-6)",
    "dissent: every surviving objection carried as a predicate or a lacuna (R-15)",
    "undeliberated: everything raised-not-decided parked in suspense.md",
    "open: every unresolved question left as an open matter on the working surface, owner of record named (R-4)",
    "finality: every graduation carries a named approver; no agent settled its own work (R-4, R-1)",
]


def _main(argv):
    for st in (sys.stdout, sys.stderr):
        rc = getattr(st, "reconfigure", None)
        if rc: rc(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="koine-gate", description="The close gate (R-2): lint clean, derived views fresh, then the checklist.")
    _cli.add_root(ap, positional=True)
    root = _cli.root_of(ap.parse_args(argv))
    if _cli.refused("koine-gate", root):
        return _cli.REFUSED

    blocking = []
    entries, decisions, findings = koine_lint.run(root)
    hard = [f for f in findings if f.hard]
    if hard:
        blocking.append(f"lint: {len(hard)} hard fail(s)")
        for f in hard:
            blocking.append(f"    {f.line()}")

    # which blocks are derived, and in which file, is the schema's to say (derived_blocks)
    stale = koine_build._check(root, entries, Schema.load(root))
    if stale:
        blocking += [f"derived: {s}" for s in stale]

    print("close gate (R-2) — run at cadence / last-call (R-23)\n")
    if blocking:
        print("BLOCKED — state has not reached disk cleanly:")
        for b in blocking:
            print(f"  {b}")
        print("\nResolve the above, then re-run the gate.")
        return 1

    print("mechanical checks: clean (lint clean, derived views fresh)\n")
    print("last-call checklist — confirm each or name the straggler and its destination:")
    for i, c in enumerate(CHECKLIST, 1):
        print(f"  {i}. {c}")
    print("\nReport stragglers with destinations, or: clean, no uncommitted state.")
    return 0


main = _cli.entry(_main)

if __name__ == "__main__":
    main()
