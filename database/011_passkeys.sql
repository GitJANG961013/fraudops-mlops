USE fraudops;

CREATE TABLE IF NOT EXISTS passkey_credentials (
    credential_hash CHAR(64) PRIMARY KEY,
    account_id VARCHAR(64) NOT NULL,
    credential_id BLOB NOT NULL,
    public_key BLOB NOT NULL,
    sign_count BIGINT UNSIGNED NOT NULL,
    INDEX idx_passkey_account (account_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS passkey_registrations (
    request_id CHAR(32) PRIMARY KEY,
    account_id VARCHAR(64) NOT NULL,
    challenge BINARY(32) NOT NULL,
    expires_at DATETIME(6) NOT NULL,
    INDEX idx_passkey_registration_expiry (expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS passkey_transactions (
    transaction_id BIGINT UNSIGNED PRIMARY KEY,
    account_id VARCHAR(64) NOT NULL,
    challenge BINARY(32) NULL,
    CONSTRAINT fk_passkey_transaction FOREIGN KEY (transaction_id) REFERENCES transactions (transaction_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
