"""Verify the requested MLflow version and list serving files without printing credentials."""

import json
import os
from datetime import datetime, timezone
from urllib.parse import urlsplit

import requests

endpoint = os.environ['MLFLOW_TRACKING_URI'].rstrip('/')
url = urlsplit(endpoint)
if (url.scheme != 'https' or not url.hostname or url.username or url.password
        or url.path or url.query or url.fragment):
    raise SystemExit('Set MLFLOW_TRACKING_URI to the HTTPS origin of the team test endpoint')

session = requests.Session()
session.trust_env = False
session.auth = (os.environ['MLFLOW_TRACKING_USERNAME'], os.environ['MLFLOW_TRACKING_PASSWORD'])
session.verify = os.environ['MLFLOW_TRACKING_SERVER_CERT_PATH']
report = {'checked_at_utc': datetime.now(timezone.utc).isoformat(),
          'target': 'models:/fraud-model/1', 'stage': 'model-version'}

try:
    response = session.get(endpoint + '/api/2.0/mlflow/model-versions/get',
                           params={'name': 'fraud-model', 'version': '1'},
                           timeout=(5, 10), allow_redirects=False)
    report['version_http_status'] = response.status_code
    response.raise_for_status()
    version = response.json()['model_version']
    if (version['name'], str(version['version'])) != ('fraud-model', '1'):
        raise ValueError('Unexpected model version')
    report.update(mlflow_run_id=version['run_id'], stage='serving-list')
    response = session.get(endpoint + '/api/2.0/mlflow/artifacts/list',
                           params={'run_id': version['run_id'], 'path': 'serving'},
                           timeout=(5, 10), allow_redirects=False)
    report['serving_http_status'] = response.status_code
    response.raise_for_status()
    report['serving_files'] = [item['path'] for item in response.json().get('files', [])]
    report['stage'] = 'complete'
except (requests.RequestException, KeyError, ValueError) as exc:
    report['error_type'] = type(exc).__name__
finally:
    session.close()

print(json.dumps(report, indent=2))
