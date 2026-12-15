USE fraudops;

CREATE TABLE IF NOT EXISTS email_payment_codes (
    challenge_id CHAR(32) PRIMARY KEY,
    code_digest BINARY(32) NULL,
    failed_attempts SMALLINT UNSIGNED NOT NULL DEFAULT 0,
    CONSTRAINT fk_email_code_challenge FOREIGN KEY (challenge_id) REFERENCES pass_challenges (challenge_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='결제 이메일 인증 코드 다이제스트 및 실패 횟수';
