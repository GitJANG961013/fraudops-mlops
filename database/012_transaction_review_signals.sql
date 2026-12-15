USE fraudops;

CREATE TABLE IF NOT EXISTS transaction_review_signals (
    transaction_id BIGINT UNSIGNED PRIMARY KEY,
    model_version VARCHAR(128) NOT NULL,
    reasons JSON NOT NULL,
    detected_at DATETIME(6) NOT NULL,
    CONSTRAINT fk_transaction_review_signals_transaction
        FOREIGN KEY (transaction_id) REFERENCES transactions(transaction_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

GRANT SELECT, INSERT ON fraudops.transaction_review_signals TO 'fraudops_backend'@'localhost';
GRANT SELECT (transaction_id) ON fraudops.fraud_labels TO 'fraudops_backend'@'localhost';
