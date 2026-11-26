import datetime
from typing import Optional, List, Dict, Any, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# ----------------- Auth Schemas -----------------
class AdminLoginRequest(BaseModel):
    cooperative_code: str
    username_or_email: str
    password: str

class FarmerLoginRequest(BaseModel):
    cooperative_code: str
    farmer_uid_or_phone: str
    pin: str = Field(min_length=1, max_length=16)

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str # "admin" or "farmer"
    user_id: int
    name: str
    cooperative_id: int
    cooperative_name: str
    cooperative_code: str
    farmer_uid: Optional[str] = None
    language: Optional[str] = "en"
    admin_role: Optional[str] = None  # "admin" (can manage staff) or "supervisor"; None for farmers
    password_change_recommended: bool = False  # logged in with a default/weak password

# ----------------- Staff (admin user) Schemas -----------------
AdminRole = Literal["admin", "supervisor"]

class AdminUserCreate(BaseModel):
    username: str
    email: str
    full_name: str
    role: AdminRole = "supervisor"
    password: str

class AdminUserUpdate(BaseModel):
    email: Optional[str] = None
    full_name: Optional[str] = None
    role: Optional[AdminRole] = None
    is_active: Optional[bool] = None

class AdminUserResponse(BaseModel):
    id: int
    username: str
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: Optional[datetime.datetime] = None
    is_self: bool = False
    activity_count: int = 0  # records naming this user; > 0 means deactivate instead of delete

    model_config = ConfigDict(from_attributes=True)

class PasswordReset(BaseModel):
    new_password: str

class PasswordChange(BaseModel):
    current_password: str
    new_password: str

class FarmerPinReset(BaseModel):
    new_pin: str

# ----------------- Cooperative Schemas -----------------
class CooperativeResponse(BaseModel):
    id: int
    name: str
    code: str
    locality: str
    district: str
    state: str
    contact_phone: str
    contact_email: Optional[str]
    vet_doctor_name: Optional[str]
    vet_contact_phone: Optional[str]
    address: Optional[str]

    model_config = ConfigDict(from_attributes=True)

# ----------------- Farmer Schemas -----------------
class FarmerCreate(BaseModel):
    farmer_uid: str
    full_name: str
    phone: str
    village: str
    pin_code: Optional[str] = ""
    bank_account_no: Optional[str] = ""
    ifsc_code: Optional[str] = ""
    initial_pin: str = Field(pattern=r"^\d{4}$", description="4-digit login PIN")

class FarmerUpdate(BaseModel):
    full_name: Optional[str] = None
    phone: Optional[str] = None
    village: Optional[str] = None
    pin_code: Optional[str] = None
    bank_account_no: Optional[str] = None
    ifsc_code: Optional[str] = None
    is_active: Optional[bool] = None
    sms_enabled: Optional[bool] = None

class FarmerResponse(BaseModel):
    id: int
    cooperative_id: int
    farmer_uid: str
    full_name: str
    phone: str
    village: str
    pin_code: Optional[str]
    bank_account_no: Optional[str]
    ifsc_code: Optional[str]
    is_active: bool
    sms_enabled: Optional[bool] = True
    created_at: datetime.datetime
    cattle_count: Optional[int] = 0
    total_litres_month: Optional[float] = 0.0
    pending_payout: Optional[float] = 0.0  # not yet paid: billed-but-unpaid + not yet billed milk value
    unbilled_amount: Optional[float] = 0.0  # not yet billed only (payment_status 'pending')

    model_config = ConfigDict(from_attributes=True)

# ----------------- Cattle Schemas -----------------
from typing import Annotated  # noqa: E402  (used by the cattle / reminder / announcement / assistant schemas)
from pydantic import StringConstraints, field_validator, model_validator  # noqa: E402,F811


# Required text: surrounding spaces are stripped, then at least one character must remain.
Text20 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
Text50 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
Text100 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Text200 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Text5000 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
# Optional free text: may be empty ("" clears the value where the endpoint allows clearing).
OptText100 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]
OptText150 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=150)]
OptText250 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=250)]
OptText255 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)]
OptText500 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
OptText2000 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
OptText5000 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]


def _reject_explicit_nulls(model: BaseModel, fields) -> None:
    """PATCH-style updates: leaving a field out keeps it, but null is not allowed for required columns."""
    for name in fields:
        if name in model.model_fields_set and getattr(model, name) is None:
            raise ValueError(f"{name} cannot be null.")


