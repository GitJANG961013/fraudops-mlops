# 점수 기준(51·71·81) DB 정책 연동 · 재학습 (신경호, 2026-12-21)

서정길님 2차 요청서 "기준 점수 조절 요청서 - 재학습(Airflow)"의 재학습 몫을 반영했습니다. 기준 코드는 `main` 935a5d9입니다. 장기욱님이 올린 정책 테이블([015_score_policies.sql](../../database/015_score_policies.sql))과 [정책 API 문서](../../backend/docs/score-policy.md)의 조회 쿼리·버전 형식을 그대로 따릅니다.

## 요청 항목별 반영

| 요청 | 반영 | 위치 |
|---|---|---|
| (1) 재학습 시작 때 정책을 한 번 읽어 파일로 고정, 재시도까지 같은 값 | 첫 작업(`fetch_transactions`)에서 읽어 파일로 남기고, 이후 작업과 재시도는 그 파일을 다시 읽음 | `fraudops_retraining_policy.py` `fix_run_policy`, `fraudops_retraining.py` `run_policy` |
| (1) DB 없이 파일로 실행하는 경로는 입력으로 받고, 없으면 51·71·81 + 그 사실 기록 | DAG conf `score_policy`, 명령행 `--policy 51 66 81`. 입력이 없으면 `default-51-71-81`, `source: default` | `resolve_policy`, `policy_arguments` |
| (2) 고정 숫자 대신 저장한 기준 사용 | `evaluate`의 0.71·0.81, `policy_metrics`·`score_band` 호출에 기준 전달 | `fraudops_retraining_evaluation.py` `evaluate`, `fraudops_retraining_team.py` `compare_policy`·`fit_team_candidate` |
| (3) 결과에 정책 버전과 세 점수 기록 | `result.json`의 `score_policy`, `comparison.score_policy`, `policy_metrics.policy_version`·`policy_points`, DAG 최종 결과의 `score_policy` | 같은 파일 |
| (4) 숫자가 들어간 이름 정리 | 역할 이름을 추가하고 기존 이름은 같은 값으로 유지 (아래 표) | 같은 파일 |
| (5) 비교 뒤 기준이 바뀐 후보 | 등록 직전 비교 당시 정책 버전과 현재 정책 버전을 대조해, 다르면 등록하지 않음 | `fraudops_retraining.py` `execute_snapshot_request`, `fraudops_retraining_registry.py` `check_policy_current` |

요청서에 없던 재학습 쪽 위험 두 가지도 함께 막았습니다.

- **비교 재사용**: 서비스 요청은 같은 입력의 비교 결과를 다른 요청 ID에서 재사용합니다(`train_or_reuse`). 재사용 판단에 정책을 넣어, 기준이 바뀌면 이전 비교를 다시 쓰지 않습니다.
- **요청 재시도**: 서비스·관리자 요청은 `request.json`이 처음과 다르면 거부합니다. 정책을 `reference_version`처럼 첫 실행 때 한 번만 읽어 `request.json`에 넣어, 중간에 기준이 바뀌어도 재시도가 거부되지 않고 처음 기준으로 이어집니다. 이 변경 전에 만들어진 `request.json`은 다음 실행에서 정책이 한 번 추가됩니다.

## 기준을 읽는 순서

| 환경 | 기준 출처 | 실패 시 |
|---|---|---|
| `FRAUDOPS_DB_HOST`가 설정된 환경 (팀 Airflow) | ``SELECT id, `signal`, auth, block FROM score_policies ORDER BY id DESC LIMIT 1``, 버전 `v<id>-<signal>-<auth>-<block>` | 51·71·81로 대신하지 않고 실행 실패 (DB 오류는 재시도, 빈 테이블은 즉시 실패) |
| DB 없음 + 입력 있음 | DAG conf `score_policy` 또는 `--policy` | 범위(1~100 정수)·순서(signal < auth < block) 위반은 시작 전에 거부 |
| DB 없음 + 입력 없음 | 51·71·81, 버전 `default-51-71-81` | - |

