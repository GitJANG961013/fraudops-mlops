import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import pandas as pd

base = Path('/handoff')
snapshot = base / 'team-gold-v1-comparison'
if not snapshot.exists():
    shutil.copytree(base / 'team-gold', snapshot)
    ref = pd.read_csv('/downloads/v1_scores_day162-182.csv', dtype={'TransactionID': 'string'})
    labels = pd.read_parquet(snapshot / 'validation.parquet')
    labels.TransactionID = labels.TransactionID.astype('string')
    assert not ref.TransactionID.duplicated().any()
    assert set(labels.TransactionID) == set(ref.TransactionID)
    aligned = ref.set_index('TransactionID').loc[labels.TransactionID]
    assert (aligned.isFraud.to_numpy() == labels.isFraud.to_numpy()).all()
    assert (aligned.day.to_numpy() == labels.day.to_numpy()).all()
    ref.rename(columns={'v1_score':'risk_score'})[['TransactionID','risk_score']].to_csv(snapshot/'reference_scores.csv',index=False)
    meta = dict(kind='verified_v1_export', model_version='1', as_of_day=302,
                validation_sha256=hashlib.file_digest((snapshot/'validation.parquet').open('rb'),'sha256').hexdigest())
    (snapshot/'reference.json').write_text(json.dumps(meta),encoding='utf-8')
os.environ.update(FRAUDOPS_RETRAIN_SNAPSHOT=str(snapshot), FRAUDOPS_RETRAIN_OUTPUT='/handoff/v1-dag-runs',
                  FRAUDOPS_ML_SOURCE='/team/ml', AIRFLOW__CORE__LOAD_EXAMPLES='false')
subprocess.run(['airflow','db','migrate'],check=True)
subprocess.run(['airflow','dags','test','fraudops_retraining','2026-12-14', '--conf',json.dumps({'as_of_day':302,'candidate_model':'lightgbm'})],check=True)
for result in (base/'v1-dag-runs').glob('*/result.json'):
    report=json.loads(result.read_text())
    assert report['comparison']['approved']
    shutil.copyfile(result,'/results/result-v1-dag.json')
    print('VERIFIED_DAG_RESULT', result, report['comparison']['reason'],flush=True)
