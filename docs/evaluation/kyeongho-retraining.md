# 신경호 재학습 준비와 검증 결과

> **무엇을 확인했는지** — 팀 공용 전처리로 Gold 피처 470개를 만들고, Airflow에서 라벨 부족 시 학습 생략과 라벨 확보 시 LightGBM 학습을 실행했다.
> **결과가 어땠는지** — 신규 라벨 0건인 실행은 생략됐다. 평가 58,731건에서 Airflow 학습은 AP 0.6133, 팀 실험 라이브러리 버전으로 다시 학습한 결과는 AP 0.6067이었다. 재현 결과는 팀의 허용 오차 안에 들었다.
> **어떤 결정을 했는지** — 제안된 분할과 팀 공용 승인 함수를 적용한다. 운영 v1과의 동일 거래 비교는 v1 산출물 또는 점수 파일 확보 후 진행한다.

## 실행 결과

| 항목 | 조건 | 실제 결과 |
| --- | --- | --- |
| 팀 공용 전처리 | IEEE-CIS 거래·신원 CSV. 학습 1~2일, 선택 3일, 평가 4일. 거래일 +120일 공개, 기준일 122일 | Gold 470개. 학습 8,852건(정상 8,617건, 사기 235건). 선택 3,241건과 평가 4,036건의 라벨은 기준일에 미확정 |
| 세 구간의 피처 순서 | 동일 거래 범위에서 기준일을 124일로 이동 | 학습 8,852건·선택 3,241건·평가 4,036건의 Gold 피처 470개 및 순서 일치. [세 구간 변환 기록](kyeongho-retraining-evidence/gold-three-splits-audit.json) |
| 라벨 부족 시 학습 | Airflow 3.1.8, 같은 스냅샷, 이전·현재 라벨 마감일 모두 122일 | 신규 확정 0건·신규 사기 0건, `skipped_insufficient_labels`. 실행 폴더의 산출물은 `result.json` 한 개 |
| 입력과 계산 검증 | 라벨·관리용 컬럼 제외, 학습 기준일 고정, 점수 ID 검증, 후보의 공용 승인 함수 호출 | 전체 11개 통과. 합성 거래에서 71·81점 정책 구간 및 거래 ID 정렬을 검증 |

