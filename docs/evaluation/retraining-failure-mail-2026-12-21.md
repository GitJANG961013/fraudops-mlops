# Airflow 최종 실패 메일 검증

## 시험 범위

2026년 12월 21일 로컬 Docker Desktop Kubernetes의 `fraudops-local`에서 `fraudops_retraining`을 실행했습니다. 테스트 서비스 요청의 파일 잠금을 두 번의 시도가 모두 끝날 때까지 유지해 `request_locked` 오류를 재현했습니다. 이 경로는 거래 DB 조회와 모델 학습 전에 실패합니다.

Airflow는 실제 공통 SMTP 함수와 TLS 릴레이를 통해 격리 Mailpit에 알림을 전달했습니다. 수신자 설정과 수신함의 봉투 주소가 일치하는지 대조했습니다. 이 테스트 SMTP는 외부 메일로 전달하지 않으므로 네이버 받은편지함 도착 여부는 별도 검증 범위입니다.

## 시험 결과

Run ID는 `manual__alert-smoke-b0c625fdb74a`입니다. 첫 시도가 실패한 뒤 `fetch_transactions`가 `up_for_retry` 상태였고, 14:09:32 KST에 분리된 수신함의 메일은 0통이었습니다.

| 항목 | 결과 |
| --- | --- |
| 재시도 | 최초 시도 → `up_for_retry` → 두 번째 시도 → `failed` |
| DAG 진행 | 14:08:34부터 14:09:44 KST까지 실행했으며 최종 상태는 `failed`였습니다. |
| 수신 건수 | 최종 실패 뒤 TLS SMTP를 통해 테스트 수신함에 한 통이 도착했습니다. 5초 뒤 다시 조회했을 때도 한 통이었습니다. |
| 메일 내용 | 제목의 원인 코드는 `request_locked`, 본문의 오류 종류는 `Timeout`이었습니다. DAG·Run ID, 실패 작업, 원인 코드, 오류 종류, 시각, 로그 항목을 대조했습니다. |

[Airflow 상태와 수신함 대조 기록](retraining-failure-mail-2026-12-21.json)

로컬에는 서비스 재학습의 기간·라벨 출처 운영값이 없어 테스트에만 임시 입력 범위를 사용했습니다. 시험 뒤 원래 SMTP 릴레이와 Airflow 설정을 복구했습니다.
