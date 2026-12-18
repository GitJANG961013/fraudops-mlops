USE fraudops;

CREATE TABLE IF NOT EXISTS model_transitions (
    id VARCHAR(32) PRIMARY KEY,
    action VARCHAR(16) NOT NULL,
    state VARCHAR(24) NOT NULL,
    requested_by VARCHAR(64) NOT NULL,
    reason VARCHAR(500) NOT NULL,
    expected_version VARCHAR(20) NOT NULL,
    requested_version VARCHAR(20) NULL,
    previous_version VARCHAR(20) NULL,
    target_version VARCHAR(20) NULL,
    error VARCHAR(64) NULL,
    requested_at DATETIME(6) NOT NULL,
    finished_at DATETIME(6) NULL,
    INDEX idx_model_transitions_state_requested (state, requested_at, id),
    INDEX idx_model_transitions_finished (finished_at, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