# Finite, realistic numbers only (NaN / Infinity / negatives are rejected).
CattleAge = Annotated[float, Field(ge=0, le=40, allow_inf_nan=False)]
CattleYield = Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]
_CATTLE_REQUIRED_ON_UPDATE = ("tag_number", "name", "breed", "gender", "milking_status", "daily_yield_estimate")


class CattleCreate(BaseModel):
    farmer_id: Optional[int] = None
    tag_number: Text50
    name: Text100
    breed: Text100
    age_years: Optional[CattleAge] = None
    gender: Optional[Text20] = "Female"
    milking_status: Optional[Text50] = "Milking"
    daily_yield_estimate: Optional[CattleYield] = 0.0
    health_notes: Optional[OptText2000] = None

class CattleUpdate(BaseModel):
    """Omitted fields are unchanged. age_years / health_notes may be cleared with null (or "" for notes)."""
    tag_number: Optional[Text50] = None
    name: Optional[Text100] = None
    breed: Optional[Text100] = None
    age_years: Optional[CattleAge] = None
    gender: Optional[Text20] = None
    milking_status: Optional[Text50] = None
    daily_yield_estimate: Optional[CattleYield] = None
    health_notes: Optional[OptText2000] = None

    @model_validator(mode="after")
    def _no_null_for_required(self):
        _reject_explicit_nulls(self, _CATTLE_REQUIRED_ON_UPDATE)
        return self

class BreedAdvisoryResponse(BaseModel):
    id: str
    name: str
    name_kn: str
    category: str
    origin: str
    avg_yield_litres: str
    fat_content: str
    snf_content: str
    heat_tolerance: str
    description: str
    description_kn: str
    feeding_guide: Dict[str, str]
    feeding_guide_kn: Dict[str, str]
    care_tips: List[str]
    care_tips_kn: List[str]
    suitability: str

class ReminderTemplateResponse(BaseModel):
    template_id: str
    title: str
    title_kn: str
    care_type: str
    recommended_frequency: str
    default_notes: str

ReminderCareType = Literal["vaccination", "deworming", "vet_camp", "health_check", "nutrition"]
# upcoming / due_soon / overdue are "open" (the API recomputes which one from the due date);
# completed and cancelled are closed.
ReminderStatus = Literal["upcoming", "due_soon", "overdue", "completed", "cancelled"]

class CattleReminderCreate(BaseModel):
    farmer_id: int
    cattle_id: Optional[int] = None  # None = herd-level reminder (all of the farmer's animals)
    title: Text200
    title_kn: Optional[OptText250] = None
    care_type: ReminderCareType
    due_date: datetime.date
    guidance: Optional[OptText2000] = None
    veterinarian_notes: Optional[OptText2000] = None

class CattleReminderUpdate(BaseModel):
    """Admins may change everything. Farmers may only send status="completed", optionally with
    administered_date (not in the future) and a short `note` (legacy clients send it as veterinarian_notes);
    the note is appended to the vet's notes, never replacing them."""
    status: ReminderStatus
    administered_date: Optional[datetime.date] = None
    administered_by: Optional[OptText150] = None
    next_due_date: Optional[datetime.date] = None
    guidance: Optional[OptText2000] = None
    veterinarian_notes: Optional[OptText2000] = None
    note: Optional[OptText500] = None

class CattleReminderResponse(BaseModel):
    id: int
    cooperative_id: int
    farmer_id: int
    cattle_id: Optional[int]
    cattle_name: Optional[str] = None
    cattle_tag: Optional[str] = None
    farmer_name: Optional[str] = None
    title: str
    title_kn: Optional[str]
    care_type: str
    due_date: datetime.date
    status: str
    administered_date: Optional[datetime.date] = None
    administered_by: Optional[str] = None
    next_due_date: Optional[datetime.date] = None
    guidance: Optional[str] = None
    veterinarian_notes: Optional[str] = None
    created_at: datetime.datetime
    updated_at: Optional[datetime.datetime] = None

    model_config = ConfigDict(from_attributes=True)

