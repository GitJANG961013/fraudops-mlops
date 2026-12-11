USE fraudops;

CREATE TABLE IF NOT EXISTS pass_challenges (
    challenge_id CHAR(32) PRIMARY KEY,
    prediction_id BIGINT UNSIGNED NOT NULL,
    attempt SMALLINT UNSIGNED NOT NULL,
    status VARCHAR(16) NOT NULL,
    expires_at DATETIME(6) NOT NULL,
    resolved_at DATETIME(6) NULL,
    CONSTRAINT fk_pass_prediction FOREIGN KEY (prediction_id) REFERENCES predictions (prediction_id),
    CONSTRAINT uq_pass_attempt UNIQUE (prediction_id, attempt),
    CONSTRAINT chk_pass_attempt CHECK (attempt BETWEEN 1 AND 2),
    CONSTRAINT chk_pass_status CHECK (status IN ('PENDING', 'VERIFIED', 'FAILED', 'EXPIRED', 'UNAVAILABLE'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='모의 PASS 본인확인 시도 및 처리 이력, 시간은 UTC';
