# 강사 피드백 4·5번 팀 Airflow 검증

2026-12-21 KST에 팀 테스트 클러스터 `docker-desktop/fraudops-local`에서 확인했습니다. 기존 점수 정책 적용 이미지 `fraudops-airflow-kube:score-policy-7320448`에 커밋 `7f7204e`의 드리프트 DAG와 집계 모듈을 넣어 `fraudops-airflow-kube:feedback-7f7204e`로 재빌드했습니다. 배포 후 `fraudops_drift_monitor`와 `fraudops_retraining`이 등록된 것을 확인했습니다.

## 4번 · 재학습 후보 비교

- Run ID `fraudops-review-861eb9ad5b9d8466868a08e4bc121f95`. 18:02:22~18:17:27 KST에 실행했습니다. 12월 18일 인계 스냅샷 10개 파일의 체크섬을 대조했고, 가상 기준일 302와 `candidate_model=both`로 학습했습니다.
- 관리자 API의 요청 목록과 `GET /admin/retraining/requests/861eb9ad5b9d8466868a08e4bc121f95`가 모두 HTTP 200으로 같은 Run의 `success`를 반환했습니다. 상세 응답의 `result.comparison` 전체가 Airflow `finalize_result`와 일치했습니다. 이 스냅샷 Run에서 실행 상태는 응답 최상위 `state`로 확인합니다. [관리자 API 응답과 XCom](backend-team-retraining-2026-12-21.json)
- 평가 거래 58,731건 중 확정 사기는 2,209건입니다. Airflow 최종 결과와 API 비교 데이터에 DB 출처(`database`)의 정책 `v1-51-71-81`이 기록됐습니다.

| 모델 | 선택 AP | 평가 AP | 71점 미만 미탐 사기 | 81점 이상 정상 차단 | 71~80점 추가 인증 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 기준 LightGBM v1 | — | 0.528750 | 1,334 | 170 | 147 |
| LightGBM 후보 | 0.690342 | 0.613318 | 1,278 | 96 | 109 |
| XGBoost 후보 | 0.689491 | 0.613510 | 1,354 | 81 | 105 |

LightGBM은 선택 AP 1위이며 승인 조건 5개를 모두 통과해 적용 검토 대상으로 제안됐습니다. XGBoost는 71점·81점 재현율 유지 조건이 미달했습니다. `register_challenger` 없이 비교만 실행했습니다. 실행 후 모델 API에서 `champion` v1, `challenger` v2, 서빙 v1을 확인했습니다. 관리자 화면에서도 같은 Run ID, 평가 건수, 후보별 지표와 추천 후보를 API 응답과 대조했습니다. [후보 비교 화면](../../../frontend/docs/evaluation/feedback-round-1/captures/retraining-comparison.png) · [기존 v2 승격·v1 복구 검증](backend-team-model-rollout-2026-12-21.md)

12월 16일 후보 평가 Run과 이 Run의 비교 스크립트를 다시 실행했습니다. 25개 항목이 허용 오차 내에서 일치했고, 23개는 정확히 일치했습니다. LightGBM AP의 최대 차이는 `2.83×10⁻⁶`입니다. [12월 16일 평가 Run에서 v2 등록까지의 근거](../../../docs/evaluation/feedback-round-1/retraining-comparison/README.md)

## 5번 · 드리프트 감시