- 기반 코드 `main` 커밋 `2931921`, 컨테이너 `fraudops-retraining:handoff-20261211`에 현재 DAG와 팀 `ml/`을 마운트.
- 실제 실행 2026-12-14 14:31 KST. DAG `fraudops_retraining`, Run ID `manual__2026-12-14T05:31:29.531128+00:00`.
- [실행 결과 JSON](kyeongho-retraining-evidence/result-gold-skip.json) · [DAG 로그 발췌](kyeongho-retraining-evidence/airflow-gold-skip.txt) · [합성 거래 정책 집계](kyeongho-retraining-evidence/policy-fixture-result.json) · [재현 명령](../retraining-candidate.md#팀-gold-준비-경로)
- 최종 이미지 `fraudops-retraining:team-20261214`에서도 신규 라벨 0건일 때 학습 생략을 확인했다. 2026-12-14 14:49~14:50 KST, DAG Run ID `manual__2026-12-14T05:49:56.418319+00:00`. [최종 이미지 실행 결과](kyeongho-retraining-evidence/result-team-image-skip.json)

## 합의된 분할에서 LightGBM 학습

학습 1~145일 484,847건, 선택 146~161일 46,962건, 최종 평가 162~182일 58,731건. 후보 전처리 통계는 학습 구간에서 새로 계산했다. 데모 라벨 마감일은 302일차, 이전 마감일은 221일차다. 신규 확정 128,631건 중 사기 5,013건이었다. 시드 42, Python 3.12, pandas 2.3.3, LightGBM 4.6.0.

| 최종 평가 58,731건 | 정길님 보고 v1 | 로컬 Airflow LightGBM 후보 | 팀 실험 라이브러리로 재학습 |
| --- | ---: | ---: | ---: |
| AP | 0.5287 | 0.6133 | 0.6067 |
| 71점 미만 사기 | 1,334 | 1,278 | 1,207 |
| 81점 이상 정상 차단 | 170 | 96 | 140 |
| 71점 이상 81점 미만 PASS 요청 | 147 | 109 | 125 |

v1 열은 정길님의 기존 보고서 값을 참고용으로 옮겼다. 로컬에서 v1의 거래별 점수를 대조할 수 없어 두 실행 모두 `not_evaluated`다. Airflow 이미지의 후보 AP는 정길님의 시드 42 결과 0.606863와 약 0.0065 차이였다. 별도 컨테이너에서 원본 읽기를 팀 실험과 동일하게 전체 파일 기준으로 맞추고 pandas 3.1.2, LightGBM 4.7.0, scikit-learn 1.10.0을 사용했을 때 차이가 약 0.00014로 줄어 요청서 허용 오차 ±0.005를 충족했다. 별도 컨테이너의 Python은 3.12였다. 실제 Airflow 이미지에서는 MLflow 3.6.0의 pandas 버전 제약에 맞춰 pandas 2.3.3을 사용한다.

- 실행 시각 2026-12-14 14:41~14:46 KST. DAG Run ID `manual__2026-12-14T05:41:20.167090+00:00`.
- [LightGBM 결과 JSON](kyeongho-retraining-evidence/result-lightgbm-backtest.json) · [학습 DAG 로그 발췌](kyeongho-retraining-evidence/airflow-lightgbm.txt) · [합의된 분할 재현 명령](../retraining-candidate.md#합의된-lightgbm-백테스트와-승격-검토)
- 별도 환경 재학습 완료 2026-12-14 14:53 KST. [팀 실험 라이브러리 버전 재현 결과](kyeongho-retraining-evidence/result-matching-versions.json)

## 등록 경로 검증과 운영 연동 대기

격리된 로컬 SQLite MLflow와 합성 거래에서 기준 버전으로 40건 점수 산출, 공용 기준 통과 후 `challenger` 등록, 기동 표본 5건의 점수 일치, 재시도 시 동일 숫자 버전 사용과 기존 `champion` 유지를 확인했다. [격리된 등록 검증 결과](kyeongho-retraining-evidence/local-registry-check.json)

팀 운영 v1의 모델·동일 버전 전처리 파일 또는 동일 평가 거래의 v1 원점수 파일을 받아야 실제 비교가 가능하다. 공유 MLflow 서버를 정한 뒤 후보 등록과 FastAPI 숫자 버전 대조를 수행한다. 실제 경보 발송, 장애·재시도·최종 통보·정상 재개, 드리프트 시연은 별도 운영 검증으로 남긴다.

## v1 원점수 전달 후 직접 비교 완료

정길님이 전달한 v1 CSV·모델 ZIP·ZIP 내부 feature_builder의 SHA-256이 안내문과 일치했다. CSV의 58,731건(사기 2,209건)은 로컬 평가셋과 TransactionID 집합·일차·정답이 모두 일치했다. v1 숫자 버전은 1, run ID는 298ae926020949f791d59daf51068a9e다.

기존 저장 후보 점수와 전달받은 v1 원점수에 공용 policy_metrics·approve를 적용했다. 두 환경 후보 모두 5개 승인 조건을 통과하여 serving_review_required다. 아래는 시드 42 단일 실행 결과다.

| 지표 | 전달받은 v1 | 팀 실험 라이브러리 후보 | Airflow 이미지 후보 |
| --- | ---: | ---: | ---: |
| AP | 0.528750 | 0.606721 | 0.613318 |
| 71점 미만 사기 | 1,334 | 1,207 | 1,278 |
| 81점 이상 정상 차단 | 170 | 140 | 96 |
| 추가 인증 요청 | 147 | 125 | 109 |
| 공용 승인 조건 | 기준 | 5개 통과 | 5개 통과 |

앞의 not_evaluated는 v1 전달 전 실행 당시 상태다. 이번 후속 비교로 오프라인 승인 근거를 확보했다. DAG 전체 재실행과 후보 등록, 실제 FastAPI 교체·복구 검증은 후속 단계다. ZIP의 실제 모델을 로드해 전체 거래 점수를 다시 산출하는 검증은 이번 실행에 포함하지 않았다. 기존 백테스트 구간을 활용한 해석상 제약도 유지한다.

- [후속 비교 결과와 파일 해시·조건별 사유](kyeongho-retraining-evidence/delivered-v1-comparison.json)
- [실행한 비교 코드](kyeongho-retraining-evidence/compare_delivered_v1.py)

재현은 fraudops-retraining:team-20261214 컨테이너에서 --network none으로 실행했다. 저장소를 /repo, 기존 백테스트 디렉터리를 /handoff, 전달 파일 위치를 /downloads에 읽기 전용 마운트하고 결과 디렉터리를 /results에 마운트한다. 실행 명령은 python /handoff/compare_delivered_v1.py다. /handoff에는 team-gold-matched/validation.parquet, matched-run/candidate_scores.csv, runs/8cc5dace69e9ef2f1370a242/candidate_scores.csv가 필요하다. 거래별 원점수 CSV와 모델 ZIP은 로컬에서 관리한다.

## v1 연결 DAG 전체 실행 완료

2026-12-14 15:43~15:47 KST, 격리된 로컬 Airflow의 dags test에서 학습 → 후보 저장·재로드 → v1 비교 → 공용 승인 판정을 실행했고 DAG·태스크 모두 success였다. Run ID는 manual__2026-12-14T06:43:50.346397+00:00이다. 신규 확정 128,631건(사기 5,013건), 학습 484,847건, 평가 58,731건이다. 데모 기준일은 302일차다.

| 항목 | v1 | 이번 DAG 후보 |
| --- | ---: | ---: |
| AP | 0.528750 | 0.613254 |
| 71점 미만 사기 | 1,334 | 1,274 |
| 81점 이상 정상 차단 | 170 | 97 |
| PASS 요청 | 147 | 118 |
| 판정 | 기준 | 5개 조건 통과, serving_review_required |

이번 결과는 이전 Airflow 후보 AP 0.613318 및 팀 실험 라이브러리 재현 AP 0.606721과 구분해 기록한다. 실행 간 소폭 차이의 원인을 이번 작업에서 특정하지 않았다. 후속 서빙에서는 이번 후보 모델과 전처리를 고정해 전달하고 해당 점수로 대조해야 한다. 공유 Registry 등록과 실제 API 교체는 미실행 상태다.

- [전체 결과 JSON](kyeongho-retraining-evidence/result-v1-dag.json)
- [전체 실행 로그](kyeongho-retraining-evidence/airflow-v1-dag.txt)
- [실행 스크립트](kyeongho-retraining-evidence/run_v1_dag.py)
- [오늘 체크리스트와 팀원 요청문](kyeongho-day03-handoff.md)

기존 team-gold 스냅샷과 전달 CSV를 준비한 뒤 run_v1_dag.py를 /handoff에 두고, 저장소 dags를 /opt/airflow/dags, 공용 ml을 /team/ml, 전달 파일 폴더를 /downloads, 결과 위치를 /results로 마운트한 fraudops-retraining:team-20261214에서 python /handoff/run_v1_dag.py로 실행한다. 실행 스크립트는 reference.json을 포함한 별도 스냅샷을 생성하고 Airflow 메타 DB를 초기화한 뒤 수동 테스트한다. 원본 CSV와 모델 ZIP은 제출 파일에 포함하지 않는다.
