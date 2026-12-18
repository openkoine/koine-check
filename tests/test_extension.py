"""Extension (D-21) — the inclusion entry, and the manifest derived from it.

An inclusion is a parameter entry carrying `extension`. The lexicon is the authority
and koine.yaml's `extensions` list is the checked derivation (R-19): lint holds the two
to agreement both ways, and koine_build writes the block. base_schema is the one
inclusion that is not an entry and stays outside all of it.

Each case builds a temp repo — lexicon files plus koine.yaml — and parses it, so the
front-matter travels the same path an authored entry does.
"""
import sys
import tempfile
import unittest
from pathlib import Path

from _koine import ROOT  # noqa: E402

from koine_check import build as koine_build  # noqa: E402
from koine_check import lint as koine_lint  # noqa: E402
from koine_check import parse as koine_parse  # noqa: E402
from koine_check.schema import Schema  # noqa: E402

ROOT_HANDLE = "00000000-0000-4000-8000-000000000001"
EXT_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
EXT_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"

MANIFEST = """\
# koine.yaml — fixture manifest.
# This header is authored and must survive a build.

format_version: 1
id: becbb637-2b4e-44e8-aa7c-d2fe72591795
slug: fixture
description: >
  A folded description, to be kept verbatim.
base_schema: "{base_schema}"
determinacy:
  line_endings: unix
  encoding: utf-8
roots:
  - 00000000-0000-4000-8000-000000000001   # I-90 — the root
{extensions}"""

ENTRY = """\
---
handle: {handle}
id: {id}
kind: {kind}
status: {status}
{extra}relates:
{relates}
---

# {id} — Fixture
"""

_KINDS = {"I": "invariant", "D": "distinction", "P": "parameter"}


def _ext(id=EXT_A, slug="alpha", generation=1):
    return f"extension:\n  id: {id}\n  slug: {slug}\n  generation: {generation}\n"


def _item(id=EXT_A, slug="alpha", version="1"):
    return f"  - id: {id}\n    slug: {slug}\n    version: \"{version}\"\n"


class Repo:
    """A temp repo: an invariant root, D-21, and whatever inclusions a case adds."""

    def __init__(self, tmp, extensions="extensions: []\n", base_schema=None, schema_edit=None):
        self.root = Path(tmp)
        # the repo's own schema.yaml, optionally edited — build and lint read what
        # they hardcode nowhere (inclusion_relation, derived_blocks) from this file
        text = (ROOT / "schema.yaml").read_text(encoding="utf-8")
        edited = schema_edit(text) if schema_edit else text
        assert schema_edit is None or edited != text, "schema_edit changed nothing"
        (self.root / "schema.yaml").write_text(edited, encoding="utf-8", newline="\n")
        self.schema = Schema.load(self.root)
        self._n = 1
        (self.root / "lexicon").mkdir()
        self.manifest(extensions, base_schema)
        self.entry("I-90", [("D-21", "peer")], handle=ROOT_HANDLE, relates_raw="  []")
        self.entry("D-21", [("I-90", "derives-from")])

    def manifest(self, extensions, base_schema=None):
        (self.root / "koine.yaml").write_text(
            MANIFEST.format(base_schema=base_schema or self.schema.version, extensions=extensions),
            encoding="utf-8", newline="\n")

    def entry(self, id, relates, status="settled", extra="", handle=None, relates_raw=None):
        self._n += 1
        text = ENTRY.format(
            handle=handle or f"00000000-0000-4000-8000-{self._n:012d}", id=id,
            kind=_KINDS[id[0]], status=status, extra=extra,
            relates=relates_raw or "\n".join(f"  - {{to: {to}, as: {as_}}}" for to, as_ in relates))
        (self.root / "lexicon" / f"{id}-fixture.md").write_text(text, encoding="utf-8", newline="\n")

    def inclusion(self, addr="P-90", status="settled", relates=(("D-21", "derives-from"),), **ext):
        """An inclusion entry at `addr`; `ext` overrides the extension's id, slug, generation."""
        self.entry(addr, list(relates), status=status, extra=_ext(**ext))

    def entries(self):
        entries, malformed = koine_parse.parse_lexicon(self.root)
        assert not malformed, malformed
        return entries

    def hard(self):
        entries, out = self.entries(), []
        koine_lint.lint_lexicon(entries, self.schema, self.root, out)
        koine_lint.lint_manifest(entries, self.schema, self.root, out)
        # these two checks make no soft finding; one appearing is a failure, so a
        # caller asserting on the hard list is asserting on the full list
        assert all(f.hard for f in out), [f.line() for f in out if not f.hard]
        return [f for f in out if f.hard]

    def text(self):
        return (self.root / "koine.yaml").read_bytes().decode("utf-8")


