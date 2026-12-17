"""
Invoice CRUD + PDF download routes.
"""
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import Response as RawResponse

from app.auth import require_api_key
from app.config import settings
from app.database import db
from app.models import (
    BookingInvoiceRequest,
    InvoiceCreate,
    InvoiceListOut,
    InvoiceOut,
    StatusUpdate,
)
from app.pdf import generate_pdf

router = APIRouter(prefix="/invoices", tags=["Invoices"], dependencies=[Depends(require_api_key)])


# ---------------------------------------------------------------------------
# Serialisation helpers
# ---------------------------------------------------------------------------

def _serialize(invoice: dict) -> dict:
    """Add computed line totals and the PDF download link."""
    items = []
    for item in invoice.get("items", []):
        quantity = float(item["quantity"])
        unit_price = float(item["unit_price"])
        vat_rate = float(item["vat_rate"])
        line_total = quantity * unit_price
        items.append(
            {
                **item,
                "line_total": round(line_total, 2),
                "vat_amount": round(line_total * vat_rate / 100.0, 2),
            }
        )
    out = dict(invoice)
    out["items"] = items
    out["pdf_url"] = f"/invoices/{invoice.get('id')}/pdf"
    return out


def _record_from_create(payload: InvoiceCreate, number: str) -> tuple[dict, list[dict]]:
    company = payload.company
    due = payload.resolved_due_date()

    record = {
        "number": number,
        "type": payload.type.value,
        "status": payload.status.value,
        "currency": payload.currency,
        "issue_date": payload.issue_date.isoformat(),
        "due_date": due.isoformat() if due else None,
        "company_name": (company.name if company and company.name else None) or settings.company_name,
        "company_address": (company.address if company and company.address else None) or settings.company_address or None,
        "company_email": (company.email if company and company.email else None) or settings.company_email or None,
        "company_tax_id": (company.tax_id if company and company.tax_id else None) or settings.company_tax_id or None,
        "client_name": payload.client.name,
        "client_address": payload.client.address,
        "client_email": payload.client.email,
        "client_tax_id": payload.client.tax_id,
        "notes": payload.notes,
        "payment_terms": payload.payment_terms,
    }
    items = [
        {
            "description": item.description,
            "quantity": item.quantity,
            "unit_price": item.unit_price,
            "vat_rate": item.vat_rate,
        }
        for item in payload.items
    ]
    return record, items


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("", response_model=InvoiceListOut)
def list_invoices(
    status: Optional[str] = Query(default=None, description="Filter by status"),
    client: Optional[str] = Query(default=None, description="Filter by client name (partial)"),
    limit: int = Query(default=50, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
):
    """List invoices, newest first."""
    return db.list_invoices(status=status, client=client, limit=limit, offset=offset)


@router.post("", response_model=InvoiceOut, status_code=201)
def create_invoice(payload: InvoiceCreate):
    """Create an invoice (or receipt / quote) and return it with a PDF link."""
    number = payload.number or db.next_number()
    if db.get_invoice_by_number(number):
        raise HTTPException(status_code=409, detail=f"Invoice number '{number}' already exists")

    record, items = _record_from_create(payload, number)
    created = db.create_invoice(record, items)
    return _serialize(created)


@router.get("/{invoice_id}", response_model=InvoiceOut)
def get_invoice(invoice_id: int):
    invoice = db.get_invoice(invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return _serialize(invoice)


@router.get("/by-number/{number}", response_model=InvoiceOut)
def get_invoice_by_number(number: str):
    invoice = db.get_invoice_by_number(number)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return _serialize(invoice)


@router.get("/{invoice_id}/pdf")
def download_pdf(invoice_id: int):
    """Download the rendered PDF for an invoice."""
    invoice = db.get_invoice(invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found")

    try:
        pdf_bytes = generate_pdf(invoice)
    except Exception as exc:  # noqa: BLE001 - surface render errors as a clean 500
        raise HTTPException(status_code=500, detail=f"Could not render PDF: {exc}") from exc

    filename = f"{invoice['number']}.pdf"
    return RawResponse(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(len(pdf_bytes)),
        },
    )


@router.patch("/{invoice_id}/status", response_model=InvoiceOut)
def update_status(invoice_id: int, payload: StatusUpdate):
    invoice = db.update_status(invoice_id, payload.status.value)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return _serialize(invoice)


@router.delete("/{invoice_id}", status_code=204)
def delete_invoice(invoice_id: int):
    if not db.delete_invoice(invoice_id):
        raise HTTPException(status_code=404, detail="Invoice not found")
    return Response(status_code=204)


@router.post("/from-booking", response_model=InvoiceOut, status_code=201)
def invoice_from_booking(payload: BookingInvoiceRequest):
    """
    Convert a booking into an invoice in one call.

    Useful for wiring the mototour / tour-booking widgets straight to billing:
    POST your booking lines here and get back an invoice with a PDF URL.
    """
    due = payload.issue_date + timedelta(days=settings.default_due_days)

    items = [{"label": line.label, "amount": line.amount, "vat_rate": line.vat_rate}
             for line in payload.lines]

    number = payload.booking_reference or db.next_number()
    if db.get_invoice_by_number(number):
        number = db.next_number()

    record = {
        "number": number,
        "type": "invoice",
        "status": "sent",
        "currency": payload.currency.upper(),
        "issue_date": payload.issue_date.isoformat(),
        "due_date": due.isoformat(),
        "company_name": (payload.company.name if payload.company and payload.company.name else None) or settings.company_name,
        "company_address": (payload.company.address if payload.company and payload.company.address else None) or settings.company_address or None,
        "company_email": (payload.company.email if payload.company and payload.company.email else None) or settings.company_email or None,
        "company_tax_id": (payload.company.tax_id if payload.company and payload.company.tax_id else None) or settings.company_tax_id or None,
        "client_name": payload.client.name,
        "client_address": payload.client.address,
        "client_email": payload.client.email,
        "client_tax_id": payload.client.tax_id,
        "notes": f"Booking reference: {payload.booking_reference}" if payload.booking_reference else None,
        "payment_terms": payload.payment_terms,
    }
    db_items = [
        {
            "description": item["label"],
            "quantity": 1,
            "unit_price": item["amount"],
            "vat_rate": item["vat_rate"],
        }
        for item in items
    ]

    created = db.create_invoice(record, db_items)
    return _serialize(created)
