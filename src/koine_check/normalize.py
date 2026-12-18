"""koine_normalize — correct repo determinacy defects, as a named, deliberate act.

Detection lives in koine_lint. This is the only tool in the repo that corrects, and
it is deliberately not folded into `koine_lint --fix` or into the close gate: a
linter that silently rewrites what it inspects is silent mutation, which is the
thing the corpus exists to forbid (R-6, R-3). Here a human names the act, the
tool prints every file it touched, and git carries the diff.

Scope is not restated here. Both the file set and the defect vocabulary are
imported from koine_lint — `_covered_files`, `determinacy_defects` and
`normalization_defects` — so the corrector cannot drift from the detector. A file
koine_lint does not scan is not touched. A defect koine_lint does not name is not
corrected. The binding is asserted directly in tests/test_determinacy.py, not left
to discipline.

Two defect classes, reported on their own lines and never conflated. Determinacy
covers the cases where the same content has more than one byte representation —
BOM, CRLF, bare CR — and its headline is what the blob-SHA measurement rests on;
`determinacy: clean` has to keep meaning exactly that. Normalization covers a rule
this repo declares in .editorconfig but that is not an encoding variant: a missing
final newline is different content, not the same content spelled differently.

Corrections, in order: strip a leading utf-8 BOM, CRLF -> LF, bare CR -> LF, then
append a final newline where one is owed. Determinacy runs first because it can
supply the newline on its own — a file ending in a bare CR ends in LF once the CR
pass has run, and appending after that would add a blank line nobody asked for. A
file that does not decode as utf-8 is reported and left alone under both classes —
the tool cannot know its encoding, and guessing would destroy content. That residue
is printed, never swallowed (R-14).

Usage:
  koine-normalize [root]           report only; exit 1 if anything needs correcting
  koine-normalize [root] --write   apply, printing every file changed

Reporting is the default, inverting koine_build's convention, and the asymmetry is
principled: koine_build writes derived views that are reproducible from source and
carry no authored content, while this rewrites authored bytes. Requiring --write
keeps the mutating invocation distinguishable in a shell history and in an agent
transcript.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import _cli
from . import lint as koine_lint
from . import manifest as koine_manifest
from . import parse as koine_parse

MID = koine_lint.MID
UNDECODABLE = f"does not decode as {koine_lint.ENFORCED_ENCODING}"


def normalize_bytes(data: bytes) -> bytes:
    """Bytes with every correctable defect koine_lint names removed.

    Property, asserted in tests: for any `data` that decodes as utf-8,
    `koine_lint.determinacy_defects(normalize_bytes(data)) == []`, and the function
    is idempotent. Order matters — the BOM is stripped before the CRLF pass so a
    file that is nothing but a BOM does not survive as a stray byte, and the bare-CR
    pass runs last so it sees only carriage returns the CRLF pass did not consume.
    """
    if data.startswith(koine_lint.BOM):
        data = data[len(koine_lint.BOM):]
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def scan(root: Path) -> list:
    """[(path, defects)] for every covered file carrying at least one determinacy defect."""
    hits = []
    for p in koine_lint._covered_files(root):
        defects = koine_lint.determinacy_defects(p.read_bytes())
        if defects:
            hits.append((p, defects))
    return hits


def scan_normalization(root: Path) -> list:
    """[(path, defects)] for every covered file owed a final newline.

    Judged against the bytes determinacy correction would leave behind, not the bytes
    as they sit. A file ending in a bare CR is owed no newline — it has one the moment
    the CR pass runs — and reporting it would name a defect --write never has to fix.
    Undecodable files are skipped here and reported once, by the determinacy pass.
    """
    hits = []
    for p in koine_lint._covered_files(root):
        data = p.read_bytes()
        try:
            data.decode(koine_lint.ENFORCED_ENCODING)
        except UnicodeDecodeError:
            continue
        defects = koine_lint.normalization_defects(normalize_bytes(data))
        if defects:
            hits.append((p, defects))
    return hits


def _declaration_blocks(root: Path):
    """The manifest reason to refuse, or None.

    The target ending is koine_lint's enforced constant, never the manifest's declared
    value — one tool decides what determinate means. The manifest is read to check
    the two agree. Where they disagree the repo holds a live contradiction between a
    declaration and an enforcement, and correcting under it would settle that
    contradiction silently, in the corrector's favour, without anyone deciding.
    """
    try:
        m = koine_manifest.Manifest.load(root)
    except koine_manifest.ManifestError as exc:
        return None, str(exc)
    if m.line_endings != koine_lint.ENFORCED_LINE_ENDINGS:
        return m, (f"koine.yaml declares determinacy.line_endings {m.line_endings!r}, "
                   f"but {koine_lint.ENFORCED_LINE_ENDINGS!r} is what koine_lint enforces. "
                   f"Correcting under that disagreement would settle it silently. "
                   f"Resolve the declaration first.")
    if m.encoding != koine_lint.ENFORCED_ENCODING:
        return m, (f"koine.yaml declares determinacy.encoding {m.encoding!r}, "
                   f"but {koine_lint.ENFORCED_ENCODING!r} is what koine_lint enforces. "
                   f"Resolve the declaration first.")
    return m, None


def _main(argv):
    for st in (sys.stdout, sys.stderr):
        rc = getattr(st, "reconfigure", None)
        if rc: rc(encoding="utf-8")

    ap = argparse.ArgumentParser(prog="koine-normalize",
                                 description="correct repo determinacy defects")
    _cli.add_root(ap, positional=True)
    ap.add_argument("--write", action="store_true",
                    help="apply corrections (default: report only)")
    args = ap.parse_args(argv)
    root = _cli.root_of(args)
    if _cli.refused("koine-normalize", root):
        return _cli.REFUSED

    m, blocked = _declaration_blocks(root)
    if blocked:
        sys.stderr.write(f"koine_normalize: {blocked}\n")
        return 2

    covered = koine_lint._covered_files(root)
    det = scan(root)
    norm = scan_normalization(root)

    stuck = [(p, d) for p, d in det if UNDECODABLE in d]
    stuck_paths = {p for p, _ in stuck}
    det_fixable = [(p, d) for p, d in det if p not in stuck_paths]
    touched = {p for p, _ in det_fixable} | {p for p, _ in norm}

    print(f"koine_normalize {MID} {m.slug} {MID} "
          f"{koine_lint.ENFORCED_LINE_ENDINGS}/{koine_lint.ENFORCED_ENCODING} {MID} "
          f"{len(covered)} files {MID} {len(touched)} correctable {MID} "
          f"{len(stuck)} not correctable\n")

    def report(label, hits, clean):
        if not hits:
            print(f"{label}: {clean}")
            return
        verb = "corrected" if args.write else "would correct (re-run with --write)"
        print(f"{label}: {len(hits)} file(s) {MID} {verb}:")
        for p, defects in hits:
            print(f"  {p.relative_to(root).as_posix()}  {MID}  {', '.join(defects)}")

    # determinacy first — the CR pass can supply a final newline on its own, and
    # appending after that would add a blank line nobody asked for
    if args.write:
        for p, _ in det_fixable:
            data = p.read_bytes()
            out = normalize_bytes(data)
            if out != data:
                p.write_bytes(out)              # bytes, so Windows cannot re-translate
    report("determinacy", det_fixable, "clean — nothing to correct")

    if args.write:
        for p, _ in norm:
            data = p.read_bytes()
            if data and not data.endswith(b"\n"):
                p.write_bytes(data + b"\n")
    report("normalization", norm, "clean — every file ends with a newline")

    if stuck:
        print("\nNOT CORRECTED — encoding unknown, left untouched:")
        for p, _ in stuck:
            print(f"  {p.relative_to(root).as_posix()}  {MID}  {UNDECODABLE}")
        print("  Re-encode these by hand; this tool will not guess an encoding.")

    if not (det or norm):
        return 0

    if not args.write:
        return 1

    residual = ([(p, d) for p, d in scan(root) if UNDECODABLE not in d]
                + scan_normalization(root))
    if residual:
        print("\nkoine_normalize: correction did not converge — this is a tool bug:")
        for p, d in residual:
            print(f"  {p.relative_to(root).as_posix()}  {MID}  {', '.join(d)}")
        return 1

    if touched:
        print(f"\n{len(touched)} file(s) corrected. Review the diff, then re-run "
              f"koine_lint and the gate.")
    return 1 if stuck else 0


main = _cli.entry(_main)

if __name__ == "__main__":
    main()
