# 실제 MySQL 적용 결과 — 2026-12-11

Workbench의 localhost:3306 / MySQL Community Server 8.4.11 연결에서 직접 실행하고 조회했습니다.

- 작업 전 fraudops 테이블 조회: 0건.
- 스키마 SQL 실행: 14 statements executed successfully.
- 적용 후 메타데이터 조회: 테이블 10개, 전체 컬럼 903개.
- 테이블 10개 모두 COMMENT 존재. 모든 테이블의 missing_column_comments = 0.
- 원본 CSV 5개 헤더와 생성 SQL의 컬럼 이름 및 순서는 일치.
- 각 CSV 첫 5행의 DECIMAL 범위 및 자릿수 검사 통과.
- raw_train_transaction에 첫 5행 저장 후 SELECT로 아래 값을 확인.

| TransactionID | DB TransactionAmt | CSV TransactionAmt | isFraud | 수치 일치 |
|---:|---:|---:|---:|---|
| 2987000 | 68.500000 | 68.5 | 0 | 일치 |
| 2987001 | 29.000000 | 29.0 | 0 | 일치 |
| 2987002 | 59.000000 | 59.0 | 0 | 일치 |
| 2987003 | 50.000000 | 50.0 | 0 | 일치 |
| 2987004 | 50.000000 | 50.0 | 0 | 일치 |

전체 CSV 적재, 전체 데이터 범위 검증, API 구현, 모델 입출력 계약, 모델 학습, Docker 연결 검증은 수행하지 않았습니다. 서비스 테이블은 초안이며 대응 상태값과 임계값은 미확정입니다.

원본 CSV를 수정하지 않았습니다. 다른 스키마에는 쓰기 작업을 수행하지 않았습니다. 현재 폴더에 .git이 없으므로 Git 브랜치나 커밋은 확인 및 생성하지 않았습니다.

팀 공유 문장: MySQL fraudops에 CSV 보관용 5개와 서비스용 초안 5개 테이블 및 전체 컬럼 주석을 적용했고, 원본 거래 샘플 5건의 ID와 금액 일치를 확인했습니다.
