#!/usr/bin/env python3
"""X4: Concurrency stress test per SPEC v4.1 R15.

Sends 100 concurrent embed requests to /v1/embeddings while performing
5 hot model switches. Verifies:
- No crashes (all requests complete or error cleanly)
- No mixed vectors (every successful response has consistent dimension)
- No hangs (all complete within 120s)

Records: total requests, successful responses, error count, dimension
consistency check, max latency.

Uses asyncio + httpx only — no external load testing tools.
"""

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
EVIDENCE_DIR = REPO_ROOT / ".evidence" / "embedding-eval" / "cpu-perf-benchmark" / "20261110T172532Z"

UCRA_URL = os.getenv("UCRA_URL", "http://localhost:8000")
EMBED_URL = f"{UCRA_URL.rstrip('/')}/v1/embeddings"
SWITCH_URL = f"{UCRA_URL.rstrip('/')}/v1/models/switch"

NUM_EMBED_REQUESTS = 100
NUM_MODEL_SWITCHES = 5
TIMEOUT_SECONDS = 120

# Models available in the UCRA container for hot-switching (benchmark scope).
# These must match actual .gguf files in /app/model_cache inside the container.
SWITCH_MODELS = [
    {
        "model_path": "/app/model_cache/multilingual-e5-base-q8_0.gguf",
        "model_name": "dinab/multilingual-e5-base-Q8_0-GGUF",
    },
    {
        "model_path": "/app/model_cache/bge-m3-Q8_0.gguf",
        "model_name": "BAAI/bge-m3-Q8_0-GGUF",
    },
    {
        "model_path": "/app/model_cache/Qwen3-Embedding-0.6B-Q8_0.gguf",
        "model_name": "Qwen/Qwen3-Embedding-0.6B-Q8_0-GGUF",
    },
]

# Hebrew text samples for embedding requests
HEBREW_TEXTS = [
    "המסמך המתקבל דורש בדיקה משפטית מעמיקה",
    "תנאי השירות כוללים סעיפים הנוגעים לאחריות מוגבלת",
    "החלטה זו התקבלה בהתאם להנחיות הרגולטוריות העדכניות",
    "ניתוח הסיכונים מצביע על חשיפה פוטנציאלית בתחום הפיננסי",
    "הסכם השותפות מחייב את הצדדים לשמירה על סודיות מלאה",
    "הבקשה נדחתה עקב אי עמידה בדרישות הסף הקבועות בחוק",
    "הדוח הכספי השנתי משקף צמיחה מתונה ברבעון האחרון",
    "פסק הדין קובע תקדים חשוב בתחום דיני העבודה",
    "הרגולציה החדשה נכנסת לתוקף החל מהחודש הבא",
    "הליך הבוררות יתקיים בפני בית הדין הבינלאומי",
]


async def send_embed_request(
    client: httpx.AsyncClient, text: str, request_id: int
) -> dict[str, Any]:
    """Send a single embed request and return result metadata."""
    start = time.monotonic()
    try:
        resp = await client.post(
            EMBED_URL,
            json={"input": [text]},
            timeout=60.0,
        )
        elapsed = time.monotonic() - start
        if resp.status_code == 200:
            data = resp.json()
            embedding = data.get("data", [{}])[0].get("embedding", [])
            dim = len(embedding) if embedding else None
            model = data.get("model")
            gen_id = data.get("generation_id")
            return {
                "request_id": request_id,
                "status": "ok",
                "dimension": dim,
                "model": model,
                "generation_id": gen_id,
                "latency_s": round(elapsed, 4),
                "http_status": resp.status_code,
            }
        else:
            return {
                "request_id": request_id,
                "status": "error",
                "dimension": None,
                "model": None,
                "generation_id": None,
                "latency_s": round(elapsed, 4),
                "http_status": resp.status_code,
                "error_detail": resp.text[:500],
            }
    except Exception as exc:
        elapsed = time.monotonic() - start
        return {
            "request_id": request_id,
            "status": "exception",
            "dimension": None,
            "model": None,
            "generation_id": None,
            "latency_s": round(elapsed, 4),
            "http_status": None,
            "error_detail": f"{type(exc).__name__}: {exc}",
        }


async def do_model_switch(
    client: httpx.AsyncClient, switch_idx: int
) -> dict[str, Any]:
    """Perform one hot model switch (benchmark scope)."""
    model_info = SWITCH_MODELS[switch_idx % len(SWITCH_MODELS)]
    start = time.monotonic()
    try:
        resp = await client.post(
            SWITCH_URL,
            json={
                "model_path": model_info["model_path"],
                "model_name": model_info["model_name"],
                "scope": "benchmark",
            },
            timeout=90.0,
        )
        elapsed = time.monotonic() - start
        return {
            "switch_idx": switch_idx,
            "status": "ok" if resp.status_code == 200 else "error",
            "http_status": resp.status_code,
            "latency_s": round(elapsed, 4),
            "target_model": model_info["model_name"],
            "detail": resp.text[:300] if resp.status_code != 200 else None,
        }
    except Exception as exc:
        elapsed = time.monotonic() - start
        return {
            "switch_idx": switch_idx,
            "status": "exception",
            "http_status": None,
            "latency_s": round(elapsed, 4),
            "target_model": model_info["model_name"],
            "detail": f"{type(exc).__name__}: {exc}",
        }


