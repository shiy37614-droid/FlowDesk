-- FlowDesk UI 2.6: remote AI usage tracking and cost estimation.
-- Run once against the configured FlowDesk MySQL database.
CREATE TABLE IF NOT EXISTS ai_usage_records (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  actor_user_id BIGINT UNSIGNED NULL,
  actor_username VARCHAR(50) NULL,
  actor_role VARCHAR(20) NULL,
  provider VARCHAR(40) NOT NULL DEFAULT 'DeepSeek',
  model VARCHAR(100) NOT NULL,
  request_type VARCHAR(40) NOT NULL DEFAULT 'TICKET_ASSIST',
  status VARCHAR(16) NOT NULL,
  fallback_used TINYINT(1) NOT NULL DEFAULT 0,
  usage_available TINYINT(1) NOT NULL DEFAULT 0,
  input_tokens INT UNSIGNED NOT NULL DEFAULT 0,
  cached_input_tokens INT UNSIGNED NOT NULL DEFAULT 0,
  output_tokens INT UNSIGNED NOT NULL DEFAULT 0,
  total_tokens INT UNSIGNED NOT NULL DEFAULT 0,
  duration_ms INT UNSIGNED NULL,
  error_code VARCHAR(64) NULL,
  currency CHAR(3) NOT NULL DEFAULT 'CNY',
  input_price_per_million DECIMAL(18,8) NOT NULL DEFAULT 0,
  cached_input_price_per_million DECIMAL(18,8) NOT NULL DEFAULT 0,
  output_price_per_million DECIMAL(18,8) NOT NULL DEFAULT 0,
  estimated_cost DECIMAL(18,8) NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_ai_usage_created_at (created_at),
  KEY idx_ai_usage_status_created (status, created_at),
  KEY idx_ai_usage_actor_created (actor_user_id, created_at),
  KEY idx_ai_usage_model_created (model, created_at),
  CONSTRAINT fk_ai_usage_actor FOREIGN KEY (actor_user_id)
    REFERENCES users(id) ON DELETE SET NULL,
  CONSTRAINT chk_ai_usage_status CHECK (status IN ('SUCCESS', 'FAILED'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
