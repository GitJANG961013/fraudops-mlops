USE fraudops;

CREATE TABLE IF NOT EXISTS score_policies (
    id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    `signal` INT NOT NULL,
    auth INT NOT NULL,
    block INT NOT NULL,
    changed_by VARCHAR(64) NOT NULL,
    reason VARCHAR(500) NOT NULL,
    created_at DATETIME(6) NOT NULL,
    request_key VARCHAR(32) NULL,
    previous_id INT NULL,
    UNIQUE KEY uq_score_policies_request_key (request_key),
    UNIQUE KEY uq_score_policies_previous_id (previous_id),
    CONSTRAINT fk_score_policies_previous FOREIGN KEY (previous_id) REFERENCES score_policies (id),
    CONSTRAINT ck_score_policies_thresholds CHECK (1 <= `signal` AND `signal` < auth AND auth < block AND block <= 100)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO score_policies (id, `signal`, auth, block, changed_by, reason, created_at)
VALUES (1, 51, 71, 81, 'system', 'Initial checkout policy', UTC_TIMESTAMP(6))
ON DUPLICATE KEY UPDATE id = id;
