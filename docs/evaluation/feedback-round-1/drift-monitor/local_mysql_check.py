"""감시 DAG 로컬 통합 점검용 데이터와 독립 기대값 (MySQL 8.0, 팀 스키마 003·015 그대로).

두 묶음을 서로 겹치지 않는 기간에 넣는다.
- A 시험 DB 모양: 12-11~12-18 v1 16건·v2 2건, 12-19~12-21 v1 100건, 라벨 없음 → 값은 보이고 판정 보류.
- B 판정 경로: 11-23~11-30 기준 1,200건, 11-30~12-07 비교 1,200건(v1). 금액만 로그 척도로 0.4 표준편차 이동,
  점수는 같은 방식으로 생성. 비교 구간에 local_simulation 라벨(사기 약 20%).
  같은 거래의 두 번째 예측, 점수 없는 예측, 숫자가 아닌 모델 이름을 한 건씩 넣어 제외되는지 본다.
기대값은 DAG 코드를 쓰지 않고 이 파일에서 따로 계산한다(고정 백테스트 drift_backtest.py와 같은 식).

사용: python local_mysql_check.py <data.sql> <expected.json>
"""
import json
import sys
from datetime import datetime, timedelta

import numpy as np

rng = np.random.default_rng(20261221)
rows, labels, predictions = [], [], []
tid = pid = 0


def add(created, amount, score, version='1', label=None):
    global tid, pid
    tid += 1
    pid += 1
    rows.append((tid, created, amount))
    predictions.append((pid, tid, score, version, created + timedelta(milliseconds=150)))
    if label is not None:
        labels.append((tid, label, created + timedelta(days=1)))
    return tid


# A: test DB shape
for i in range(18):
    add(datetime(2026, 12, 11 + i % 7, 8, 0, i), round(20 + 10 * i, 2), round(0.02 + 0.01 * i, 9), '1' if i < 16 else '2')
a_current = []
for i in range(100):
    amount, score = round(float(rng.lognormal(4.5, 1)), 2), round(float(rng.beta(1, 8)), 9)
    add(datetime(2026, 12, 19, 0, 0) + timedelta(minutes=40 * i), amount, score)
    a_current.append((amount, score))

# B: judged path
def window(start, n, amount_shift, labelled):
    out = []
    for i in range(n):
        fraud = int(rng.random() < 0.2)
        amount = round(float(np.exp(4.5 + rng.standard_normal() + amount_shift)), 2)
        score = round(float(1 / (1 + np.exp(-(-3 + rng.standard_normal() + 3.5 * fraud)))), 9)
        add(start + timedelta(minutes=8 * i), amount, score, label=fraud if labelled else None)
        out.append((amount, score, fraud))
    return out

b_base = window(datetime(2026, 11, 23), 1200, 0.0, False)
b_cur = window(datetime(2026, 11, 30), 1200, 0.4, True)
# Rows the DAG must ignore: a second prediction for a counted transaction, an unscored one, a non-numeric model.
pid += 1
predictions.append((pid, tid, 0.999, '1', datetime(2026, 12, 6, 23, 0)))
add(datetime(2026, 12, 1, 12, 0), 99999.0, None)
add(datetime(2026, 12, 1, 12, 5), 99999.0, 0.5, 'demo')


def psi(baseline, current):
    baseline, current = np.asarray(baseline, float), np.asarray(current, float)
    edges = np.r_[-np.inf, np.unique(np.quantile(baseline, np.arange(1, 10) / 10)), np.inf]
    base = (np.histogram(baseline, edges)[0] + 0.5) / (len(baseline) + 0.5 * (len(edges) - 1))
    cur = (np.histogram(current, edges)[0] + 0.5) / (len(current) + 0.5 * (len(edges) - 1))
    return float(np.sum((cur - base) * np.log(cur / base)))


a_base = [(20 + 10 * i, 0.02 + 0.01 * i) for i in range(16)]
fraud_scores = np.array([s for _, s, f in b_cur if f])
expected = {
    'A_integration_test': {'model_version': '1', 'baseline_rows': 16, 'current_rows': 100,
                           'transaction_amount_psi': psi([a for a, _ in a_base], [a for a, _ in a_current]),
                           'risk_score_psi': psi([s for _, s in a_base], [s for _, s in a_current]),
                           'no_change_psi': 9 * (1 / 16 + 1 / 100)},
    'B_monitoring': {'model_version': '1', 'baseline_rows': 1200, 'current_rows': 1200,
                     'transaction_amount_psi': psi([a for a, _, _ in b_base], [a for a, _, _ in b_cur]),
                     'risk_score_psi': psi([s for _, s, _ in b_base], [s for _, s, _ in b_cur]),
                     'no_change_psi': 9 * (2 / 1200),
                     'confirmed_rows': len(b_cur), 'confirmed_fraud': int(fraud_scores.size),
                     'recall_at_71': float((fraud_scores >= 0.71).mean()),
                     'recall_at_81': float((fraud_scores >= 0.81).mean())},
}


def sql_value(value):
    if value is None:
        return 'NULL'
    if isinstance(value, datetime):
        return f"'{value:%Y-%m-%d %H:%M:%S.%f}'"
    if isinstance(value, str):
        return f"'{value}'"
    return repr(value)


with open(sys.argv[1], 'w', encoding='utf-8') as out:
    out.write("SET time_zone = '+00:00';\nUSE fraudops;\n")
    for chunk in range(0, len(rows), 500):
        out.write('INSERT INTO transactions (transaction_id, idempotency_key, amount, created_at) VALUES\n')
        out.write(',\n'.join(f'({t}, \'local-drift-{t}\', {a}, {sql_value(c)})' for t, c, a in rows[chunk:chunk + 500]) + ';\n')
    for chunk in range(0, len(predictions), 500):
        out.write('INSERT INTO predictions (prediction_id, transaction_id, risk_score, model_version, prediction_status, predicted_at) VALUES\n')
        out.write(',\n'.join(f'({p}, {t}, {sql_value(s)}, {sql_value(v)}, \'{"SUCCEEDED" if s is not None else "FAILED"}\', {sql_value(at)})'
                             for p, t, s, v, at in predictions[chunk:chunk + 500]) + ';\n')
    for chunk in range(0, len(labels), 500):
        out.write('INSERT INTO fraud_labels (transaction_id, is_fraud, label_source, labeled_at) VALUES\n')
        out.write(',\n'.join(f'({t}, {f}, \'local_simulation\', {sql_value(at)})' for t, f, at in labels[chunk:chunk + 500]) + ';\n')

json.dump({'seed': 20261221, 'transactions': len(rows), 'predictions': len(predictions), 'labels': len(labels),
           'expected': expected}, open(sys.argv[2], 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
print(json.dumps(expected, indent=2))