class CattleResponse(BaseModel):
    id: int
    cooperative_id: int
    farmer_id: int
    farmer_name: Optional[str] = None
    tag_number: str
    name: str
    breed: str
    age_years: Optional[float]
    gender: str
    milking_status: str
    daily_yield_estimate: float
    health_notes: Optional[str]
    reminders: List[CattleReminderResponse] = []
    created_at: datetime.datetime

    model_config = ConfigDict(from_attributes=True)

# ----------------- Milk Collection & Rates -----------------
def _cooperative_today() -> datetime.date:
    from app.timeutil import local_today
    return local_today()


class MilkRateRuleCreate(BaseModel):
    # NaN / infinity are never valid prices or percentages.
    model_config = ConfigDict(allow_inf_nan=False)

    rule_name: Optional[str] = Field("Standard Quality Matrix (Demo)", max_length=100)
    version: Optional[str] = Field("1.0", max_length=20)
    calculation_method: Literal["fat_snf_formula", "flat_rate"] = "fat_snf_formula"
    flat_rate: Optional[float] = Field(40.0, gt=0, le=1000)
    base_rate: float = Field(40.0, gt=0, le=1000)
    base_fat: float = Field(4.0, ge=1.0, le=15.0)
    base_snf: float = Field(8.5, ge=4.0, le=15.0)
    fat_rate_step: float = Field(0.45, ge=0, le=100)
    snf_rate_step: float = Field(0.30, ge=0, le=100)
    min_fat: float = Field(2.0, ge=0, le=15.0)
    max_fat: float = Field(12.0, gt=0, le=20.0)
    min_snf: float = Field(5.0, ge=0, le=15.0)
    max_snf: float = Field(12.0, gt=0, le=20.0)
    min_rate: float = Field(20.0, ge=0, le=1000)
    max_rate: float = Field(80.0, gt=0, le=1000)
    effective_date: datetime.date = Field(default_factory=_cooperative_today)
    effective_to: Optional[datetime.date] = None

    @field_validator("calculation_method", mode="before")
    @classmethod
    def _method_lower(cls, v):
        return v.strip().lower() if isinstance(v, str) else (v or "fat_snf_formula")

    @model_validator(mode="after")
    def _consistent(self):
        if self.min_fat >= self.max_fat:
            raise ValueError("Minimum fat must be below maximum fat.")
        if self.min_snf >= self.max_snf:
            raise ValueError("Minimum SNF must be below maximum SNF.")
        if self.min_rate > self.max_rate:
            raise ValueError("Minimum rate cannot exceed maximum rate.")
        if self.calculation_method == "fat_snf_formula":
            if not (self.min_rate <= self.base_rate <= self.max_rate):
                raise ValueError("Base rate must lie between the minimum and maximum rate.")
            if not (self.min_fat <= self.base_fat <= self.max_fat) or not (self.min_snf <= self.base_snf <= self.max_snf):
                raise ValueError("Base fat/SNF must lie inside the allowed fat/SNF range.")
        elif self.flat_rate is None:
            raise ValueError("A flat-rate rule needs a flat rate.")
        if self.effective_to and self.effective_to < self.effective_date:
            raise ValueError("Effective-to date cannot be before the effective date.")
        return self

class MilkRateRuleResponse(BaseModel):
    id: int
    cooperative_id: int
    rule_name: str
    version: str
    calculation_method: str
    flat_rate: float
    base_rate: float
    base_fat: float
    base_snf: float
    fat_rate_step: float
    snf_rate_step: float
    min_fat: float
    max_fat: float
    min_snf: float
    max_snf: float
    min_rate: float
    max_rate: float
    effective_date: datetime.date
    effective_to: Optional[datetime.date] = None
    is_active: bool

    model_config = ConfigDict(from_attributes=True)

