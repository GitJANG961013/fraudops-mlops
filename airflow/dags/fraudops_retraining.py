"""Manually train an offline candidate from an immutable feature snapshot."""

from datetime import datetime, timedelta, timezone
import hashlib
import logging
import os
from pathlib import Path

from airflow.sdk import dag, get_current_context, task

from fraudops_retraining_candidate import run_candidate

LOGGER = logging.getLogger(__name__)


@dag(
    dag_id='fraudops_retraining',
    start_date=datetime(2026, 12, 11, tzinfo=timezone.utc),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    tags=['fraudops', 'retraining'],
)
def fraudops_retraining():
    @task(retries=1, retry_delay=timedelta(minutes=1))
    def train_candidate():
        dag_run = get_current_context()['dag_run']
        as_of_day = (dag_run.conf or {}).get('as_of_day')
        if type(as_of_day) is not int or as_of_day < 0:
            raise ValueError('Trigger config requires a nonnegative integer as_of_day')
        run_key = hashlib.sha256(dag_run.run_id.encode()).hexdigest()[:24]
        snapshot = Path(os.environ['FRAUDOPS_RETRAIN_SNAPSHOT'])
        output = Path(os.environ['FRAUDOPS_RETRAIN_OUTPUT']) / run_key
        LOGGER.info('dag_run_id=%s as_of_day=%s snapshot=%s output=%s', dag_run.run_id, as_of_day, snapshot, output)
        try:
            result = run_candidate(snapshot, output, as_of_day)
        except Exception:
            LOGGER.exception('Retraining failed for run %s', dag_run.run_id)
            raise
        LOGGER.info('dag_run_id=%s status=%s counts=%s', dag_run.run_id, result['status'], result['counts'])
        return {'status': result['status'], 'result_path': str(output / 'result.json'),
                'counts': result['counts']}

    train_candidate()


retraining_dag = fraudops_retraining()
