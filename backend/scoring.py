import logging
import math
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from dataclasses import dataclass
from decimal import Decimal
from threading import BoundedSemaphore, Lock

LOGGER = logging.getLogger(__name__)
REVIEW_CATEGORY_FIELDS = ("id_31", "DeviceInfo", "id_33", "id_30", "card1")


@dataclass(frozen=True)
class Score:
    value: Decimal | None
    version: str
    reason: str
    review_reasons: tuple[str, ...] = ()


def new_category_reasons(frame, feature_builder) -> tuple[str, ...]:
    reasons = []
    for field in REVIEW_CATEGORY_FIELDS:
        if field not in frame or not frame[field].notna().iat[0]:
            continue
        value = frame[field].iat[0]
        if isinstance(value, str) and not value.strip():
            continue
        maps = feature_builder.freq_maps if field == "card1" else feature_builder.cat_maps
        known = maps.get(field)
        if known and value not in known:
            reasons.append(f"NEW_CATEGORY:{field}={value}")
    return tuple(reasons)


class DemoScorer:
    def score(self, amount, features, *, currency="USD"):
        return Score(min(amount, Decimal(100)) / 100, "demo", "SCORED")


class MLflowScorer:
    def __init__(self, tracking_uri, artifact_dir, timeout=3, *, pinned_version=None, model_uri=None):
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("Model timeout must be a positive number of seconds")
        self.tracking_uri = tracking_uri
        self.artifact_dir = artifact_dir
        self.model_uri = model_uri
        self.pinned_version = pinned_version
        self.timeout = timeout
        self.version = "unresolved"
        self.predictor = None
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.slot = BoundedSemaphore(1)
        self.registry_worker = ThreadPoolExecutor(max_workers=1)
        self.registry_lock = Lock()
        self.registry_lookup = None

    def close(self):
        self.worker.shutdown(wait=False, cancel_futures=True)
        self.registry_worker.shutdown(wait=False, cancel_futures=True)

    def load(self):
        from ml.serving.predictor import FraudPredictor

        if self.pinned_version is not None:
            version = self.pinned_version
        else:
            version = self._registry_version()
        self.version = str(version)
        predictor = FraudPredictor.load(self.version, artifacts_root=str(self.artifact_dir), model_uri=self.model_uri)
        if predictor.meta.get("algorithm") == "xgboost":
            model_features = getattr(predictor.model, "feature_names_in_", None)
        else:
            model_features = predictor.model.feature_name_
        if model_features is None or list(model_features) != list(predictor.fb.feature_names):
            raise ValueError("Model and preprocessor feature contracts differ")
        verification = predictor.self_check()
        self.predictor = predictor
        return verification

    def _registry_version(self, alias="champion"):
        import mlflow
        from mlflow import MlflowClient

        mlflow.set_tracking_uri(self.tracking_uri)
        client = MlflowClient(tracking_uri=self.tracking_uri)
        return client.get_model_version_by_alias("fraud-model", alias).version

    def _registry_versions(self):
        versions = {}
        for alias in ("champion", "challenger"):
            try:
                versions[alias] = str(self._registry_version(alias))
            except Exception as error:
                if alias != "challenger" or getattr(error, "error_code", None) not in {
                    "INVALID_PARAMETER_VALUE", "RESOURCE_DOES_NOT_EXIST",
                }:
                    LOGGER.warning("model_registry_unavailable alias=%s error_type=%s", alias, type(error).__name__)
        return versions

    def model_info(self):
        from socket import gethostname

        predictor = self.predictor
        serving = None
        if predictor is not None:
            meta = predictor.meta
            serving = {
                "instance": gethostname(),
                "version": predictor.model_version,
                "algorithm": meta.get("algorithm"),
                "feature_count": len(predictor.fb.feature_names),
                "trained_at": meta.get("trained_at"),
                "validation_ap": (meta.get("valid_metrics") or {}).get("pr_auc"),
                "validation_period": meta.get("fixed_validation_set"),
            }
        try:
            with self.registry_lock:
                if self.registry_lookup is None or self.registry_lookup.done():
                    self.registry_lookup = self.registry_worker.submit(self._registry_versions)
                lookup = self.registry_lookup
            versions = lookup.result(timeout=2)
        except Exception as error:
            LOGGER.warning("model_registry_unavailable error_type=%s", type(error).__name__)
            versions = {}
        return {"model_name": "fraud-model", "registry_version": versions.get("champion"),
                "challenger_version": versions.get("challenger"), "serving": serving}

    def _predict(self, amount, features):
        if self.predictor is None:
            try:
                self.load()
            except Exception as error:
                LOGGER.warning("model_load_failed version=%s error_type=%s", self.version, type(error).__name__)
                return Score(None, self.version, "MODEL_LOAD_FAILED")
        try:
            from ml.serving.predictor import to_frame

            frame = to_frame([{**features, "TransactionAmt": float(amount)}], self.predictor.schema)
            inputs = self.predictor.fb.transform(frame)
            value = float(self.predictor.model.predict_proba(inputs)[0, 1])
            if not math.isfinite(value) or not 0 <= value <= 1:
                return Score(None, self.version, "INVALID_MODEL_SCORE")
        except Exception as error:
            LOGGER.warning("prediction_failed version=%s error_type=%s", self.version, type(error).__name__)
            return Score(None, self.version, "PREDICTION_FAILED")
        try:
            review_reasons = new_category_reasons(frame, self.predictor.fb)
        except Exception as error:
            LOGGER.warning("review_detection_failed version=%s error_type=%s", self.version, type(error).__name__)
            review_reasons = ()
        return Score(Decimal(str(value)), self.version, "SCORED", review_reasons)

    def score(self, amount, features, *, currency="USD"):
        if currency != "USD":
            return Score(None, self.version, "MODEL_CURRENCY_UNSUPPORTED")
        if not self.slot.acquire(blocking=False):
            return Score(None, self.version, "MODEL_BUSY")
        try:
            future = self.worker.submit(self._predict, amount, features)
        except RuntimeError:
            self.slot.release()
            return Score(None, self.version, "MODEL_UNAVAILABLE")
        future.add_done_callback(lambda _: self.slot.release())
        try:
            return future.result(timeout=self.timeout)
        except TimeoutError:
            return Score(None, self.version, "PREDICTION_TIMEOUT")
        except Exception as error:
            LOGGER.warning("prediction_unavailable version=%s error_type=%s", self.version, type(error).__name__)
            return Score(None, self.version, "MODEL_UNAVAILABLE")
