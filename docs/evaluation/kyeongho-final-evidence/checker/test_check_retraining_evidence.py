"""Contract checks using reviewed evidence and deliberately inconsistent copies."""
import copy
import json
from pathlib import Path
import unittest
from check_retraining_evidence import validate

BASE = Path(__file__).resolve().parent


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


class EvidenceCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.status = load(BASE / "historical-fixture-status.json")
        cls.dag_run = load(BASE.parent.parent / "kyeongho-day04-evidence/dag-branch-summary.json")["service"]

    def assert_failed_check(self, report, name):
        self.assertEqual(report["outcome"], "failed")
        self.assertTrue(any(c["check"] == name and not c["passed"] for c in report["checks"]))

    def test_reviewed_local_six_task_skip(self):
        self.assertEqual(validate(self.status, self.dag_run, 4)["outcome"], "passed")

    def test_backend_old_evidence_remains_incomplete(self):
        old = load(BASE / "mysql-transaction-4-status.json")
        result = validate(old, expected_pending_id=4)
        self.assertEqual(result["outcome"], "incomplete")
        self.assertTrue(all(c["passed"] for c in result["checks"]))

    def test_wrong_missing_count_rejected(self):
        status = copy.deepcopy(self.status)
        status["missing"]["new_fraud"] = 0
        self.assert_failed_check(validate(status, self.dag_run), "missing_counts")

    def test_current_policy_counts_historical_fraud_in_training_set(self):
        status = copy.deepcopy(self.status)
        status.update(state="completed", counts={"new_confirmed": 10000, "new_fraud": 50,
                      "train_fraud": 300, "train_rows": 10250},
                      required={"new_confirmed": 10000, "train_fraud": 300},
                      missing={"new_confirmed": 0, "train_fraud": 0},
                      selection={"included_transaction_ids": [1], "excluded_transactions": [],
                                 "selected_count": 1}, comparison={"approved": True}, result_path="result.json")
        report = validate(status)
        self.assertEqual(report["eligibility_policy"], "total_training_fraud")
        self.assertEqual(report["outcome"], "incomplete")
        self.assertTrue(all(check["passed"] for check in report["checks"]))
        status["counts"]["train_fraud"] = 299
        self.assert_failed_check(validate(status), "training_gate")

    def test_different_execution_rejected(self):
        run = copy.deepcopy(self.dag_run)
        run["dag_run_id"] = "another-run"
        self.assert_failed_check(validate(self.status, run), "same_run")

    def test_training_in_skip_branch_rejected(self):
        run = copy.deepcopy(self.dag_run)
        run["task_states"]["train_candidate"] = "success"
        self.assert_failed_check(validate(self.status, run), "branch_states")

    def test_pending_transaction_cannot_be_included(self):
        status = copy.deepcopy(self.status)
        status["selection"]["included_transaction_ids"] = [4]
        self.assert_failed_check(validate(status, self.dag_run, 4), "pending_transaction")

    def test_count_boolean_rejected(self):
        status = copy.deepcopy(self.status)
        status["counts"]["new_fraud"] = True
        self.assert_failed_check(validate(status, self.dag_run), "nonnegative_integer_counts")

    def test_changed_threshold_rejected(self):
        status = copy.deepcopy(self.status)
        status["required"]["new_confirmed"] = 10
        self.assert_failed_check(validate(status, self.dag_run), "agreed_limits")

    def test_completed_is_not_automatically_approved(self):
        status = copy.deepcopy(self.status)
        status.update(state="completed", reason="candidate_compared",
                      counts={"new_confirmed": 10000, "new_fraud": 300, "train_rows": 11000},
                      missing={"new_confirmed": 0, "new_fraud": 0},
                      selection={"included_transaction_ids": [5], "excluded_transactions": [], "selected_count": 1},
                      comparison={"approved": False}, result_path="candidate/result.json")
        run = copy.deepcopy(self.dag_run)
        run["task_states"].update(train_candidate="success", skip_training="skipped")
        result = validate(status, run)
        self.assertEqual(result["outcome"], "incomplete")
        self.assertTrue(all(c["passed"] for c in result["checks"]))
        del status["comparison"]
        self.assert_failed_check(validate(status, run), "comparison_decision")

    def test_no_selection_skip_requires_sufficient_counts(self):
        status = copy.deepcopy(self.status)
        status["reason"] = "no_eligible_selected_transactions"
        self.assert_failed_check(validate(status, self.dag_run), "skip_reason")

    def test_malformed_objects_return_failed(self):
        for value in ([], None, "not-an-object", {}):
            with self.subTest(value=value):
                self.assertEqual(validate(value)["outcome"], "failed")


if __name__ == "__main__":
    unittest.main()