class _Case(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)

    def repo(self, **kw):
        return Repo(self._td.name, **kw)

    def assertHard(self, repo, needle, where=None):
        finds = repo.hard()
        self.assertTrue(
            any(needle in f.rule and (where is None or f.where == where) for f in finds),
            f"no hard finding containing {needle!r}: {[f.line() for f in finds]}")


class InclusionEntry(_Case):
    def test_valid_inclusion_listed_in_manifest_is_clean(self):
        r = self.repo(extensions="extensions:\n" + _item())
        r.inclusion()
        self.assertEqual([f.line() for f in r.hard()], [])

    def test_fixture_without_inclusions_is_clean(self):
        self.assertEqual([f.line() for f in self.repo().hard()], [])

    def test_helper_parses_the_inclusion(self):
        r = self.repo()
        r.inclusion(generation=3)
        (inc,) = koine_parse.inclusions(r.entries())
        self.assertEqual((inc.entry, inc.id, inc.slug, inc.generation), ("P-90", EXT_A, "alpha", 3))
        self.assertTrue(inc.settled)
        self.assertEqual(inc.version, "3")

    def test_extension_on_a_distinction_is_hard(self):
        r = self.repo()
        r.entry("D-90", [("D-21", "derives-from")], extra=_ext())
        self.assertHard(r, "an inclusion is a parameter entry", where="D-90")
        self.assertEqual(koine_parse.inclusions(r.entries()), [])

    def test_bad_uuid_is_hard(self):
        r = self.repo()
        r.inclusion(id="not-a-uuid")
        self.assertHard(r, "is not a valid uuid", where="P-90")

    def test_bad_slug_is_hard(self):
        r = self.repo()
        r.inclusion(slug="Not_Kebab")
        self.assertHard(r, "is not kebab-case", where="P-90")

    def test_negative_generation_is_hard(self):
        r = self.repo()
        r.inclusion(generation=-1)
        self.assertHard(r, "is not a non-negative int", where="P-90")

    def test_missing_extension_key_is_hard(self):
        r = self.repo()
        r.entry("P-90", [("D-21", "derives-from")], extra=f"extension:\n  id: {EXT_A}\n  slug: alpha\n")
        self.assertHard(r, "!= {id, slug, generation}", where="P-90")

    def test_two_settled_inclusions_of_one_extension_is_hard(self):
        r = self.repo(extensions="extensions:\n" + _item(version="1"))
        r.inclusion("P-90", generation=1)
        r.inclusion("P-91", generation=2)
        self.assertHard(r, "one inclusion per extension", where="P-90")
        self.assertHard(r, "one inclusion per extension", where="P-91")

    def test_settled_inclusion_without_edge_to_d21_is_hard(self):
        r = self.repo(extensions="extensions:\n" + _item())
        r.inclusion(relates=(("I-90", "derives-from"),))
        self.assertHard(r, "no derives-from edge to D-21", where="P-90")

    def test_the_relation_is_the_one_the_schema_names(self):
        rename = lambda s: s.replace("inclusion_relation: D-21", "inclusion_relation: D-99")
        r = self.repo(extensions="extensions:\n" + _item(), schema_edit=rename)
        self.assertEqual(r.schema.inclusion_relation, "D-99")
        r.entry("D-99", [("I-90", "derives-from")])
        r.inclusion()                                            # derives-from D-21
        self.assertHard(r, "no derives-from edge to D-99", where="P-90")
        r.inclusion(relates=(("D-99", "derives-from"),))
        self.assertEqual([f.line() for f in r.hard()], [])

    def test_repo_schema_declares_the_relation_and_it_resolves(self):
        relation = Schema.load(ROOT).inclusion_relation
        entries, _ = koine_parse.parse_lexicon(ROOT)
        self.assertIn(relation, {str(e.id) for e in entries})

    def test_peer_edge_to_d21_does_not_satisfy_the_dependency(self):
        r = self.repo(extensions="extensions:\n" + _item())
        r.inclusion(relates=(("D-21", "peer"),))
        self.assertHard(r, "no derives-from edge to D-21", where="P-90")


