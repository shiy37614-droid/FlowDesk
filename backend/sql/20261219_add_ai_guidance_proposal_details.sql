-- Add nullable detail fields; preserve all existing proposal receipts.
-- Run once after 20261218_create_ai_guidance_proposals.sql.
ALTER TABLE ai_guidance_proposals
    ADD COLUMN ticket_id BIGINT UNSIGNED NULL,
    ADD COLUMN generated_by_id BIGINT UNSIGNED NULL,
    ADD COLUMN previous_values JSON NULL,
    ADD COLUMN suggested_changes JSON NULL,
    ADD COLUMN expires_at DATETIME NULL,
    ADD COLUMN adopted_by_id BIGINT UNSIGNED NULL,
    ADD INDEX idx_ai_guidance_proposals_ticket (ticket_id);
