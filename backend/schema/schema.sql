-- DairySathi database schema (sqlite). Generated; do not edit by hand.

CREATE TABLE cooperatives (
	id INTEGER NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	code VARCHAR(50) NOT NULL, 
	locality VARCHAR(100) NOT NULL, 
	district VARCHAR(100) NOT NULL, 
	state VARCHAR(100) NOT NULL, 
	contact_phone VARCHAR(20) NOT NULL, 
	contact_email VARCHAR(100), 
	vet_doctor_name VARCHAR(150), 
	vet_contact_phone VARCHAR(20), 
	address TEXT, 
	created_at DATETIME, 
	PRIMARY KEY (id)
);

CREATE UNIQUE INDEX ix_cooperatives_code ON cooperatives (code);

CREATE INDEX ix_cooperatives_id ON cooperatives (id);

CREATE TABLE admin_users (
	id INTEGER NOT NULL, 
	cooperative_id INTEGER NOT NULL, 
	username VARCHAR(100) NOT NULL, 
	email VARCHAR(150) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	full_name VARCHAR(150) NOT NULL, 
	role VARCHAR(50), 
	is_active BOOLEAN, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(cooperative_id) REFERENCES cooperatives (id)
);

CREATE INDEX ix_admin_users_cooperative_id ON admin_users (cooperative_id);

CREATE UNIQUE INDEX ix_admin_users_email ON admin_users (email);

CREATE INDEX ix_admin_users_id ON admin_users (id);

CREATE UNIQUE INDEX ix_admin_users_username ON admin_users (username);

CREATE TABLE farmers (
	id INTEGER NOT NULL, 
	cooperative_id INTEGER NOT NULL, 
	farmer_uid VARCHAR(50) NOT NULL, 
	full_name VARCHAR(150) NOT NULL, 
	phone VARCHAR(20) NOT NULL, 
	village VARCHAR(100) NOT NULL, 
	pin_code VARCHAR(10), 
	bank_account_no VARCHAR(50), 
	ifsc_code VARCHAR(20), 
	is_active BOOLEAN, 
	sms_enabled BOOLEAN, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(cooperative_id) REFERENCES cooperatives (id)
);

CREATE INDEX ix_farmers_cooperative_id ON farmers (cooperative_id);

CREATE UNIQUE INDEX ix_farmers_farmer_uid ON farmers (farmer_uid);

CREATE INDEX ix_farmers_id ON farmers (id);

CREATE INDEX ix_farmers_phone ON farmers (phone);

CREATE INDEX ix_farmers_village ON farmers (village);

CREATE TABLE announcements (
	id INTEGER NOT NULL, 
	cooperative_id INTEGER NOT NULL, 
	admin_id INTEGER, 
	title VARCHAR(200) NOT NULL, 
	title_kn VARCHAR(250), 
	content TEXT NOT NULL, 
	content_kn TEXT, 
	category VARCHAR(50), 
	target_audience VARCHAR(50), 
	target_village VARCHAR(100), 
	target_farmer_id INTEGER, 
	is_published BOOLEAN, 
	publish_date DATE NOT NULL, 
	expiry_date DATE, 
	sms_notify BOOLEAN, 
	official_link VARCHAR(255), 
	contact_info VARCHAR(150), 
	created_at DATETIME, 
	updated_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(cooperative_id) REFERENCES cooperatives (id), 
	FOREIGN KEY(admin_id) REFERENCES admin_users (id), 
	FOREIGN KEY(target_farmer_id) REFERENCES farmers (id)
);

CREATE INDEX ix_announcements_cooperative_id ON announcements (cooperative_id);

CREATE INDEX ix_announcements_id ON announcements (id);

CREATE TABLE cattle (
	id INTEGER NOT NULL, 
	cooperative_id INTEGER NOT NULL, 
	farmer_id INTEGER NOT NULL, 
	tag_number VARCHAR(50) NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	breed VARCHAR(100) NOT NULL, 
	age_years FLOAT, 
	gender VARCHAR(20), 
	milking_status VARCHAR(50), 
	daily_yield_estimate FLOAT, 
	health_notes TEXT, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(cooperative_id) REFERENCES cooperatives (id), 
	FOREIGN KEY(farmer_id) REFERENCES farmers (id)
);

CREATE INDEX ix_cattle_cooperative_id ON cattle (cooperative_id);

CREATE INDEX ix_cattle_farmer_id ON cattle (farmer_id);

CREATE INDEX ix_cattle_id ON cattle (id);

CREATE UNIQUE INDEX ix_cattle_tag_number ON cattle (tag_number);

