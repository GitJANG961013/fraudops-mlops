# FraudOps MySQL 구성

2026-12-11 준비. 대상 스키마 `fraudops`, MySQL 8.4.
원본 CSV 파일은 로컬에서 보관합니다. 기존 로컬 MySQL에서는 원본 5개 테이블의 총 1,890,062건, 거래 ID 범위와 거래 금액 합계를 확인했습니다. 최초 스키마 적용과 샘플 검증 결과는 [SETUP_RESULT.md](SETUP_RESULT.md)에 있습니다.

## 파일과 실행 순서

1. `001_raw_schema.sql`: CSV별 보관 테이블 5개와 모든 컬럼 주석.
2. `003_service_schema_draft.sql`: 결제 API용 테이블 5개 초안과 모든 컬럼 주석.
3. `002_sample_5.sql`: 실제 train_transaction.csv 첫 5행 저장. 같은 ID가 있으면 기존 행을 보존.
4. `004_verify.sql`: 컬럼 수, 주석, ID와 금액 대조.
5. `validate_full_csv.py`: CSV 5개 전체의 행 수, 중복 ID, 자료형 범위, NULL 개수, SHA-256 검사.
6. `prepare_full_import.py`: 원본을 변경하지 않고 `.import/`에 MySQL용 TSV 생성.
7. `005_full_import.sql`: MySQL 지정 Uploads 폴더에 복사한 TSV 전체 적재. 기존 샘플 5건이 있는 최초 적재 환경 전용이며 재실행용 upsert가 아닙니다.
8. `006_verify_full_import.sql`: 전체 적재 후 행 수, ID 범위, 거래 금액 합계 확인.
9. `007_verify_null_counts.sql`: 모든 원본 컬럼의 NULL 개수를 CSV와 대조. 결과 0은 불일치 컬럼이 없다는 뜻입니다.
10. `008_verify_relationships.sql`: 신원 정보에 대응하는 거래가 없는 행 수 검사.
11. `009_pass_challenges.sql`: 결제 API의 모의 PASS 인증 이력 테이블.
12. `010_admin_alert_reads.sql`: 고위험 차단 알림의 읽음 이력 테이블.
13. `011_passkeys.sql`: 시연 계정의 패스키 공개키, 등록 요청 및 거래 연결 테이블.
14. `012_transaction_review_signals.sql`: 거래별 새 패턴 검토 사유와 감지 모델 버전. MySQL 관리자 계정으로 적용하며 LAN API의 기존 계정에 기록·조회 권한과 라벨 조인에 필요한 거래 ID 조회 권한을 부여합니다.
15. [`013_email_payment_codes.sql`](013_email_payment_codes.sql): 결제 이메일 인증번호의 다이제스트와 오입력 횟수를 저장합니다.
16. [`014_model_transitions.sql`](014_model_transitions.sql): 관리자 모델 승격·복구 요청과 처리 상태를 기록합니다.
17. [`015_score_policies.sql`](015_score_policies.sql): 결제 임계값의 변경 이력을 저장하고 초기값 51·71·81점을 등록합니다. **새 백엔드를 배포하기 전에** 대상 DB에 적용합니다.