- Run ID `manual__feedback-7f7204e-20261221T090209Z`. 18:02:20 KST에 `finalize_result`까지 성공했습니다.
- Airflow DB 계정 `fraudops_airflow@localhost`로 `predictions`의 `prediction_id`, `transaction_id`, `risk_score`, `model_version`, `predicted_at` 조회에 성공했습니다. 기존 권한으로 쿼리가 실행됐습니다. [권한 재점검](../../../docs/drift-monitoring-handoff.md#db-조회-권한-재점검)
- 관리자 세션의 `GET /admin/monitoring/drift`가 HTTP 200을 반환했습니다. `latest_run.dag_run_id`와 `report_run_id`가 모두 이 Run ID였고, 기간·거래 수·PSI·기준값·상태·재현율을 Airflow `finalize_result` XCom과 대조했습니다. [관리자 API 응답과 XCom](backend-team-drift-2026-12-21.json)

| 모델 v1 지표 | API `value` | 화면 대조값 | 기준값 | 화면 대조 상태 |
| --- | ---: | ---: | ---: | --- |
| 거래 금액 PSI | 0.871158 | 0.8712 | 0.1 | 판정 보류 |
| 위험 점수 PSI | 3.366078 | 3.3661 | 0.1 | 판정 보류 |

기준 구간은 12월 11일 00:00~19일 00:00 UTC의 16건, 비교 구간은 12월 19일 00:00~23일 00:00 UTC의 107건입니다. 구간별 최소 1,000건에 미달해 두 지표 모두 `insufficient_data`입니다. 확정 라벨은 0건으로, 71점·81점 재현율은 `null`이며 상태는 `label_pending`입니다. `/admin/drift` 화면에서 같은 Run ID, 소수점 네 자리 PSI, `판정 보류`, `라벨 대기`를 대조합니다.

### 표준 Airflow 이미지로 재검증

커밋 `9255239`의 표준 `airflow-runtime.Dockerfile`을 사용해 `fraudops-airflow-kube:runtime-drift-20261221`을 빌드했습니다. 이미지의 드리프트 모듈 두 파일과 재학습 DAG를 확인한 뒤 팀 테스트 Airflow를 재배포했습니다. `fraudops_drift_monitor`와 `fraudops_retraining`이 DAG 목록에 표시됐고, Airflow 계정의 `predictions` 컬럼 조회가 성공했습니다.

같은 입력으로 수동 실행한 `manual__runtime-9255239-20261221T092629Z`는 18:26:36 KST에 성공했습니다. `GET /admin/monitoring/drift`의 `report_run_id`와 Airflow Run ID가 일치했고, 금액 PSI `0.871158`, 점수 PSI `3.366078`, 판정 보류, 라벨 대기가 재현됐습니다. 선영님이 올린 드리프트 화면에서 같은 Run ID, 금액 `0.8712`, 점수 `3.3661`을, 운영 대시보드에서 같은 Run ID와 분포 판정 보류를 확인했습니다. [API 응답과 XCom](backend-team-drift-runtime-2026-12-21.json) · [드리프트 화면](../../../frontend/docs/evaluation/feedback-round-1/captures/drift-screen-api-response.png) · [운영 대시보드](../../../frontend/docs/evaluation/feedback-round-1/captures/dashboard-drift-run-id.png)

### 7일 비교와 결제 단계 PSI 검증

기존 Run의 화면 증빙을 확인한 뒤 `8150732`를 포함한 `7b9f6d7`의 표준 Airflow 이미지로 팀 환경을 재배포했습니다. `fraudops_drift_monitor`를 기준 12월 11~19일, 비교 12월 19~26일 UTC, 모델 v1, `integration_test`로 수동 실행했습니다. 정기 실행은 꺼진 상태입니다.

`manual__runtime-8150732-20261221T094916Z`가 18:49:23 KST에 성공했습니다. `GET /admin/monitoring/drift`가 HTTP 200을 반환했고 `report_run_id`, 기간, 표본 수, 세 지표와 라벨 상태가 Airflow XCom과 일치했습니다. 기간별 표본은 16건과 107건, 확정 라벨은 0건입니다. [7일 비교 API 응답과 XCom](backend-team-drift-seven-day-2026-12-21.json)

| 지표 | API PSI | 화면 대조값 | 기준값 | 상태 |
| --- | ---: | ---: | ---: | --- |
| 거래 금액 | 0.871158 | 0.8712 | 0.1 | 판정 보류 |
| 위험 점수 | 3.366078 | 3.3661 | 0.1 | 판정 보류 |
| 결제 단계 `decision_band` | 0.558951 | 0.5590 | 0.1 | 판정 보류 |

백선영이 공유한 화면 확인에서 같은 Run ID, 7일 비교 기간, 세 PSI의 소수점 네 자리 표시값과 판정 보류가 관리자 API 응답과 일치했습니다. 화면 확인 결과는 프론트 검증 기록에 남겼습니다. [프론트 화면 대조 기록](../../../frontend/docs/evaluation/feedback-round-1/README.md#확인-완료)