class ManifestAgreement(_Case):
    def test_manifest_extension_with_no_inclusion_is_hard(self):
        r = self.repo(extensions="extensions:\n" + _item())
        self.assertHard(r, "is backed by no settled inclusion entry", where="koine.yaml")

    def test_settled_inclusion_with_no_manifest_item_is_hard(self):
        r = self.repo()
        r.inclusion()
        self.assertHard(r, "settled inclusion P-90 has no extensions item", where="koine.yaml")

    def test_manifest_pinned_at_another_generation_is_hard_both_ways(self):
        r = self.repo(extensions="extensions:\n" + _item(version="1"))
        r.inclusion(generation=2)
        self.assertHard(r, "is backed by no settled inclusion entry")
        self.assertHard(r, "settled inclusion P-90 has no extensions item")

    def test_slug_differing_is_hard_both_ways(self):
        # id and version agree; only the slug differs
        r = self.repo(extensions="extensions:\n" + _item(slug="renamed"))
        r.inclusion()
        finds = [f.rule for f in r.hard()]
        self.assertEqual(len(finds), 2, finds)
        self.assertHard(r, "extension renamed (", where="koine.yaml")
        self.assertHard(r, "is backed by no settled inclusion entry", where="koine.yaml")
        self.assertHard(r, "settled inclusion P-90 has no extensions item", where="koine.yaml")
        self.assertHard(r, "slug: alpha", where="koine.yaml")

    def test_provisional_inclusion_does_not_back_a_manifest_item(self):
        r = self.repo(extensions="extensions:\n" + _item())
        r.inclusion(status="provisional")
        self.assertHard(r, "is backed by no settled inclusion entry")

    def test_superseded_inclusion_and_its_successor_is_clean(self):
        r = self.repo(extensions="extensions:\n" + _item(version="2"))
        r.inclusion("P-90", status="superseded", generation=1,
                    relates=(("D-21", "derives-from"), ("P-91", "superseded-by")))
        r.inclusion("P-91", generation=2,
                    relates=(("D-21", "derives-from"), ("P-90", "supersedes")))
        self.assertEqual([f.line() for f in r.hard()], [])

    def test_manifest_item_missing_slug_is_hard(self):
        r = self.repo(extensions=f"extensions:\n  - id: {EXT_A}\n    version: \"1\"\n")
        r.inclusion()
        self.assertHard(r, "!= {id, slug, version}", where="koine.yaml")

    def test_manifest_version_not_a_string_is_hard(self):
        r = self.repo(extensions=f"extensions:\n  - id: {EXT_A}\n    slug: alpha\n    version: 1\n")
        r.inclusion()
        self.assertHard(r, "is not a pinned generation as a string", where="koine.yaml")

    def test_manifest_item_bad_uuid_is_hard(self):
        r = self.repo(extensions="extensions:\n" + _item(id="nope"))
        self.assertHard(r, "is not a valid uuid", where="koine.yaml")

    def test_base_schema_is_not_an_inclusion(self):
        # disagreeing base_schema is its own finding, and the extensions comparison
        # neither reports it nor is disturbed by it
        r = self.repo(extensions="extensions:\n" + _item(), base_schema="9.9.9")
        r.inclusion()
        finds = [f.rule for f in r.hard()]
        self.assertEqual(len(finds), 1, finds)
        self.assertIn("base_schema", finds[0])
        self.assertEqual([i.entry for i in koine_parse.inclusions(r.entries())], ["P-90"])


