-- Base receipts. Apply 20261219_add_ai_guidance_proposal_details.sql separately.
CREATE TABLE IF NOT EXISTS ai_guidance_proposals (
    proposal_digest VARCHAR(64) NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    adopted_at DATETIME NULL,
    PRIMARY KEY (proposal_digest),
    KEY idx_ai_guidance_proposals_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='AI 工单建议生成与采纳记录';