class MilkCollectionCreate(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    farmer_id: int = Field(..., gt=0, description="Valid registered farmer ID")
    collection_date: datetime.date
    session: str = Field(..., pattern="^(morning|evening)$", description="Session must be 'morning' or 'evening'")
    quantity_litres: float = Field(..., ge=0.1, le=1000.0, description="Quantity in litres (0.1 - 1000)")
    fat_percentage: Optional[float] = Field(None, ge=1.0, le=15.0, description="Fat percentage between 1.0% and 15.0%")
    snf_percentage: Optional[float] = Field(None, ge=4.0, le=15.0, description="SNF percentage between 4.0% and 15.0%")
    notes: Optional[str] = None

class MilkCollectionCorrection(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    quantity_litres: float = Field(..., ge=0.1, le=1000.0, description="Quantity in litres (0.1 - 1000)")
    fat_percentage: Optional[float] = Field(None, ge=1.0, le=15.0, description="Fat percentage between 1.0% and 15.0%; omit to keep the recorded value")
    snf_percentage: Optional[float] = Field(None, ge=4.0, le=15.0, description="SNF percentage between 4.0% and 15.0%; omit to keep the recorded value")
    reason: str = Field(..., min_length=3, max_length=255, description="Mandatory audit justification for correcting milk record")
    notes: Optional[str] = Field(None, max_length=500)

class MilkVoidRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=255, description="Why this entry is removed (kept in the audit trail)")

class MilkAuditResponse(BaseModel):
    id: int
    collection_id: int
    admin_id: Optional[int]
    previous_quantity: float
    new_quantity: float
    previous_fat: Optional[float]
    new_fat: Optional[float]
    previous_snf: Optional[float]
    new_snf: Optional[float]
    previous_rate: Optional[float] = None
    new_rate: Optional[float] = None
    previous_amount: float
    new_amount: float
    reason: str
    corrected_at: datetime.datetime

    model_config = ConfigDict(from_attributes=True)

class MilkCollectionResponse(BaseModel):
    id: int
    cooperative_id: int
    farmer_id: int
    farmer_name: Optional[str] = None
    farmer_uid: Optional[str] = None
    collection_date: datetime.date
    session: str
    quantity_litres: float
    fat_percentage: Optional[float]
    snf_percentage: Optional[float]
    rate_per_litre: float
    total_amount: float
    rate_rule_id: Optional[int] = None
    calculation_method: Optional[str] = "fat_snf_formula"
    record_status: Optional[str] = "recorded"
    payment_status: str
    correction_reason: Optional[str] = None
    notes: Optional[str]
    created_at: datetime.datetime
    updated_at: datetime.datetime
    audits: List[MilkAuditResponse] = []

    model_config = ConfigDict(from_attributes=True)

class MilkHistorySummaryResponse(BaseModel):
    total_litres: float
    total_amount: float
    total_records: int
    morning_litres: float
    evening_litres: float


# ----------------- Payments & Settlements -----------------
class SettlementCreate(BaseModel):
    farmer_id: int
    period_start: datetime.date
    period_end: datetime.date
    payment_mode: str = "Direct Deposit"
    reference_no: Optional[str] = None

SettlementStatus = Literal["approved", "on_hold", "failed", "completed", "cancelled"]


class SettlementUpdate(BaseModel):
    """Status change request. Which fields are required depends on the target status
    (enforced in routers/payments.py): completed needs a bank reference (except cash),
    on_hold / failed / cancelled need a reason."""
    status: SettlementStatus
    note: Optional[str] = Field(default=None, max_length=500)
    paid_amount: Optional[float] = Field(default=None, ge=0)
    payment_date: Optional[datetime.date] = None
    reference_no: Optional[str] = Field(default=None, max_length=100)
    payment_mode: Optional[str] = Field(default=None, max_length=50)


class SettlementHistoryResponse(BaseModel):
    id: int
    from_status: Optional[str]
    to_status: str
    note: Optional[str]
    admin_name: Optional[str] = None
    changed_at: datetime.datetime

    model_config = ConfigDict(from_attributes=True)

class PaymentSettlementResponse(BaseModel):
    id: int
    cooperative_id: int
    farmer_id: int
    farmer_name: Optional[str] = None
    farmer_uid: Optional[str] = None
    period_start: datetime.date
    period_end: datetime.date
    total_litres: float
    calculated_amount: float
    approved_amount: float
    paid_amount: float
    payment_mode: str
    reference_no: Optional[str]
    payment_date: Optional[datetime.date]
    status: str
    status_note: Optional[str] = None
    created_at: datetime.datetime
    updated_at: Optional[datetime.datetime] = None
    allowed_transitions: List[str] = []
    farmer_bank_last4: Optional[str] = None
    farmer_ifsc: Optional[str] = None
    deductions_amount: float = 0.0  # completed bills: approved_amount - paid_amount (short payment)
    history: List[SettlementHistoryResponse] = []

    model_config = ConfigDict(from_attributes=True)

# ----------------- SMS Campaign Schemas -----------------
SMSCategory = Literal["scheme", "vaccination_camp", "cooperative_notice", "payment", "advisory"]
SMSAudience = Literal["all", "locality", "individual"]


SMS_MAX_MESSAGE_CHARS = 1600  # gateway limit (Twilio); about 10 SMS parts, 23 in Kannada

class SMSPreviewRequest(BaseModel):
    title: str
    message: str = Field(max_length=SMS_MAX_MESSAGE_CHARS)
    category: SMSCategory = "cooperative_notice"
    target_audience: SMSAudience = "all"
    target_locality: Optional[str] = None
    target_farmer_id: Optional[int] = None

class SMSPreviewResponse(BaseModel):
    recipient_count: int  # SMS messages that will be sent (opted-in, valid, de-duplicated numbers)
    estimated_parts: int
    sample_recipients: List[Dict[str, str]]
    message_length: int
    is_unicode: bool
    is_mock_gateway: bool
    mock_banner: str
    in_app_recipient_count: int = 0  # every active farmer in the audience gets the in-app notification

class SMSCampaignCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    message: str = Field(max_length=SMS_MAX_MESSAGE_CHARS)  # empty is answered with a 400 by the endpoint
    category: SMSCategory = "cooperative_notice"
    target_audience: SMSAudience = "all"
    target_locality: Optional[str] = None
    target_farmer_id: Optional[int] = None

class SMSCampaignResponse(BaseModel):
    id: int
    cooperative_id: int
    title: str
    message: str
    category: Optional[str] = "cooperative_notice"
    target_audience: str
    target_locality: Optional[str]
    recipient_count: int
    is_mock_delivery: bool
    delivery_status: str
    sent_at: datetime.datetime
    notes: Optional[str]

    model_config = ConfigDict(from_attributes=True)

# ----------------- Notifications & Assistant -----------------
class NotificationResponse(BaseModel):
    id: int
    cooperative_id: int
    farmer_id: Optional[int]
    title: str
    title_kn: Optional[str]
    message: str
    message_kn: Optional[str]
    category: str
    is_read: bool
    created_at: datetime.datetime

    model_config = ConfigDict(from_attributes=True)

ASSISTANT_MAX_QUESTION_CHARS = 1000

class AssistantChatRequest(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=ASSISTANT_MAX_QUESTION_CHARS)]
    language: Annotated[str, StringConstraints(max_length=10)] = "en" # "en" or "kn"
    farmer_id: Optional[int] = None

