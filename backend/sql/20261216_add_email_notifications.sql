-- FlowDesk email notification migration.
-- Back up the database before running. Execute once against the database in backend/.env.

ALTER TABLE users
    ADD COLUMN email VARCHAR(254) NULL COMMENT '通知邮箱' AFTER display_name,
    ADD UNIQUE KEY uk_users_email (email);

CREATE TABLE email_outbox (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '邮件队列ID',
    user_id BIGINT UNSIGNED NOT NULL COMMENT '接收用户ID',
    ticket_id BIGINT UNSIGNED NULL COMMENT '关联工单ID',
    recipient_email VARCHAR(254) NOT NULL COMMENT '收件邮箱快照',
    subject VARCHAR(255) NOT NULL COMMENT '邮件主题',
    body_text TEXT NOT NULL COMMENT '纯文本邮件正文',
    event_key VARCHAR(191) NOT NULL COMMENT '幂等事件键',
    status VARCHAR(16) NOT NULL DEFAULT 'PENDING' COMMENT 'PENDING/SENT/FAILED',
    attempts INT NOT NULL DEFAULT 0 COMMENT '已尝试次数',
    next_attempt_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '下次发送时间',
    last_error TEXT NULL COMMENT '最近一次错误',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    sent_at DATETIME NULL COMMENT '发送成功时间',
    PRIMARY KEY (id),
    UNIQUE KEY uk_email_outbox_event (event_key),
    KEY idx_email_outbox_status_next (status, next_attempt_at),
    KEY idx_email_outbox_user_created (user_id, created_at),
    CONSTRAINT fk_email_outbox_user FOREIGN KEY (user_id)
        REFERENCES users (id) ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_email_outbox_ticket FOREIGN KEY (ticket_id)
        REFERENCES tickets (id) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='邮件发送队列表';
