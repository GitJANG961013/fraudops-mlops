"""Apply the FraudOps local stack to the Docker Desktop Kubernetes context."""

import argparse
import base64
import json
import os
from pathlib import Path
from secrets import token_urlsafe
import subprocess
from urllib.error import URLError
from urllib.request import urlopen


DIRECTORY = Path(__file__).resolve().parent
ROOT = DIRECTORY.parents[1]
LOCAL_WORKSPACE = Path(os.environ.get('FRAUDOPS_LOCAL_WORKSPACE', ROOT))
STATE = LOCAL_WORKSPACE / '.venv/fraudops-integration-state'
STAGING = LOCAL_WORKSPACE / '.venv/fraudops-retraining-staging'
NAMESPACE = 'fraudops-local'
KUBE = ['kubectl', '--context', 'docker-desktop']
NAMESPACED = [*KUBE, '--namespace', NAMESPACE]
KIND_IMAGES = ('fraudops-backend:kube-ha-local', 'fraudops-frontend:integrated-8b6b809',
               'fraudops-airflow-kube:integrated-8b6b809')


def kubectl(*arguments, **kwargs):
    return subprocess.run([*NAMESPACED, *arguments], check=True, **kwargs)


def load_kind_images():
    nodes = json.loads(kubectl('get', 'nodes', '-o', 'json', capture_output=True, text=True).stdout)['items']
    for node in nodes:
        name = node['metadata']['name']
        platform = 'linux/' + node['status']['nodeInfo']['architecture']
        subprocess.run(['docker', 'container', 'inspect', name], check=True, stdout=subprocess.DEVNULL)
        with subprocess.Popen(['docker', 'image', 'save', '--platform', platform, *KIND_IMAGES],
                              stdout=subprocess.PIPE) as archive:
            try:
                subprocess.run(['docker', 'exec', '-i', name, 'ctr', '--namespace', 'k8s.io', 'images',
                                'import', '--platform', platform, '--no-unpack', '-'], stdin=archive.stdout, check=True)
            finally:
                archive.stdout.close()
            if archive.wait():
                raise RuntimeError(f'Could not export the FraudOps images for {name}')


def read_env(path, prefix):
    return {key: value.strip('"') for line in path.read_text(encoding='utf-8-sig').splitlines()
            if '=' in line for key, value in [line.split('=', 1)] if key.startswith(prefix)}


def apply_object(kind, name, values):
    resource = {'apiVersion': 'v1', 'kind': kind,
                'metadata': {'name': name, 'namespace': NAMESPACE}, 'data': values}
    if kind == 'Secret':
        resource['type'] = 'Opaque'
        resource['data'] = {k: base64.b64encode(v.encode()).decode('ascii') for k, v in values.items()}
    kubectl('apply', '--server-side', '-f', '-', input=json.dumps(resource), text=True)


def configure_redis():
    existing = kubectl('get', 'secret', 'fraudops-redis-auth', '--ignore-not-found',
                       '-o', 'jsonpath={.data.password}', capture_output=True, text=True).stdout.strip()
    password = base64.b64decode(existing).decode('ascii') if existing else token_urlsafe(32)
    apply_object('Secret', 'fraudops-redis-auth', {
        'password': password,
        'redis.conf': f'bind 0.0.0.0\nprotected-mode yes\nrequirepass {password}\nsave ""\nappendonly no\n',
    })


