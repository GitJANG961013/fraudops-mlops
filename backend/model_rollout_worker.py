"""Reconcile model transitions outside the Deployment being rolled out."""

import json
import logging
import ssl
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from time import monotonic, sleep
from urllib.request import Request, urlopen

from sqlalchemy import text

from backend.model_rollout import next_transition, previous_version, record
from backend.storage import mysql_engine


LOG = logging.getLogger(__name__)
MODEL = "fraud-model"
NAMESPACE = "fraudops-local"
ANNOTATION = "fraudops/model-version"
SERVICE_ACCOUNT = Path("/var/run/secrets/kubernetes.io/serviceaccount")
DEPLOYMENT_URL = (f"https://kubernetes.default.svc/apis/apps/v1/namespaces/{NAMESPACE}"
                  "/deployments/fraudops-backend")
ENDPOINTS_URL = f"https://kubernetes.default.svc/api/v1/namespaces/{NAMESPACE}/endpoints/fraudops-backend"


class ReleaseError(Exception):
    """A stable code safe to include in administrator history."""


class Deployment:
    def __init__(self):
        self.tls = ssl.create_default_context(cafile=str(SERVICE_ACCOUNT / "ca.crt"))

    def request(self, patch=None, *, url=DEPLOYMENT_URL):
        token = (SERVICE_ACCOUNT / "token").read_text().strip()
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        if patch is not None:
            headers["Content-Type"] = "application/merge-patch+json"
        request = Request(url, headers=headers,
                          data=json.dumps(patch).encode() if patch is not None else None,
                          method="PATCH" if patch is not None else "GET")
        with urlopen(request, context=self.tls, timeout=6) as response:
            return json.load(response)

    @staticmethod
    def version(data):
        template = data["spec"]["template"]
        api = next(container for container in template["spec"]["containers"] if container["name"] == "api")
        bundle = next(container for container in template["spec"]["initContainers"] if container["name"] == "reference-bundle")
        if not all(any(env["name"] == "FRAUDOPS_DEPLOYED_MODEL_VERSION" and
                       env.get("valueFrom", {}).get("fieldRef", {}).get("fieldPath") == f"metadata.annotations['{ANNOTATION}']"
                       for env in container["env"]) for container in (api, bundle)):
            raise ReleaseError("deployment_not_configured")
        fallback = next(env["value"] for env in api["env"] if env["name"] == "FRAUDOPS_REFERENCE_VERSION")
        return template["metadata"].get("annotations", {}).get(ANNOTATION) or fallback

    @staticmethod
    def ready(data):
        status, spec = data.get("status", {}), data["spec"]
        count = spec.get("replicas", 1)
        return (count > 0 and status.get("observedGeneration", 0) >= data["metadata"]["generation"] and
                all(status.get(field, 0) == count for field in ("replicas", "updatedReplicas", "availableReplicas")))

    def roll(self, expected, target):
        data = self.request()
        current = self.version(data)
        if current == target:
            return
        if current != expected:
            raise ReleaseError("deployment_version_changed")
        self.request({"metadata": {"resourceVersion": data["metadata"]["resourceVersion"]},
                      "spec": {"template": {"metadata": {"annotations": {ANNOTATION: target}}}}})

    def verified(self, data, target):
        if not self.ready(data):
            return False
        subsets = self.request(url=ENDPOINTS_URL).get("subsets", ())
        addresses = {address["ip"] for subset in subsets for address in subset.get("addresses", ())}
        if len(addresses) != data["spec"].get("replicas", 1):
            return False
        for address in addresses:
            connection = HTTPConnection(address, 8000, timeout=2)
            try:
                connection.request("GET", "/health/model")
                response = connection.getresponse()
                if response.status != 200 or str(json.loads(response.read(8192)).get("model_version")) != target:
                    return False
            except (OSError, ValueError, HTTPException):
                return False
            finally:
                connection.close()
        return True

    def wait(self, target):
        end = monotonic() + 210
        while monotonic() < end:
            data = self.request()
            if self.version(data) != target:
                raise ReleaseError("deployment_version_changed")
            if self.verified(data, target):
                return
            sleep(3)
        raise ReleaseError("rollout_timeout")


def alias(registry, name="champion"):
    return str(registry.get_model_version_by_alias(MODEL, name).version)


def prepare(db, row, deployment, registry):
    current = row["expected_version"]
    running = deployment.request()
    if deployment.version(running) != current or alias(registry) != current or not deployment.verified(running, current):
        raise ReleaseError("operating_version_changed_or_unready")
    if row["action"] == "rollback":
        target = previous_version(db, current)
        if target is None:
            raise ReleaseError("no_previous_version")
    else:
        try:
            candidate = registry.get_model_version_by_alias(MODEL, "challenger")
        except Exception as error:
            if getattr(error, "error_code", None) in {"INVALID_PARAMETER_VALUE", "RESOURCE_DOES_NOT_EXIST"}:
                raise ReleaseError("candidate_not_verified") from error
            raise
        target = row["requested_version"]
        if str(candidate.version) != target or candidate.status != "READY" or not candidate.tags.get("fraudops_run_key"):
            raise ReleaseError("candidate_not_verified")
    record(db, row["id"], state="running", previous_version=current, target_version=target)
    return current, target


def advance(db, row, deployment, registry):
    key = row["id"]
    current, target = row["previous_version"], row["target_version"]
    if row["state"] == "queued":
        try:
            current, target = prepare(db, row, deployment, registry)
        except ReleaseError as error:
            record(db, key, state="rejected", error=str(error))
            return
    if row["state"] != "restoring":
        try:
            if alias(registry) not in (current, target):
                raise ReleaseError("registry_version_changed")
            deployment.roll(current, target)
            deployment.wait(target)
            live_alias = alias(registry)
            if live_alias == current:
                registry.set_registered_model_alias(MODEL, "champion", target)
            elif live_alias != target:
                raise ReleaseError("registry_version_changed")
            if alias(registry) != target:
                raise ReleaseError("registry_update_unconfirmed")
        except Exception as error:
            reason = str(error) if isinstance(error, ReleaseError) else "transition_failed"
            LOG.warning("Transition %s failed (%s)", key, type(error).__name__)
            record(db, key, state="restoring", error=reason)
        else:
            record(db, key, state="applied", error=None)
            return
    # Persisted recovery runs before any subsequent requests, including after a worker restart.
    live_alias = alias(registry)
    if live_alias not in (current, target):
        raise ReleaseError("registry_version_changed")
    deployment.roll(target, current)
    deployment.wait(current)
    if live_alias == target:
        if alias(registry) != target:
            raise ReleaseError("registry_version_changed")
        registry.set_registered_model_alias(MODEL, "champion", current)
    if alias(registry) != current:
        raise ReleaseError("registry_restore_unconfirmed")
    record(db, key, state="failed")


def main():
    from mlflow import MlflowClient

    logging.basicConfig(level=logging.INFO)
    engine, deployment, registry = mysql_engine(), Deployment(), MlflowClient()
    lock = text("SELECT GET_LOCK('fraudops.model-rollout', 0)")
    release = text("SELECT RELEASE_LOCK('fraudops.model-rollout')")
    while True:
        try:
            with engine.connect() as db:
                if db.scalar(lock) == 1:
                    try:
                        pending = next_transition(db)
                        if pending is not None:
                            advance(db, pending, deployment, registry)
                    finally:
                        db.scalar(release)
        except Exception as error:
            LOG.warning("Model rollout worker will retry (%s)", type(error).__name__)
        sleep(5)


if __name__ == "__main__":
    main()