class BuildDerivesTheBlock(_Case):
    def test_build_writes_the_block_and_keeps_everything_else(self):
        r = self.repo()
        r.inclusion("P-90", id=EXT_B, slug="zulu", generation=4)
        r.inclusion("P-91", id=EXT_A, slug="alpha", generation=0)
        before = r.text()
        self.assertTrue(koine_build._write(r.root, r.entries()))
        after = r.text()
        derived = "extensions:\n" + _item(EXT_A, "alpha", "0") + _item(EXT_B, "zulu", "4")   # by slug
        self.assertEqual(after, before.replace("extensions: []\n", derived))
        self.assertEqual([f.line() for f in r.hard()], [])
        self.assertEqual(koine_build._check(r.root, r.entries()), [])

    def test_check_is_stale_when_the_authored_block_differs(self):
        r = self.repo(extensions="extensions:\n" + _item(version="1"))
        r.inclusion(generation=2)
        stale = koine_build._check(r.root, r.entries())
        self.assertTrue(any("koine.yaml extensions block stale" in s for s in stale), stale)

    def test_check_is_stale_when_only_the_slug_differs(self):
        r = self.repo(extensions="extensions:\n" + _item(slug="renamed"))
        r.inclusion()
        self.assertTrue(any("koine.yaml extensions block stale" in s
                            for s in koine_build._check(r.root, r.entries())))

    def test_block_is_emptied_when_no_settled_inclusion_remains(self):
        tail = "\n# trailing comment, authored\n"
        r = self.repo(extensions="extensions:\n" + _item() + tail)
        r.inclusion(status="superseded", relates=(("D-21", "derives-from"),))
        koine_build._write(r.root, r.entries())
        self.assertTrue(r.text().endswith("extensions: []\n" + tail))

    def test_a_key_after_the_block_is_kept_verbatim(self):
        r = self.repo(extensions="extensions: []\ntitle: After   # authored comment\n")
        r.inclusion()
        koine_build._write(r.root, r.entries())
        self.assertTrue(r.text().endswith(
            "extensions:\n" + _item() + "title: After   # authored comment\n"))

    def test_absent_key_gains_the_block_only_when_there_is_something_to_include(self):
        r = self.repo(extensions="")
        before = r.text()
        self.assertFalse(koine_build._write(r.root, r.entries()))
        self.assertEqual(r.text(), before)
        r.inclusion()
        self.assertTrue(koine_build._write(r.root, r.entries()))
        self.assertEqual(r.text(), before + "extensions:\n" + _item())

    def test_crlf_manifest_keeps_its_line_endings(self):
        r = self.repo()
        crlf = r.text().replace("\n", "\r\n")
        (r.root / "koine.yaml").write_bytes(crlf.encode("utf-8"))
        r.inclusion()
        koine_build._write(r.root, r.entries())
        derived = ("extensions:\n" + _item()).replace("\n", "\r\n")
        self.assertEqual(r.text(), crlf.replace("extensions: []\r\n", derived))

    def test_fresh_block_is_not_rewritten(self):
        r = self.repo(extensions="extensions:\n" + _item())
        r.inclusion()
        self.assertFalse(koine_build._write(r.root, r.entries()))

    def test_malformed_settled_inclusion_is_not_derivable(self):
        r = self.repo()
        r.inclusion(generation=-1)
        before = r.text()
        with self.assertRaises(koine_build.BuildError):
            koine_build._write(r.root, r.entries())
        self.assertEqual(r.text(), before)
        self.assertFalse((r.root / "graph.json").exists())      # nothing written
        self.assertTrue(any("not derivable" in s for s in koine_build._check(r.root, r.entries())))

    def test_repo_declared_blocks_are_the_derived_ones(self):
        entries, _ = koine_parse.parse_lexicon(ROOT)
        declared = Schema.load(ROOT).derived_blocks
        self.assertEqual(declared, {"koine.yaml": ("extensions",)})
        for rel, blocks in declared.items():
            text = (ROOT / rel).read_bytes().decode("utf-8")
            for block in blocks:
                self.assertEqual(koine_build.derive_block(text, entries, block, rel), text)


