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
        if 'service_request' in conf:
            if conf.get('register_challenger', False):
                raise ValueError('Service requests currently return comparison results for backend review')
            if 'admin_request' in conf:
                raise ValueError('Choose service_request or admin_request')
            from fraudops_retraining_service import run_service_request

            return run_service_request(conf['service_request'], Path(os.environ['FRAUDOPS_RETRAIN_OUTPUT']),
                run_id=dag_run.run_id, candidate_model=conf.get('candidate_model'))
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
            if 'admin_request' in conf:
                from fraudops_retraining_admin import run_admin_request

                admin_status = run_admin_request(snapshot, Path(os.environ['FRAUDOPS_RETRAIN_OUTPUT']),
                    conf['admin_request'], as_of_day, run_id=dag_run.run_id,
                    candidate_model=conf.get('candidate_model'))
                if 'result_path' not in admin_status:
                    return admin_status
                output = Path(admin_status['result_path']).parent
                result = json.loads((output / 'result.json').read_text(encoding='utf-8'))
            else:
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
        response = {'status': result['status'], 'result_path': str(output / 'result.json'),
                    'counts': result['counts']}
        if 'admin_request' in conf:
            response.update(request_id=admin_status['request_id'], status_path=admin_status['status_path'],
                            state=admin_status['state'], selection=admin_status['selection'])
        return response

    train_candidate()


retraining_dag = fraudops_retraining()
