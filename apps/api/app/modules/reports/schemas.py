from datetime import datetime

from pydantic import BaseModel

Cell = str | int | None


class ColumnOut(BaseModel):
    key: str
    label: str
    kind: str


class FigureOut(BaseModel):
    label: str
    value: Cell
    kind: str
    note: str | None


class SectionOut(BaseModel):
    title: str
    columns: list[ColumnOut]
    rows: list[dict[str, Cell]]
    total: dict[str, Cell] | None
    note: str | None
    empty: str
    truncated: bool = False


class ReportOut(BaseModel):
    key: str
    title: str
    period: str
    figures: list[FigureOut]
    sections: list[SectionOut]
    notes: list[str]


class StatusCountOut(BaseModel):
    status: str
    label: str
    count: int


class MembersOverview(BaseModel):
    on_register: int
    good_standing: int
    not_good_standing: int
    joined_this_month: int
    renewals_this_month: int
    due_next_30_days: int
    by_status: list[StatusCountOut]


class MonthAmount(BaseModel):
    month: str  # YYYY-MM
    label: str
    amount: str


class FinanceOverview(BaseModel):
    received_this_month: str
    received_last_month: str
    owed: str
    overdue: str
    pending_confirmation: int
    income_by_month: list[MonthAmount]


class UpcomingEvent(BaseModel):
    id: str
    title: str
    starts_at: datetime
    confirmed: int
    pending: int
    capacity: int | None


class Overview(BaseModel):
    members: MembersOverview
    finance: FinanceOverview | None
    upcoming_events: list[UpcomingEvent]
    applications_waiting: int