CREATE TABLE cattle_requests (
	id INTEGER NOT NULL, 
	cooperative_id INTEGER NOT NULL, 
	farmer_id INTEGER NOT NULL, 
	request_type VARCHAR(50) NOT NULL, 
	details TEXT NOT NULL, 
	status VARCHAR(30), 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(cooperative_id) REFERENCES cooperatives (id), 
	FOREIGN KEY(farmer_id) REFERENCES farmers (id)
);

CREATE INDEX ix_cattle_requests_cooperative_id ON cattle_requests (cooperative_id);

CREATE INDEX ix_cattle_requests_farmer_id ON cattle_requests (farmer_id);

CREATE INDEX ix_cattle_requests_id ON cattle_requests (id);

CREATE TABLE farmer_accounts (
	id INTEGER NOT NULL, 
	farmer_id INTEGER NOT NULL, 
	pin_hash VARCHAR(255) NOT NULL, 
	language_preference VARCHAR(10), 
	is_active BOOLEAN, 
	last_login DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(farmer_id) REFERENCES farmers (id)
);

CREATE UNIQUE INDEX ix_farmer_accounts_farmer_id ON farmer_accounts (farmer_id);

CREATE INDEX ix_farmer_accounts_id ON farmer_accounts (id);

CREATE TABLE milk_rate_rules (
	id INTEGER NOT NULL, 
	cooperative_id INTEGER NOT NULL, 
	rule_name VARCHAR(100) NOT NULL, 
	version VARCHAR(20) NOT NULL, 
	calculation_method VARCHAR(50) NOT NULL, 
	flat_rate NUMERIC(10, 2) NOT NULL, 
	base_rate NUMERIC(10, 2) NOT NULL, 
	base_fat FLOAT NOT NULL, 
	base_snf FLOAT NOT NULL, 
	fat_rate_step NUMERIC(8, 4) NOT NULL, 
	snf_rate_step NUMERIC(8, 4) NOT NULL, 
	min_fat FLOAT NOT NULL, 
	max_fat FLOAT NOT NULL, 
	min_snf FLOAT NOT NULL, 
	max_snf FLOAT NOT NULL, 
	min_rate NUMERIC(10, 2) NOT NULL, 
	max_rate NUMERIC(10, 2) NOT NULL, 
	effective_date DATE NOT NULL, 
	effective_to DATE, 
	is_active BOOLEAN, 
	created_by_admin_id INTEGER, 
	created_at DATETIME, 
	updated_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(cooperative_id) REFERENCES cooperatives (id), 
	FOREIGN KEY(created_by_admin_id) REFERENCES admin_users (id)
);

CREATE INDEX ix_milk_rate_rules_cooperative_id ON milk_rate_rules (cooperative_id);

CREATE INDEX ix_milk_rate_rules_id ON milk_rate_rules (id);

CREATE TABLE notifications (
	id INTEGER NOT NULL, 
	cooperative_id INTEGER NOT NULL, 
	farmer_id INTEGER, 
	title VARCHAR(200) NOT NULL, 
	title_kn VARCHAR(250), 
	message TEXT NOT NULL, 
	message_kn TEXT, 
	category VARCHAR(50), 
	is_read BOOLEAN, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(cooperative_id) REFERENCES cooperatives (id), 
	FOREIGN KEY(farmer_id) REFERENCES farmers (id)
);

CREATE INDEX ix_notifications_cooperative_id ON notifications (cooperative_id);

CREATE INDEX ix_notifications_farmer_id ON notifications (farmer_id);

CREATE INDEX ix_notifications_id ON notifications (id);

CREATE TABLE passbook_download_audits (
	id INTEGER NOT NULL, 
	cooperative_id INTEGER NOT NULL, 
	farmer_id INTEGER NOT NULL, 
	requested_by_role VARCHAR(20) NOT NULL, 
	requested_by_id INTEGER NOT NULL, 
	period_start DATE NOT NULL, 
	period_end DATE NOT NULL, 
	record_count INTEGER, 
	total_milk_value NUMERIC(12, 2), 
	reference_number VARCHAR(100) NOT NULL, 
	generated_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(cooperative_id) REFERENCES cooperatives (id), 
	FOREIGN KEY(farmer_id) REFERENCES farmers (id)
);

CREATE INDEX ix_passbook_download_audits_cooperative_id ON passbook_download_audits (cooperative_id);

CREATE INDEX ix_passbook_download_audits_farmer_id ON passbook_download_audits (farmer_id);

CREATE INDEX ix_passbook_download_audits_id ON passbook_download_audits (id);

CREATE TABLE payment_settlements (
	id INTEGER NOT NULL, 
	cooperative_id INTEGER NOT NULL, 
	farmer_id INTEGER NOT NULL, 
	period_start DATE NOT NULL, 
	period_end DATE NOT NULL, 
	total_litres FLOAT NOT NULL, 
	calculated_amount NUMERIC(12, 2) NOT NULL, 
	approved_amount NUMERIC(12, 2) NOT NULL, 
	paid_amount NUMERIC(12, 2), 
	payment_mode VARCHAR(50), 
	reference_no VARCHAR(100), 
	payment_date DATE, 
	status VARCHAR(30), 
	created_at DATETIME, 
	status_note TEXT DEFAULT NULL, 
	updated_at DATETIME DEFAULT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(cooperative_id) REFERENCES cooperatives (id), 
	FOREIGN KEY(farmer_id) REFERENCES farmers (id)
);

