# 신경호 · FraudOps 재학습 인수 자료

- **무엇을 확인했는지** — Airflow 재학습과 후보 비교, 장애 후 재실행, MLflow 후보 등록·재로드의 실행 결과를 모았다.
- **결과가 어땠는지** — 전체 백테스트에서 LightGBM이 승인 조건 5개를 통과했다. 격리된 로컬 Registry에서 후보의 샘플 5건 점수가 허용 오차 안에 들었다. 운영 조건 합산 변경의 회귀 테스트는 47개가 통과했다.
- **그래서 어떤 결정을 했는지** — 첫 인수 후보는 LightGBM이다. 팀 테스트 Registry에서 후보 등록을 확인하고 백엔드·관리자 검증을 거쳐 운영 적용을 판단한다.

## 최종 기준과 현재 범위

| 결정 | 구현과 검증 |
| --- | --- |
| 확정 라벨 재학습 | 신규 확정 10,000건 이상 및 이번 학습셋의 기존·신규 확정 사기 합계 300건 이상. MySQL 조회 결과와 학습 스냅샷에서 동일하게 판정한다. [합산 기준](../kyeongho-training-fraud-gate.md) |
| 동일 평가 거래에서 비교 | 첫 비교는 LAN v1과 동일한 가중치의 기존 점수를 사용한다. LightGBM·XGBoost의 선택 구간 AP로 순위를 정하고 고정 평가 구간에서 승인 조건을 적용한다. 운영 모델이 교체되면 그 모델을 새 비교 기준으로 지정한다. |
| 후보 등록과 운영 반영 | 승인 통과 후보 중 추천 1개를 등록한다. 기존 DAG에서 두 후보 모드는 비교까지 수행하고, 승인된 후보 패키지를 등록 단계에 전달한다. 관리자 결정과 백엔드 검증 뒤 운영 전환을 진행한다. |
| 일간·월간 운영 | 일간 드리프트 대응, 월간 우선, 같은 범위 중복 방지가 운영 방향이다. 서비스 요청의 동일 비교 재사용은 구현했다. 일정과 드리프트는 연동 대기다. |
| 장애 처리 | 자동 재시도 1회, 수동 재실행, 결과 재사용을 로컬 Airflow에서 검증했다. 실제 Slack·이메일 송수신은 연동 대기다. |
| 신규 패턴 평가 | 검토 신호는 패턴별 비교 그룹을 정의하는 데 쓰고, 학습은 결제 당시 피처와 나중에 확정된 정답으로 수행한다. 패턴의 실제 평가 거래·확정 라벨 확보 후 비교한다. [리포트 양식](../kyeongho-training-fraud-gate.md#신규-패턴-비교-리포트) |

## 실행 결과와 재현 자료

| 작업 | 실행 자료 |
| --- | --- |
| 두 후보 전체 백테스트 | [검증 설명](two-candidate/verification.md), [그룹 결과 JSON](two-candidate/result.json), [DAG 실행 로그](two-candidate/airflow.txt), [소규모 시험](two-candidate/smoke.json), [재사용 검증](two-candidate/request-reuse-evidence.json) |
| 장애·재시도·수동 재실행 | [요약 JSON](recovery/recovery-proof.json), [격리 Airflow 로그](recovery/airflow-recovery-verified.txt), [실행 코드](recovery/check_dag_recovery.py), [합산 검증 테스트 로그](recovery/retraining-tests.txt) |
| 실제 MySQL 거래 4번 | 백엔드가 제공한 12/15 검증용 자료. [당시 상태 JSON](checker/mysql-transaction-4-status.json), [첨부 대조 기록](checker/mysql-transaction-4-receipt.json). 기록 당시에는 신규 사기 300건 기준을 사용했다. |
| 로컬 LightGBM 등록·재로드 | [등록 로그](mlflow/registry-smoke.txt), [샘플 5건 점수 대조](mlflow/sample-roundtrip.json). 이 로그의 버전 1은 격리 Registry에서 발급된 후보 번호다. |
| LAN 기준 모델과 Docker 연결 | [Windows 조회](mlflow/windows-recheck-20261217.json), [v1 서빙 파일 대조](mlflow/lan-v1-serving-hashes-20261217.json), [Docker 타임아웃](mlflow/docker-recheck-20261217.json), [CA 경로 재시험](mlflow/backend-settings-recheck-20261217.txt). 공유 후보 등록은 팀 서버에서 실행 대기다. |
| Docker 이미지 | [Dockerfile](../../../airflow/Dockerfile.retraining), [실행·빌드 안내](../kyeongho-airflow-final-validation.md), [검증 이미지 태그와 tar 해시](mlflow/manifest.json) |
| 교보재와 초기 분석 | [4가지 모델 비교 PDF·코드](teaching/model-comparison/), [시간별 사기 분포 PNG·PDF·코드](teaching/distribution/), [DAY02 실습](teaching/FraudOps_DAY02_실습.ipynb), [프로젝트 흐름 HTML](teaching/kyeongho-fraudops-day05-20261216.html), [초기 제출·협의 자료](teaching/) |

초기 비교 실습과 교보재는 작성 당시 기준을 설명한다. 실제 운영 합산 기준과 현재 연동 상태는 이 문서와 [합산 기준](../kyeongho-training-fraud-gate.md)을 따른다. 이후 운영 데이터의 독립 평가 결과는 확보 후 별도로 추가한다.

## 결과 JSON 점검 도구

현재의 `train_fraud` 기준과 과거의 `new_fraud` 기준을 구분해 상태·건수·태스크 결과가 같은 요청에 속하는지 검사한다. 저장소 루트에서 다음을 실행한다.

```bash
python -m unittest discover -s docs/evaluation/kyeongho-final-evidence/checker -v
```

```bash
python docs/evaluation/kyeongho-final-evidence/checker/check_retraining_evidence.py \
  --status status.json --run dag-run.json --output evidence-check.json
```

실행 코드는 팀 [Airflow 안내](../../../airflow/README-service-retraining.md)와 [스냅샷 안내](../../retraining-candidate.md)의 입력·출력 마운트를 사용한다. 전체 백테스트 스크립트는 이 스냅샷을 사용하며, 소규모 시험의 컨테이너 입력은 `/snapshot`, 출력은 `/results`다. DAY02 노트북은 `teaching/`에서 열고 원본 ZIP 위치를 지정한다.

원본 거래·거래별 점수·공유 계정·현재 로컬 Registry DB·모델 파일과 Docker tar는 별도 인계한다. 외부 데이터와 v1 스냅샷 위치는 [최초 학습 인수 문서](../../ml-initial-training.md), 실제 후보 인수 항목은 [후보 인수표](../kyeongho-candidate-handoff.md)에 있다.
