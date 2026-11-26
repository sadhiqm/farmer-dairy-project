import datetime
from sqlalchemy import Column, Integer, String, Float, Boolean, Date, DateTime, Text, ForeignKey, Numeric, UniqueConstraint
from sqlalchemy.orm import relationship
from app.database import Base
from app.timeutil import utcnow

# Money/rate columns are exact NUMERIC in the database; asdecimal=False hands the app a float
# that is already 2-dp (all arithmetic goes through app.money).
Money = Numeric(12, 2, asdecimal=False)
Rate = Numeric(10, 2, asdecimal=False)
RateStep = Numeric(8, 4, asdecimal=False)


class Cooperative(Base):
    __tablename__ = "cooperatives"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    code = Column(String(50), unique=True, index=True, nullable=False)
    locality = Column(String(100), nullable=False)
    district = Column(String(100), nullable=False, default="Shivamogga")
    state = Column(String(100), nullable=False, default="Karnataka")
    contact_phone = Column(String(20), nullable=False)
    contact_email = Column(String(100), nullable=True)
    vet_doctor_name = Column(String(150), nullable=True)
    vet_contact_phone = Column(String(20), nullable=True)
    address = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow)

    # Relationships
    admins = relationship("AdminUser", back_populates="cooperative", cascade="all, delete-orphan")
    farmers = relationship("Farmer", back_populates="cooperative", cascade="all, delete-orphan")
    rate_rules = relationship("MilkRateRule", back_populates="cooperative", cascade="all, delete-orphan")
    collections = relationship("MilkCollection", back_populates="cooperative", cascade="all, delete-orphan")
    cattle = relationship("Cattle", back_populates="cooperative", cascade="all, delete-orphan")
    reminders = relationship("CattleReminder", back_populates="cooperative", cascade="all, delete-orphan")
    settlements = relationship("PaymentSettlement", back_populates="cooperative", cascade="all, delete-orphan")
    notifications = relationship("Notification", back_populates="cooperative", cascade="all, delete-orphan")
    sms_campaigns = relationship("SMSCampaign", back_populates="cooperative", cascade="all, delete-orphan")
    announcements = relationship("Announcement", back_populates="cooperative", cascade="all, delete-orphan")
    sms_jobs = relationship("SMSNotificationJob", back_populates="cooperative", cascade="all, delete-orphan")
    passbook_audits = relationship("PassbookDownloadAudit", back_populates="cooperative", cascade="all, delete-orphan")


class AdminUser(Base):
    __tablename__ = "admin_users"

    id = Column(Integer, primary_key=True, index=True)
    cooperative_id = Column(Integer, ForeignKey("cooperatives.id"), nullable=False, index=True)
    username = Column(String(100), unique=True, index=True, nullable=False)
    email = Column(String(150), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    full_name = Column(String(150), nullable=False)
    role = Column(String(50), default="admin") # admin, supervisor
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utcnow)

    cooperative = relationship("Cooperative", back_populates="admins")


class Farmer(Base):
    __tablename__ = "farmers"

    id = Column(Integer, primary_key=True, index=True)
    cooperative_id = Column(Integer, ForeignKey("cooperatives.id"), nullable=False, index=True)
    farmer_uid = Column(String(50), unique=True, index=True, nullable=False)
    full_name = Column(String(150), nullable=False)
    phone = Column(String(20), nullable=False, index=True)
    village = Column(String(100), nullable=False, index=True)
    pin_code = Column(String(10), nullable=True)
    bank_account_no = Column(String(50), nullable=True)
    ifsc_code = Column(String(20), nullable=True)
    is_active = Column(Boolean, default=True)
    sms_enabled = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utcnow)

    # Relationships
    cooperative = relationship("Cooperative", back_populates="farmers")
    account = relationship("FarmerAccount", back_populates="farmer", uselist=False, cascade="all, delete-orphan")
    cattle = relationship("Cattle", back_populates="farmer", cascade="all, delete-orphan")
    collections = relationship("MilkCollection", back_populates="farmer", cascade="all, delete-orphan")
    reminders = relationship("CattleReminder", back_populates="farmer", cascade="all, delete-orphan")
    settlements = relationship("PaymentSettlement", back_populates="farmer", cascade="all, delete-orphan")
    notifications = relationship("Notification", back_populates="farmer", cascade="all, delete-orphan")
    announcements = relationship("Announcement", back_populates="farmer")
    sms_jobs = relationship("SMSNotificationJob", back_populates="farmer")
    passbook_audits = relationship("PassbookDownloadAudit", back_populates="farmer")


