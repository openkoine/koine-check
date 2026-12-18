"""What every entry point shares: where the koine is, the version, and the schema refusal."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__, refusal

REFUSED = 2          # exit status when the koine pins a base schema this checker does not read


def add_root(ap: argparse.ArgumentParser, positional: bool = False) -> None:
    """`--root`, the koine to read, defaulting to the current directory; `--version`. A tool
    that has always taken its root as a bare argument goes on taking it."""
    if positional:
        ap.add_argument("root_arg", nargs="?", default=None, metavar="root",
                        help="the koine's root (same as --root)")
    ap.add_argument("--root", type=Path, default=None, help="the koine's root (default: the current directory)")
    ap.add_argument("--version", action="version", version=f"%(prog)s (koine-check) {__version__}")


def root_of(args: argparse.Namespace) -> Path:
    given = args.root if args.root is not None else getattr(args, "root_arg", None)
    return Path(given).resolve() if given is not None else Path.cwd()


def refused(prog: str, root: Path) -> bool:
    """Say why the koine is not read, when it is not."""
    why = refusal(root)
    if why:
        sys.stderr.write(f"{prog}: {why}\n")
    return bool(why)


def entry(main):
    """A console entry point over a tool's `_main(argv)`."""
    def run() -> None:
        raise SystemExit(main(sys.argv[1:]))
    return run
