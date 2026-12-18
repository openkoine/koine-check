"""koine_lint — schema- and graph-driven lint for the lexicon and the working surface.

Hard fails (exit non-zero):
  repo
    · determinacy    every text file git carries — tracked plus untracked-not-ignored,
                     binaries excluded by attribute: decodes as utf-8, carries no utf-8
                     BOM, no CRLF pair, no bare CR. koine_normalize corrects; this reports.
  lexicon
    · key-set        every authored front-matter key is in the schema; required
                     present; enforcement iff rule
    · predicate      required of an empirical and of a conditional entry; admitted beside
                     those only on an entry that has left force, which keeps the one it
                     carried (R-3, R-12); observation iff settled empirical
    · kind/address   kind matches the address initial
    · filename       <address>-<slug>.md (R-19)
    · enums          status / kind / enforcement in their schema sets
    · relates        each edge is {to, as}; as in edge_as; to resolves
    · island         every entry is touched by at least one edge, in or out (R-9, R-24)
    · reciprocity    supersedes a->b requires superseded-by b->a (R-3)
    · supersession   an entry carrying a superseded-by edge is superseded, and a superseded
                     entry carries exactly one (R-3)
    · force          no entry in force (settled or conditional) carries a peer or
                     derives-from edge to an entry that has left force (R-9)
    · uniqueness     id and handle unique
    · inclusion      extension only on a parameter; it is {id: uuid, slug: kebab,
                     generation: int >= 0}; one settled inclusion per extension id;
                     a settled inclusion derives-from the schema's inclusion_relation
                     (D-21, R-24)
  manifest
    · identity       one koine.yaml at the root; format_version, uuid id, kebab slug
    · key-set        every authored manifest key is one the loader reads
    · pin            base_schema equals schema.yaml's version
    · determinacy    line_endings in {unix, windows}, agreeing with what is enforced;
                     encoding utf-8
    · extensions     each item is {id: uuid, slug: kebab, version: the pinned generation
                     as a string}; the (id, slug, version) triples equal the settled inclusion
                     entries', both ways; base_schema is not among them (D-21, R-19)
    · roots         non-empty; every handle resolves to a lexicon entry
    · reachability   every entry traces to a declared root over the undirected
                     relates graph (generalizes the old connectivity check, R-9)
  working
    · key-set        keys known; required present; predicate required of a conditional
                     record (R-12) and of a record under Rejected (D-15)
    · enums          status in decision_status; locus in locus
    · section        a record's status is its section's: Open, Conditional, Rejected
    · relates        same shape as the lexicon
    · owner          open/conditional decisions name an owner of record (R-4)
    · labels         a seat/owner label is <= label_max_words

Soft warnings (exit zero): the seal manifest absent or unreadable, which skips the
provenance check (R-17).

Also defined here, detected but not linted: normalization_defects (missing final
newline). koine_normalize reports and corrects it. It is not a hard fail — it is a
declared repo convention, not a claim the blob-SHA measurement rests on.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import yaml
import sys
from dataclasses import dataclass
from pathlib import Path

from . import _cli
from . import manifest as koine_manifest
from . import parse as koine_parse
from .schema import Schema, SchemaError

MID = "\u00b7"

BOM = b"\xef\xbb\xbf"                               # utf-8 BOM; a blob-SHA change nothing else sees

_UUID = koine_parse.UUID                            # one definition, shared with the inclusion parser
_KEBAB = koine_parse.KEBAB
_GENERATION = re.compile(r"^(0|[1-9][0-9]*)$")      # str(int): a pinned generation as the manifest spells it
MANIFEST_EXTENSION_KEYS = ("id", "slug", "version")
LINE_ENDINGS = {"unix", "windows"}
ENFORCED_LINE_ENDINGS = "unix"                      # what lint_determinacy actually enforces
ENFORCED_ENCODING = "utf-8"                         # ditto, for koine.yaml's determinacy.encoding
IN_FORCE = ("settled", "conditional")               # the statuses of an entry in force
LEFT_FORCE = ("superseded", "cancelled")            # R-3: the two ways an entry leaves force
DEPENDENCY_EDGES = ("peer", "derives-from")         # the edges R-9 keeps current; the supersession pair is the record
WORKING_SECTIONS = {"Open": "open", "Conditional": "conditional", "Rejected": "rejected"}   # section -> its records' status


@dataclass
class Finding:
    where: str
    field: str
    rule: str
    hard: bool = True

    def line(self):
        return f"{self.where} {MID} {self.field} {MID} {self.rule}"


def _edge_ok(edge, schema, ids, root, out, where):
    if not isinstance(edge, dict):
        out.append(Finding(where, "relates", f"edge not a mapping: {edge!r}")); return
    if set(edge) != {"to", "as"}:
        out.append(Finding(where, "relates", f"edge keys {sorted(edge)} != {{to, as}}"))
    as_v = edge.get("as")
    if as_v is not None and as_v not in schema.edge_as:
        out.append(Finding(where, "relates", f"unknown edge type {as_v!r}"))
    to_v = edge.get("to")
    if to_v is not None and not (str(to_v) in ids or (root / str(to_v)).exists()):
        out.append(Finding(where, "relates", f"dangling edge target {to_v!r}"))


def _label_ok(value, cap, where, field, out):
    if value is None:
        return
    if len(str(value).split()) > cap:
        out.append(Finding(where, field, f"label > {cap} words"))


def _git(root: Path, args, stdin: bytes = None):
    """git's stdout as bytes, or None if git cannot answer (absent, or not a work tree)."""
    try:
        r = subprocess.run(["git", "-C", str(root)] + args, input=stdin,
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        return None
    return r.stdout if r.returncode == 0 else None


def _binary_paths(root: Path, rel) -> set:
    """The subset of `rel` whose text attribute resolves `unset` — git's word for binary.

    Asked in one batch over --stdin rather than once per path: the answer is
    .gitattributes' to give, and extension sniffing is exactly the guess this defers.
    """
    if not rel:
        return set()
    stdin = b"\0".join(os.fsencode(p) for p in rel) + b"\0"
    out = _git(root, ["check-attr", "-z", "--stdin", "text"], stdin=stdin)
    if out is None:
        return set()
    f = out.split(b"\0")                             # flat path, attr, value triples
    return {os.fsdecode(f[i]) for i in range(0, len(f) - 2, 3) if f[i + 2] == b"unset"}


def _covered_files(root: Path):
    """Every text file the repo carries, in stable order — one scope, both checks.

    Enumeration is git's, not a glob's. A glob needs a directory or suffix allowlist to
    know where to look, and every allowlist has a blind spot. The previous one could not
    see .gitattributes, .editorconfig or .gitignore, because dotfiles have no suffix —
    so the three files that declare the determinacy rules were the three files exempt
    from them, and an edit to .gitattributes passed unnoticed.

    Scope is tracked plus untracked-not-ignored. Commit state does not change whether a
    file is this repo's content, and catching a defect before it is committed is the
    point. .gitignore is honoured because it is the repo's own declaration of what is
    not its content — one declared boundary replacing the hardcoded .git, __pycache__
    and *.pyc carve-outs this supersedes.

    Outside a work tree nothing is covered, and the caller sees an empty scope rather
    than a partial one: a half-answer here would report a clean tree that was never read.
    """
    rel, seen = [], set()
    for args in (["ls-files", "-z"],
                 ["ls-files", "-z", "--others", "--exclude-standard"]):
        out = _git(root, args)
        if out is None:
            return []
        for name in out.split(b"\0"):
            if name and name not in seen:
                seen.add(name)
                rel.append(os.fsdecode(name))
    binary = _binary_paths(root, rel)
    return [root / p for p in sorted(rel)
            if p not in binary and (root / p).is_file()]


def determinacy_defects(data: bytes) -> list:
    """The determinacy defects in one file's bytes, named.

    The single definition of what determinate bytes are. koine_lint reports what this
    returns; koine_normalize corrects exactly what this returns and nothing else. A
    defect named here but not corrected there — or corrected there but not named
    here — is the detector/corrector drift the pair exists to prevent, and
    tests/test_determinacy.py asserts the two stay bound.

    Bytes, not decoded text: a decoded read normalizes away the thing being checked.
    """
    try:
        data.decode(ENFORCED_ENCODING)
    except UnicodeDecodeError:
        # nothing further is meaningful, and nothing here is correctable: a tool that
        # cannot know the encoding cannot rewrite the file without destroying content
        return [f"does not decode as {ENFORCED_ENCODING}"]
    defects = []
    if data.startswith(BOM):
        defects.append("utf-8 BOM")
    if b"\r\n" in data:
        defects.append("CRLF")
    if b"\r" in data.replace(b"\r\n", b""):
        defects.append("bare CR")
    return defects


def normalization_defects(data: bytes) -> list:
    """The normalization defects in one file's bytes, named.

    Deliberately not folded into determinacy_defects. Determinacy is the claim that the
    same content has exactly one byte representation — CRLF/LF and the BOM are two
    encodings of identical content, and that equivalence is what makes a blob SHA a
    measurement of anything. A missing final newline is different content, not a second
    encoding of the same content; folding it in would dilute the one concept the
    headline measure rests on.

    Same shape as determinacy_defects, so the two consume identically. An empty file is
    exempt: it has no final byte to be wrong about. .editorconfig declares
    insert_final_newline for this repo and nothing enforced it, which is why the
    violation count grew from 10 to 14 unobserved.
    """
    return ["missing final newline"] if data and not data.endswith(b"\n") else []


def lint_determinacy(root, out):
    for p in _covered_files(root):
        rel = p.relative_to(root).as_posix()
        for d in determinacy_defects(p.read_bytes()):
            out.append(Finding("repo", "determinacy", f"{d} in {rel}"))


def lint_lexicon(entries, schema, root, out):
    allowed = schema.entry_allowed()
    ids = {str(e.id) for e in entries if e.id is not None}

    # uniqueness
    seen_id, seen_h = {}, {}
    for e in entries:
        seen_id[str(e.id)] = seen_id.get(str(e.id), 0) + 1
        if e.handle is not None:
            seen_h[str(e.handle)] = seen_h.get(str(e.handle), 0) + 1
    inbound = {}
    for e in entries:
        for edge in e.relates:
            if isinstance(edge, dict):
                inbound[str(edge.get("to"))] = inbound.get(str(edge.get("to")), 0) + 1
    for e in entries:
        where = str(e.id)
        # authored keys, not the parser's field set — a key the schema does not
        # admit is rejected here rather than dropped at parse
        for k in e.raw:
            if k not in allowed:
                out.append(Finding(where, str(k), "key not in entry schema"))
        for k in schema.entry_required:
            if getattr(e, k, None) in (None, ""):
                out.append(Finding(where, k, "required key absent"))
        # enforcement iff rule
        is_rule = e.kind == "rule"
        if is_rule and e.enforcement is None:
            out.append(Finding(where, "enforcement", "rule requires enforcement"))
        if not is_rule and e.enforcement is not None:
            out.append(Finding(where, "enforcement", "enforcement present on a non-rule"))
        # predicate required of an empirical and of a conditional entry, and admitted beside
        # those only on an entry that has left force: superseding or cancelling an entry changes
        # its status and nothing else it carried (R-3, R-12); observation iff settled empirical
        is_empirical = e.kind == "empirical"
        is_conditional = e.status == "conditional"
        has_left_force = e.status in LEFT_FORCE
        if is_empirical and e.predicate is None:
            out.append(Finding(where, "predicate", "empirical requires predicate"))
        if is_conditional and e.predicate is None:
            out.append(Finding(where, "predicate", "conditional entry requires predicate (R-12)"))
        if not (is_empirical or is_conditional or has_left_force) and e.predicate is not None:
            out.append(Finding(where, "predicate", "predicate present on a non-empirical, non-conditional entry that has not left force"))
        if is_empirical and e.status == "settled" and e.observation is None:
            out.append(Finding(where, "observation", "settled empirical requires observation"))
        if not is_empirical and e.observation is not None:
            out.append(Finding(where, "observation", "observation present on a non-empirical"))
        # enums
        if e.status not in schema.status:
            out.append(Finding(where, "status", f"status {e.status!r} not in schema"))
        if e.kind not in schema.kinds.values():
            out.append(Finding(where, "kind", f"kind {e.kind!r} not in schema"))
        if e.enforcement is not None and e.enforcement not in schema.enforcement:
            out.append(Finding(where, "enforcement", f"enforcement {e.enforcement!r} not in schema"))
        # kind matches address initial
        initial = str(e.id).split("-")[0]
        if schema.kinds.get(initial) != e.kind:
            out.append(Finding(where, "kind", f"kind {e.kind!r} != address initial {initial!r}"))
        # filename == <id>-<slug>.md
        if not e.path.stem.startswith(str(e.id) + "-"):
            out.append(Finding(where, "filename", f"{e.path.name} does not start with {e.id}-"))
        # island: no edge touches the entry, inbound or outbound (R-9; inbound
        # counts because R-24 leaves an invariant with no outbound edges by design)
        if not e.relates and not inbound.get(str(e.id)):
            out.append(Finding(where, "relates", "island — no edge touches this entry"))
        for edge in e.relates:
            _edge_ok(edge, schema, ids, root, out, where)
        # uniqueness reports
        if seen_id[str(e.id)] > 1:
            out.append(Finding(where, "id", "duplicate id"))
        if e.handle is not None and seen_h[str(e.handle)] > 1:
            out.append(Finding(where, "handle", "duplicate handle"))

    # R-24 — no forward references: an edge lives on the entry that depends.
    # Layer rank from schema.rank, highest first; peer within a layer only;
    # derives-from upward or within a layer, never down, never in a cycle; supersession pair
    # exempt (a dated act, not a dependency).
    rank = {k: -depth for depth, kinds in enumerate(schema.rank) for k in kinds}
    if rank:
        for e in entries:
            for edge in e.relates:
                if not isinstance(edge, dict):
                    continue
                to, as_ = str(edge.get("to")), edge.get("as")
                if as_ in ("supersedes", "superseded-by") or to[:1] not in rank or str(e.id)[:1] not in rank:
                    continue
                rs, rt = rank[str(e.id)[:1]], rank[to[:1]]
                if rs > rt:
                    out.append(Finding(str(e.id), "relates", f"forward reference to {to}: an edge lives on the entry that depends (R-24)"))
                elif as_ == "peer" and rs != rt:
                    out.append(Finding(str(e.id), "relates", f"peer edge to {to} crosses layers; use derives-from (R-24)"))

    # R-24 — derives-from is acyclic. Within a layer it may run sideways, so direction alone
    # no longer guarantees termination; walk the derives-from graph and report each cycle once.
    dgraph = {}
    for e in entries:
        for edge in e.relates:
            if isinstance(edge, dict) and edge.get("as") == "derives-from":
                dgraph.setdefault(str(e.id), []).append(str(edge.get("to")))
    state, reported = {}, set()
    def _visit(n, path):
        state[n] = 1; path.append(n)
        for m in dgraph.get(n, []):
            if state.get(m) == 1:
                cyc = tuple(path[path.index(m):])
                key = frozenset(cyc)
                if key not in reported:
                    reported.add(key)
                    out.append(Finding(cyc[0], "relates", "derives-from cycle: " + " -> ".join(cyc + (m,)) + " (R-24)"))
            elif state.get(m) is None:
                _visit(m, path)
        path.pop(); state[n] = 2
    for n in list(dgraph):
        if state.get(n) is None:
            _visit(n, [])

    # supersede reciprocity
    edgeset = {(str(e.id), edge.get("to"), edge.get("as")) for e in entries for edge in e.relates if isinstance(edge, dict)}
    for a, b, kind in edgeset:
        if kind == "supersedes" and (str(b), a, "superseded-by") not in edgeset:
            out.append(Finding(a, "relates", f"supersedes {b} without reciprocal superseded-by"))
        if kind == "superseded-by" and (str(b), a, "supersedes") not in edgeset:
            out.append(Finding(a, "relates", f"superseded-by {b} without reciprocal supersedes"))

    lint_force(entries, out)
    lint_inclusions(entries, schema, out)

    # reachability from the manifest's declared roots lives in lint_manifest — it
    # generalizes the old one-connected-component check and replaces it


def lint_force(entries, out):
    """R-3, R-9 — what leaving force looks like on the page, and that nothing in force still
    leans on what has left.

    An entry that names its successor is marked superseded, and a superseded entry names
    exactly one. An entry in force carries no peer or derives-from edge to an entry that has
    left force: the edge follows to the successor or is removed. The supersession pair is not
    looked at here. A successor in force points at the entry it replaced, and that is the record.
    """
    status = {str(e.id): e.status for e in entries}
    for e in entries:
        where = str(e.id)
        edges = [edge for edge in e.relates if isinstance(edge, dict)]
        successors = [str(edge.get("to")) for edge in edges if edge.get("as") == "superseded-by"]
        if successors and e.status != "superseded":
            out.append(Finding(where, "status", f"{where} carries a superseded-by edge to {', '.join(successors)} and its status is "
                                                f"{e.status!r}. An entry that names its successor is marked superseded (R-3)."))
        if e.status == "superseded" and len(successors) != 1:
            carried = f"{len(successors)}, to {', '.join(successors)}" if successors else "none"
            out.append(Finding(where, "relates", f"{where} is superseded and carries {carried}, where it must carry exactly one "
                                                 f"superseded-by edge. A superseded entry names the one entry that replaced it (R-3)."))
        if e.status in IN_FORCE:
            for edge in edges:
                to, as_ = str(edge.get("to")), edge.get("as")
                if as_ in DEPENDENCY_EDGES and status.get(to) in LEFT_FORCE:
                    out.append(Finding(where, "relates", f"{where} is in force and carries a {as_} edge to {to}, which is {status[to]}. "
                                                         f"Move the edge to the entry in force that {where} depends on now, or remove it (R-9)."))


def lint_inclusions(entries, schema, out):
    """D-21 — the inclusion entries: which kind may carry `extension`, its shape, one
    settled inclusion per extension, and the edge to the relation that defines it.

    Which entry that relation is, the schema says (inclusion_relation). A schema that
    declares none is clean only while no inclusion entry exists: the dependency is a
    property of D-21, not of the key, so an inclusion under such a schema is hard.
    """
    relation = schema.inclusion_relation
    for e in entries:
        if "extension" not in e.raw:
            continue
        where = str(e.id)
        is_parameter = e.kind == koine_parse.INCLUSION_KIND
        if not is_parameter:
            out.append(Finding(where, "extension", f"extension present on a {e.kind}; an inclusion is a parameter entry (D-21)"))
        for d in koine_parse.extension_defects(e.raw["extension"]):
            out.append(Finding(where, "extension", d))
        # the entry depends on the relation that defines it, so the edge lives here (R-24)
        if relation is None:
            if is_parameter:
                out.append(Finding(where, "relates", "schema declares no inclusion_relation; every inclusion P must derive from one (D-21, R-24)"))
        elif is_parameter and e.status == "settled" and not any(
                isinstance(edge, dict) and str(edge.get("to")) == relation
                and edge.get("as") == "derives-from" for edge in e.relates):
            out.append(Finding(where, "relates", f"settled inclusion carries no derives-from edge to {relation} (D-21, R-24)"))

    # one inclusion per extension: revising the pin is supersession (R-3), which leaves
    # the superseded entry no longer settled, so two settled ones are a contradiction
    by_ext = {}
    for i in koine_parse.inclusions(entries):
        if i.settled:
            by_ext.setdefault(i.id, []).append(i.entry)
    for ext_id, holders in by_ext.items():
        for entry in holders:
            if len(holders) > 1:
                others = ", ".join(h for h in holders if h != entry) or entry
                out.append(Finding(entry, "extension", f"extension {ext_id} is also included by settled {others}; one inclusion per extension — revise the pin by supersession (D-21, R-3)"))


def _adjacency(entries):
    """Undirected lexicon-internal relates graph (I-2: relatedness reads both ways).

    Undirected is what lets an extension's entries be reached at all: an inclusion entry
    carries an edge to the schema's inclusion_relation and is reached from the root through it. If this walk ever
    becomes directed, inclusion entries are the designated bridge to an extension's
    entries (D-21) and the walk must cross them deliberately; nothing here does so today.
    """
    nodes = {str(e.id) for e in entries}
    adj = {n: set() for n in nodes}
    for e in entries:
        for edge in e.relates:
            if not isinstance(edge, dict):
                continue
            to = str(edge.get("to"))
            if to in nodes:
                adj[str(e.id)].add(to); adj[to].add(str(e.id))
    return nodes, adj


SEAL_REL = "generations/gen-0.md"


def sealed_handles(root):
    """Handles admitted ex nihilo at the Generation 0 seal (D-18), read from the
    seal manifest's yaml block. Returns None when no manifest exists."""
    path = Path(root) / SEAL_REL
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8")
    m = re.search(r"```yaml\n(.*?)```", text, re.S)
    if not m:
        return None
    try:
        data = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        return None
    return {str(e.get("handle")) for e in data.get("entries", []) if isinstance(e, dict)}


def lint_provenance(entries, schema, root, out):
    """R-17 — from the seal, every settled entry not in the seal manifest carries
    an approver of record. Sealed entries carry theirs by the manifest."""
    sealed = sealed_handles(root)
    if sealed is None:
        out.append(Finding("generations", "seal", f"{SEAL_REL} absent or unreadable; provenance check skipped (R-17)", hard=False))
        return
    for e in entries:
        if e.status == "settled" and str(e.handle) not in sealed and not e.approver:
            out.append(Finding(str(e.id), "approver", "settled entry after the seal requires an approver of record (R-17)"))


def _manifest_extension_defects(ext) -> list:
    """The shape defects in one manifest `extensions` item, named; empty when well-formed."""
    if not isinstance(ext, dict):
        return [f"extensions item is not a mapping: {ext!r}"]
    defects = []
    if set(ext) != set(MANIFEST_EXTENSION_KEYS):
        defects.append(f"extensions item keys {sorted(str(k) for k in ext)} != {{{', '.join(MANIFEST_EXTENSION_KEYS)}}}")
    if "id" in ext and not (isinstance(ext["id"], str) and _UUID.match(ext["id"])):
        defects.append(f"extensions item id {ext['id']!r} is not a valid uuid")
    if "slug" in ext and not (isinstance(ext["slug"], str) and _KEBAB.match(ext["slug"])):
        defects.append(f"extensions item slug {ext['slug']!r} is not kebab-case")
    if "version" in ext and not (isinstance(ext["version"], str) and _GENERATION.match(ext["version"])):
        defects.append(f"extensions item version {ext['version']!r} is not a pinned generation as a string, e.g. \"3\"")
    return defects


def _lint_extensions(m, entries, where, out):
    """D-21, R-19 — the manifest's extensions list is derived from the settled inclusion
    entries and agrees with them both ways.

    The lexicon is the authority; the list is the checked derivation koine_build writes.
    base_schema is deliberately outside this comparison: it is the one inclusion that is
    not an entry (D-21), pinned against schema.yaml by lint_manifest and never modelled
    as an inclusion.
    """
    listed, id_count = set(), {}                     # (id, slug, version)
    for ext in m.extensions:
        defects = _manifest_extension_defects(ext)
        for d in defects:
            out.append(Finding(where, "manifest", d))
        if not defects:
            ext_id = ext["id"].lower()
            listed.add((ext_id, ext["slug"], ext["version"]))
            id_count[ext_id] = id_count.get(ext_id, 0) + 1
    for ext_id, n in sorted(id_count.items()):
        if n > 1:
            out.append(Finding(where, "manifest", f"extension {ext_id} is listed {n} times; one inclusion per extension (D-21)"))

    # compared on (id, slug, version): each side is named for what the other lacks
    backed = {(i.id, i.slug, i.version): i for i in koine_parse.inclusions(entries) if i.settled}
    for ext_id, slug, version in sorted(listed - set(backed)):
        out.append(Finding(where, "manifest", f"extension {slug} ({ext_id} @ {version}) is backed by no settled inclusion entry "
                                              "with that id, slug and generation (D-21)"))
    for key in sorted(set(backed) - listed):
        i = backed[key]
        out.append(Finding(where, "manifest", f"settled inclusion {i.entry} has no extensions item; the block must carry "
                                              f"{{id: {i.id}, slug: {i.slug}, version: \"{i.version}\"}} — run koine_build (D-21, R-19)"))


def lint_manifest(entries, schema, root, out):
    where = koine_manifest.MANIFEST_REL
    # exactly one manifest, at the well-known root path
    strays = [p for p in root.rglob(koine_manifest.MANIFEST_REL)
              if p != root / koine_manifest.MANIFEST_REL and ".git" not in p.parts]
    for p in strays:
        out.append(Finding(where, "manifest", f"stray manifest at {p.relative_to(root).as_posix()} — the only one is {koine_manifest.MANIFEST_REL}"))
    try:
        m = koine_manifest.Manifest.load(root)
    except koine_manifest.ManifestError as exc:
        out.append(Finding(where, "manifest", str(exc))); return

    for k in m.unknown_keys:
        out.append(Finding(where, "manifest", f"key {k!r} is not read by the loader"))
    if not _UUID.match(m.id):
        out.append(Finding(where, "manifest", f"id {m.id!r} is not a valid uuid"))
    if not _KEBAB.match(m.slug):
        out.append(Finding(where, "manifest", f"slug {m.slug!r} is not kebab-case"))
    if m.base_schema != schema.version:
        out.append(Finding(where, "manifest", f"base_schema {m.base_schema!r} != schema.yaml version {schema.version!r}"))
    if m.line_endings not in LINE_ENDINGS:
        out.append(Finding(where, "manifest", f"determinacy.line_endings {m.line_endings!r} not in {sorted(LINE_ENDINGS)}"))
    elif m.line_endings != ENFORCED_LINE_ENDINGS:
        out.append(Finding(where, "manifest", f"determinacy.line_endings {m.line_endings!r} disagrees with the enforced ending {ENFORCED_LINE_ENDINGS!r}"))
    if m.encoding != "utf-8":
        out.append(Finding(where, "manifest", f"determinacy.encoding {m.encoding!r} is not utf-8"))
    _lint_extensions(m, entries, where, out)

    # roots resolve, by bare handle
    if not m.roots:
        out.append(Finding(where, "manifest", "roots is empty"))
    handles = {str(e.handle): str(e.id) for e in entries if e.handle is not None}
    seeds = set()
    for h in m.roots:
        if h in handles:
            seeds.add(handles[h])
        else:
            out.append(Finding(where, "manifest", f"root handle {h} resolves to no lexicon entry"))

    # reachability — every entry traces to a declared root (replaces connectivity)
    nodes, adj = _adjacency(entries)
    if nodes and seeds:
        seen = set(seeds); stack = list(seeds)
        while stack:
            n = stack.pop()
            for nb in adj[n]:
                if nb not in seen:
                    seen.add(nb); stack.append(nb)
        missing = nodes - seen
        if missing:
            out.append(Finding("graph", "manifest", f"{len(missing)} node(s) unreachable from roots {sorted(seeds)}: {sorted(missing)}"))


def lint_working(decisions, schema, entries, root, out):
    allowed = schema.decision_allowed() | {"handle", "id", "statement", "status"}
    lex_ids = {str(e.id) for e in entries if e.id is not None}
    dec_ids = {str(d.id) for d in decisions if d.id is not None}
    ids = lex_ids | dec_ids
    prefix = f"{schema.matter_prefix}-"
    # matter-id uniqueness among decisions — closes the parallel-session collision the
    # reserved namespace exists to prevent (mirrors the lexicon seen_id pattern)
    seen_id = {}
    for d in decisions:
        if d.id is not None:
            seen_id[str(d.id)] = seen_id.get(str(d.id), 0) + 1
    for d in decisions:
        where = d.display_id
        # matter addressing: id in the reserved M- namespace, unique among decisions
        if d.id is not None:
            if not str(d.id).startswith(prefix):
                out.append(Finding(where, "id", f"matter id must begin with {prefix}"))
            if seen_id[str(d.id)] > 1:
                out.append(Finding(where, "id", "duplicate id"))
        for k in d.data:
            if k not in allowed:
                out.append(Finding(where, k, "key not in decision schema"))
        for k in schema.decision_required:
            if d.get(k) in (None, ""):
                out.append(Finding(where, k, "required key absent"))
        status = d.get("status")
        if status is not None and status not in schema.decision_status:
            out.append(Finding(where, "status", f"status {status!r} not in decision_status"))
        if status == "conditional":
            for k in schema.decision_conditional_requires:
                if d.get(k) in (None, ""):
                    out.append(Finding(where, k, "conditional decision requires predicate (R-12)"))
        # a rejected decision stays visible with the predicate that would reopen it (D-15)
        if d.section == "Rejected" and d.get("predicate") in (None, ""):
            out.append(Finding(where, "predicate", f"{where} stands under Rejected and carries no predicate. A rejected decision stays "
                                                   f"with the predicate that would reopen it (D-15)."))
        # a record's status is the section it stands under: the working surface's own form
        if status is not None and d.section in WORKING_SECTIONS and status != WORKING_SECTIONS[d.section]:
            out.append(Finding(where, "status", f"{where} stands under {d.section} and its status is {status!r}. A record under "
                                                f"{d.section} has status {WORKING_SECTIONS[d.section]!r}: move the record, or correct its status."))
        locus = d.get("locus")
        if locus is not None and locus not in schema.locus:
            out.append(Finding(where, "locus", f"locus {locus!r} not in schema"))
        # owner of record on live matter (R-4)
        if status in ("open", "conditional") and not d.get("owner"):
            out.append(Finding(where, "owner", "open/conditional matter needs an owner of record (R-4)"))
        # labels
        for f in ("proposer", "reviewer", "approver", "owner"):
            _label_ok(d.get(f), schema.label_max_words, where, f, out)
        # relates
        for edge in d.get("relates") or []:
            _edge_ok(edge, schema, ids, root, out, where)


def run(root: Path):
    schema = Schema.load(root)
    entries, malformed = koine_parse.parse_lexicon(root)
    out = []
    lint_determinacy(root, out)
    for m in malformed:
        out.append(Finding(m.name, "front-matter", "no parseable front-matter"))
    lint_lexicon(entries, schema, root, out)
    lint_provenance(entries, schema, root, out)
    lint_manifest(entries, schema, root, out)
    try:
        decisions = koine_parse.parse_working(root)
    except ValueError as exc:
        out.append(Finding("working.md", "parse", str(exc))); decisions = []
    lint_working(decisions, schema, entries, root, out)
    return entries, decisions, out


def _main(argv):
    for st in (sys.stdout, sys.stderr):
        rc = getattr(st, "reconfigure", None)
        if rc: rc(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="koine-lint", description="Lint a koine: its lexicon, manifest and working surface.")
    _cli.add_root(ap, positional=True)
    root = _cli.root_of(ap.parse_args(argv))
    if _cli.refused("koine-lint", root):
        return _cli.REFUSED
    try:
        entries, decisions, findings = run(root)
    except SchemaError as exc:
        sys.stderr.write(f"koine-lint: schema failure — {exc}\n"); return 1
    hard = [f for f in findings if f.hard]
    soft = [f for f in findings if not f.hard]
    print(f"koine-lint {MID} {len(entries)} entries {MID} {len(decisions)} decisions {MID} {len(hard)} hard {MID} {len(soft)} soft\n")
    print("HARD FAILS:")
    print("\n".join(f"  {f.line()}" for f in hard) if hard else "  none")
    print("\nSOFT WARNINGS:")
    print("\n".join(f"  {f.line()}" for f in soft) if soft else "  none")
    return 1 if hard else 0


main = _cli.entry(_main)

if __name__ == "__main__":
    main()
