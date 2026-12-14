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
