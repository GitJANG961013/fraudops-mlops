-- 결제 API용 초안. 상태값, 임계값, 모델 입력 규격은 팀 합의 전입니다.
SET NAMES utf8mb4;
USE fraudops;

CREATE TABLE IF NOT EXISTS transactions (
    transaction_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY COMMENT '서비스 내부 거래 ID. 원본 CSV ID와 별개',
    idempotency_key VARCHAR(128) NOT NULL UNIQUE COMMENT '중복 결제 요청 식별 키. API에서 생성 및 검증',
    source_dataset VARCHAR(32) NULL COMMENT '시뮬레이션 출처 train 또는 test. 실제 요청은 NULL',
    source_transaction_id BIGINT UNSIGNED NULL COMMENT '시뮬레이션 원본 TransactionID. 출처와 함께 해석',
    amount DECIMAL(20,6) NOT NULL COMMENT '요청 거래 금액. 소수 정밀도는 원본 샘플을 고려한 초안',
    currency CHAR(3) NULL COMMENT 'API 통화 코드. CSV에는 없으므로 임의로 채우지 않음',
    product_code VARCHAR(32) NULL COMMENT '상품 코드. 원본 ProductCD에 대응 가능',
    model_features JSON NULL COMMENT '모델 담당자 규격 확정 후 저장할 입력. isFraud 포함 금지',
    created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT '서비스 거래 기록 생성 시각. 연결 시간대는 UTC 권장',
    CONSTRAINT chk_transaction_amount CHECK (amount >= 0),
    CONSTRAINT chk_features_no_label CHECK (model_features IS NULL OR JSON_CONTAINS_PATH(model_features, 'one', '$.isFraud') = 0),
    INDEX idx_transaction_source (source_dataset, source_transaction_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='결제 요청 저장 초안. 정답을 분리하고 요청 중복 방지';

CREATE TABLE IF NOT EXISTS predictions (
    prediction_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY COMMENT '예측 이력 ID',
    transaction_id BIGINT UNSIGNED NOT NULL COMMENT '서비스 거래 ID. transactions 참조',
    risk_score DECIMAL(10,9) NULL COMMENT '0~1 위험 점수 초안. 예측 실패 시 NULL',
    model_version VARCHAR(128) NOT NULL COMMENT '실제로 사용하거나 로딩을 시도한 모델 버전',
    prediction_status VARCHAR(32) NOT NULL COMMENT '예측 실행 상태 자유 문자열. 값 목록 팀 합의 전 초안',
    predicted_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT '예측 기록 생성 시각',
    CONSTRAINT fk_prediction_transaction FOREIGN KEY (transaction_id) REFERENCES transactions(transaction_id),
    CONSTRAINT chk_risk_score CHECK (risk_score IS NULL OR risk_score BETWEEN 0 AND 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='모델 예측 이력 초안. 한 거래의 여러 예측 허용';

CREATE TABLE IF NOT EXISTS decisions (
    decision_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY COMMENT '대응 이력 ID',
    prediction_id BIGINT UNSIGNED NOT NULL COMMENT '대응 근거가 된 예측 ID. 거래는 predictions로 연결',
    response_status VARCHAR(32) NOT NULL COMMENT '결제 대응 상태. 허용값은 프론트 협의 전 초안',
    policy_version VARCHAR(128) NOT NULL COMMENT '적용한 대응 정책 버전. 임계값 추적용',
    reason TEXT NULL COMMENT '대응 사유 또는 예측 오류 설명',
    decided_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT '대응 기록 시각',
    CONSTRAINT fk_decision_prediction FOREIGN KEY (prediction_id) REFERENCES predictions(prediction_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='결제 대응 이력 초안. 상태값과 임계값 미확정';

CREATE TABLE IF NOT EXISTS fraud_labels (
    transaction_id BIGINT UNSIGNED PRIMARY KEY COMMENT '정답이 확인된 서비스 거래 ID',
    is_fraud TINYINT UNSIGNED NOT NULL COMMENT '사후 정답 0 또는 1. 결제 시점 모델 입력에 사용 금지',
    label_source VARCHAR(128) NOT NULL COMMENT '정답 확인 출처. 시뮬레이션 또는 사후 확인 방식',
    labeled_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT '정답을 확보한 시각',
    CONSTRAINT fk_label_transaction FOREIGN KEY (transaction_id) REFERENCES transactions(transaction_id),
    CONSTRAINT chk_label_value CHECK (is_fraud IN (0, 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='학습 평가용 사후 정답. 예측 입력과 별도 보관';

CREATE TABLE IF NOT EXISTS retraining_history (
    retraining_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY COMMENT '재학습 실행 이력 ID',
    run_id VARCHAR(128) NOT NULL UNIQUE COMMENT 'MLflow 또는 Airflow와 연결할 실행 식별자 초안',
    model_version VARCHAR(128) NULL COMMENT '학습 결과 모델 버전. 실패 또는 미등록 시 NULL',
    run_status VARCHAR(32) NOT NULL COMMENT '학습 실행 상태. 값 목록 팀 합의 전 초안',
    metrics JSON NULL COMMENT '평가 지표. Precision Recall F1 등 실제 계산 결과만 기록',
    started_at DATETIME(6) NOT NULL COMMENT '실제 학습 시작 시각. UTC 기준 저장',
    finished_at DATETIME(6) NULL COMMENT '실제 학습 종료 시각. 진행 중 NULL'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='재학습 실행 결과 초안. 배포 승인 정책은 별도 확정';