class AssistantChatResponse(BaseModel):
    response: str
    response_kn: Optional[str] = None
    source: str # "live_llm" or "curated_expert_faq"
    vet_contact: Optional[Dict[str, str]] = None
    suggested_followups: List[str] = []

class PassbookSummaryResponse(BaseModel):
    farmer_id: int
    farmer_name: str
    farmer_uid: str
    cooperative_name: str
    cooperative_code: str
    total_litres: float
    avg_fat: float
    avg_snf: float
    total_earnings: float # Clearly calculated milk value
    paid_amount: float  # money actually paid (completed bills' paid amount) for milk in the period
    deductions_amount: float = 0.0  # short payments: settled milk value - paid_amount
    pending_amount: float  # milk value not yet paid: billed-awaiting-payment + not yet billed
    today_litres: Optional[float] = 0.0
    today_earnings: Optional[float] = 0.0
    month_litres: Optional[float] = 0.0
    month_earnings: Optional[float] = 0.0
    records: List[MilkCollectionResponse]

# ----------------- Phase 4: Announcements & Schemes -----------------
AnnouncementAudience = Literal["all", "village", "individual"]
_ANNOUNCEMENT_REQUIRED_ON_UPDATE = ("title", "content", "category", "target_audience", "is_published", "publish_date", "sms_notify")


def _check_official_link(link: Optional[str]) -> Optional[str]:
    """Only plain web links: the farmer app renders this as a clickable link (no javascript: etc.)."""
    if link and not link.lower().startswith(("http://", "https://")):
        raise ValueError("official_link must start with http:// or https://")
    return link


