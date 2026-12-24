-- FlowDesk SLA policy setup (MySQL 8.0.16+)
-- Run once against the FlowDesk application database before starting the updated API.

CREATE TABLE IF NOT EXISTS sla_policies (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    priority VARCHAR(16) NOT NULL,
    first_response_hours INT NULL,
    resolution_hours INT NULL,
    enabled TINYINT(1) NOT NULL DEFAULT 0,
    updated_by_id BIGINT UNSIGNED NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT uk_sla_policies_priority UNIQUE (priority),
    CONSTRAINT chk_sla_first_response_positive
        CHECK (first_response_hours IS NULL OR first_response_hours > 0),
    CONSTRAINT chk_sla_resolution_positive
        CHECK (resolution_hours IS NULL OR resolution_hours > 0),
    CONSTRAINT chk_sla_enabled_targets_required
        CHECK (enabled = 0 OR (first_response_hours IS NOT NULL AND resolution_hours IS NOT NULL)),
    CONSTRAINT fk_sla_policies_updated_by
        FOREIGN KEY (updated_by_id) REFERENCES users(id)
        ON DELETE SET NULL ON UPDATE RESTRICT
) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci
  COMMENT='工单 SLA 时限策略';

INSERT INTO sla_policies (priority, enabled)
VALUES ('LOW', 0), ('NORMAL', 0), ('HIGH', 0)
ON DUPLICATE KEY UPDATE priority = VALUES(priority);
