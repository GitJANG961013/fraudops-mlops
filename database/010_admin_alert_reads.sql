USE fraudops;

CREATE TABLE IF NOT EXISTS admin_alert_reads (
    alert_id BIGINT UNSIGNED PRIMARY KEY COMMENT '고위험 차단 판정 ID',
    read_at DATETIME(6) NOT NULL COMMENT '관리자 공용 알림을 처음 읽은 UTC 시각',
    CONSTRAINT fk_admin_alert_read_decision FOREIGN KEY (alert_id) REFERENCES decisions (decision_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='관리자 알림 읽음 이력';
