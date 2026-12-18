"""koine_schema — load schema.yaml, the single machine-readable authority.

Enums, key sets, surface paths and the derived set are parsed from schema.yaml
rather than hardcoded, so no tool can drift from the documented schema. A missing
or malformed schema fails loudly with SchemaError — never a silent default.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

try:
    import yaml
except ImportError:                                    # fail loud
    sys.stderr.write("koine_schema: PyYAML is required (pip install pyyaml).\n")
    raise

SCHEMA_REL = "schema.yaml"


class SchemaError(Exception):
    """Raised when schema.yaml cannot be loaded into a usable schema."""


@dataclass(frozen=True)
class Schema:
    version: str           # pinned by koine.yaml's base_schema
    kinds: dict            # initial -> name
    status: tuple
    enforcement: tuple
    edge_as: tuple
    layer_of_kind: dict    # warrant layer -> kind initials (I-4)
    rank: tuple            # dependency order, highest first (R-24)
    decision_status: tuple
    locus: tuple
    seats: tuple
    entry_required: tuple
    entry_rule_requires: tuple
    entry_conditional_requires: tuple
    entry_empirical_requires: tuple
    entry_empirical_settled_requires: tuple
    entry_optional: tuple
    decision_required: tuple
    decision_conditional_requires: tuple
    decision_optional: tuple
    matter_prefix: str
    label_max_words: int
    surfaces: dict
    derived: tuple
    inclusion_relation: str = None   # address every inclusion P derives from (D-21); None: not declared, hard once an inclusion exists
    derived_blocks: dict = field(default_factory=dict)   # file -> block names derived inside it (R-19)

    @classmethod
    def load(cls, root: Path | None = None) -> "Schema":
        root = Path.cwd() if root is None else Path(root)
        path = root / SCHEMA_REL
        if not path.exists():
            raise SchemaError(f"missing schema: {path}")
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise SchemaError(f"schema.yaml invalid YAML — {exc}") from exc

        def req(key, sub=None):
            node = raw.get(key)
            if node is None:
                raise SchemaError(f"schema.yaml: '{key}' absent")
            if sub is not None:
                if not isinstance(node, dict) or sub not in node:
                    raise SchemaError(f"schema.yaml: '{key}.{sub}' absent")
                return node[sub]
            return node

        keys = req("keys")
        entry = keys.get("entry", {})
        decision = keys.get("decision", {})
        kinds = dict(req("kinds"))
        matter_prefix = str(req("matter_prefix"))
        # Both optional at load, so a schema written before D-21 still loads. With no blocks
        # declared build derives none, and lint still holds the manifest to the lexicon.
        # With no relation declared lint is clean only while no inclusion entry exists.
        relation = raw.get("inclusion_relation")
        blocks = raw.get("derived_blocks") or {}
        if not isinstance(blocks, dict) or not all(isinstance(v, list) for v in blocks.values()):
            raise SchemaError("schema.yaml: 'derived_blocks' is not a mapping of file -> [block, ...]")
        # The matter namespace and the kind set must be disjoint: a reserved, non-kind
        # initial is what makes "any non-kind initial is a matter" provable, not merely
        # conventional. Fails at load for every tool, not just the linter.
        if matter_prefix in kinds:
            raise SchemaError(
                f"schema.yaml: matter_prefix {matter_prefix!r} is also a kind initial — "
                "the matter namespace must be disjoint from kinds"
            )
        return cls(
            version=str(req("version")),
            kinds=kinds,
            status=tuple(req("status")),
            enforcement=tuple(req("enforcement")),
            edge_as=tuple(req("edge_as")),
            layer_of_kind={k: tuple(v) for k, v in dict(raw.get("layer_of_kind", {})).items()},
            rank=tuple(tuple(r) for r in raw.get("rank", [])),
            decision_status=tuple(req("decision_status")),
            locus=tuple(req("locus")),
            seats=tuple(req("seats")),
            entry_required=tuple(entry.get("required", [])),
            entry_rule_requires=tuple(entry.get("rule_requires", [])),
            entry_conditional_requires=tuple(entry.get("conditional_requires", [])),
            entry_empirical_requires=tuple(entry.get("empirical_requires", [])),
            entry_empirical_settled_requires=tuple(entry.get("empirical_settled_requires", [])),
            entry_optional=tuple(entry.get("optional", [])),
            decision_required=tuple(decision.get("required", [])),
            decision_conditional_requires=tuple(decision.get("conditional_requires", [])),
            decision_optional=tuple(decision.get("optional", [])),
            matter_prefix=matter_prefix,
            label_max_words=int(raw.get("label_max_words", 3)),
            surfaces=dict(req("surfaces")),
            derived=tuple(req("derived")),
            inclusion_relation=None if relation is None else str(relation),
            derived_blocks={str(f): tuple(str(b) for b in bs) for f, bs in blocks.items()},
        )

    def entry_allowed(self) -> set:
        return (set(self.entry_required) | set(self.entry_rule_requires)
                | set(self.entry_conditional_requires)
                | set(self.entry_empirical_requires) | set(self.entry_empirical_settled_requires)
                | set(self.entry_optional) | {"relates"})

    def decision_allowed(self) -> set:
        return set(self.decision_required) | set(self.decision_conditional_requires) | set(self.decision_optional)


def _main(argv):
    root = Path(argv[0]).resolve() if argv else Path.cwd()
    try:
        s = Schema.load(root)
    except SchemaError as exc:
        sys.stderr.write(f"koine_schema: {exc}\n"); return 1
    print("VERSION:        ", s.version)
    print("KINDS:          ", s.kinds)
    print("STATUS:         ", list(s.status))
    print("ENFORCEMENT:    ", list(s.enforcement))
    print("EDGE_AS:        ", list(s.edge_as))
    print("DECISION_STATUS:", list(s.decision_status))
    print("LOCUS:          ", list(s.locus))
    print("SEATS:          ", list(s.seats))
    print("ENTRY keys:     ", "required", list(s.entry_required), "rule", list(s.entry_rule_requires), "cond", list(s.entry_conditional_requires), "optional", list(s.entry_optional))
    print("ENTRY empirical:", "requires", list(s.entry_empirical_requires), "settled", list(s.entry_empirical_settled_requires))
    print("DECISION keys:  ", "required", list(s.decision_required), "cond", list(s.decision_conditional_requires), "optional", list(s.decision_optional))
    print("MATTER_PREFIX:  ", s.matter_prefix)
    print("SURFACES:       ", s.surfaces)
    print("DERIVED:        ", list(s.derived))
    print("DERIVED_BLOCKS: ", {f: list(b) for f, b in s.derived_blocks.items()})
    print("INCLUSION_REL:  ", s.inclusion_relation)
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