`015` 적용 후 FastAPI 계정에 `fraudops.score_policies`의 `SELECT`, `INSERT`를, Airflow 계정에 `SELECT`를 부여합니다. 백엔드 교체 전에 각 서비스가 실제 사용하는 계정으로 최신 정책 행을 조회해 확인합니다. [Kubernetes 배포 순서](../infrastructure/kubernetes/README.md#시작) · [정책 API 계약](../backend/docs/score-policy.md)

SQL 파일은 Workbench에서 열어 전체 실행합니다. 스키마는 미리 생성되어 있어야 합니다.
`CREATE TABLE IF NOT EXISTS`는 기존 테이블을 변경하거나 검증하지 않습니다. 다른 환경에서는 기존 구조부터 비교하세요.
DDL은 자동 커밋됩니다. 샘플 INSERT에 오류가 나면 실행을 중단하고 ROLLBACK 후 원인을 확인하세요.
`prepare_schema.py`는 CSV 헤더와 첫 5행만 읽어 원본 스키마, 샘플 SQL, 컬럼 사전을 재생성합니다.

## 테이블 요약

| 테이블 | 컬럼 수 | 역할 |
|---|---:|---|
| raw_train_transaction | 394 | 학습 거래, isFraud 정답 포함 |
| raw_test_transaction | 393 | 테스트 거래, isFraud 없음 |
| raw_train_identity | 41 | 학습 신원 정보, id_01~id_38 |
| raw_test_identity | 41 | 테스트 신원 정보, id-01~id-38 |
| raw_sample_submission | 2 | 제출 형식 예시. isFraud는 정답이 아님 |
| transactions | 9 | 결제 요청, 금액, 중복 요청 키, 모델 입력 |
| predictions | 6 | 위험 점수, 실제 모델 버전, 실행 상태 |
| decisions | 6 | 대응 상태, 사유, 정책 버전 |
| fraud_labels | 4 | 사후 정답과 확보 시점, 출처 |
| retraining_history | 7 | 재학습 실행 상태, 버전, 평가 지표 |
| score_policies | 9 | 결제 임계값, 변경자, 변경 사유 및 정책 이력 |

원본 테이블은 각 파일의 TransactionID를 기본키로 사용합니다. identity는 일부 거래에만 존재할 수 있어 transaction에서 LEFT JOIN으로 조회합니다. 원본 테이블에는 적재 순서 의존성을 피하려고 외래키를 만들지 않았습니다. train과 test는 별도로 연결해야 합니다.

서비스 관계: transactions → predictions → decisions. fraud_labels는 transactions와 1:1이며 실제 정답이 확보된 거래에만 생성합니다. retraining_history는 실행 단위 이력입니다. 원본 거래 ID는 서비스 ID와 다르므로 source_dataset과 source_transaction_id로 출처를 기록합니다.

## 주요 컬럼과 자료형

- `TransactionID`: BIGINT UNSIGNED, 원본 거래 식별자와 기본키.
- `TransactionAmt`: DECIMAL(20,6), 금액을 부동소수점 오차 없이 저장. CSV의 통화는 임의로 확정하지 않음.
- `TransactionDT`: BIGINT, 원본 상대 거래 시간. 실제 달력 날짜로 임의 변환하지 않음.
- `isFraud`: 학습 거래의 정답. 모델 입력에서 반드시 제외. 제출 예시의 동명 컬럼과 의미가 다름.
- `ProductCD`, `card*`, `addr*`, `dist*`, 이메일, `M*`, `id_*`/`id-*`, 장치 정보: TEXT로 원본 표기 유지. 숫자처럼 보이는 코드도 자동 인코딩하지 않음.
- `C*`, `D*`, `V*`: DECIMAL(38,18). 익명화 수치 특성으로, 세부 업무 의미는 확인되지 않았으므로 추측하지 않음.
- CSV 빈 필드는 SQL NULL로 변환. 원본 파일은 그대로 보존. SQL 수치 표기의 후행 0은 원본 문자열과 달라도 수치값은 같음.

871개 원본 컬럼 각각의 설명은 [COLUMN_DICTIONARY.md](COLUMN_DICTIONARY.md), 서비스 컬럼 각각의 설명은 [003_service_schema_draft.sql](003_service_schema_draft.sql)의 COMMENT에 있습니다.

## 미확정 사항과 적용 범위

서비스 구조는 초안입니다. 대응 상태값, 임계값, 모델 입력 컬럼 및 전처리, 모델 버전 규격, 통화 정책은 팀 합의 후 확정합니다. 모델 파일이 Git에 올라왔다고 가정하지 않았습니다.

`model_features`에는 isFraud를 넣지 않으며 최상위 isFraud는 DB CHECK로도 차단합니다. 이 제약만으로 모든 누수를 막지는 못하므로 API에서 모델 입력 허용 목록 검증이 필요합니다. 학습에서는 시간순 분할 후 학습 데이터에만 전처리를 fit해야 합니다.

전체 CSV 5개 1,890,062행에 대해 DECIMAL 범위·소수 자릿수·ID 중복·행 길이 검사를 통과했습니다. 검사 결과는 `full_csv_validation.json`에 있습니다. 이 설계는 전처리 및 학습용 수치형 변환을 대신하지 않습니다.

적재용 TSV는 탭·개행·역슬래시를 이스케이프하고 빈 필드를 MySQL NULL 표기로 변환합니다. 원본 CSV는 그대로 보존합니다. `.import/`는 Git 추적에서 제외됩니다. DB 적재 후 임시 파일은 재사용하지 말고 필요 시 검증된 원본에서 다시 생성하세요.

## 샘플 기대값

| TransactionID | TransactionAmt |
|---:|---:|
| 2987000 | 68.5 |
| 2987001 | 29.0 |
| 2987002 | 59.0 |
| 2987003 | 50.0 |
| 2987004 | 50.0 |

실행 결과는 별도 `SETUP_RESULT.md`에 기록합니다.
