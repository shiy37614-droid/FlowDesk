-- FlowDesk User Management migration
-- Run once against the database configured in backend/.env.
-- Existing accounts are kept enabled by default.

ALTER TABLE users
    ADD COLUMN is_active TINYINT(1) NOT NULL DEFAULT 1
    COMMENT '账号是否启用';

CREATE INDEX idx_users_is_active_role
    ON users (is_active, role_id);