class FarmerAccount(Base):
    __tablename__ = "farmer_accounts"

    id = Column(Integer, primary_key=True, index=True)
    farmer_id = Column(Integer, ForeignKey("farmers.id"), unique=True, nullable=False, index=True)
    pin_hash = Column(String(255), nullable=False)
    language_preference = Column(String(10), default="en") # en, kn
    is_active = Column(Boolean, default=True)
    last_login = Column(DateTime, nullable=True)

    farmer = relationship("Farmer", back_populates="account")


class Cattle(Base):
    __tablename__ = "cattle"

    id = Column(Integer, primary_key=True, index=True)
    cooperative_id = Column(Integer, ForeignKey("cooperatives.id"), nullable=False, index=True)
    farmer_id = Column(Integer, ForeignKey("farmers.id"), nullable=False, index=True)
    tag_number = Column(String(50), unique=True, index=True, nullable=False)
    name = Column(String(100), nullable=False)
    breed = Column(String(100), nullable=False)
    age_years = Column(Float, nullable=True)
    gender = Column(String(20), default="Female") # Female, Male
    milking_status = Column(String(50), default="Milking") # Milking, Dry, Pregnant, Heifer
    daily_yield_estimate = Column(Float, default=0.0)
    health_notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow)

    cooperative = relationship("Cooperative", back_populates="cattle")
    farmer = relationship("Farmer", back_populates="cattle")
    reminders = relationship("CattleReminder", back_populates="cattle", cascade="all, delete-orphan")


class CattleReminder(Base):
    __tablename__ = "cattle_reminders"

    id = Column(Integer, primary_key=True, index=True)
    cooperative_id = Column(Integer, ForeignKey("cooperatives.id"), nullable=False, index=True)
    farmer_id = Column(Integer, ForeignKey("farmers.id"), nullable=False, index=True)
    cattle_id = Column(Integer, ForeignKey("cattle.id"), nullable=True, index=True)
    title = Column(String(200), nullable=False)
    title_kn = Column(String(250), nullable=True)
    care_type = Column(String(50), nullable=False) # vaccination, deworming, vet_camp, health_check, nutrition
    due_date = Column(Date, nullable=False, index=True)
    status = Column(String(30), default="upcoming") # upcoming, due_soon, overdue, completed, cancelled
    administered_date = Column(Date, nullable=True)
    administered_by = Column(String(150), nullable=True)
    next_due_date = Column(Date, nullable=True)
    veterinarian_notes = Column(Text, nullable=True)
    guidance = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    cooperative = relationship("Cooperative", back_populates="reminders")
    farmer = relationship("Farmer", back_populates="reminders")
    cattle = relationship("Cattle", back_populates="reminders")


