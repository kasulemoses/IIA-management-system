from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class OrganisationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    legal_name: str
    short_name: str
    tin: str | None
    address: str
    phone: str | None
    email: str | None
    website: str | None
    currency: str
    membership_year_start_month: int
    invoice_prefix: str
    receipt_prefix: str
    invoice_due_days: int
    payment_instructions: str
    invoice_footer: str
    payments_require_second_person: bool
    grace_period_days: int
    reactivation_after_years: int
    renewal_reminder_days: list[int]
    event_reminder_days: list[int]
    event_payment_reminder_every_days: int
    birthday_greetings: bool
    daily_jobs_hour: int
    letter_signatory_name: str
    letter_signatory_title: str
    cpd_annual_target_hours: int
    cpd_reminder_month: int
    updated_at: datetime


class OrganisationUpdate(BaseModel):
    legal_name: str | None = Field(default=None, min_length=2, max_length=200)
    short_name: str | None = Field(default=None, min_length=2, max_length=50)
    tin: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=1000)
    phone: str | None = Field(default=None, max_length=50)
    email: EmailStr | None = None
    website: str | None = Field(default=None, max_length=200)
    membership_year_start_month: int | None = Field(default=None, ge=1, le=12)
    invoice_prefix: str | None = Field(
        default=None, min_length=1, max_length=10, pattern=r"^[A-Z0-9]+$"
    )
    receipt_prefix: str | None = Field(
        default=None, min_length=1, max_length=10, pattern=r"^[A-Z0-9]+$"
    )
    invoice_due_days: int | None = Field(default=None, ge=0, le=365)
    payment_instructions: str | None = Field(default=None, max_length=4000)
    invoice_footer: str | None = Field(default=None, max_length=2000)
    payments_require_second_person: bool | None = None
    grace_period_days: int | None = Field(default=None, ge=0, le=365)
    reactivation_after_years: int | None = Field(default=None, ge=1, le=10)
    renewal_reminder_days: list[int] | None = Field(default=None, max_length=10)
    event_reminder_days: list[int] | None = Field(default=None, max_length=6)
    event_payment_reminder_every_days: int | None = Field(default=None, ge=0, le=60)
    birthday_greetings: bool | None = None
    daily_jobs_hour: int | None = Field(default=None, ge=0, le=23)
    letter_signatory_name: str | None = Field(default=None, max_length=200)
    letter_signatory_title: str | None = Field(default=None, max_length=200)
    cpd_annual_target_hours: int | None = Field(default=None, ge=0, le=500)
    cpd_reminder_month: int | None = Field(default=None, ge=0, le=12)

    @field_validator("renewal_reminder_days")
    @classmethod
    def _reminder_days(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        if any(d < -365 or d > 365 for d in value):
            raise ValueError("Reminder days must be between -365 and 365.")
        return sorted(set(value), reverse=True)

    @field_validator("event_reminder_days")
    @classmethod
    def _event_days(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        if any(d < 0 or d > 90 for d in value):
            raise ValueError("Event reminder days must be between 0 and 90.")
        return sorted(set(value), reverse=True)


class MembershipYearOut(BaseModel):
    label: str
    start: str
    end: str
