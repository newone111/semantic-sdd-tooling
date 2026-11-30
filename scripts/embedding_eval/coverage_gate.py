#!/usr/bin/env python3
"""EEL-1.3: corpus-coverage gate for benchmark graphs.

The benchmark reports in RGEC-130 claim the three allow-listed graphs carry the
full 1213-chunk corpus, but nothing verified that claim: retrieval metrics only
compare top-K hits against QRELs, so a graph that is missing chunks (or holds
chunks the QRELs never mention) still produces a plausible-looking score. This
gate makes the assumption explicit and fail-closed: the set of `DocChunk.id`
values actually resident in a graph must equal the set of canonical chunk ids in
the frozen corpus manifest, with no duplicates.

Any difference — missing chunk, extra chunk, duplicate node, empty graph — is a
FAIL. So is an unreachable graph or an empty expected set: a gate that cannot
compare must not report success.

Input:
  - data/embedding-eval/corpus/manifests/chunks.jsonl (EEL-030, 1213 chunks)
  - a FalkorDB graph name (bench graphs: `eel_bench_<model_slug>`)

FalkorDB access mirrors `benchmark_retrieval.py`: `redis.Redis.from_url`, then
`conn.graph(graph_name)`. No docker exec. Two environment notes:

* `arish-falkordb` publishes no host port — `FALKORDB_URL` must be set to a
reachable address (`redis://arish-falkordb:6379/0` inside the compose network,
or the container IP from the host).
* redis-py >= 6 dropped `Redis.graph()`. When the client has no graph module the
same Cypher is issued as a raw `GRAPH.QUERY` command, so the gate runs under
either client without changing the check.

Usage:
python3 scripts/embedding_eval/coverage_gate.py [graph_name ...]

With no arguments the three allow-listed benchmark graphs are checked. Exit code
is 0 only when every checked graph passes.
"""

import json
import os
import sys
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Protocol

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CHUNKS_PATH = (
    REPO_ROOT / "data" / "embedding-eval" / "corpus" / "manifests" / "chunks.jsonl"
)
# Same connection string benchmark_retrieval.py uses; env-overridable because
# `arish-falkordb` has no host port mapping (compose-network only).
FALKORDB_URL = os.getenv("FALKORDB_URL", "redis://localhost:6379/0")

# Every DocChunk id in the graph, duplicates included (dedup happens in the gate).
INDEXED_CHUNK_IDS_CYPHER = "MATCH (c:DocChunk) RETURN c.id AS chunk_id"


class GraphClient(Protocol):
    """The part of `redis.Redis.graph(...)` this module needs."""

    def query(self, cypher: str, params: dict | None = ...) -> object: ...


class _RawQueryGraph:
    """`graph(name).query(cypher)` over a client without the graph module."""

    def __init__(self, connection, graph_name: str):
        self._connection = connection
        self._graph_name = graph_name

    def query(self, cypher: str, params: dict | None = None) -> object:
        if params:
            raise ValueError("GRAPH.QUERY fallback takes no query parameters")
        # Reply shape: [header, rows, stats].
        reply = self._connection.execute_command("GRAPH.QUERY", self._graph_name, cypher)
        return SimpleNamespace(result_set=list(reply[1]))


def _graph_handle(connection, graph_name: str) -> GraphClient:
    """Return a query-able handle on `graph_name` for either redis client shape."""
    graph = getattr(connection, "graph", None)
    if graph is not None:
        return graph(graph_name)
    return _RawQueryGraph(connection, graph_name)


def load_expected_chunk_ids(path: Path | None = None) -> list[str]:
    """Read the canonical chunk ids from the frozen corpus manifest."""
    manifest_path = path or CHUNKS_PATH
    chunk_ids: list[str] = []
    with manifest_path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            chunk_ids.append(json.loads(line)["chunk_id"])
    return chunk_ids


@contextmanager
def open_graph(graph_name: str) -> Iterator[GraphClient]:
    """Open `graph_name` on FalkorDB, closing the connection afterwards."""
    import redis  # type: ignore[import-untyped]

    connection = redis.Redis.from_url(FALKORDB_URL, decode_responses=False)
    try:
        yield _graph_handle(connection, graph_name)
    finally:
        connection.close()


def fetch_indexed_chunk_ids(graph: GraphClient) -> list[str]:
    """Return every `DocChunk.id` resident in `graph`, in stored order."""
    result = graph.query(INDEXED_CHUNK_IDS_CYPHER)
    chunk_ids: list[str] = []
    for row in result.result_set:  # type: ignore[attr-defined]
        value = row[0]
        chunk_ids.append(value.decode() if isinstance(value, bytes) else str(value))
    return chunk_ids


def _report(
    graph_name: str,
    expected: list[str],
    indexed: list[str] | None,
    error: str | None = None,
) -> tuple[bool, dict]:
    """Compare expected vs indexed ids and return (ok, report)."""
    expected_set = set(expected)
    if indexed is None:
        return False, {
            "graph_name": graph_name,
            "expected_count": len(expected),
            "indexed_count": None,
            "missing": [],
            "extra": [],
            "duplicate_count": None,
            "ok": False,
            "error": error,
        }

    indexed_set = set(indexed)
    missing = sorted(expected_set - indexed_set)
    extra = sorted(indexed_set - expected_set)
    duplicate_count = len(indexed) - len(indexed_set)
    ok = (
        len(expected_set) > 0
        and not missing
        and not extra
        and duplicate_count == 0
        and len(expected) == len(indexed)
    )
    return ok, {
        "graph_name": graph_name,
        "expected_count": len(expected),
        "indexed_count": len(indexed),
        "missing": missing,
        "extra": extra,
        "duplicate_count": duplicate_count,
        "ok": ok,
    }


def check_coverage(
    expected_chunk_ids: Iterable[str],
    graph_name: str,
    *,
    graph: GraphClient | None = None,
) -> tuple[bool, dict]:
    """Gate one graph against the expected chunk ids. Fail closed on any mismatch.

    `graph` is an optional pre-opened FalkorDB graph handle (tests inject a fake);
    when omitted the graph is opened on `FALKORDB_URL` and closed again.
    """
    expected = list(expected_chunk_ids)
    try:
        if graph is not None:
            indexed = fetch_indexed_chunk_ids(graph)
        else:
            with open_graph(graph_name) as live_graph:
                indexed = fetch_indexed_chunk_ids(live_graph)
    except Exception as exc:  # noqa: BLE001 - unreachable graph/query must fail closed
        return _report(graph_name, expected, None, error=str(exc))
    return _report(graph_name, expected, indexed)


def main(argv: list[str] | None = None) -> int:
    """Check the allow-listed benchmark graphs (or the graph names given)."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        graph_names = args
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import benchmark_retrieval

        graph_names = [
            f"{benchmark_retrieval.BENCH_GRAPH_PREFIX}{m.slug}"
            for m in benchmark_retrieval.ALLOWED_MODELS
        ]

    expected = load_expected_chunk_ids()
    all_ok = True
    for graph_name in graph_names:
        ok, report = check_coverage(expected, graph_name)
        all_ok = all_ok and ok
        print(f"{'PASS' if ok else 'FAIL'} {graph_name}")
        print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
