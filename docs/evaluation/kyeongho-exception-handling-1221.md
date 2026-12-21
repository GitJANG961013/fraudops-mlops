# 재학습 예외처리 보완 · 신경호 (2026-12-21)

서정길님의 12-21 예외처리 점검(main `153e47d` 기준) 중 `airflow/` 담당 5건과 비교 기준 모델 설정 1건을 반영했다. 수정 범위는 재학습 DAG와 재학습 테스트다.

## 반영 내용

| 번호 | 점검 내용 | 처리 | 코드 |
| --- | --- | --- | --- |
| 7 | 재시도 후 최종 실패해도 알림 없음 | 태스크 실패 콜백을 추가했다. Airflow가 마지막 재시도까지 실패했을 때만 호출하며, 실행 1건당 메일 1통만 보낸다. 메일 발송이 실패하면 로그만 남기고 DAG의 실패 상태는 유지한다. 본문에는 DAG ID, Run ID, 실패 작업, 원인 코드, 오류 종류, 실패 시각, 로그 링크만 넣고 오류 메시지 전문·거래 정보·접속 정보는 넣지 않는다. | [실패 처리](../../airflow/dags/fraudops_retraining_failures.py) |
| 8 | 시간 제한 없음 | 작업별 제한(조회 10분, 검사·생략 15분, 학습 60분, 결과 5분)과 전체 실행 제한(120분)을 두었다. 학습 60분은 12-16 전체 스냅샷 두 후보 실행 시간(약 8분)에 여유를 둔 값이다. `FRAUDOPS_*_TIMEOUT_MINUTES`로 조정한다. | [재학습 DAG](../../airflow/dags/fraudops_retraining.py) |
| 9 | 데이터 오류까지 재시도 | 입력·계약 오류와 파일 누락은 재시도하지 않고 바로 실패시킨다. DB·연결·시간 초과·분류되지 않은 오류는 기존대로 1회 재시도한다. 12-17 장애 주입 시험의 오류는 재시도 대상으로 유지된다. | [실패 처리](../../airflow/dags/fraudops_retraining_failures.py) |
| 10 | 평가 구간 최소 건수 없음 | 평가 구간 확정 사기가 200건 미만이면 학습 전에 `skipped_insufficient_evaluation_labels`로 생략하고 부족 건수를 `missing.evaluation_fraud`에 남긴다. 재현율이 약 40%일 때 사기 200건이면 표준오차는 약 3.5%p다. 고정 백테스트 평가 구간은 2,209건이다. `FRAUDOPS_MIN_EVALUATION_FRAUD`로 조정한다. | [후보 입력 검사](../../airflow/dags/fraudops_retraining_candidate.py) |
| 11 | 실패 원인이 기록되지 않음 | 실패한 요청의 `status.json`에 `error_code`, `error_type`, `failed_phase`, `failed_at`을 기록한다. 원인 코드는 `input_validation`, `data_missing`, `request_locked`, `db_unavailable`, `registry_unavailable`, `timeout`, `connection`, `unexpected`다. 오류 메시지 원문은 저장하지 않는다. | [서비스 요청](../../airflow/dags/fraudops_retraining_service.py) · [관리자 요청](../../airflow/dags/fraudops_retraining_admin.py) |
| 참고 | 승격 후에도 비교 기준이 v1 | `FRAUDOPS_REFERENCE_VERSION=champion`이면 요청 시점에 Registry `@champion`을 한 번 조회해 `request.json`에 고정한다. 같은 요청을 재실행해도 같은 기준과 비교한다. 숫자를 지정하면 기존처럼 해당 버전을 사용한다. | [서비스 요청](../../airflow/dags/fraudops_retraining_service.py) |

## 실행 설정

| 환경 변수 | 용도 | 기본값 |
| --- | --- | --- |
| `FRAUDOPS_ALERT_EMAIL_TO` | 최종 실패 알림 수신 주소 | 없음 (없으면 발송하지 않고 경고 로그) |
| `FRAUDOPS_MAILER_MODULE` | 공통 메일 함수 `send_mail(*, to, subject, body)`가 있는 모듈 (시험용 교체) | `backend.smtp_mail` (cf6dce6, Airflow 런타임 이미지에 포함) |
| `FRAUDOPS_REFERENCE_VERSION` | 비교 기준 모델 | 숫자 또는 `champion` |
| `FRAUDOPS_MIN_EVALUATION_FRAUD` | 평가 구간 최소 확정 사기 | `200` |

최종 실패 콜백은 공통 SMTP 함수 `backend.smtp_mail.send_mail()`(장기욱, cf6dce6)을 호출한다. 수신 주소 `FRAUDOPS_ALERT_EMAIL_TO`가 없으면 보내지 않고 `alert_not_sent` 경고만 남긴다. SMTP 설정 누락·연결 실패(`OSError`)는 `alert_failed`로 기록하고 DAG 실패 상태는 유지한다. 실제 송수신은 수신 주소를 설정한 뒤 테스트 Run 1건으로 확인한다.

## 시험 결과

2026-12-21 12:33 KST, 로컬 Linux · Python 3.13 · Airflow task-sdk 1.1, 기준 main `cf6dce6`.

| 시험 | 입력 | 기대 결과 | 실제 결과 |
| --- | --- | --- | --- |
| 전체 테스트 (수정 전) | `pytest tests/` | — | 73 통과, 1 실패 |
| 전체 테스트 (수정 후) | `pytest tests/` | 기존 통과 유지, 신규 통과 | 87 통과, 1 실패 (신규 14개 통과) |
| 남은 실패 1건 | `test_candidate_scores_reload_and_repeat_uses_same_artifact` | — | 수정 전후 동일. 실행 환경에 PyTorch 미설치 |
| 평가 사기 최소 건수 경계 | 평가 사기 7건·8건, 기준 8건 | 7건 생략, 8건 진행 | 일치 |
| 재시도 구분 | `ValueError` / `ConnectionRefusedError` / `RuntimeError` | 즉시 실패 / 재시도 / 재시도 | 일치 |
| 알림 중복 방지 | 같은 실행에서 실패 콜백 2회 | 메일 1통, 오류 메시지 전문 미포함 | 일치 |
| 알림 발송 실패 | 메일 함수가 `OSError` 발생 | 예외 없이 오류 로그 | 일치 |
| 실패 원인 기록 | 조회 중 `ConnectionRefusedError` | `failed`·`connection`·`fetch`, 접속 주소 미포함 | 일치 |
| 비교 기준 | `champion` → Registry v3(모의), 저장된 요청 v2 | 3 / 2 | 일치 |
| 공통 SMTP 연결 | 기본 설정에서 메일 함수 조회 / SMTP 설정 누락 | `backend.smtp_mail.send_mail` / 예외 없이 `alert_failed` | 일치 |

[시험 코드](../../tests/test_fraudops_retraining_failures.py) · [평가 최소 건수 시험](../../tests/test_fraudops_retraining_candidate.py)
