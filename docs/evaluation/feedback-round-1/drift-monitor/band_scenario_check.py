"""차단(81점 이상) 비율이 k배가 될 때 점수 10분위 PSI와 결제 단계 PSI를 표본 잡음 없이 계산한다.

기준 분포: v1 검증 구간(102~130일, 88,957건)의 단계별 건수. 서정길 threshold-policy-bands.csv의
점수대 행을 합쳤다: 51점 미만 86,194 / 51~70 616 / 71~80 272 / 81점 이상 1,875.
10분위 구조: 고정 백테스트의 v1 점수 90% 분위수가 0.115이므로 51점 이상은 모두 맨 위 10분위에 있다.
가정: 늘어난 차단 비율만큼 나머지 단계가 같은 비율로 줄어든다.
사용: python band_scenario_check.py <out.json>
"""
import json
import sys

import numpy as np

counts = np.array([86194, 616, 272, 1875], dtype=float)
base = counts / counts.sum()


def psi(p, q):
    return float(np.sum((q - p) * np.log(q / p)))


rows = []
for factor in (1.5, 2, 3, 4, 5, 10):
    cur = base.copy()
    cur[3] = base[3] * factor
    shrink = (1 - cur[3]) / base[:3].sum()
    cur[:3] = base[:3] * shrink
    deciles_base = np.full(10, 0.1)
    deciles_cur = np.r_[np.full(9, 0.1 * shrink), (0.1 - base[3]) * shrink + cur[3]]
    rows.append({'block_factor': factor, 'block_share_before': round(float(base[3]), 6), 'block_share_after': round(float(cur[3]), 6),
                 'auth_or_block_after': round(float(cur[2] + cur[3]), 6),
                 'score_decile_psi': round(psi(deciles_base, deciles_cur), 4),
                 'decision_band_psi': round(psi(base, cur), 4)})
    print(rows[-1])
json.dump({'baseline_counts': dict(zip(['normal', 'risk_signal', 'step_up_auth', 'block'], counts.astype(int).tolist())),
           'assumption': 'other bands shrink in proportion', 'scenarios': rows},
          open(sys.argv[1], 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
