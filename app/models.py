"""
Pydantic models for the Invoice PDF API
"""
from datetime import date, timedelta
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator

from app.config import settings


class InvoiceType(str, Enum):
    invoice = "invoice"
    receipt = "receipt"
    quote = "quote"


class InvoiceStatus(str, Enum):
    draft = "draft"
    sent = "sent"
    paid = "paid"
    overdue = "overdue"
    cancelled = "cancelled"


# ---------------------------------------------------------------------------
# Line items
# ---------------------------------------------------------------------------

class InvoiceItemIn(BaseModel):
    description: str = Field(..., min_length=1, max_length=500, examples=["Alps Adventure — 7 days"])
    quantity: float = Field(default=1, gt=0, le=1_000_000, examples=[2])
    unit_price: float = Field(default=0, ge=0, le=1_000_000_000, examples=[899.0])
    vat_rate: float = Field(default=0, ge=0, le=100, examples=[20], description="Percentage, 0-100")

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("description cannot be blank")
        return cleaned


class InvoiceItemOut(InvoiceItemIn):
    id: int
    position: int
    line_total: float = 0.0
    vat_amount: float = 0.0


# ---------------------------------------------------------------------------
# Company / client blocks
# ---------------------------------------------------------------------------

class CompanyInfo(BaseModel):
    name: Optional[str] = Field(default=None, examples=["My Company"])
    address: Optional[str] = None
    email: Optional[str] = None
    tax_id: Optional[str] = None


class ClientInfo(BaseModel):
    name: str = Field(..., min_length=1, max_length=200, examples=["Sarl Dupont"])
    address: Optional[str] = None
    email: Optional[str] = Field(default=None, examples=["billing@example.com"])
    tax_id: Optional[str] = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("client name cannot be blank")
        return cleaned


# ---------------------------------------------------------------------------
# Totals
# ---------------------------------------------------------------------------

class Totals(BaseModel):
    subtotal: float = 0.0
    vat_total: float = 0.0
    total: float = 0.0


# ---------------------------------------------------------------------------
# Requests / responses
# ---------------------------------------------------------------------------

class InvoiceCreate(BaseModel):
    type: InvoiceType = Field(default=InvoiceType.invoice)
    status: InvoiceStatus = Field(default=InvoiceStatus.draft)
    currency: str = Field(default_factory=lambda: settings.default_currency, min_length=3, max_length=3,
                          examples=["EUR"])
    issue_date: date = Field(default_factory=date.today)
    due_date: Optional[date] = None
    number: Optional[str] = Field(default=None, max_length=40, description="Auto-generated when omitted")
    company: Optional[CompanyInfo] = None
    client: ClientInfo
    items: List[InvoiceItemIn] = Field(..., min_length=1, max_length=200)
    notes: Optional[str] = Field(default=None, max_length=2000)
    payment_terms: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("currency")
    @classmethod
    def upper_currency(cls, value: str) -> str:
        value = value.strip().upper()
        if not value.isalpha():
            raise ValueError("currency must be a 3-letter code like EUR or USD")
        return value

    @field_validator("due_date")
    @classmethod
    def due_not_before_issue(cls, due: Optional[date], info) -> Optional[date]:
        issue = info.data.get("issue_date")
        if due and issue and due < issue:
            raise ValueError("due_date cannot be before issue_date")
        return due

    def resolved_due_date(self) -> Optional[date]:
        if self.due_date:
            return self.due_date
        if self.type == InvoiceType.invoice:
            return self.issue_date + timedelta(days=settings.default_due_days)
        return None


class InvoiceOut(BaseModel):
    id: int
    number: str
    type: InvoiceType
    status: InvoiceStatus
    currency: str
    issue_date: date
    due_date: Optional[date] = None
    company_name: Optional[str] = None
    company_address: Optional[str] = None
    company_email: Optional[str] = None
    company_tax_id: Optional[str] = None
    client_name: str
    client_address: Optional[str] = None
    client_email: Optional[str] = None
    client_tax_id: Optional[str] = None
    notes: Optional[str] = None
    payment_terms: Optional[str] = None
    items: List[InvoiceItemOut] = []
    totals: Totals = Field(default_factory=Totals)
    pdf_url: str = ""

    model_config = {"from_attributes": True}


class InvoiceListOut(BaseModel):
    total: int
    limit: int
    offset: int
    items: List[InvoiceOut]


class StatusUpdate(BaseModel):
    status: InvoiceStatus


class HealthCheck(BaseModel):
    status: str
    service: str
    version: str
    invoices: int
    database: str


class BookingLine(BaseModel):
    """One charge coming from a booking (e.g. the mototour widget)."""
    label: str = Field(..., min_length=1, max_length=200)
    amount: float = Field(..., ge=0)
    vat_rate: float = Field(default=0, ge=0, le=100)


class BookingInvoiceRequest(BaseModel):
    """Turn a completed booking into an invoice in one call."""
    booking_reference: Optional[str] = Field(default=None, max_length=60, examples=["MT-2026-0042"])
    client: ClientInfo
    company: Optional[CompanyInfo] = None
    currency: str = Field(default_factory=lambda: settings.default_currency, min_length=3, max_length=3)
    issue_date: date = Field(default_factory=date.today)
    lines: List[BookingLine] = Field(..., min_length=1, max_length=100)
    payment_terms: Optional[str] = None

    @field_validator("currency")
    @classmethod
    def upper_currency(cls, value: str) -> str:
        value = value.strip().upper()
        if not value.isalpha():
            raise ValueError("currency must be a 3-letter code like EUR or USD")
        return value
