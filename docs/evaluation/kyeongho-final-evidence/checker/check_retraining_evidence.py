"""Read-only consistency checks for finalized service_request evidence (stdlib only)."""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

TASKS = ("fetch_transactions", "check_data", "choose_training_path",
         "train_candidate", "skip_training", "finalize_result")
CURRENT_LIMITS = {"new_confirmed": 10000, "train_fraud": 300}
HISTORICAL_LIMITS = {"new_confirmed": 10000, "new_fraud": 300}


def validate(status, run=None, expected_pending_id=None):
    checks, pending = [], []

    def check(name, valid, explanation):
        checks.append({"check": name, "passed": bool(valid), "meaning": explanation})

    if not isinstance(status, dict):
        return {"outcome": "failed", "checks": [{"check": "status_object", "passed": False,
                "meaning": "status.json must be an object"}], "pending": []}

    request_id = status.get("request_id")
    run_ids = status.get("dag_run_ids")
    check("request_id", isinstance(request_id, str) and bool(request_id.strip()),
          "A nonempty backend request identifier is recorded")
    check("run_ids", isinstance(run_ids, list) and bool(run_ids)
          and all(isinstance(i, str) and bool(i.strip()) for i in run_ids),
          "At least one DAG Run ID is recorded")
    state = status.get("state")
    check("final_business_state", state in ("skipped", "completed"),
          "This checker accepts finalized skip/comparison results, not running/failed snapshots")
    counts, required, missing = (status.get(k) for k in ("counts", "required", "missing"))
    historical = (isinstance(required, dict) and set(required) == set(HISTORICAL_LIMITS)
                  and not (isinstance(counts, dict) and "train_fraud" in counts))
    limits = HISTORICAL_LIMITS if historical else CURRENT_LIMITS
    count_fields = set(limits) | {"train_rows", "new_fraud"}
    count_valid = isinstance(counts, dict) and all(
        type(counts.get(k)) is int and counts[k] >= 0 for k in count_fields)
    check("nonnegative_integer_counts", count_valid, "Counts must be nonnegative integers")
    gate_ok = False
    if count_valid:
        ordered = counts["new_fraud"] <= counts["new_confirmed"] <= counts["train_rows"]
        if not historical:
            ordered = ordered and counts["new_fraud"] <= counts["train_fraud"] <= counts["train_rows"]
        check("count_order", ordered, "New fraud is bounded by new labels and all training fraud")
        gate_ok = all(counts[k] >= v for k, v in limits.items())
    check("agreed_limits", required == limits,
          "The thresholds match the current or historical result contract")
    check("missing_counts", count_valid and isinstance(missing, dict) and all(
        type(missing.get(k)) is int and missing[k] == max(0, v - counts[k])
        for k, v in limits.items()), "Missing counts agree with counts and agreed limits")
    selection = status.get("selection")
    included = selection.get("included_transaction_ids") if isinstance(selection, dict) else None
    excluded = selection.get("excluded_transactions") if isinstance(selection, dict) else None
    included_ok = isinstance(included, list) and all(type(i) is int and i > 0 for i in included)
    excluded_ok = isinstance(excluded, list) and all(isinstance(e, dict)
        and type(e.get("transaction_id")) is int and e["transaction_id"] > 0
        and isinstance(e.get("reason"), str) and bool(e["reason"].strip()) for e in excluded)
    check("selection_format", included_ok and excluded_ok,
          "Included IDs and excluded IDs with reasons are recorded")
    if included_ok and excluded_ok:
        excluded_ids = [e["transaction_id"] for e in excluded]
        check("selection_unique_disjoint", len(included) == len(set(included))
              and len(excluded_ids) == len(set(excluded_ids)) and not set(included) & set(excluded_ids),
              "Selected service IDs occur once and are not both included and excluded")
        check("selection_total", type(selection.get("selected_count")) is int
              and selection["selected_count"] == len(included) + len(excluded),
              "Included and excluded counts cover the selected IDs")
    if expected_pending_id is not None:
        check("pending_transaction", included_ok and excluded_ok
              and expected_pending_id not in included and any(
                  e["transaction_id"] == expected_pending_id and e["reason"] == "label_pending"
                  for e in excluded), "The specified service transaction was excluded as label_pending")
    if state == "skipped":
        reason = status.get("reason")
        consistent_reason = count_valid and (
            (reason == "skipped_insufficient_labels" and not gate_ok)
            or (reason == "no_eligible_selected_transactions" and gate_ok and included == []))
        check("skip_reason", consistent_reason, "Skip reason agrees with the gate and selection")
        check("skip_has_no_comparison", status.get("comparison") is None,
              "A skipped result does not claim a completed candidate comparison")
    elif state == "completed":
        check("training_gate", count_valid and gate_ok and included_ok and bool(included),
              "Completed training requires sufficient labels and at least one eligible selected ID")
        comparison = status.get("comparison")
        check("comparison_decision", isinstance(comparison, dict)
              and type(comparison.get("approved")) is bool,
              "Comparison states whether approval passed; completed alone is not approval")
        check("candidate_result_path", isinstance(status.get("result_path"), str)
              and bool(status["result_path"].strip()), "Candidate result location is recorded")
        pending.append("Recompute approval from original metrics and verify the candidate bundle separately")
    if run is None:
        pending.append("Latest six-task Airflow state evidence has not been supplied")
    else:
        valid_run = isinstance(run, dict)
        run_id = run.get("dag_run_id") if valid_run else None
        check("same_run", bool(run_id) and isinstance(run_ids, list) and run_id in run_ids,
              "Task-state evidence belongs to the same recorded DAG Run ID")
        check("dag_success", valid_run and run.get("dag_state") == "success",
              "The finalized business result belongs to a successful DAG run")
        task_states = run.get("task_states") if valid_run else None
        states_present = isinstance(task_states, dict) and all(k in task_states for k in TASKS)
        check("six_tasks_present", states_present, "All six tasks of the latest DAG are recorded")
        if states_present:
            expected = {k: "success" for k in TASKS}
            expected["train_candidate" if state == "skipped" else "skip_training"] = "skipped"
            check("branch_states", all(task_states[k] == expected[k] for k in TASKS),
                  "Only the selected branch runs and finalize_result succeeds")
    failed = any(not c["passed"] for c in checks)
    return {"outcome": "failed" if failed else ("incomplete" if pending else "passed"),
            "request_id": request_id, "business_state": state,
            "eligibility_policy": "historical_new_fraud" if historical else "total_training_fraud",
            "declared_evidence_source": status.get("evidence_source"),
            "checks": checks, "pending": pending,
            "scope": "JSON consistency only; no DB/API/UI/network connection or model scoring. "
                     "Declared provenance and task states are not independently authenticated. "
                     "Passing is not proof of deployment, rollback, alert receipt or model quality."}