_NO_BLOCKS = lambda s: s.replace(
    "derived_blocks:            # derived spans inside otherwise-authored files (R-19)\n"
    "  koine.yaml: [extensions]\n", "")


class DerivedBlocksAreDeclared(_Case):
    def test_schema_without_derived_blocks_derives_none(self):
        r = self.repo(schema_edit=_NO_BLOCKS)
        self.assertEqual(r.schema.derived_blocks, {})
        r.inclusion()                                # settled, and the authored block is empty
        before = r.text()
        self.assertFalse(koine_build._write(r.root, r.entries()))
        self.assertEqual(r.text(), before)           # no block written
        self.assertEqual(koine_build._check(r.root, r.entries()), [])
        # lint's agreement check does not depend on the declaration
        self.assertHard(r, "settled inclusion P-90 has no extensions item")

    def test_schema_without_derived_blocks_lints_clean(self):
        self.assertEqual([f.line() for f in self.repo(schema_edit=_NO_BLOCKS).hard()], [])

    _NO_RELATION = staticmethod(lambda s: s.replace(
        "inclusion_relation: D-21     # the entry every inclusion P derives from (D-21)\n", ""))

    def test_schema_without_inclusion_relation_and_no_inclusions_is_clean(self):
        r = self.repo(schema_edit=self._NO_RELATION)
        self.assertIsNone(r.schema.inclusion_relation)
        self.assertEqual([f.line() for f in r.hard()], [])

    def test_schema_without_inclusion_relation_and_an_inclusion_is_hard(self):
        # the dependency is D-21's property, not the key's: it does not vanish with the key
        r = self.repo(extensions="extensions:\n" + _item(), schema_edit=self._NO_RELATION)
        r.inclusion()                                # even one that does derive from D-21
        self.assertHard(r, "schema declares no inclusion_relation; every inclusion P must derive from one",
                        where="P-90")
        r.inclusion(status="provisional")            # any inclusion entry, not only a settled one
        self.assertHard(r, "schema declares no inclusion_relation", where="P-90")

    def test_block_moves_with_the_declaration(self):
        # the file and block come from the schema: declare another file, and that is
        # the one build writes — koine.yaml is left as authored
        move = lambda s: s.replace("  koine.yaml: [extensions]\n", "  other.yaml: [extensions]\n")
        r = self.repo(schema_edit=move)
        (r.root / "other.yaml").write_text("# authored\nname: other\nextensions: []\n",
                                           encoding="utf-8", newline="\n")
        r.inclusion()
        before = r.text()
        self.assertEqual(koine_build._write(r.root, r.entries()), ["other.yaml"])
        self.assertEqual(r.text(), before)
        self.assertEqual((r.root / "other.yaml").read_text(encoding="utf-8"),
                         "# authored\nname: other\nextensions:\n" + _item())

    def test_undeclared_kind_of_block_is_not_derivable(self):
        odd = lambda s: s.replace("  koine.yaml: [extensions]\n", "  koine.yaml: [roots]\n")
        r = self.repo(schema_edit=odd)
        with self.assertRaises(koine_build.BuildError):
            koine_build._write(r.root, r.entries())
        self.assertTrue(any("roots block not derivable" in s
                            for s in koine_build._check(r.root, r.entries())))


if __name__ == "__main__":
    unittest.main()