CREATE INDEX ix_payment_settlements_cooperative_id ON payment_settlements (cooperative_id);

CREATE INDEX ix_payment_settlements_farmer_id ON payment_settlements (farmer_id);

CREATE INDEX ix_payment_settlements_id ON payment_settlements (id);

CREATE TABLE sms_campaigns (
	id INTEGER NOT NULL, 
	cooperative_id INTEGER NOT NULL, 
	admin_id INTEGER, 
	title VARCHAR(200) NOT NULL, 
	message TEXT NOT NULL, 
	target_audience VARCHAR(50), 
	target_locality VARCHAR(100), 
	target_farmer_id INTEGER, 
	recipient_count INTEGER, 
	is_mock_delivery BOOLEAN, 
	delivery_status VARCHAR(50), 
	sent_at DATETIME, 
	notes TEXT, 
	category VARCHAR(40) DEFAULT 'cooperative_notice', 
	PRIMARY KEY (id), 
	FOREIGN KEY(cooperative_id) REFERENCES cooperatives (id), 
	FOREIGN KEY(admin_id) REFERENCES admin_users (id)
);

CREATE INDEX ix_sms_campaigns_cooperative_id ON sms_campaigns (cooperative_id);

CREATE INDEX ix_sms_campaigns_id ON sms_campaigns (id);

CREATE TABLE announcement_notifications (
	id INTEGER NOT NULL, 
	announcement_id INTEGER NOT NULL, 
	notification_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(announcement_id) REFERENCES announcements (id) ON DELETE CASCADE, 
	FOREIGN KEY(notification_id) REFERENCES notifications (id) ON DELETE CASCADE, 
	CONSTRAINT uq_announcement_notification UNIQUE (announcement_id, notification_id)
);

CREATE INDEX ix_announcement_notifications_announcement_id ON announcement_notifications (announcement_id);

CREATE INDEX ix_announcement_notifications_id ON announcement_notifications (id);

CREATE INDEX ix_announcement_notifications_notification_id ON announcement_notifications (notification_id);

CREATE TABLE cattle_reminders (
	id INTEGER NOT NULL, 
	cooperative_id INTEGER NOT NULL, 
	farmer_id INTEGER NOT NULL, 
	cattle_id INTEGER, 
	title VARCHAR(200) NOT NULL, 
	title_kn VARCHAR(250), 
	care_type VARCHAR(50) NOT NULL, 
	due_date DATE NOT NULL, 
	status VARCHAR(30), 
	administered_date DATE, 
	administered_by VARCHAR(150), 
	next_due_date DATE, 
	veterinarian_notes TEXT, 
	guidance TEXT, 
	created_at DATETIME, 
	updated_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(cooperative_id) REFERENCES cooperatives (id), 
	FOREIGN KEY(farmer_id) REFERENCES farmers (id), 
	FOREIGN KEY(cattle_id) REFERENCES cattle (id)
);

CREATE INDEX ix_cattle_reminders_cattle_id ON cattle_reminders (cattle_id);

CREATE INDEX ix_cattle_reminders_cooperative_id ON cattle_reminders (cooperative_id);

CREATE INDEX ix_cattle_reminders_due_date ON cattle_reminders (due_date);

CREATE INDEX ix_cattle_reminders_farmer_id ON cattle_reminders (farmer_id);

CREATE INDEX ix_cattle_reminders_id ON cattle_reminders (id);

CREATE TABLE milk_collections (
	id INTEGER NOT NULL, 
	cooperative_id INTEGER NOT NULL, 
	farmer_id INTEGER NOT NULL, 
	collection_date DATE NOT NULL, 
	session VARCHAR(20) NOT NULL, 
	quantity_litres FLOAT NOT NULL, 
	fat_percentage FLOAT, 
	snf_percentage FLOAT, 
	rate_per_litre NUMERIC(12, 2) NOT NULL, 
	total_amount NUMERIC(12, 2) NOT NULL, 
	rate_rule_id INTEGER, 
	calculation_method VARCHAR(50), 
	record_status VARCHAR(30), 
	payment_status VARCHAR(30), 
	settlement_id INTEGER, 
	recorded_by_admin_id INTEGER, 
	correction_reason TEXT, 
	notes TEXT, 
	created_at DATETIME, 
	updated_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(cooperative_id) REFERENCES cooperatives (id), 
	FOREIGN KEY(farmer_id) REFERENCES farmers (id), 
	FOREIGN KEY(rate_rule_id) REFERENCES milk_rate_rules (id), 
	FOREIGN KEY(recorded_by_admin_id) REFERENCES admin_users (id), 
	CONSTRAINT uq_milk_farmer_date_session UNIQUE (farmer_id, collection_date, session)
);

