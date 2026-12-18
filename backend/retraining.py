import json
import logging
import os
from datetime import UTC, datetime
from typing import Annotated
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

from fastapi import HTTPException
from pydantic import BaseModel, Field, StringConstraints

from backend.drift import DriftReport


LOGGER = logging.getLogger(__name__)
DAG_PATH = "/api/v2/dags/fraudops_retraining"
RUNS_PATH = f"{DAG_PATH}/dagRuns"
DRIFT_RUNS_PATH = "/api/v2/dags/fraudops_drift_monitor/dagRuns"
REQUEST_PREFIX = "fraudops-review-"
KEY_PATTERN = r"^[0-9a-f]{32}$"


class RetrainingRequest(BaseModel):
    selected_transaction_ids: Annotated[list[Annotated[int, Field(strict=True, gt=0, le=9007199254740991)]],
                                        Field(min_length=1, max_length=100)]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class AirflowRetraining:
    def __init__(self):
        self.origin = os.getenv("FRAUDOPS_AIRFLOW_URL", "").rstrip("/")
        self.username = os.getenv("FRAUDOPS_AIRFLOW_USERNAME")
        self.password = os.getenv("FRAUDOPS_AIRFLOW_PASSWORD")
        self.opener = build_opener(NoRedirect())

    def _request(self, path, *, token=None, body=None, allowed_status=()):
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = Request(self.origin + path, data=None if body is None else json.dumps(body).encode(),
                          headers=headers)
        try:
            with self.opener.open(request, timeout=4) as response:
                data = json.load(response)
            if not isinstance(data, dict):
                raise ValueError("Invalid Airflow response")
            return data
        except HTTPError as error:
            error.close()
            if error.code in allowed_status:
                return None
            LOGGER.warning("Airflow API returned HTTP %s", error.code)
        except (URLError, OSError, ValueError) as error:
            LOGGER.warning("Airflow API unavailable: %s", type(error).__name__)
        raise HTTPException(503, "Airflow API unavailable")

    def _token(self):
        if not (self.origin and self.username and self.password):
            raise HTTPException(503, "Airflow API is not configured")
        data = self._request("/auth/token", body={"username": self.username, "password": self.password})
        token = data.get("access_token")
        if not isinstance(token, str) or not token:
            raise HTTPException(503, "Airflow did not issue an access token")
        return token

    def submit(self, key, payload, validate_selection):
        token = self._token()
        run_id = REQUEST_PREFIX + key
        path = f"{RUNS_PATH}/{run_id}"
        selection = sorted(set(payload.selected_transaction_ids))
        details = {"request_id": run_id, "selected_transaction_ids": selection, "reason": payload.reason}
        run = self._request(path, token=token, allowed_status=(404,))
        if run is None:
            validate_selection(selection)
            if self._request(DAG_PATH, token=token).get("is_paused"):
                raise HTTPException(503, "Airflow retraining DAG is paused")
            request = {**details, "as_of_time": datetime.now(UTC).isoformat()}
            run = self._request(RUNS_PATH, token=token, allowed_status=(409,), body={
                "dag_run_id": run_id, "logical_date": None,
                "conf": {"service_request": request, "candidate_model": "both"},
            })
        if run is None:
            run = self._request(path, token=token)
        saved = (run.get("conf") or {}).get("service_request") or {}
        if any(saved.get(field) != value for field, value in details.items()):
            raise HTTPException(409, "Retraining request key already has a different payload")
        return self._summary(run)

    def list_runs(self):
        token = self._token()
        data = self._request(RUNS_PATH + "?limit=20&order_by=-id&run_id_pattern=fraudops-review-%25", token=token)
        return {"items": [self._summary(run) for run in data["dag_runs"]
                          if run["dag_run_id"].startswith(REQUEST_PREFIX)]}

    def get_run(self, key):
        token = self._token()
        path = f"{RUNS_PATH}/{REQUEST_PREFIX}{key}"
        run = self._request(path, token=token, allowed_status=(404,))
        if run is None:
            raise HTTPException(404, "Retraining request not found")
        summary = self._summary(run)
        if summary["state"] in {"success", "failed"}:
            try:
                value = self._final_result(path, token)
            except ValueError:
                LOGGER.warning("Airflow returned a non-JSON retraining result")
                value = None
            if isinstance(value, dict):
                comparison = value.get("comparison")
                comparison = comparison if isinstance(comparison, dict) and comparison else None
                result = {
                    "state": value.get("state"), "reason": value.get("reason"),
                    "counts": value.get("counts"), "missing": value.get("missing"),
                    "recommended_candidate": comparison.get("selected") if comparison else None,
                    "comparison": comparison,
                }
                context = value.get("comparison_context")
                if comparison and isinstance(context, dict):
                    result["comparison_context"] = context
                summary["result"] = result
        return summary

    def get_drift_report(self):
        token = self._token()
        data = self._request(DRIFT_RUNS_PATH + "?limit=10&order_by=-id", token=token, allowed_status=(404,))
        runs = (data or {}).get("dag_runs", [])
        latest = ({"dag_run_id": runs[0]["dag_run_id"], "state": runs[0]["state"]} if runs else None)
        for run in runs:
            if run["state"] != "success":
                continue
            run_id = run["dag_run_id"]
            path = f"{DRIFT_RUNS_PATH}/{quote(run_id, safe='')}"
            try:
                value = self._final_result(path, token)
                if value is None:
                    continue
                report = DriftReport.model_validate(value).model_dump(mode="json")
            except ValueError as error:
                LOGGER.warning("Airflow returned an invalid drift report: %s", type(error).__name__)
                raise HTTPException(502, "Invalid Airflow drift report") from error
            return {"status": "available", "latest_run": latest, "report_run_id": run_id, "report": report}
        return {"status": "awaiting_result", "latest_run": latest, "report_run_id": None, "report": None}

    def _final_result(self, run_path, token):
        entry = self._request(run_path + "/taskInstances/finalize_result/xcomEntries/return_value",
                              token=token, allowed_status=(404,))
        value = (entry or {}).get("value")
        return json.loads(value) if isinstance(value, str) else value

    @staticmethod
    def _summary(run):
        request = (run.get("conf") or {}).get("service_request") or {}
        run_id = run["dag_run_id"]
        return {"key": run_id.removeprefix(REQUEST_PREFIX), "request_id": request.get("request_id"),
                "dag_run_id": run_id, "state": run["state"], "reason": request.get("reason"),
                "as_of_time": request.get("as_of_time")}
