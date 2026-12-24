-- FlowDesk customer satisfaction migration.
-- Run once against the database configured in backend/.env.

CREATE TABLE IF NOT EXISTS ticket_satisfactions (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    ticket_id BIGINT UNSIGNED NOT NULL,
    customer_id BIGINT UNSIGNED NOT NULL,
    agent_id BIGINT UNSIGNED NULL,
    rating SMALLINT NOT NULL,
    feedback TEXT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_ticket_satisfactions_ticket (ticket_id),
    KEY idx_ticket_satisfactions_agent_created (agent_id, created_at),
    KEY idx_ticket_satisfactions_customer_created (customer_id, created_at),
    KEY idx_ticket_satisfactions_created (created_at),
    CONSTRAINT fk_ticket_satisfactions_ticket
        FOREIGN KEY (ticket_id) REFERENCES tickets (id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_ticket_satisfactions_customer
        FOREIGN KEY (customer_id) REFERENCES users (id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_ticket_satisfactions_agent
        FOREIGN KEY (agent_id) REFERENCES users (id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT chk_ticket_satisfaction_rating CHECK (rating BETWEEN 1 AND 5)
) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci
  COMMENT='工单客户满意度评价（每张工单仅一次）';
