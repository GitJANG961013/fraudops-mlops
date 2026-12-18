from argparse import ArgumentParser
from contextlib import ExitStack, contextmanager
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import subprocess
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[2]
LOCAL_WORKSPACE = Path(os.environ.get('FRAUDOPS_LOCAL_WORKSPACE', ROOT))
KUBE = ['kubectl', '--context', 'docker-desktop', '-n', 'fraudops-local']
ORIGIN = 'http://127.0.0.1:5175'


def kubectl(*args):
    return subprocess.check_output([*KUBE, *args], text=True)


def request(url, *, payload=None, headers=None):
    data = None if payload is None else json.dumps(payload).encode()
    req = Request(url, data=data, headers={'Content-Type': 'application/json', **(headers or {})})
    try:
        with urlopen(req, timeout=8) as response:
            body = response.read()
            return response.status, response.headers, json.loads(body) if body else None
    except HTTPError as error:
        body = json.loads(error.read()) if error.code == 422 else {}
        detail = body.get('detail', [])
        fields = [(item['loc'], item['type']) for item in detail] if isinstance(detail, list) else []
        return error.code, error.headers, fields


@contextmanager
def forward(pod, port):
    process = subprocess.Popen([*KUBE, 'port-forward', '--address', '127.0.0.1', f'pod/{pod}',
                                f'{port}:8000'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f'http://127.0.0.1:{port}'
    try:
        for _ in range(30):
            if process.poll() is not None:
                raise RuntimeError(f'Port forward failed for {pod}')
            try:
                if request(url + '/health')[0] == 200:
                    break
            except URLError:
                sleep(0.3)
        else:
            raise RuntimeError(f'Port forward timeout for {pod}')
        yield url
    finally:
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=10)


def available_pods():
    result = json.loads(kubectl('get', 'pods', '-l', 'app=fraudops-backend', '-o', 'json'))
    return sorted(item['metadata']['name'] for item in result['items']
                  if not item['metadata'].get('deletionTimestamp') and
                  any(c['type'] == 'Ready' and c['status'] == 'True' for c in item['status'].get('conditions', [])))


def main():
    parser = ArgumentParser()
    parser.add_argument('--failover', action='store_true')
    args = parser.parse_args()
    pod_a, pod_b = available_pods()
    local = json.loads((LOCAL_WORKSPACE / '.venv/fraudops-integration-state/local-access.json').read_text(encoding='utf-8'))
    login = {key: local[key] for key in ('username', 'password')}
    with ExitStack() as stack:
        a = stack.enter_context(forward(pod_a, 18001))
        b = stack.enter_context(forward(pod_b, 18002))
        models = [request(base + '/health/model') for base in (a, b)]
        assert all(status == 200 for status, _, _ in models)
        assert models[0][2] == models[1][2] and str(models[0][2]['model_version']) == '1', models
        print('Both pods serve model v1 with matching self-check:', models[0][2], flush=True)

        status, headers, _ = request(a + '/admin/login', payload=login, headers={'Origin': ORIGIN})
        assert status == 200, f'Login on pod A returned {status}'
        cookie = SimpleCookie(headers['Set-Cookie'])['fraudops_admin_session']
        session = {'Cookie': f'{cookie.key}={cookie.value}', 'Origin': ORIGIN}
        assert request(b + '/admin/dashboard', headers=session)[0] == 200
        print('Admin session issued on pod A is usable on pod B.', flush=True)

        features = json.loads((ROOT / 'ml/serving/examples/request_no_identity.json').read_text())
        amount = round(features.pop('TransactionAmt'), 6)
        features.pop('TransactionID', None)
        features = {key: int(value) if isinstance(value, bool) else value for key, value in features.items()}
        txn_payload = {'amount': amount, 'currency': 'USD', 'features': features}
        txn_headers = {'X-API-Key': local['payment_test_key'],
                       'Authorization': f"Bearer {local['email_demo_token']}",
                       'Idempotency-Key': uuid4().hex}
        transactions = [request(base + '/transactions', payload=txn_payload, headers=txn_headers)
                        for base in (a, b)]
        assert all(status == 200 for status, _, _ in transactions), [(status, data) for status, _, data in transactions]
        first, repeat = (result[2] for result in transactions)
        assert first == repeat and first['model_version'] == '1' and first['risk_score'] is not None
        print('Payment through A and B reuses transaction ID, model v1, and the scored decision.', flush=True)

        if args.failover:
            assert request(ORIGIN + '/api/admin/me', headers=session)[0] == 200
            print(kubectl('delete', 'pod', pod_a, '--wait=false').strip(), flush=True)
            deadline = monotonic() + 35
            while monotonic() < deadline:
                if available_pods() == [pod_b]:
                    assert request(ORIGIN + '/api/admin/me', headers=session)[0] == 200
                    code, _, result = request(ORIGIN + '/pay/transactions', payload=txn_payload,
                                              headers={'Idempotency-Key': txn_headers['Idempotency-Key']})
                    assert code == 200 and result == first
                    print('Frontend service preserved admin session and payment response with pod B alone.', flush=True)
                    code, _, fresh = request(ORIGIN + '/pay/transactions', payload=txn_payload,
                                             headers={'Idempotency-Key': uuid4().hex})
                    assert code == 200 and fresh['transaction_id'] != first['transaction_id']
                    assert fresh['model_version'] == '1' and fresh['risk_score'] is not None
                    assert fresh['risk_score'] == first['risk_score'] and fresh['status'] == first['status']
                    print(f"New payment scored with pod B alone: version={fresh['model_version']}, "
                          f"risk_score={fresh['risk_score']}, decision={fresh['status']}.", flush=True)
                    break
                sleep(0.5)
            else:
                raise RuntimeError('Could not observe the single remaining ready backend endpoint')
            print(kubectl('rollout', 'status', 'deployment/fraudops-backend', '--timeout=150s').strip(), flush=True)
            assert len(available_pods()) == 2 and pod_a not in available_pods()
            print('Deployment recovered to two ready backend pods.', flush=True)

        assert request(b + '/admin/logout', payload={}, headers=session)[0] == 204
        assert request(b + '/admin/me', headers=session)[0] == 401
        if not args.failover:
            assert request(a + '/admin/me', headers=session)[0] == 401
        print('Logout revokes the shared admin session.', flush=True)


if __name__ == '__main__':
    main()
