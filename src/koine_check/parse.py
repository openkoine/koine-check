"""koine_parse — one parser for both authored surfaces.

parse_lexicon(root)  -> (entries, malformed)  from lexicon/<addr>-<slug>.md
parse_working(root)  -> decisions             from working.md yaml blocks
inclusions(entries)  -> [Inclusion]           the inclusion entries among them (D-21)

A lexicon entry is a graph node: front-matter is the machine surface, the body is
the statement. A decision is a working-surface record with seats + owner. Both are
returned in document order; CRLF is tolerated.

Both surfaces retain what was authored. `Entry.raw` is the front-matter exactly as
loaded and `Decision.data` the decision mapping, so lint can reject a key the schema
does not admit rather than drop it; the named `Entry` fields are a convenience
view over `raw`, never the record of what the file contained.
"""
from __future__ import annotations

import glob
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:
    sys.stderr.write("koine_parse: PyYAML is required (pip install pyyaml).\n")
    raise

FM = re.compile(r"^---\s*\n(.*?)\n---\s*\n(.*)$", re.S)
_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
_FENCE = re.compile(r"^```(\w*)\s*$")
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
KEBAB = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

# D-21 — an inclusion is a parameter entry whose front-matter carries `extension`.
INCLUSION_KIND = "parameter"
EXTENSION_KEYS = ("id", "slug", "generation")


@dataclass
class Entry:
    handle: Any
    id: Any
    kind: Any
    status: Any
    enforcement: Any
    predicate: Any
    observation: Any
    relates: list
    rationale: Any
    body: str
    path: Path
    title: str = ""
    raw: dict = field(default_factory=dict)   # front-matter as authored
    approver: Any = None                      # approver of record (R-4); required post-seal (R-17)
    origin: Any = None                        # handle of the matter graduated from (R-17)

    @property
    def statement(self) -> str:
        return "\n".join(l for l in self.body.splitlines() if not l.startswith("# ")).strip()


@dataclass
class Decision:
    data: dict
    section: str
    path: Path
    index: int = field(default=-1)

    def get(self, k, default=None):
        return self.data.get(k, default)

    @property
    def id(self):
        return self.data.get("id")

    @property
    def display_id(self) -> str:
        return str(self.id or self.data.get("handle") or f"<working#{self.index}>")


@dataclass(frozen=True)
class Inclusion:
    """One inclusion entry, parsed (D-21): which extension, pinned at which generation."""
    entry: str          # address of the inclusion entry
    status: Any
    id: str             # the publisher koine's manifest id, lower-cased
    slug: str           # the publisher's slug
    generation: int     # the sealed generation pinned

    @property
    def settled(self) -> bool:
        return self.status == "settled"

    @property
    def version(self) -> str:
        """The pin as the manifest spells it: the generation as a string."""
        return str(self.generation)


def extension_defects(ext) -> list:
    """The shape defects in one authored `extension` value, named; empty when well-formed.

    The single definition of a well-formed inclusion pin. koine_lint reports what this
    returns and koine_build refuses to derive from an entry it names, so the two cannot
    disagree about which entries are inclusions.
    """
    if not isinstance(ext, dict):
        return [f"not a mapping: {ext!r}"]
    defects = []
    if set(ext) != set(EXTENSION_KEYS):
        defects.append(f"keys {sorted(str(k) for k in ext)} != {{{', '.join(EXTENSION_KEYS)}}}")
    if "id" in ext and not (isinstance(ext["id"], str) and UUID.match(ext["id"])):
        defects.append(f"id {ext['id']!r} is not a valid uuid")
    if "slug" in ext and not (isinstance(ext["slug"], str) and KEBAB.match(ext["slug"])):
        defects.append(f"slug {ext['slug']!r} is not kebab-case")
    if "generation" in ext:
        g = ext["generation"]
        # bool is an int in Python and `generation: yes` is a bool in YAML; neither is a pin
        if isinstance(g, bool) or not isinstance(g, int) or g < 0:
            defects.append(f"generation {g!r} is not a non-negative int")
    return defects


def inclusions(entries) -> list:
    """The inclusion entries among `entries`, parsed, in document order (D-21).

    An inclusion is a parameter entry carrying a well-formed `extension`. Every status
    is returned — a superseded inclusion is still an inclusion, only no longer in force
    — so a caller that wants the ones in force filters on `.settled`. An `extension` on
    a non-parameter, or a malformed one, is not an inclusion and is absent here; lint
    names it.
    """
    out = []
    for e in entries:
        if "extension" not in e.raw or e.kind != INCLUSION_KIND:
            continue
        ext = e.raw["extension"]
        if extension_defects(ext):
            continue
        out.append(Inclusion(str(e.id), e.status, ext["id"].lower(), ext["slug"], ext["generation"]))
    return out


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def parse_lexicon(root: Path | None = None):
    root = Path.cwd() if root is None else Path(root)
    entries, malformed = [], []
    for f in sorted(glob.glob(str(root / "lexicon" / "*.md"))):
        raw = _read(Path(f))
        m = FM.match(raw)
        if not m:
            malformed.append(Path(f)); continue
        try:
            fm = yaml.safe_load(m.group(1)) or {}
        except yaml.YAMLError:
            malformed.append(Path(f)); continue
        if not isinstance(fm, dict):
            malformed.append(Path(f)); continue
        body = m.group(2).strip()
        title = next((l[2:].strip() for l in body.splitlines() if l.startswith("# ")), "")
        entries.append(Entry(
            fm.get("handle"), fm.get("id"), fm.get("kind"), fm.get("status"),
            fm.get("enforcement"), fm.get("predicate"), fm.get("observation"),
            fm.get("relates") or [], fm.get("rationale"),
            body, Path(f), title, dict(fm), fm.get("approver"), fm.get("origin")))
    return entries, malformed


def _iter_yaml_blocks(text: str, sections: set):
    in_fence = False; lang = ""; heading = None; buf = []
    for line in text.splitlines():
        if not in_fence:
            h = _HEADING.match(line)
            if h:
                heading = h.group(2).strip(); continue
            fe = _FENCE.match(line)
            if fe:
                in_fence = True; lang = fe.group(1); buf = []
            continue
        if line.strip() == "```":
            in_fence = False
            if lang == "yaml" and heading in sections:
                yield heading, "\n".join(buf)
            buf = []; continue
        buf.append(line)


def parse_working(root: Path | None = None):
    root = Path.cwd() if root is None else Path(root)
    path = root / "working.md"
    decisions = []
    if not path.exists():
        return decisions
    text = _read(path)
    sections = {"Open", "Conditional", "Rejected"}
    for section, block in _iter_yaml_blocks(text, sections):
        loaded = yaml.safe_load(block)
        if loaded is None:
            continue
        if not isinstance(loaded, list):
            raise ValueError(f"working.md §{section}: expected a yaml sequence")
        for item in loaded:
            if not isinstance(item, dict):
                raise ValueError(f"working.md §{section}: entry is not a mapping: {item!r}")
            decisions.append(Decision(item, section, path))
    for i, d in enumerate(decisions):
        d.index = i
    return decisions


def _main(argv):
    root = Path(argv[0]).resolve() if argv else Path.cwd()
    entries, malformed = parse_lexicon(root)
    for e in entries:
        print(f"  {str(e.id):<6} {str(e.kind):<14} {e.status:<12} {e.title}")
    print(f"{len(entries)} lexicon entries, {len(malformed)} malformed")
    decisions = parse_working(root)
    for d in decisions:
        print(f"  {d.display_id:<6} {d.section:<12} {d.get('status')}")
    print(f"{len(decisions)} working decisions")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