class MilkRateRule(Base):
    __tablename__ = "milk_rate_rules"

    id = Column(Integer, primary_key=True, index=True)
    cooperative_id = Column(Integer, ForeignKey("cooperatives.id"), nullable=False, index=True)
    rule_name = Column(String(100), nullable=False, default="Standard Quality Matrix (Demo)")
    version = Column(String(20), nullable=False, default="1.0")
    calculation_method = Column(String(50), nullable=False, default="fat_snf_formula") # "fat_snf_formula" or "flat_rate"
    flat_rate = Column(Rate, nullable=False, default=40.0) # Used when calculation_method == 'flat_rate'
    base_rate = Column(Rate, nullable=False, default=40.0) # Base rate per litre at standard quality
    base_fat = Column(Float, nullable=False, default=4.0)
    base_snf = Column(Float, nullable=False, default=8.5)
    fat_rate_step = Column(RateStep, nullable=False, default=0.45) # Rate adjustment per 0.1% fat diff
    snf_rate_step = Column(RateStep, nullable=False, default=0.30) # Rate adjustment per 0.1% snf diff
    min_fat = Column(Float, nullable=False, default=2.0)
    max_fat = Column(Float, nullable=False, default=12.0)
    min_snf = Column(Float, nullable=False, default=5.0)
    max_snf = Column(Float, nullable=False, default=12.0)
    min_rate = Column(Rate, nullable=False, default=20.0)
    max_rate = Column(Rate, nullable=False, default=80.0)
    effective_date = Column(Date, nullable=False, default=datetime.date.today)
    effective_to = Column(Date, nullable=True)
    is_active = Column(Boolean, default=True)
    created_by_admin_id = Column(Integer, ForeignKey("admin_users.id"), nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    cooperative = relationship("Cooperative", back_populates="rate_rules")
    creator = relationship("AdminUser")


class MilkCollection(Base):
    __tablename__ = "milk_collections"

    id = Column(Integer, primary_key=True, index=True)
    cooperative_id = Column(Integer, ForeignKey("cooperatives.id"), nullable=False, index=True)
    farmer_id = Column(Integer, ForeignKey("farmers.id"), nullable=False, index=True)
    collection_date = Column(Date, nullable=False, index=True)
    session = Column(String(20), nullable=False) # morning, evening
    quantity_litres = Column(Float, nullable=False)
    fat_percentage = Column(Float, nullable=True)
    snf_percentage = Column(Float, nullable=True)
    rate_per_litre = Column(Money, nullable=False)
    total_amount = Column(Money, nullable=False)
    rate_rule_id = Column(Integer, ForeignKey("milk_rate_rules.id"), nullable=True)
    calculation_method = Column(String(50), default="fat_snf_formula") # "fat_snf_formula" or "flat_rate"
    record_status = Column(String(30), default="recorded") # "recorded", "corrected"
    payment_status = Column(String(30), default="pending") # pending, approved, settled
    settlement_id = Column(Integer, nullable=True)
    recorded_by_admin_id = Column(Integer, ForeignKey("admin_users.id"), nullable=True)
    correction_reason = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    cooperative = relationship("Cooperative", back_populates="collections")
    farmer = relationship("Farmer", back_populates="collections")
    rate_rule = relationship("MilkRateRule")
    audits = relationship("MilkRecordAudit", back_populates="collection", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("farmer_id", "collection_date", "session", name="uq_milk_farmer_date_session"),
    )


class MilkRecordAudit(Base):
    __tablename__ = "milk_record_audits"

    id = Column(Integer, primary_key=True, index=True)
    collection_id = Column(Integer, ForeignKey("milk_collections.id"), nullable=False, index=True)
    admin_id = Column(Integer, ForeignKey("admin_users.id"), nullable=True)
    previous_quantity = Column(Float, nullable=False)
    new_quantity = Column(Float, nullable=False)
    previous_fat = Column(Float, nullable=True)
    new_fat = Column(Float, nullable=True)
    previous_snf = Column(Float, nullable=True)
    new_snf = Column(Float, nullable=True)
    previous_rate = Column(Money, nullable=True)
    new_rate = Column(Money, nullable=True)
    previous_amount = Column(Money, nullable=False)
    new_amount = Column(Money, nullable=False)
    reason = Column(String(255), nullable=False)
    corrected_at = Column(DateTime, default=utcnow)

    collection = relationship("MilkCollection", back_populates="audits")
    admin = relationship("AdminUser")


class PaymentSettlement(Base):
    __tablename__ = "payment_settlements"

    id = Column(Integer, primary_key=True, index=True)
    cooperative_id = Column(Integer, ForeignKey("cooperatives.id"), nullable=False, index=True)
    farmer_id = Column(Integer, ForeignKey("farmers.id"), nullable=False, index=True)
    period_start = Column(Date, nullable=False)
    period_end = Column(Date, nullable=False)
    total_litres = Column(Float, nullable=False)
    calculated_amount = Column(Money, nullable=False)
    approved_amount = Column(Money, nullable=False)
    paid_amount = Column(Money, default=0.0)
    payment_mode = Column(String(50), default="Direct Deposit") # Direct Deposit, Bank Transfer, Cash
    reference_no = Column(String(100), nullable=True)
    payment_date = Column(Date, nullable=True)
    # approved (= pending payment), on_hold, failed, completed (= paid/settled), cancelled
    status = Column(String(30), default="approved")
    status_note = Column(Text, nullable=True)  # reason for the latest hold / failure / cancellation
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    cooperative = relationship("Cooperative", back_populates="settlements")
    farmer = relationship("Farmer", back_populates="settlements")
    history = relationship(
        "SettlementStatusHistory", back_populates="settlement",
        order_by="SettlementStatusHistory.id", cascade="all, delete-orphan"
    )


class SettlementStatusHistory(Base):
    """Audit trail: every status change of a settlement, who made it and why."""
    __tablename__ = "settlement_status_history"

    id = Column(Integer, primary_key=True, index=True)
    settlement_id = Column(Integer, ForeignKey("payment_settlements.id"), nullable=False, index=True)
    from_status = Column(String(30), nullable=True)
    to_status = Column(String(30), nullable=False)
    note = Column(Text, nullable=True)
    admin_id = Column(Integer, ForeignKey("admin_users.id"), nullable=True)
    changed_at = Column(DateTime, default=utcnow)

    settlement = relationship("PaymentSettlement", back_populates="history")
    admin = relationship("AdminUser")


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    cooperative_id = Column(Integer, ForeignKey("cooperatives.id"), nullable=False, index=True)
    farmer_id = Column(Integer, ForeignKey("farmers.id"), nullable=True, index=True) # None = all farmers in cooperative
    title = Column(String(200), nullable=False)
    title_kn = Column(String(250), nullable=True)
    message = Column(Text, nullable=False)
    message_kn = Column(Text, nullable=True)
    category = Column(String(50), default="milk") # milk, payment, cattle, announcement
    is_read = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utcnow)

    cooperative = relationship("Cooperative", back_populates="notifications")
    farmer = relationship("Farmer", back_populates="notifications")


