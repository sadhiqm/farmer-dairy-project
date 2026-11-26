-- =============================================================================
-- DairySathi Phase 5: settlement status workflow + SMS campaign categories.
-- Idempotent, no BEGIN/COMMIT, and no semicolons inside comments (app.migrate
-- runs every file in one transaction and splits statements on semicolons).
-- =============================================================================

-- Settlement workflow: approved (pending payment), on_hold, failed, completed (paid), cancelled
ALTER TABLE payment_settlements ADD COLUMN IF NOT EXISTS status_note TEXT;
ALTER TABLE payment_settlements ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT (NOW() AT TIME ZONE 'utc');

-- Audit trail of every status change (who, when, from, to, why)
CREATE TABLE IF NOT EXISTS settlement_status_history (
    id SERIAL PRIMARY KEY,
    settlement_id INTEGER NOT NULL REFERENCES payment_settlements(id),
    from_status VARCHAR(30),
    to_status VARCHAR(30) NOT NULL,
    note TEXT,
    admin_id INTEGER REFERENCES admin_users(id),
    changed_at TIMESTAMP WITHOUT TIME ZONE DEFAULT (NOW() AT TIME ZONE 'utc')
);
CREATE INDEX IF NOT EXISTS ix_settlement_status_history_settlement_id
    ON settlement_status_history (settlement_id);

-- SMS campaign category: scheme, vaccination_camp, cooperative_notice, payment, advisory
ALTER TABLE sms_campaigns ADD COLUMN IF NOT EXISTS category VARCHAR(40) DEFAULT 'cooperative_notice';
