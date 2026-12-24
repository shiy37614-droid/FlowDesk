-- FlowDesk in-app notifications
-- Run once against the same MySQL database configured in backend/.env.

CREATE TABLE IF NOT EXISTS notifications (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '通知ID',
    user_id BIGINT UNSIGNED NOT NULL COMMENT '接收用户ID',
    ticket_id BIGINT UNSIGNED NULL COMMENT '关联工单ID',
    notification_type VARCHAR(50) NOT NULL COMMENT '通知类型',
    title VARCHAR(200) NOT NULL COMMENT '通知标题',
    message TEXT NOT NULL COMMENT '通知内容',
    event_key VARCHAR(191) NOT NULL COMMENT '幂等事件键，避免重复通知',
    link_url VARCHAR(255) NULL COMMENT '前端跳转地址',
    is_read TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否已读',
    read_at DATETIME NULL COMMENT '阅读时间',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '通知创建时间',
    PRIMARY KEY (id),
    UNIQUE KEY uk_notifications_user_event (user_id, event_key),
    KEY idx_notifications_user_read_created (user_id, is_read, created_at),
    KEY idx_notifications_ticket_created (ticket_id, created_at),
    CONSTRAINT fk_notifications_user
        FOREIGN KEY (user_id) REFERENCES users (id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_notifications_ticket
        FOREIGN KEY (ticket_id) REFERENCES tickets (id)
        ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci
  COMMENT='站内通知表';