DB가 설정된 환경에서는 원본이 DB 한 곳이므로 실행 입력으로 점수를 넘기면 거부합니다. 서비스 요청(관리자 화면 재학습)도 점수를 입력받지 않습니다.

고정 파일 위치는 다음과 같습니다.

| 경로 | 고정 파일 |
|---|---|
| 스냅샷 실행 (`as_of_day`) | `${FRAUDOPS_RETRAIN_OUTPUT}/run-policies/<run_key>.json` ([예시](kyeongho-score-policy-1221/run-policy-file.json)) |
| 서비스 요청 | `service-requests/<key>/request.json`의 `score_policy` |
| 관리자 요청 | `admin-requests/<key>/request.json`의 `score_policy` |

## 이름 대응

기존 이름은 화면이 역할 이름으로 옮겨 갈 때까지 같은 값으로 남깁니다. **기존 이름의 값도 실행 기준으로 계산합니다.** 인증 기준이 66이면 `at_71`에도 66점 기준 값이 들어갑니다.

| 기존 이름 | 역할 이름 |
|---|---|
| `confusion_matrices.at_71` / `at_81` | `confusion_matrices.at_auth` / `at_block` |
| `fraud_below_71` / `fraud_below_71_amount` | `fraud_below_auth` / `fraud_below_auth_amount` |
| `approval_limits.maximum_recall_drop_at_71_and_81` | `approval_limits.maximum_recall_drop_at_auth_and_block` |
| `approval_limits.maximum_precision_drop_at_81` | `approval_limits.maximum_precision_drop_at_block` |
| `policy_bands.below_71` / `pass_71_to_below_81` / `block_81_or_above` (PyTorch 교보재 경로) | `score_bands.below_auth` / `auth_to_below_block` / `block_or_above` |

## 등록 전 정책 비교

`register_challenger: true`로 실행했을 때 비교 당시 정책과 현재 정책(DB가 있으면 DB, 없으면 실행 정책)이 다르면 등록하지 않고 DAG 결과에 남깁니다.

```json
"registration": {"status": "blocked_policy_changed",
                 "compared_policy_version": "v1-51-71-81", "current_policy_version": "v2-51-66-81"}
```

기준 변경은 운영 중 생기는 정상 상황이라 파이프라인 장애로 처리하지 않습니다(실패 메일 없음). 새 Run으로 다시 비교하면 됩니다. 등록한 경우에도 `registration`에 `status: registered`, 모델 버전, MLflow Run ID를 남깁니다. `register_challenger` 함수 자체도 같은 검사를 하므로 명령행으로 직접 등록해도 막힙니다. 정책이 기록되지 않은 이전 결과는 다시 비교해야 등록할 수 있습니다.

## 시험 결과 (2026-12-21 16:20~16:30 KST, 컨테이너 Python 3.13, Airflow 3.1.8)

