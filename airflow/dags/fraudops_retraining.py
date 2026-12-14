"""Manually train an offline candidate from an immutable feature snapshot."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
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
        conf = dag_run.conf or {}
        as_of_day = conf.get('as_of_day')
        if type(as_of_day) is not int or as_of_day < 0:
            raise ValueError('Trigger config requires a nonnegative integer as_of_day')
        register = conf.get('register_challenger', False)
        if type(register) is not bool:
            raise ValueError('register_challenger must be a boolean')
        run_key = hashlib.sha256(dag_run.run_id.encode()).hexdigest()[:24]
        snapshot = Path(os.environ['FRAUDOPS_RETRAIN_SNAPSHOT'])
        output = Path(os.environ['FRAUDOPS_RETRAIN_OUTPUT']) / run_key
        LOGGER.info('dag_run_id=%s as_of_day=%s snapshot=%s output=%s', dag_run.run_id, as_of_day, snapshot, output)
        try:
            result = run_candidate(snapshot, output, as_of_day, candidate_model=conf.get('candidate_model'))
            if register and result.get('comparison', {}).get('approved'):
                from fraudops_retraining_registry import register_challenger

                registration = register_challenger(snapshot, output, Path(os.environ['FRAUDOPS_MODEL_ARTIFACTS']))
                temporary = output / '.registry.json.tmp'
                temporary.write_text(json.dumps(registration, indent=2), encoding='utf-8')
                temporary.replace(output / 'registry.json')
                LOGGER.info('Registered challenger version=%s mlflow_run_id=%s',
                            registration['model_version'], registration['mlflow_run_id'])
        except Exception:
            LOGGER.exception('Retraining failed for run %s', dag_run.run_id)
            raise
        LOGGER.info('dag_run_id=%s status=%s counts=%s', dag_run.run_id, result['status'], result['counts'])
        return {'status': result['status'], 'result_path': str(output / 'result.json'),
                'counts': result['counts']}

    train_candidate()


retraining_dag = fraudops_retraining()
