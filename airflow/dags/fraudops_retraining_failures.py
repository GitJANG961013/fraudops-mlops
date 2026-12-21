"""Failure handling shared by the retraining DAG: cause codes, retry policy and final-failure alerts.

Rules (feedback 12-21 items 7, 9, 11):
- Data and request errors fail immediately; retrying cannot fix them.
- Connection, timeout and other runtime errors keep the task's configured retry.
- Only the final failure of a run sends one alert. A failed alert is logged and never
  changes the task's original failed state.
- Status files and alerts record a cause code, the exception type and the phase.
  They never include the exception message, transaction contents, labels or credentials.
"""

from datetime import datetime, timezone
import importlib
import logging
import os
from pathlib import Path

LOGGER = logging.getLogger(__name__)

# Cause codes written to status.json and to the alert mail.
INPUT_VALIDATION = 'input_validation'   # request, snapshot or schema contract violated
DATA_MISSING = 'data_missing'           # required file or column not found
REQUEST_LOCKED = 'request_locked'       # the same request is already running
DB_UNAVAILABLE = 'db_unavailable'       # MySQL connection or query failure
REGISTRY_UNAVAILABLE = 'registry_unavailable'  # MLflow Tracking/Registry failure
TIMEOUT = 'timeout'
CONNECTION = 'connection'
UNEXPECTED = 'unexpected'

NON_RETRYABLE = {INPUT_VALIDATION, DATA_MISSING}


def classify_error(error):
    """Return a stable cause code for an exception without reading its message."""
    module = type(error).__module__ or ''
    names = {klass.__name__ for klass in type(error).__mro__}
    if 'Timeout' in names and module.startswith('filelock'):
        return REQUEST_LOCKED
    if module.startswith('pymysql') or module.startswith('sqlalchemy'):
        return DB_UNAVAILABLE
    if module.startswith('mlflow'):
        return REGISTRY_UNAVAILABLE
    if 'ScoreError' in names:  # ml/serving/predictor.py: input contract, sample score or bundle hash check failed
        return INPUT_VALIDATION
    if isinstance(error, TimeoutError) or 'AirflowTaskTimeout' in names:
        return TIMEOUT
    if isinstance(error, (FileNotFoundError, NotADirectoryError)):
        return DATA_MISSING
    if isinstance(error, (ConnectionError, OSError)):
        return CONNECTION
    if isinstance(error, (ValueError, TypeError, KeyError, IndexError)):
        return INPUT_VALIDATION
    return UNEXPECTED


def failure_fields(error, phase):
    """Fields stored with a failed status; safe to show to administrators."""
    return {'error_type': type(error).__name__, 'error_code': classify_error(error), 'failed_phase': phase,
            'failed_at': datetime.now(timezone.utc).isoformat(timespec='seconds')}


def _fail_exception():
    try:
        from airflow.sdk.exceptions import AirflowFailException
    except ImportError:  # Airflow 3.1 keeps the class in airflow.exceptions
        from airflow.exceptions import AirflowFailException
    return AirflowFailException


def run_with_retry_policy(phase, function, *args, **kwargs):
    """Run a task body; data errors stop at once, every other error keeps the task retry."""
    try:
        return function(*args, **kwargs)
    except Exception as error:
        code = classify_error(error)
        LOGGER.error('phase=%s error_code=%s error_type=%s retryable=%s',
                     phase, code, type(error).__name__, code not in NON_RETRYABLE)
        if code in NON_RETRYABLE:
            raise _fail_exception()(f'{phase} failed with {code} ({type(error).__name__}); not retried') from error
        raise


def _load_sender():
    """Return backend.smtp_mail.send_mail(*, to, subject, body) shipped in the Airflow runtime image (cf6dce6)."""
    module_name = os.getenv('FRAUDOPS_MAILER_MODULE', 'backend.smtp_mail')
    try:
        return importlib.import_module(module_name).send_mail
    except (ImportError, AttributeError):
        return None


def _original_error(context):
    error = context.get('exception')
    while error is not None and type(error).__name__ == 'AirflowFailException' and error.__cause__ is not None:
        error = error.__cause__
    return error


def _claim_alert(run_id):
    """Create one marker per run so a run sends at most one alert, even if callbacks repeat."""
    root = os.getenv('FRAUDOPS_RETRAIN_OUTPUT')
    if not root:
        return True
    import hashlib

    marker = Path(root) / 'failure-alerts' / f'{hashlib.sha256(run_id.encode()).hexdigest()[:24]}.sent'
    marker.parent.mkdir(parents=True, exist_ok=True)
    try:
        marker.touch(exist_ok=False)
    except FileExistsError:
        return False
    return True


def build_alert(context):
    ti = context['ti']
    dag_run = context['dag_run']
    error = _original_error(context)
    fields = failure_fields(error, ti.task_id) if error is not None else {
        'error_type': 'unknown', 'error_code': UNEXPECTED, 'failed_phase': ti.task_id,
        'failed_at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
    log_url = getattr(ti, 'log_url', None) or '(Airflow 화면에서 확인)'
    subject = f'[FraudOps 파이프라인 장애] {ti.dag_id} 최종 실패 · {fields["error_code"]}'
    body = '\n'.join([
        '재학습 DAG가 자동 재시도 후 최종 실패했습니다.',
        f'DAG ID: {ti.dag_id}',
        f'Run ID: {dag_run.run_id}',
        f'실패 작업: {ti.task_id}',
        f'원인 코드: {fields["error_code"]}',
        f'오류 종류: {fields["error_type"]}',
        f'실패 시각(UTC): {fields["failed_at"]}',
        f'로그: {log_url}',
        '',
        '조치 후 같은 요청으로 다시 실행하면 저장된 조회 결과를 재사용합니다.',
    ])
    return subject, body


def notify_final_failure(context):
    """Task on_failure_callback. Airflow calls it only after the last retry has failed."""
    try:
        run_id = context['dag_run'].run_id
        recipient = os.getenv('FRAUDOPS_ALERT_EMAIL_TO')
        send_mail = _load_sender()
        if not recipient or send_mail is None:
            LOGGER.warning('alert_not_sent run_id=%s reason=%s', run_id,
                           'recipient_not_configured' if not recipient else 'mailer_not_available')
            return
        if not _claim_alert(run_id):
            LOGGER.info('alert_already_sent run_id=%s', run_id)
            return
        subject, body = build_alert(context)
        send_mail(to=recipient, subject=subject, body=body)
        LOGGER.info('alert_sent run_id=%s task=%s', run_id, context['ti'].task_id)
    except Exception as error:  # an alert failure must not mask the original task failure
        LOGGER.error('alert_failed error_type=%s', type(error).__name__)