def read_document(path):
    raw = path.read_bytes()
    return json.loads(raw.decode("utf-8-sig")), hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--status", type=Path, required=True)
    parser.add_argument("--run", type=Path)
    parser.add_argument("--run-key", help="Select a run object, e.g. service, from a summary JSON")
    parser.add_argument("--expect-unconfirmed-id", type=int)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    input_paths = {args.status.resolve()}
    if args.run:
        input_paths.add(args.run.resolve())
    if args.output.resolve() in input_paths:
        parser.error("--output must not overwrite an input evidence file")
    inputs = {}
    try:
        status, digest = read_document(args.status)
        inputs["status"] = {"filename": args.status.name, "sha256": digest}
        run = None
        if args.run:
            run, digest = read_document(args.run)
            inputs["run"] = {"filename": args.run.name, "sha256": digest, "key": args.run_key}
            if args.run_key:
                run = run[args.run_key]
        elif args.run_key:
            raise ValueError("--run-key requires --run")
        report = validate(status, run, args.expect_unconfirmed_id)
    except (OSError, ValueError, KeyError, TypeError):
        report = {"outcome": "failed", "checks": [{"check": "read_input",
            "passed": False, "meaning": "Missing/malformed JSON or invalid run key"}], "pending": []}
    report.update(checked_at=datetime.now(timezone.utc).isoformat(), inputs=inputs)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"outcome": report["outcome"], "checks": len(report["checks"]),
                      "failed": sum(not c["passed"] for c in report["checks"]),
                      "pending": len(report["pending"])}, ensure_ascii=False))
    return {"passed": 0, "failed": 1, "incomplete": 2}[report["outcome"]]


if __name__ == "__main__":
    raise SystemExit(main())
