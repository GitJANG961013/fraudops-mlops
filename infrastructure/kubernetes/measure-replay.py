"""Measure the local Kubernetes payment path using the existing replay API."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from math import ceil
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4


ORIGIN = "http://127.0.0.1:5175"
PAYMENT_PATH = "/pay/transactions"


def replay_rows(query):
    with urlopen(f"{ORIGIN}/replay-rows?{query}", timeout=60) as response:
        return json.load(response)["items"]


def payment(row, run_id):
    request = Request(
        ORIGIN + PAYMENT_PATH,
        data=json.dumps({"amount": row["amount"], "currency": "USD", "features": row["features"]}).encode(),
        headers={"Content-Type": "application/json", "Idempotency-Key": f"{run_id}-{row['source_id']}"},
    )
    started = perf_counter()
    try:
        with urlopen(request, timeout=25) as response:
            body = json.load(response)
            http_status = response.status
    except HTTPError as error:
        body = {}
        http_status = error.code
        error.close()
    except (URLError, TimeoutError):
        body = {}
        http_status = None
    return {
        "source_id": row["source_id"], "label": row["label"], "http_status": http_status,
        "latency_ms": round((perf_counter() - started) * 1000, 2),
        **{key: body.get(key) for key in ("transaction_id", "status", "reason", "risk_score", "model_version")},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-ms", type=float, help="Optional comparison value for reporting overages")
    args = parser.parse_args()
    if args.reference_ms is not None and args.reference_ms <= 0:
        parser.error("--reference-ms must be positive")

    normal = [row for row in replay_rows("limit=200&offset=0") if row["label"] == 0]
    fraud = replay_rows("only=fraud&limit=20&offset=0")
    if len(normal) < 85 or len(fraud) < 20:
        raise SystemExit("Replay source does not have enough rows for this measurement.")
    run_id = f"kube-replay-{uuid4().hex[:12]}"
    for row in normal[:5]:
        result = payment(row, run_id)
        if result["http_status"] != 200 or result["model_version"] in (None, "demo") or result["risk_score"] is None:
            raise SystemExit(f"Warm-up did not return a scored payment: {result}")

    started_at = datetime.now(timezone.utc)
    started = perf_counter()
    results = [
        payment(row, run_id)
        for index, suspicious in enumerate(fraud)
        for row in [*normal[5 + index * 4:9 + index * 4], suspicious]
    ]
    successful = sorted(row["latency_ms"] for row in results if row["http_status"] == 200)
    print(json.dumps({
        "run_id": run_id, "started_at_utc": started_at.isoformat(), "path": PAYMENT_PATH,
        "requests": len(results), "warm_up_requests": 5, "concurrency": 1,
        "elapsed_seconds": round(perf_counter() - started, 3),
        "input_labels": dict(Counter(row["label"] for row in results)),
        "http_statuses": dict(Counter(row["http_status"] for row in results)),
        "decisions": dict(Counter(row["status"] for row in results)),
        "p95_success_ms": successful[ceil(len(successful) * .95) - 1] if successful else None,
        "reference_ms": args.reference_ms,
        "results": results,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