class SMSCampaign(Base):
    __tablename__ = "sms_campaigns"

    id = Column(Integer, primary_key=True, index=True)
    cooperative_id = Column(Integer, ForeignKey("cooperatives.id"), nullable=False, index=True)
    admin_id = Column(Integer, ForeignKey("admin_users.id"), nullable=True)
    title = Column(String(200), nullable=False)
    message = Column(Text, nullable=False)
    category = Column(String(40), default="cooperative_notice")  # scheme, vaccination_camp, cooperative_notice, payment, advisory
    target_audience = Column(String(50), default="all") # all, locality, individual
    target_locality = Column(String(100), nullable=True)
    target_farmer_id = Column(Integer, nullable=True)
    recipient_count = Column(Integer, default=0)
    is_mock_delivery = Column(Boolean, default=True)
    delivery_status = Column(String(50), default="Simulated Delivered")
    sent_at = Column(DateTime, default=utcnow)
    notes = Column(Text, nullable=True)

    cooperative = relationship("Cooperative", back_populates="sms_campaigns")


class CattleRequest(Base):
    __tablename__ = "cattle_requests"

    id = Column(Integer, primary_key=True, index=True)
    cooperative_id = Column(Integer, ForeignKey("cooperatives.id"), nullable=False, index=True)
    farmer_id = Column(Integer, ForeignKey("farmers.id"), nullable=False, index=True)
    request_type = Column(String(50), nullable=False) # new_cattle, correction, health_report
    details = Column(Text, nullable=False)
    status = Column(String(30), default="pending") # pending, approved, rejected
    created_at = Column(DateTime, default=utcnow)


