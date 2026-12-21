"""12-16 로컬 후보 평가(v2 인계 근거)와 12-21 팀 Airflow 재학습 Run의 후보 비교를 항목별로 대조한다.

입력(저장소 안 파일만 읽음)
- docs/evaluation/kyeongho-final-evidence/two-candidate/result.json : 12-16 로컬 Run의 comparison
- infrastructure/kubernetes/evidence/backend-team-retraining-2026-12-21.json : 12-21 팀 Run의
  Airflow finalize_result와 관리자 API 응답(장기욱 기록)

판정
- 문자열·정수·참거짓·목록: 완전히 같아야 같음.
- 실수(AP): 차이가 FLOAT_TOLERANCE 미만이면 같음. 1e-5는 두 후보 선택 AP 차이(약 8.5e-4)와
  승인 조건 최소 AP 향상(0.005)보다 수백 배 작아 순위·승인 판단을 바꿀 수 없는 크기다.

사용(저장소 루트): python docs/evaluation/feedback-round-1/retraining-comparison/compare_with_handoff.py <out.json>
"""
import json
from pathlib import Path
import sys

FLOAT_TOLERANCE = 1e-5
HANDOFF_RUN_ID = 'manual__2026-12-16T00:14:26.806833+00:00'
ROOT = Path(__file__).resolve().parents[4]


def load(relative):
    return json.loads((ROOT / relative).read_text(encoding='utf-8'))


def compare(item, a, b):
    if isinstance(a, float) or isinstance(b, float):
        diff = abs(a - b)
        return {'item': item, 'handoff_2026_12_16': a, 'team_run_2026_12_21': b,
                'abs_diff': diff, 'exact': a == b, 'same': diff < FLOAT_TOLERANCE}
    return {'item': item, 'handoff_2026_12_16': a, 'team_run_2026_12_21': b,
            'abs_diff': None, 'exact': a == b, 'same': a == b}


def main(out_path):
    old = load('docs/evaluation/kyeongho-final-evidence/two-candidate/result.json')['comparison']
    team = load('infrastructure/kubernetes/evidence/backend-team-retraining-2026-12-21.json')
    new = team['airflow']['finalize_result']['comparison']
    api = team['response']['result']['comparison']

    checks = [compare(key, old[key], new[key])
              for key in ('decision', 'selected', 'ranking', 'approved', 'reference_version', 'champion_pr_auc')]
    for key in ('fraud_below_71', 'normal_blocked', 'pass_requests'):
        checks.append(compare(f'reference.{key}', old['reference'][key], new['reference'][key]))
    for model in ('lightgbm', 'xgboost'):
        a, b = old['candidates'][model], new['candidates'][model]
        for key in ('rank', 'approved', 'selection_ap', 'pr_auc'):
            checks.append(compare(f'{model}.{key}', a[key], b[key]))
        for key in ('fraud_below_71', 'normal_blocked', 'pass_requests'):
            checks.append(compare(f'{model}.{key}', a['policy_counts'][key], b['policy_counts'][key]))
        checks.append(compare(f'{model}.checks_passed',
                              [(c['name'], c['passed']) for c in a['checks']],
                              [(c['name'], c['passed']) for c in b['checks']]))

    margin = new['candidates']['lightgbm']['selection_ap'] - new['candidates']['xgboost']['selection_ap']
    largest = max(c['abs_diff'] for c in checks if c['abs_diff'] is not None)
    out = {
        'handoff_run_id': HANDOFF_RUN_ID,
        'team_run_id': team['airflow']['dag_run_id'],
        'team_run_state': team['airflow']['state'],
        'api_http_status': team['http_status'],
        'api_equals_xcom': api == new,
        'score_policy': new.get('score_policy'),
        'evaluation_rows': new.get('evaluation_rows'),
        'evaluation_fraud': new.get('evaluation_fraud'),
        'float_tolerance': FLOAT_TOLERANCE,
        'largest_float_diff': largest,
        'team_selection_ap_margin_lightgbm_minus_xgboost': margin,
        'all_same': all(c['same'] for c in checks),
        'exact_count': sum(c['exact'] for c in checks),
        'check_count': len(checks),
        'checks': checks,
    }
    Path(out_path).write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    for c in checks:
        print(f"{c['item']:<28} {str(c['handoff_2026_12_16'])[:26]:<27} {str(c['team_run_2026_12_21'])[:26]:<27} "
              f"{c['abs_diff']!s:<24} exact={c['exact']} same={c['same']}")
    print(f"same {sum(c['same'] for c in checks)}/{len(checks)} (exact {out['exact_count']}), "
          f"largest float diff {largest:.2e}, selection AP margin {margin:.6f}, api_equals_xcom {out['api_equals_xcom']}")
    return 0 if out['all_same'] and out['api_equals_xcom'] else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1]))
