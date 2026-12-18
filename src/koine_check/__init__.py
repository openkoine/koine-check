"""koine-check — the checker a koine is read and held by: schema reader, manifest reader,
parser, builder, traversal, linter, close gate and normalizer.

It reads a koine at a path and assumes nothing about where it sits itself. `schema.yaml` and
`koine.yaml` are the koine's own declaration and are read from the koine it is pointed at.

SCHEMA_VERSIONS is the one place that says which base schemas this checker reads. A koine
whose manifest pins another is refused by every entry point, and `refusal` is the sentence.
"""
from __future__ import annotations

from pathlib import Path

__version__ = "0.1.0"

SCHEMA_VERSIONS = ("1.0.0",)        # the base_schema values this checker reads; the only such list


class UnreadSchema(Exception):
    """The koine pins a base schema this checker does not read."""


def refusal(root: Path | str | None = None) -> str | None:
    """Why this checker will not read the koine at `root`, as a sentence, or None when it
    reads it. A koine whose manifest is absent or unreadable is not refused here: the
    linter names that fault itself."""
    from . import manifest
    root = Path.cwd() if root is None else Path(root)
    try:
        pinned = manifest.Manifest.load(root).base_schema
    except manifest.ManifestError:
        return None
    if pinned in SCHEMA_VERSIONS:
        return None
    return (f"The koine at {root} pins base_schema {pinned!r} in koine.yaml, and koine-check {__version__} "
            f"reads {', '.join(SCHEMA_VERSIONS)} and no other. Use a koine-check that reads {pinned}.")


def require_readable(root: Path | str | None = None) -> None:
    """Raise UnreadSchema, carrying the sentence, when `refusal` has one."""
    why = refusal(root)
    if why:
        raise UnreadSchema(why)
