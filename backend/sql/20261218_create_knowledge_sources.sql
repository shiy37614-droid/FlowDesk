CREATE TABLE IF NOT EXISTS knowledge_sources (
    ticket_id BIGINT UNSIGNED NOT NULL,
    article_id BIGINT UNSIGNED NOT NULL,
    submitted_by BIGINT UNSIGNED NOT NULL,
    engine VARCHAR(16) NOT NULL,
    draft_digest VARCHAR(64) NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    submitted_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    published_at DATETIME NULL,
    PRIMARY KEY (ticket_id),
    UNIQUE KEY uq_knowledge_sources_article (article_id),
    KEY idx_knowledge_sources_submitted (submitted_at),
    CONSTRAINT fk_knowledge_sources_ticket FOREIGN KEY (ticket_id) REFERENCES tickets(id) ON DELETE RESTRICT,
    CONSTRAINT fk_knowledge_sources_article FOREIGN KEY (article_id) REFERENCES knowledge_articles(id) ON DELETE RESTRICT,
    CONSTRAINT fk_knowledge_sources_submitter FOREIGN KEY (submitted_by) REFERENCES users(id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='工单知识沉淀来源与审核版本';