def configure(rollout_env=None, airflow_api=None):
    ui = json.loads((STATE / 'local-access.json').read_text(encoding='utf-8'))
    database = json.loads((STATE / 'local-db.json').read_text(encoding='utf-8'))
    backend = {'FRAUDOPS_DB_USER': database['username'], 'FRAUDOPS_DB_PASSWORD': database['password'],
               'LOCAL_ADMIN_USERNAME': ui['username'], 'LOCAL_ADMIN_PASSWORD': ui['password']}
    smtp = LOCAL_WORKSPACE / '.venv/fraudops-email-smtp.env'
    smtp_settings = read_env(smtp, 'FRAUDOPS_SMTP_')
    backend.update(smtp_settings)
    backend.update(read_env(smtp, 'FRAUDOPS_EMAIL_DEMO_ADDRESS'))
    airflow_smtp = {key: smtp_settings[key] for key in
                    ('FRAUDOPS_SMTP_FROM', 'FRAUDOPS_SMTP_USER', 'FRAUDOPS_SMTP_PASSWORD')}
    recipient = read_env(smtp, 'FRAUDOPS_ALERT_EMAIL_TO').get('FRAUDOPS_ALERT_EMAIL_TO', '').strip()
    if recipient:
        airflow_smtp['FRAUDOPS_ALERT_EMAIL_TO'] = recipient
    payment = {'FRAUDOPS_PG_KEY': ui['payment_test_key'], 'FRAUDOPS_EMAIL_DEMO_TOKEN': ui['email_demo_token']}

    # The workload can start as soon as its manifest is applied. Refresh its
    # bootstrap scripts and connection settings before creating new Pods.
    namespace = {'apiVersion': 'v1', 'kind': 'Namespace', 'metadata': {'name': NAMESPACE}}
    kubectl('apply', '-f', '-', input=json.dumps(namespace), text=True)
    configure_redis()
    for name, values in {
        'fraudops-backend-config': backend,
        'fraudops-payment-test': payment,
        'fraudops-mlflow-reader': read_env(STAGING / 'backend-reader.env', 'MLFLOW_TRACKING_'),
        'fraudops-mlflow-airflow': read_env(STAGING / 'kyeongho-airflow.env', 'MLFLOW_TRACKING_'),
        'fraudops-airflow-db': read_env(LOCAL_WORKSPACE / '.venv/fraudops-airflow-state/mysql.env', 'FRAUDOPS_DB_'),
        'fraudops-airflow-smtp': airflow_smtp,
    }.items():
        apply_object('Secret', name, values)
    apply_object('ConfigMap', 'fraudops-bootstrap', {
        name: (DIRECTORY / name).read_text(encoding='utf-8')
        for name in ('backend-launch.py', 'fetch-model-bundle.py', 'smtp-relay.py')
    })
    apply_object('ConfigMap', 'fraudops-local-ca', {
        'mlflow.pem': (STAGING / 'mlflow-test-ca.pem').read_text(encoding='ascii'),
        'smtp.pem': (LOCAL_WORKSPACE / '.venv/fraudops-team-email-demo/demo-cert.pem').read_text(encoding='ascii'),
    })
    if airflow_api is not None:
        apply_object('Secret', 'fraudops-airflow-api', airflow_api)
    if rollout_env is not None:
        writer = read_env(rollout_env, 'MLFLOW_TRACKING_')
        if not writer.get('MLFLOW_TRACKING_URI'):
            raise ValueError('The rollout environment must include MLFLOW_TRACKING_URI')
        apply_object('Secret', 'fraudops-mlflow-rollout-writer', writer)
    kubectl('apply', '-f', str(DIRECTORY / 'local-stack.yaml'))
    if rollout_env is not None:
        kubectl('apply', '-f', str(DIRECTORY / 'model-rollout.yaml'))
    if rollout_env is not None or airflow_api is not None:
        # The API reads these settings at process startup.
        kubectl('rollout', 'restart', 'deployment/fraudops-backend')


def seed_replay(data):
    target = '/app/ieee-fraud-detection/train_transaction.csv'
    probe = kubectl('exec', 'deployment/fraudops-frontend', '--', 'sh', '-c',
                    f'test -f {target} && wc -c < {target} || true', capture_output=True, text=True)
    if probe.stdout.strip() == str(data.stat().st_size):
        return
    with data.open('rb') as source:
        kubectl('exec', '-i', 'deployment/fraudops-frontend', '--', 'sh', '-c',
                f'cat > {target}.tmp && mv {target}.tmp {target}', stdin=source)


def port_forward(service, local, remote, probe):
    try:
        with urlopen(f'http://127.0.0.1:{local}{probe}', timeout=2):
            return
    except URLError:
        pass
    flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    with (STATE / f'kube-{service}.log').open('a', encoding='utf-8') as log:
        subprocess.Popen([*NAMESPACED, 'port-forward', '--address', '127.0.0.1', f'service/{service}',
                          f'{local}:{remote}'], stdout=log, stderr=subprocess.STDOUT, creationflags=flags)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--load-kind-images', action='store_true',
                        help='Import local Docker images into visible Docker Desktop kind nodes before deploying.')
    parser.add_argument('--model-rollout-mlflow-env', type=Path,
                        help='Enable model transitions with a dedicated MLflow alias writer environment file.')
    parser.add_argument('--airflow-api-env', type=Path,
                        help='Load the FastAPI Airflow connection settings from a private environment file.')
    args = parser.parse_args()
    replay_data = LOCAL_WORKSPACE / 'database/train_transaction.csv'
    if not replay_data.is_file() or not replay_data.stat().st_size:
        parser.error(f'Replay data is required. Place a nonempty train_transaction.csv at {replay_data}')
    airflow_api = None
    if args.airflow_api_env is not None:
        values = read_env(args.airflow_api_env, 'FRAUDOPS_AIRFLOW_')
        keys = ('FRAUDOPS_AIRFLOW_URL', 'FRAUDOPS_AIRFLOW_USERNAME', 'FRAUDOPS_AIRFLOW_PASSWORD')
        if any(not values.get(key) for key in keys):
            parser.error('--airflow-api-env requires FRAUDOPS_AIRFLOW_URL, USERNAME and PASSWORD settings')
        airflow_api = {key: values[key] for key in keys}
    subprocess.run([*KUBE, 'wait', 'node', '--all', '--for=condition=Ready', '--timeout=45s'], check=True)
    if args.load_kind_images:
        load_kind_images()
    configure(args.model_rollout_mlflow_env, airflow_api)
    if args.model_rollout_mlflow_env is not None:
        kubectl('rollout', 'status', 'deployment/fraudops-model-rollout', '--timeout=120s')
    for service in ('fraudops-redis', 'fraudops-backend', 'fraudops-frontend', 'fraudops-airflow'):
        kubectl('rollout', 'status', f'deployment/{service}', '--timeout=240s')
    seed_replay(replay_data)
    port_forward('fraudops-frontend', 5175, 5173, '/')
    port_forward('fraudops-airflow', 8082, 8080, '/api/v2/monitor/health')
    print('Frontend: http://localhost:5175/ | Airflow: http://127.0.0.1:8082/')


if __name__ == '__main__':
    main()
