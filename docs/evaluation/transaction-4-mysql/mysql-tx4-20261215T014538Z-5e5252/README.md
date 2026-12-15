# 거래 4번 실제 MySQL 조회·재학습 생략 검증

2026-12-15 10:45 KST에 로컬 Airflow에서 `fraudops_retraining`의 `service_request`를 실행했습니다. `720314c`의 Airflow·ML 경로와 동일한 코드로 `airflow dags test`를 실행했으며, `train_candidate` 태스크와 DAG Run은 성공으로 끝났습니다. 학습 처리 결과는 `skipped_insufficient_labels`입니다.

| 확인 항목 | 실제 결과 |
| --- | --- |
| DAG Run ID | `manual__2026-12-15T01:45:41.181372+00:00` |
| 데이터 출처 | `mysql` (로컬 MySQL 8.4.11, 읽기 전용 계정) |
| 선택 거래 | 거래 4번. 확정 라벨과 라벨 확보 시각이 없어 `label_pending`으로 제외 |
| 전체 학습 범위의 신규 확정·신규 사기 | 각각 0건 |
| 최소 기준 | 신규 확정 10,000건, 신규 사기 300건 |
| 부족 건수 | 신규 확정 10,000건, 신규 사기 300건 |

실행 전 로컬 DB의 `fraud_labels` 전체를 조회했을 때 0건이었습니다. `settings.json`의 기간과 `local_smoke_no_labels` 출처는 이 체크리스트 재현용입니다. 팀 운영 범위의 결과가 필요하면 합의된 날짜·라벨 출처로 별도 실행합니다.

- [결과 JSON](status.json)
- [Airflow 실행 로그](airflow-dag-test.log)
- [요청 JSON](dag-conf.json)
- [실행 설정](settings.json)
