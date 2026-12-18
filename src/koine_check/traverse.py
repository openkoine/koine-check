"""koine_traverse — graph-local retrieval by degree (R-7).

A matter imports the subgraph around the entries it touches, never the whole
lexicon. Edges read as undirected for relatedness (I-2); degree is the BFS level.

  koine_traverse <start> [degree=1] [--root R] [--json]

Prose is the default. --json emits one machine-readable JSON object on stdout and
nothing else; it is a serializer over the identical walk, never a second traversal.
The ids it emits are graph.json's keys (D-6 addresses), so a consumer can resolve
each node to (path, blob) through graph.json. This tool reports ids, edges, depths,
and the echoed invocation only — no sizes, tokens, ratios, paths, or blob shas;
resolution and measurement are downstream (koine_measure, the app), not its job.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from . import _cli
from . import build as koine_build
from . import parse as koine_parse

_MISSING = object()


@dataclass
class Traversal:
    """The one structured result of a walk. Prose and JSON both render this; the
    graph is walked exactly once. `pulled` is the ordered pulled set, seeds first,
    already sorted by (depth, id) so the record is byte-identical across runs."""
    seeds: list          # depth-0 seed ids, in the order given
    degree: int          # the requested BFS level (echoed for a self-describing record)
    budget: object       # node-count budget, if any; this tool bounds by degree only -> None
    budget_exhausted: bool  # did the degree/budget bound cut the walk (nodes left unpulled)?
    pulled: list         # [{"id", "depth", "pulled_by"}], sorted by (depth, id)


def typed_adj(graph):
    """Undirected adjacency carrying the pulling edge type (I-2). Same node pairs
    as a plain adjacency — only a type is remembered per pair, so the node set and
    depths are unchanged. When two nodes are joined by more than one edge, the type
    kept is the lexicographically smallest ``as``, so the reported edge is
    deterministic without affecting who is reachable."""
    adj = {n: {} for n in graph["nodes"]}
    for e in graph["edges"]:
        f, t, kind = e["from"], e["to"], e.get("as")
        if f in adj and t in adj:
            for a, b in ((f, t), (t, f)):
                cur = adj[a].get(b, _MISSING)
                if cur is _MISSING or str(kind) < str(cur):
                    adj[a][b] = kind
    return adj


def walk(graph, seeds, degree) -> Traversal:
    """BFS the graph once and return the structured result (R-7). A node's depth
    is its shortest undirected hop-distance from a seed, capped at `degree` — the
    historical semantics, preserved. Determinism: seeds hold depth 0 in given order;
    every deeper level expands over frontier and neighbours in id order, so each
    pulled node's `pulled_by` is the smallest-id frontier node that reaches it. An
    unknown seed raises KeyError(seed)."""
    nodes = graph["nodes"]
    for s in seeds:
        if s not in nodes:
            raise KeyError(s)
    adj = typed_adj(graph)
    seen = {}                       # id -> (depth, pulled_by | None)
    for s in seeds:
        seen.setdefault(s, (0, None))
    frontier = list(dict.fromkeys(seeds))   # de-duplicated, order preserved
    for d in range(1, degree + 1):
        nxt = []
        for n in sorted(frontier):
            for nb in sorted(adj[n]):
                if nb not in seen:
                    seen[nb] = (d, {"from": n, "as": adj[n][nb]})
                    nxt.append(nb)
        frontier = nxt
    # The bound cut the walk iff one more level would still discover a node. Only the
    # final frontier can have unpulled neighbours; every earlier level was expanded.
    budget_exhausted = any(nb not in seen for n in frontier for nb in adj[n])
    pulled = [{"id": nid, "depth": dep, "pulled_by": pb} for nid, (dep, pb) in seen.items()]
    pulled.sort(key=lambda r: (r["depth"], r["id"]))
    return Traversal(seeds=list(seeds), degree=degree, budget=None,
                     budget_exhausted=budget_exhausted, pulled=pulled)


def render_prose(graph, tr: Traversal) -> str:
    """The human preview (default). Same walk as --json, rendered for a terminal."""
    start = tr.seeds[0]
    lines = [f"subgraph of {start} to degree {tr.degree}: {len(tr.pulled)} node(s)"]
    for rec in tr.pulled:
        title = graph["nodes"][rec["id"]]["title"]
        lines.append(f"  [{rec['depth']}] {rec['id']:<6} {title}")
    return "\n".join(lines)


def render_json(tr: Traversal) -> str:
    """The machine surface. One JSON object, stable key order, LF, integers not
    floats, no trailing whitespace — byte-identical across runs on an unchanged
    corpus. No trailing newline (the caller adds one)."""
    obj = {
        "seeds": list(tr.seeds),
        "degree": tr.degree,
        "budget": tr.budget,
        "budget_exhausted": tr.budget_exhausted,
        "pulled": tr.pulled,
    }
    return json.dumps(obj, ensure_ascii=False, indent=2)


def _main(argv):
    for st in (sys.stdout, sys.stderr):
        rc = getattr(st, "reconfigure", None)
        if rc:
            rc(encoding="utf-8", newline="\n")   # LF, matching the corpus determinacy mode
    ap = argparse.ArgumentParser(prog="koine-traverse", description="BFS the lexicon graph by degree (R-7).")
    ap.add_argument("start")
    ap.add_argument("degree", nargs="?", type=int, default=1)
    _cli.add_root(ap)
    ap.add_argument("--json", dest="as_json", action="store_true",
                    help="emit the traversal as one JSON object on stdout (machine-readable; prose is the default)")
    args = ap.parse_args(argv)
    args.root = _cli.root_of(args)
    if _cli.refused("koine-traverse", args.root):
        return _cli.REFUSED
    entries, _ = koine_parse.parse_lexicon(args.root)
    graph = koine_build.build_graph(entries)
    try:
        tr = walk(graph, [args.start], args.degree)
    except KeyError:
        sys.stderr.write(f"koine_traverse: {args.start!r} not in lexicon\n"); return 1
    print(render_json(tr) if args.as_json else render_prose(graph, tr))
    return 0


main = _cli.entry(_main)

if __name__ == "__main__":
    main()
