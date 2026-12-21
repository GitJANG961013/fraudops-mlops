# 재학습 예외처리 근거

담당은 신경호입니다. 관리자 요청으로 시작하는 Airflow 재학습에서 데이터 부족, 태스크 실패, 요청 재실행을 다룹니다.

| 상황 | 현재 처리 | 코드·운영 근거 |
| --- | --- | --- |
| 확정 라벨이나 적격 거래 부족 | 미확정 거래는 `label_pending` 등 사유와 함께 제외합니다. 신규 확정 10,000건 또는 학습 구간의 사기 300건 기준에 못 미치면 `skipped_insufficient_labels`로 학습을 생략합니다. 건수 기준을 충족해도 선택 거래가 모두 부적격이면 `no_eligible_selected_transactions`로 생략합니다. | [서비스 데이터 확인과 결과 저장](../../airflow/dags/fraudops_retraining_service.py) · [학습 데이터 기준](../../airflow/README-service-retraining.md) |
| 조회·검증·학습 태스크 실패 | `fetch_transactions`, `check_data`, `train_candidate`는 각각 1분 뒤 한 번 자동 재시도합니다. 재시도까지 실패하면 DAG가 실패 상태로 남습니다. 정상적으로 학습했거나 조건에 따라 생략한 경우에는 `finalize_result`에서 결과를 확인할 수 있습니다. | [DAG 분기 및 재시도](../../airflow/dags/fraudops_retraining.py) · [재학습 인수인계](../../airflow/README-service-retraining.md#재실행과-결과-확인) |
| 장애 조치 후 같은 요청 재실행 | 새 DAG Run ID로 같은 요청을 실행합니다. 이전에 조회 스냅샷을 저장했다면 재사용하고, 조회 전에 실패했다면 복구 후 처음 조회한 내용을 저장합니다. 동일한 요청이 이미 완료되거나 생략됐다면 기존 결과를 반환합니다. | [스냅샷과 요청 처리](../../airflow/dags/fraudops_retraining_service.py) · [요청 재사용 테스트](../../tests/test_fraudops_retraining_service.py) |

## 확인 자료

- 격리 Airflow에서 DB 조회 오류를 주입했을 때 최초 시도와 자동 재시도까지 실패했습니다. 오류를 제거하고 같은 요청으로 재실행했을 때 모의 거래 4번은 미확정으로 제외됐고, `train_candidate`는 생략됐으며 `finalize_result`는 성공했습니다. 동일 요청을 다시 실행했을 때 추가 DB 조회가 없었습니다. 시험에서 재시도 대기 시간은 0초로 줄였습니다. [최종 검증 기록](../evaluation/kyeongho-airflow-final-validation.md) · [장애 주입과 재실행 기록](../evaluation/kyeongho-final-evidence/recovery/recovery-proof.json)
- 서비스 요청 테스트에서 라벨 부족, 요청 범위 오류, 같은 요청의 재사용, 실패한 조회의 재시도를 확인할 수 있습니다. [서비스 요청 테스트](../../tests/test_fraudops_retraining_service.py) · [DAG 분기 테스트](../../tests/test_fraudops_retraining_dag.py)