class Announcement(Base):
    __tablename__ = "announcements"

    id = Column(Integer, primary_key=True, index=True)
    cooperative_id = Column(Integer, ForeignKey("cooperatives.id"), nullable=False, index=True)
    admin_id = Column(Integer, ForeignKey("admin_users.id"), nullable=True)
    title = Column(String(200), nullable=False)
    title_kn = Column(String(250), nullable=True)
    content = Column(Text, nullable=False)
    content_kn = Column(Text, nullable=True)
    category = Column(String(50), default="scheme") # scheme, milk_procurement, meeting, payment, training, general
    target_audience = Column(String(50), default="all") # all, village, individual
    target_village = Column(String(100), nullable=True)
    target_farmer_id = Column(Integer, ForeignKey("farmers.id"), nullable=True)
    is_published = Column(Boolean, default=True)
    publish_date = Column(Date, nullable=False, default=datetime.date.today)
    expiry_date = Column(Date, nullable=True)
    sms_notify = Column(Boolean, default=False)
    official_link = Column(String(255), nullable=True)
    contact_info = Column(String(150), nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    cooperative = relationship("Cooperative", back_populates="announcements")
    admin = relationship("AdminUser")
    farmer = relationship("Farmer", back_populates="announcements")


class SMSNotificationJob(Base):
    __tablename__ = "sms_notification_jobs"

    id = Column(Integer, primary_key=True, index=True)
    cooperative_id = Column(Integer, ForeignKey("cooperatives.id"), nullable=False, index=True)
    campaign_id = Column(Integer, ForeignKey("sms_campaigns.id"), nullable=True, index=True)
    source_type = Column(String(50), default="campaign") # campaign, announcement, vaccination, general
    source_id = Column(Integer, nullable=True)
    farmer_id = Column(Integer, ForeignKey("farmers.id"), nullable=True, index=True)
    recipient_name = Column(String(150), nullable=False)
    phone_number = Column(String(20), nullable=False)
    message_text = Column(Text, nullable=False)
    status = Column(String(30), default="queued") # queued, submitted, sent, delivered, failed, cancelled
    error_message = Column(Text, nullable=True)
    retry_count = Column(Integer, default=0)
    max_retries = Column(Integer, default=3)
    idempotency_key = Column(String(100), unique=True, index=True, nullable=True)
    provider_ref = Column(String(100), nullable=True)
    is_mock = Column(Boolean, default=True)
    scheduled_at = Column(DateTime, nullable=True)
    sent_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    cooperative = relationship("Cooperative", back_populates="sms_jobs")
    campaign = relationship("SMSCampaign")
    farmer = relationship("Farmer", back_populates="sms_jobs")


class PassbookDownloadAudit(Base):
    __tablename__ = "passbook_download_audits"

    id = Column(Integer, primary_key=True, index=True)
    cooperative_id = Column(Integer, ForeignKey("cooperatives.id"), nullable=False, index=True)
    farmer_id = Column(Integer, ForeignKey("farmers.id"), nullable=False, index=True)
    requested_by_role = Column(String(20), nullable=False) # admin, farmer
    requested_by_id = Column(Integer, nullable=False)
    period_start = Column(Date, nullable=False)
    period_end = Column(Date, nullable=False)
    record_count = Column(Integer, default=0)
    total_milk_value = Column(Money, default=0.0)
    reference_number = Column(String(100), nullable=False)
    generated_at = Column(DateTime, default=utcnow)

    cooperative = relationship("Cooperative", back_populates="passbook_audits")
    farmer = relationship("Farmer", back_populates="passbook_audits")


class NotificationRead(Base):
    """Per-farmer read state of a broadcast notification (Notification.farmer_id IS NULL).

    A broadcast row is shared by every farmer of the cooperative, so its own is_read flag cannot
    say who has read it; one row here per (notification, farmer) does. Farmer-specific notifications
    keep using Notification.is_read.
    """
    __tablename__ = "notification_reads"

    id = Column(Integer, primary_key=True, index=True)
    notification_id = Column(Integer, ForeignKey("notifications.id", ondelete="CASCADE"), nullable=False, index=True)
    farmer_id = Column(Integer, ForeignKey("farmers.id", ondelete="CASCADE"), nullable=False, index=True)
    read_at = Column(DateTime, default=utcnow)

    __table_args__ = (
        UniqueConstraint("notification_id", "farmer_id", name="uq_notification_read_farmer"),
    )


class AnnouncementNotification(Base):
    """Which in-app notifications an announcement created, so unpublishing / deleting it can withdraw
    the ones nobody has read yet, and publishing it again does not notify the same farmer twice."""
    __tablename__ = "announcement_notifications"

    id = Column(Integer, primary_key=True, index=True)
    announcement_id = Column(Integer, ForeignKey("announcements.id", ondelete="CASCADE"), nullable=False, index=True)
    notification_id = Column(Integer, ForeignKey("notifications.id", ondelete="CASCADE"), nullable=False, index=True)

    __table_args__ = (
        UniqueConstraint("announcement_id", "notification_id", name="uq_announcement_notification"),
    )