| 시험 | 입력 | 기대 결과 | 실제 결과 |
|---|---|---|---|
| 전체 pytest | `tests/` | 기존 시험 통과 | 136 통과 / 1 실패 (수정 전 935a5d9: 118 통과 / 1 실패). 실패 1건은 torch 미설치로 원래 실패하는 교보재 시험 |
| 새 시험 `test_fraudops_retraining_policy.py` | 아래 항목 | 모두 통과 | 18 통과 |
| 초기값 결과 동일 | 합성 Gold 16,000건, 두 후보 비교를 수정 전(935a5d9)·후 코드로 각각 실행 | 기존 값 변경 0건 | 결과 3개 파일에서 기존 값 변경 0건, 역할 이름과 `score_policy`만 추가. 정책 버전 표기만 `backend-draft-2026-12-11` → `default-51-71-81` ([비교 결과](kyeongho-score-policy-1221/before-after-report.json)) |
| 인증 기준 66 | 같은 합성 데이터, `auth=66` | 미탐·추가 인증 건수가 66점 기준 | 기존 모델 미탐 사기 133 → 110건, 추가 인증 31 → 54건. 점수 파일에서 직접 센 값과 일치 ([결과](kyeongho-score-policy-1221/auth66-report.json)) |
| 실행 중 기준 변경 | 시작 때 v1 읽음 → 실행 중 v2로 변경 | 그 실행은 v1 유지 | 스냅샷 실행·서비스 요청·관리자 재시도 모두 v1 유지 (단위 시험) |
| 비교 재사용 | 같은 입력, 정책 v1 → v1 → v2 | v1 재사용, v2는 새로 비교 | 일치 (단위 시험) |
| 등록 전 비교 | 비교 v1, 현재 v2 | 등록 안 함, `blocked_policy_changed` | 일치. 같으면 등록 함수 호출 (단위 시험) |
| DB 조회 | 가짜 연결이 `(2, 51, 66, 81)` 반환 | 버전 `v2-51-66-81`, 백엔드 문서와 같은 쿼리 | 일치. 빈 테이블은 실패 (단위 시험) |
| DAG 실제 실행 | `airflow dags test`, conf `{"as_of_day": 159, "candidate_model": "both", "score_policy": {"signal": 51, "auth": 66, "block": 81}}` | 시작 때 정책 고정, 결과에 기록 | Run `manual__2026-12-21T07:21:25.202739+00:00` 성공, `run-policies` 파일 생성, 결과·로그에 `input-51-66-81` ([로그 발췌](kyeongho-score-policy-1221/airflow-dags-test.txt)) |
| 등록 경로 스모크 | `tests/retraining_registry_smoke.py` (임시 SQLite Registry) | LightGBM·XGBoost 등록 통과 | 두 알고리즘 모두 v2 등록·self_check 5건 통과 |

합성 데이터는 코드 변경 전후 숫자가 같은지 보는 용도이며 사기 탐지 성능 수치가 아닙니다. 재현 스크립트: [equivalence.py](kyeongho-score-policy-1221/equivalence.py), [compare.py](kyeongho-score-policy-1221/compare.py).

## 아직 확인하지 못한 것

- **실제 MySQL 조회**: 장기욱님이 공용 테스트 DB에 015를 적용하고 Airflow 계정에 `fraudops.score_policies` SELECT 권한을 부여했습니다. Airflow 파드에서 조회해 `id=1, signal=51, auth=71, block=81`이 반환되는 것까지 확인했습니다(2026-12-21 16:29 KST 회신). 이 코드를 넣은 테스트 Airflow 이미지로 재학습 1회를 실행해 결과에 `v1-51-71-81`, `source: database`가 남는지는 이미지 재빌드 후 확인합니다.
- **팀 통합 시연**: 관리자 화면에서 66으로 바꾼 뒤 재학습 1회 → 결과의 `score_policy`가 `v2-51-66-81`인지 확인 → 71로 복구 후 다시 1회.
- 드리프트 결과의 `recall_at_71`·`recall_at_81` 이름은 드리프트 감시 DAG 작업 때 정합니다.

## 설계 판단

- **DB를 못 읽으면 51·71·81로 대신하지 않음**: 백엔드가 503으로 멈추는 것과 맞췄습니다. 결제는 새 기준, 재학습은 초기값을 쓰면 비교 근거가 결제와 달라집니다.
- **기준을 실행마다 파일로 고정**: XCom만 쓰면 Run을 지우고 다시 돌릴 때 첫 작업이 다시 실행되어 새 기준을 읽습니다. 파일은 같은 Run ID에서 다시 실행해도 처음 기준을 유지합니다.
- **기존 이름을 같은 값으로 유지**: 화면이 옮겨 가기 전에 이름을 지우면 화면이 깨집니다. 대신 기존 이름도 실행 기준으로 계산한다는 점을 이 문서에 남겼습니다.
