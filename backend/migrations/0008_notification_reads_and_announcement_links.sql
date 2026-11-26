-- =============================================================================
-- DairySathi: per-farmer read state of broadcast notifications, and the link
-- between an announcement and the in-app notifications it created.
-- Idempotent, no BEGIN/COMMIT, and no semicolons inside comments (app.migrate
-- runs every file in one transaction and splits statements on semicolons).
-- =============================================================================

-- A broadcast notification (farmer_id NULL) is shared by all farmers of the cooperative,
-- so whether one farmer has read it is stored here, one row per notification and farmer.
CREATE TABLE IF NOT EXISTS notification_reads (
    id SERIAL PRIMARY KEY,
    notification_id INTEGER NOT NULL REFERENCES notifications(id) ON DELETE CASCADE,
    farmer_id INTEGER NOT NULL REFERENCES farmers(id) ON DELETE CASCADE,
    read_at TIMESTAMP WITHOUT TIME ZONE DEFAULT (NOW() AT TIME ZONE 'utc'),
    CONSTRAINT uq_notification_read_farmer UNIQUE (notification_id, farmer_id)
);
CREATE INDEX IF NOT EXISTS ix_notification_reads_id ON notification_reads (id);
CREATE INDEX IF NOT EXISTS ix_notification_reads_notification_id ON notification_reads (notification_id);
CREATE INDEX IF NOT EXISTS ix_notification_reads_farmer_id ON notification_reads (farmer_id);

-- In-app notifications created for an announcement (withdrawn when it is unpublished or deleted)
CREATE TABLE IF NOT EXISTS announcement_notifications (
    id SERIAL PRIMARY KEY,
    announcement_id INTEGER NOT NULL REFERENCES announcements(id) ON DELETE CASCADE,
    notification_id INTEGER NOT NULL REFERENCES notifications(id) ON DELETE CASCADE,
    CONSTRAINT uq_announcement_notification UNIQUE (announcement_id, notification_id)
);
CREATE INDEX IF NOT EXISTS ix_announcement_notifications_id ON announcement_notifications (id);
CREATE INDEX IF NOT EXISTS ix_announcement_notifications_announcement_id ON announcement_notifications (announcement_id);
CREATE INDEX IF NOT EXISTS ix_announcement_notifications_notification_id ON announcement_notifications (notification_id);