class AnnouncementCreate(BaseModel):
    """Unknown fields are rejected (a mistyped field name must not be silently dropped)."""
    model_config = ConfigDict(extra="forbid")

    title: Text200
    title_kn: Optional[OptText250] = None
    content: Text5000
    content_kn: Optional[OptText5000] = None
    category: Text50 = "scheme" # scheme, subsidy, procurement, health_camp, meeting, payment, training, general
    target_audience: AnnouncementAudience = "all"
    target_village: Optional[OptText100] = None  # required when target_audience == "village"
    target_farmer_id: Optional[int] = None  # required when target_audience == "individual"
    is_published: bool = True
    publish_date: Optional[datetime.date] = None  # default: today (cooperative time zone)
    expiry_date: Optional[datetime.date] = None  # last day it is shown to farmers
    sms_notify: bool = False
    official_link: Optional[OptText255] = None
    contact_info: Optional[OptText150] = None

    @model_validator(mode="after")
    def _consistent(self):
        _check_official_link(self.official_link)
        if self.target_audience == "village" and not self.target_village:
            raise ValueError("target_village is required when target_audience is 'village'.")
        if self.target_audience == "individual" and not self.target_farmer_id:
            raise ValueError("target_farmer_id is required when target_audience is 'individual'.")
        if self.publish_date and self.expiry_date and self.expiry_date < self.publish_date:
            raise ValueError("expiry_date cannot be before publish_date.")
        return self

class AnnouncementUpdate(BaseModel):
    """Only the fields sent are changed. Unknown fields and null for required columns are rejected (422);
    the combined result (audience + target, dates) is checked by the endpoint."""
    model_config = ConfigDict(extra="forbid")

    title: Optional[Text200] = None
    title_kn: Optional[OptText250] = None
    content: Optional[Text5000] = None
    content_kn: Optional[OptText5000] = None
    category: Optional[Text50] = None
    target_audience: Optional[AnnouncementAudience] = None
    target_village: Optional[OptText100] = None
    target_farmer_id: Optional[int] = None
    is_published: Optional[bool] = None
    publish_date: Optional[datetime.date] = None
    expiry_date: Optional[datetime.date] = None
    sms_notify: Optional[bool] = None
    official_link: Optional[OptText255] = None
    contact_info: Optional[OptText150] = None

    @model_validator(mode="after")
    def _no_null_for_required(self):
        _reject_explicit_nulls(self, _ANNOUNCEMENT_REQUIRED_ON_UPDATE)
        _check_official_link(self.official_link)
        return self

class AnnouncementResponse(BaseModel):
    id: int
    cooperative_id: int
    admin_id: Optional[int]
    title: str
    title_kn: Optional[str]
    content: str
    content_kn: Optional[str]
    category: str
    target_audience: str
    target_village: Optional[str]
    target_farmer_id: Optional[int]
    is_published: bool
    publish_date: datetime.date
    expiry_date: Optional[datetime.date]
    sms_notify: bool
    official_link: Optional[str]
    contact_info: Optional[str]
    created_at: datetime.datetime
    updated_at: Optional[datetime.datetime]

    model_config = ConfigDict(from_attributes=True)

    @field_validator("is_published", "sms_notify", mode="before")
    @classmethod
    def _null_flag_is_false(cls, value):
        # Older versions let PUT store NULL here; show it as "no" instead of failing the whole list.
        return False if value is None else value

# ----------------- Phase 4: SMS Jobs & Delivery Reporting -----------------
class SMSJobResponse(BaseModel):
    id: int
    cooperative_id: int
    campaign_id: Optional[int]
    source_type: str
    source_id: Optional[int]
    farmer_id: Optional[int]
    recipient_name: str
    phone_number: str # masked in client response
    message_text: str
    status: str # queued, submitted, sent, delivered, failed, cancelled
    error_message: Optional[str]
    retry_count: int
    max_retries: int
    is_mock: bool
    provider_ref: Optional[str] = None  # gateway message id, e.g. Twilio SM...
    scheduled_at: Optional[datetime.datetime]
    sent_at: Optional[datetime.datetime]
    created_at: datetime.datetime
    updated_at: Optional[datetime.datetime] = None

    model_config = ConfigDict(from_attributes=True)

class SMSDeliverySummaryResponse(BaseModel):
    total_jobs: int
    queued: int
    submitted: int
    sent: int
    delivered: int
    failed: int
    cancelled: int
    is_mock_gateway: bool
    gateway_provider: str