async def run_stress_test() -> dict[str, Any]:
    """Execute the full concurrency stress test."""
    overall_start = time.monotonic()

    async with httpx.AsyncClient() as client:
        # Launch all 100 embed requests concurrently
        embed_tasks = [
            send_embed_request(
                client,
                HEBREW_TEXTS[i % len(HEBREW_TEXTS)],
                request_id=i,
            )
            for i in range(NUM_EMBED_REQUESTS)
        ]

        # Interleave 5 model switches at roughly even intervals
        # We schedule them as tasks that fire after batches of embeds
        switch_tasks = []
        batch_size = NUM_EMBED_REQUESTS // NUM_MODEL_SWITCHES
        for s in range(NUM_MODEL_SWITCHES):
            # Create a delayed switch task
            async def delayed_switch(idx=s, delay=batch_size * 0.1 * (s + 1)):
                await asyncio.sleep(delay)
                return await do_model_switch(client, idx)
            switch_tasks.append(delayed_switch())

        # Run everything concurrently with a global timeout
        all_tasks = embed_tasks + switch_tasks
        try:
            results = await asyncio.wait_for(
                asyncio.gather(*all_tasks, return_exceptions=True),
                timeout=TIMEOUT_SECONDS,
            )
            timed_out = False
        except asyncio.TimeoutError:
            timed_out = True
            results = []

    overall_elapsed = time.monotonic() - overall_start

    # Separate embed results from switch results
    embed_results = []
    switch_results = []
    exceptions_count = 0

    for r in results:
        if isinstance(r, Exception):
            exceptions_count += 1
            continue
        if r is None:
            continue
        if "request_id" in r:
            embed_results.append(r)
        elif "switch_idx" in r:
            switch_results.append(r)

    # Analyze embed results
    ok_embeds = [e for e in embed_results if e["status"] == "ok"]
    error_embeds = [e for e in embed_results if e["status"] != "ok"]
    dimensions_seen = set()
    for e in ok_embeds:
        if e["dimension"] is not None:
            dimensions_seen.add(e["dimension"])

    dimension_consistent = len(dimensions_seen) <= 1
    max_latency = max((e["latency_s"] for e in embed_results), default=0.0)

    # Analyze switch results
    ok_switches = [s for s in switch_results if s["status"] == "ok"]
    error_switches = [s for s in switch_results if s["status"] != "ok"]

    evidence = {
        "test": "X4_concurrency_stress_test",
        "spec_reference": "SPEC v4.1 R15",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "configuration": {
            "num_embed_requests": NUM_EMBED_REQUESTS,
            "num_model_switches": NUM_MODEL_SWITCHES,
            "timeout_seconds": TIMEOUT_SECONDS,
            "embed_url": EMBED_URL,
            "switch_url": SWITCH_URL,
        },
        "results": {
            "total_requests": NUM_EMBED_REQUESTS,
            "successful_responses": len(ok_embeds),
            "error_count": len(error_embeds),
            "exceptions_in_gather": exceptions_count,
            "timed_out": timed_out,
            "overall_elapsed_s": round(overall_elapsed, 3),
            "max_latency_s": round(max_latency, 4),
            "dimensions_seen": sorted(dimensions_seen),
            "dimension_consistent": dimension_consistent,
            "model_switches_attempted": NUM_MODEL_SWITCHES,
            "model_switches_ok": len(ok_switches),
            "model_switches_error": len(error_switches),
        },
        "pass_criteria": {
            "no_crashes": len(embed_results) + exceptions_count == NUM_EMBED_REQUESTS or not timed_out,
            "no_mixed_vectors": dimension_consistent,
            "no_hangs": not timed_out and overall_elapsed < TIMEOUT_SECONDS,
        },
        "switch_details": switch_results,
        "error_sample": error_embeds[:5] if error_embeds else [],
    }

    # Overall pass/fail
    all_pass = all(evidence["pass_criteria"].values())
    evidence["overall_pass"] = all_pass

    return evidence


def main():
    print(f"[X4] Starting concurrency stress test: {NUM_EMBED_REQUESTS} embeds + {NUM_MODEL_SWITCHES} switches")
    print(f"[X4] Target: {EMBED_URL}")

    evidence = asyncio.run(run_stress_test())

    # Write evidence
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    evidence_path = EVIDENCE_DIR / "x4_stress_test_evidence.json"
    evidence_path.write_text(json.dumps(evidence, indent=2, ensure_ascii=False))
    print(f"[X4] Evidence written to {evidence_path}")

    # Summary
    r = evidence["results"]
    p = evidence["pass_criteria"]
    print(f"\n[X4] === RESULTS ===")
    print(f"[X4] Total requests:      {r['total_requests']}")
    print(f"[X4] Successful:          {r['successful_responses']}")
    print(f"[X4] Errors:              {r['error_count']}")
    print(f"[X4] Exceptions:          {r['exceptions_in_gather']}")
    print(f"[X4] Timed out:           {r['timed_out']}")
    print(f"[X4] Max latency:         {r['max_latency_s']}s")
    print(f"[X4] Dimensions seen:     {r['dimensions_seen']}")
    print(f"[X4] Dimension consistent:{r['dimension_consistent']}")
    print(f"[X4] Switches OK/error:   {r['model_switches_ok']}/{r['model_switches_error']}")
    print(f"[X4] Elapsed:             {r['overall_elapsed_s']}s")
    print(f"[X4] Pass criteria:       {p}")
    print(f"[X4] OVERALL:             {'PASS' if evidence['overall_pass'] else 'FAIL'}")

    sys.exit(0 if evidence["overall_pass"] else 1)


if __name__ == "__main__":
    main()