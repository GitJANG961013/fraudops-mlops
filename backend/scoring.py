import logging
import math
import sys
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from threading import BoundedSemaphore

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class Score:
    value: Decimal | None
    version: str
    reason: str


class DemoScorer:
    def score(self, amount, features):
        return Score(min(amount, Decimal(100)) / 100, "demo", "SCORED")


class MLflowScorer:
    def __init__(self, tracking_uri, artifact_dir, timeout=3):
        self.tracking_uri = tracking_uri
        self.artifact_dir = artifact_dir
        self.timeout = timeout
        self.version = "unresolved"
        self.model = None
        self.feature_builder = None
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.slot = BoundedSemaphore(1)

    def close(self):
        self.worker.shutdown(wait=False, cancel_futures=True)

    def _load(self):
        import pickle

        import mlflow
        import mlflow.lightgbm
        from mlflow import MlflowClient

        mlflow.set_tracking_uri(self.tracking_uri)
        client = MlflowClient(tracking_uri=self.tracking_uri)
        version = client.get_model_version_by_alias("fraud-model", "champion").version
        self.version = str(version)
        # The training job pickles the class under preprocessing.features.
        ml_path = str(Path(__file__).resolve().parents[1] / "ml")
        if ml_path not in sys.path:
            sys.path.insert(0, ml_path)
        with (self.artifact_dir / self.version / "feature_builder.pkl").open("rb") as artifact:
            builder = pickle.load(artifact)
        model = mlflow.lightgbm.load_model(f"models:/fraud-model/{self.version}")
        if list(model.feature_name_) != list(builder.feature_names):
            raise ValueError("Model and preprocessor feature contracts differ")
        self.feature_builder = builder
        self.model = model

    def _predict(self, amount, features):
        import pandas as pd

        if self.model is None:
            try:
                self._load()
            except Exception as error:
                LOGGER.warning("model_load_failed version=%s error_type=%s", self.version, type(error).__name__)
                return Score(None, self.version, "MODEL_LOAD_FAILED")
        try:
            # The caller supplies Silver-format features from the agreed ML contract.
            row = self.feature_builder.transform(pd.DataFrame([{**features, "TransactionAmt": float(amount)}]))
            value = float(self.model.predict_proba(row)[0, 1])
            if not math.isfinite(value) or not 0 <= value <= 1:
                return Score(None, self.version, "INVALID_MODEL_SCORE")
        except Exception as error:
            LOGGER.warning("prediction_failed version=%s error_type=%s", self.version, type(error).__name__)
            return Score(None, self.version, "PREDICTION_FAILED")
        return Score(Decimal(str(value)), self.version, "SCORED")

    def score(self, amount, features):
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
