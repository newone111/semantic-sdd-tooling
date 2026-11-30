#!/usr/bin/env python3
"""Extract gold chunks from FalkorDB for ground-truth query building."""
import json

import redis


def main():
    r = redis.Redis(host="arish-falkordb", port=6379, decode_responses=False)

    # FalkorDB returns: [header_row, data_row, stats_row]
    # data_row is [[val1], [val2], ...] — a single list containing all results
    docs_res = r.execute_command(
        "GRAPH.QUERY",
        "memory_bench_e5_base_q8",
        "MATCH (d:Document) RETURN d.id ORDER BY d.id",
    )
    doc_ids = []
    if len(docs_res) >= 2 and isinstance(docs_res[1], list):
        data_row = docs_res[1]
        for val in data_row:
            if isinstance(val, list) and len(val) == 1:
                raw = val[0]
                if isinstance(raw, bytes):
                    doc_ids.append(raw.decode("utf-8"))
                elif isinstance(raw, str):
                    doc_ids.append(raw)

    print(f"Found {len(doc_ids)} documents")

    gold_data = {}
    for doc_id in sorted(doc_ids):
        safe_id = doc_id.replace("'", "\\'")
        cypher = (
            f"MATCH (d:Document {{id: '{safe_id}'}})"
            "-[:HAS_VERSION]->(v:DocVersion)"
            "-[:CONTAINS]->(c:DocChunk) "
            "RETURN c.chunk_index AS idx, c.raw_text AS text "
            "ORDER BY c.chunk_index LIMIT 5"
        )
        res = r.execute_command("GRAPH.QUERY", "memory_bench_e5_base_q8", cypher)
        chunks = []
        if len(res) >= 2 and isinstance(res[1], list):
            for val in res[1]:
                if not isinstance(val, list) or len(val) != 2:
                    continue
                idx_raw, txt_raw = val[0], val[1]
                try:
                    idx = int(idx_raw) if isinstance(idx_raw, bytes) else int(idx_raw)
                except (ValueError, TypeError):
                    continue
                if isinstance(txt_raw, bytes):
                    txt = txt_raw.decode("utf-8", errors="replace")
                elif isinstance(txt_raw, str):
                    txt = txt_raw
                else:
                    continue
                if txt and len(txt) > 20:
                    chunks.append({"index": idx, "text_preview": txt[:500]})
        gold_data[doc_id] = chunks
        print(f"  {doc_id}: {len(chunks)} sample chunks")
        for c in chunks[:1]:
            preview = c["text_preview"][:150].replace("\n", " ")
            print(f"   [idx={c['index']}] {preview}...")

    out_path = "/tmp/bench_gold_chunks.json"  # noqa: S108 — container-internal
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(gold_data, f, ensure_ascii=False, indent=2)
    print(f"\nSaved {len(gold_data)} docs to {out_path}")


if __name__ == "__main__":
    main()
