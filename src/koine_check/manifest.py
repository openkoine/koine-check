"""koine_manifest — load koine.yaml, the repo genesis manifest.

Repo identity: uuid, slug, the schema version in force, the determinacy the blob-SHA
space assumes, the sanctioned roots, and the enabled extensions. Deliberately not
folded into koine_schema: the schema is the type system and the manifest is which repo
this is. Merging them would make an absent manifest indistinguishable from a schema
failure. A missing or malformed manifest fails loudly with ManifestError — never a
silent default, and `raw` keeps the file as authored so a key the loader does not
read is rejected by lint rather than dropped here.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

try:
    import yaml
except ImportError:                                    # fail loud
    sys.stderr.write("koine_manifest: PyYAML is required (pip install pyyaml).\n")
    raise

MANIFEST_REL = "koine.yaml"                            # the well-known root path

# Every key the loader reads. A manifest key outside this set is not a harmless
# annotation: it is authored matter the toolchain would silently drop, so lint
# rejects it. Widening this set is how a key becomes real.
KNOWN_KEYS = frozenset({
    "format_version", "id", "slug", "title", "description",
    "base_schema", "determinacy", "roots", "extensions",
})


class ManifestError(Exception):
    """Raised when koine.yaml cannot be loaded into a usable manifest."""


@dataclass(frozen=True)
class Manifest:
    format_version: int
    id: str
    slug: str
    title: str
    description: str
    base_schema: str          # pins schema.yaml's version
    line_endings: str
    encoding: str
    roots: tuple              # bare handles, not addresses
    extensions: tuple
    raw: dict = field(default_factory=dict, compare=False)   # as authored

    @property
    def unknown_keys(self) -> tuple:
        """Authored keys the loader does not read, in document order."""
        return tuple(k for k in self.raw if k not in KNOWN_KEYS)

    @classmethod
    def load(cls, root: Path | None = None) -> "Manifest":
        root = Path.cwd() if root is None else Path(root)
        path = root / MANIFEST_REL
        if not path.exists():
            raise ManifestError(f"missing manifest: {path}")
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise ManifestError(f"koine.yaml invalid YAML — {exc}") from exc
        if not isinstance(raw, dict):
            raise ManifestError("koine.yaml: top level is not a mapping")

        def req(key, sub=None):
            node = raw.get(key)
            if node is None:
                raise ManifestError(f"koine.yaml: '{key}' absent")
            if sub is not None:
                if not isinstance(node, dict) or sub not in node:
                    raise ManifestError(f"koine.yaml: '{key}.{sub}' absent")
                return node[sub]
            return node

        return cls(
            format_version=int(req("format_version")),
            id=str(req("id")),
            slug=str(req("slug")),
            title=str(raw.get("title", "")),
            description=str(raw.get("description", "")).strip(),
            base_schema=str(req("base_schema")),
            line_endings=str(req("determinacy", "line_endings")),
            encoding=str(req("determinacy", "encoding")),
            roots=tuple(str(r) for r in (raw.get("roots") or [])),
            extensions=tuple(raw.get("extensions") or []),
            raw=dict(raw),
        )


def _main(argv):
    root = Path(argv[0]).resolve() if argv else Path.cwd()
    try:
        m = Manifest.load(root)
    except ManifestError as exc:
        sys.stderr.write(f"koine_manifest: {exc}\n"); return 1
    print("FORMAT_VERSION: ", m.format_version)
    print("ID:             ", m.id)
    print("SLUG:           ", m.slug)
    print("TITLE:          ", m.title)
    print("DESCRIPTION:    ", m.description)
    print("BASE_SCHEMA:    ", m.base_schema)
    print("DETERMINACY:    ", "line_endings", m.line_endings, "encoding", m.encoding)
    print("ROOTS:          ", list(m.roots))
    print("EXTENSIONS:     ", list(m.extensions))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
