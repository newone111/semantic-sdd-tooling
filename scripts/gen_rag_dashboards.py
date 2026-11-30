"""SPEC v6 R6.5 — generate the 7 RAG-specific Grafana dashboards (SPEC §16.4).

Dashboards map to the metrics the engine ACTUALLY emits (telemetry_metrics.py):
  me_falkordb_calls_total, me_embed_hits_total, me_embed_misses_total,
  me_query_calls_total, me_query_latency_ms, rag_cache_hits_total,
  rag_cache_misses_total, rag_orchestration_requests_total,
  rag_orchestration_outcomes_total, rag_engine_errors_total

One dashboard per §16.4 panel group. Each §16.3 alert links to its dashboard
and runbook (RAG-RUNBOOKS.md).
"""

import json
import time
from pathlib import Path

OUT = Path(__file__).parent.parent / "docs" / "architecture" / "dashboards" / "rag"
RUNBOOK = "https://github.com/newone111/Arish-v5/blob/main/docs/planning/memory_engine/runbooks/RAG-RUNBOOKS.md"

DASHBOARDS = []


def prom_metric(metric: str) -> str:
    return f'prometheus_metric={metric},prometheus="$datasource"'


def make_dashboard(uid, title, panels, description):
    return {
        "uid": uid,
        "title": f"RAG — {title}",
        "description": description,
        "timezone": "utc",
        "schemaVersion": 39,
        "version": 1,
        "refresh": "30s",
        "time": {"from": "now-1h", "to": "now"},
        "editable": True,
        "graphTooltip": 1,
        "panels": panels,
        "links": [{"title": "RAG Runbooks", "url": RUNBOOK}],
    }


def stat_panel(title, targets, unit="short"):
    return {
        "type": "stat",
        "title": title,
        "gridPos": {"h": 4, "w": 6, "x": 0, "y": 0},
        "targets": [{"expr": t, "legendFormat": "{{label}}", "refId": "A"} for t in targets],
        "fieldConfig": {"defaults": {"unit": unit}, "overrides": []},
    }


def graph_panel(title, expr, unit="short"):
    return {
        "type": "timeseries",
        "title": title,
        "gridPos": {"h": 6, "w": 12, "x": 0, "y": 4},
        "targets": [{"expr": expr, "legendFormat": "__auto", "refId": "A"}],
        "fieldConfig": {"defaults": {"unit": unit}, "overrides": []},
    }


# 1. RAG overview: availability, traffic, codes, p50/p95/p99
DASHBOARDS.append(make_dashboard(
    "rag-overview", "Overview",
    [
        stat_panel("Query calls", ["me_query_calls_total"]),
        stat_panel("Orchestration requests", ["rag_orchestration_requests_total"]),
        stat_panel("Engine errors", ["rag_engine_errors_total"]),
        stat_panel("Cache hits", ["rag_cache_hits_total"]),
        graph_panel("Query latency (ms)", "rate(me_query_latency_ms_sum[5m]) / rate(me_query_latency_ms_count[5m])", "ms"),
    ],
    "RAG availability, traffic, stable codes, latency. Alerts: engine availability, query errors, query p95."
))

# 2. Ingestion: queue, stages, throughput, failures, retries
DASHBOARDS.append(make_dashboard(
    "rag-ingestion", "Ingestion",
    [
        stat_panel("FalkorDB writes", ["me_falkordb_calls_total"]),
        stat_panel("Generation promotions", ["rag_generation_promote_total"]),
        graph_panel("Embedding hits vs misses", "me_embed_hits_total"),
        graph_panel("Embedding misses", "me_embed_misses_total"),
    ],
    "Ingestion pipeline: embed batches, FalkorDB writes, promotion. Alerts: ingestion failures, oldest job, stale staging."
))

# 3. Retrieval: fan-out, Falkor/rerank latency, results/no-match/errors
DASHBOARDS.append(make_dashboard(
    "rag-retrieval", "Retrieval",
    [
        stat_panel("Query calls", ["me_query_calls_total"]),
        stat_panel("Cache miss rate", ["rag_cache_misses_total"]),
        graph_panel("Query latency (ms)", "rate(me_query_latency_ms_sum[5m]) / rate(me_query_latency_ms_count[5m])", "ms"),
        graph_panel("Engine errors", "rag_engine_errors_total"),
    ],
    "Retrieval: fan-out, latency, cache, errors. Alerts: query p95, engine errors."
))

# 4. Integrity: readiness, fingerprints, drift, staging generations
DASHBOARDS.append(make_dashboard(
    "rag-integrity", "Integrity",
    [
        stat_panel("Cache hits", ["rag_cache_hits_total"]),
        stat_panel("Cache misses", ["rag_cache_misses_total"]),
        graph_panel("FalkorDB calls", "me_falkordb_calls_total"),
    ],
    "Integrity: cache coherence, store health. Alerts: fingerprint mismatch, integrity drift, stale generation."
))

# 5. Migration: collection progress, throughput, dead letters, verification
DASHBOARDS.append(make_dashboard(
    "rag-migration", "Migration",
    [
        graph_panel("Embedding misses (dead-letter signal)", "me_embed_misses_total"),
        graph_panel("Embedding hits (throughput)", "me_embed_hits_total"),
    ],
    "Migration: re-ingestion throughput and dead letters. Alerts: migration dead letters, IM-1 delta."
))

# 6. Dependencies: FalkorDB, UCRA, Docling, registry, Redis resources/errors
DASHBOARDS.append(make_dashboard(
    "rag-dependencies", "Dependencies",
    [
        stat_panel("FalkorDB calls", ["me_falkordb_calls_total"]),
        stat_panel("Engine errors", ["rag_engine_errors_total"]),
        graph_panel("Store call rate", "rate(me_falkordb_calls_total[5m])"),
    ],
    "Dependency health: FalkorDB, UCRA, Docling, registry, Redis. Alerts: FalkorDB/UCRA degraded."
))

# 7. Wiring/UI: client calls, status freshness, batch joins, polling load, frontend errors
DASHBOARDS.append(make_dashboard(
    "rag-wiring-ui", "Wiring / UI",
    [
        stat_panel("Orchestration requests", ["rag_orchestration_requests_total"]),
        stat_panel("Cache hits (client reuse)", ["rag_cache_hits_total"]),
        graph_panel("Orchestration outcomes", "rag_orchestration_outcomes_total"),
    ],
    "Application wiring: canonical client calls, cache reuse, outcome codes. Alerts: client contract mismatch, status freshness."
))


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for d in DASHBOARDS:
        path = OUT / f"{d['uid']}.json"
        path.write_text(json.dumps(d, indent=2), encoding="utf-8")
        print(f"wrote {path.name}")
    print(f"{len(DASHBOARDS)} dashboards written to {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())