CREATE INDEX ix_milk_collections_collection_date ON milk_collections (collection_date);

CREATE INDEX ix_milk_collections_cooperative_id ON milk_collections (cooperative_id);

CREATE INDEX ix_milk_collections_farmer_id ON milk_collections (farmer_id);

CREATE INDEX ix_milk_collections_id ON milk_collections (id);

CREATE UNIQUE INDEX uq_milk_farmer_date_session ON milk_collections (farmer_id, collection_date, session);

CREATE TABLE notification_reads (
	id INTEGER NOT NULL, 
	notification_id INTEGER NOT NULL, 
	farmer_id INTEGER NOT NULL, 
	read_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(notification_id) REFERENCES notifications (id) ON DELETE CASCADE, 
	FOREIGN KEY(farmer_id) REFERENCES farmers (id) ON DELETE CASCADE, 
	CONSTRAINT uq_notification_read_farmer UNIQUE (notification_id, farmer_id)
);

CREATE INDEX ix_notification_reads_farmer_id ON notification_reads (farmer_id);

CREATE INDEX ix_notification_reads_id ON notification_reads (id);

CREATE INDEX ix_notification_reads_notification_id ON notification_reads (notification_id);

CREATE TABLE settlement_status_history (
	id INTEGER NOT NULL, 
	settlement_id INTEGER NOT NULL, 
	from_status VARCHAR(30), 
	to_status VARCHAR(30) NOT NULL, 
	note TEXT, 
	admin_id INTEGER, 
	changed_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(settlement_id) REFERENCES payment_settlements (id), 
	FOREIGN KEY(admin_id) REFERENCES admin_users (id)
);

CREATE INDEX ix_settlement_status_history_id ON settlement_status_history (id);

CREATE INDEX ix_settlement_status_history_settlement_id ON settlement_status_history (settlement_id);

CREATE TABLE sms_notification_jobs (
	id INTEGER NOT NULL, 
	cooperative_id INTEGER NOT NULL, 
	campaign_id INTEGER, 
	source_type VARCHAR(50), 
	source_id INTEGER, 
	farmer_id INTEGER, 
	recipient_name VARCHAR(150) NOT NULL, 
	phone_number VARCHAR(20) NOT NULL, 
	message_text TEXT NOT NULL, 
	status VARCHAR(30), 
	error_message TEXT, 
	retry_count INTEGER, 
	max_retries INTEGER, 
	idempotency_key VARCHAR(100), 
	provider_ref VARCHAR(100), 
	is_mock BOOLEAN, 
	scheduled_at DATETIME, 
	sent_at DATETIME, 
	created_at DATETIME, 
	updated_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(cooperative_id) REFERENCES cooperatives (id), 
	FOREIGN KEY(campaign_id) REFERENCES sms_campaigns (id), 
	FOREIGN KEY(farmer_id) REFERENCES farmers (id)
);

CREATE INDEX ix_sms_notification_jobs_campaign_id ON sms_notification_jobs (campaign_id);

CREATE INDEX ix_sms_notification_jobs_cooperative_id ON sms_notification_jobs (cooperative_id);

CREATE INDEX ix_sms_notification_jobs_farmer_id ON sms_notification_jobs (farmer_id);

CREATE INDEX ix_sms_notification_jobs_id ON sms_notification_jobs (id);

CREATE UNIQUE INDEX ix_sms_notification_jobs_idempotency_key ON sms_notification_jobs (idempotency_key);

CREATE TABLE milk_record_audits (
	id INTEGER NOT NULL, 
	collection_id INTEGER NOT NULL, 
	admin_id INTEGER, 
	previous_quantity FLOAT NOT NULL, 
	new_quantity FLOAT NOT NULL, 
	previous_fat FLOAT, 
	new_fat FLOAT, 
	previous_snf FLOAT, 
	new_snf FLOAT, 
	previous_rate NUMERIC(12, 2), 
	new_rate NUMERIC(12, 2), 
	previous_amount NUMERIC(12, 2) NOT NULL, 
	new_amount NUMERIC(12, 2) NOT NULL, 
	reason VARCHAR(255) NOT NULL, 
	corrected_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(collection_id) REFERENCES milk_collections (id), 
	FOREIGN KEY(admin_id) REFERENCES admin_users (id)
);

CREATE INDEX ix_milk_record_audits_collection_id ON milk_record_audits (collection_id);

CREATE INDEX ix_milk_record_audits_id ON milk_record_audits (id);
