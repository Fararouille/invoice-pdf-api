"""
PDF document rendering for the Invoice PDF API.

Uses ReportLab (pure Python, no system libraries or fonts required) so the
project runs identically on Windows, Linux and macOS.
"""
from __future__ import annotations

import io
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.config import settings

PAGE_WIDTH, PAGE_HEIGHT = A4
MARGIN = 18 * mm
CONTENT_WIDTH = PAGE_WIDTH - (2 * MARGIN)

CURRENCY_SYMBOLS = {"EUR": "\u20ac", "USD": "$", "GBP": "\u00a3", "CHF": "CHF", "MAD": "MAD"}

TYPE_LABELS = {"invoice": "INVOICE", "receipt": "RECEIPT", "quote": "QUOTE"}

STATUS_COLORS = {
    "draft": colors.HexColor("#64748b"),
    "sent": colors.HexColor("#0369a1"),
    "paid": colors.HexColor("#15803d"),
    "overdue": colors.HexColor("#b91c1c"),
    "cancelled": colors.HexColor("#9f1239"),
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def hex_color(value: str, fallback: colors.Color = colors.black) -> colors.Color:
    """Parse a '#rrggbb' string into a reportlab colour."""
    try:
        return colors.HexColor(value)
    except Exception:  # noqa: BLE001 - never let a bad env value crash a download
        return fallback


def format_money(amount: float, currency: str) -> str:
    """Format 1234.5 + 'EUR' -> '1,234.50 \u20ac'."""
    code = (currency or "").upper()
    symbol = CURRENCY_SYMBOLS.get(code, code)
    return f"{amount:,.2f} {symbol}".replace(" ", "\u00a0")


def format_date(value: Any) -> str:
    """Render a date-ish value as '05 Jun 2026'."""
    if value in (None, ""):
        return "-"
    if isinstance(value, datetime):
        return value.strftime("%d %b %Y")
    if isinstance(value, date):
        return value.strftime("%d %b %Y")
    try:
        return datetime.fromisoformat(str(value)[:10]).strftime("%d %b %Y")
    except ValueError:
        return str(value)


def multiline(text: Optional[str]) -> str:
    """Turn plain text into safe HTML with line breaks preserved."""
    if not text:
        return ""
    return escape(text).replace("\n", "<br/>")


def compute_totals(items: List[Dict[str, Any]]) -> Dict[str, float]:
    subtotal = sum(i["quantity"] * i["unit_price"] for i in items)
    vat_total = sum(
        i["quantity"] * i["unit_price"] * (i["vat_rate"] / 100.0) for i in items
    )
    return {
        "subtotal": round(subtotal, 2),
        "vat_total": round(vat_total, 2),
        "total": round(subtotal + vat_total, 2),
    }


def vat_breakdown(items: List[Dict[str, Any]]) -> List[Tuple[float, float]]:
    """Group VAT by rate -> [(rate, vat_amount), ...] sorted by rate desc."""
    grouped: Dict[float, float] = {}
    for item in items:
        rate = round(float(item["vat_rate"]), 2)
        grouped[rate] = grouped.get(rate, 0.0) + (
            item["quantity"] * item["unit_price"] * (rate / 100.0)
        )
    return sorted(
        ((rate, amount) for rate, amount in grouped.items() if rate > 0),
        key=lambda pair: pair[0],
        reverse=True,
    )


# ---------------------------------------------------------------------------
# Styles
# ---------------------------------------------------------------------------

def _build_styles() -> Dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    brand = hex_color(settings.brand_color, colors.HexColor("#1e3a5f"))

    return {
        "company": ParagraphStyle(
            "company", parent=base["Normal"], fontName="Helvetica-Bold",
            fontSize=15, leading=18, textColor=brand, spaceAfter=2,
        ),
        "muted": ParagraphStyle(
            "muted", parent=base["Normal"], fontName="Helvetica",
            fontSize=8.5, leading=11.5, textColor=colors.HexColor("#475569"),
        ),
        "blockTitle": ParagraphStyle(
            "blockTitle", parent=base["Normal"], fontName="Helvetica-Bold",
            fontSize=8, leading=11, textColor=brand, spaceAfter=4,
        ),
        "blockBody": ParagraphStyle(
            "blockBody", parent=base["Normal"], fontName="Helvetica",
            fontSize=9, leading=12.5, textColor=colors.HexColor("#0f172a"),
        ),
        "docTitle": ParagraphStyle(
            "docTitle", parent=base["Normal"], fontName="Helvetica-Bold",
            fontSize=22, leading=24, textColor=brand, alignment=TA_RIGHT,
        ),
        "docNumber": ParagraphStyle(
            "docNumber", parent=base["Normal"], fontName="Helvetica",
            fontSize=10, leading=13, alignment=TA_RIGHT,
            textColor=colors.HexColor("#475569"),
        ),
        "cell": ParagraphStyle(
            "cell", parent=base["Normal"], fontName="Helvetica",
            fontSize=8.5, leading=11, textColor=colors.HexColor("#0f172a"),
        ),
        "cellRight": ParagraphStyle(
            "cellRight", parent=base["Normal"], fontName="Helvetica",
            fontSize=8.5, leading=11, alignment=TA_RIGHT,
            textColor=colors.HexColor("#0f172a"),
        ),
        "cellHead": ParagraphStyle(
            "cellHead", parent=base["Normal"], fontName="Helvetica-Bold",
            fontSize=8, leading=10, textColor=colors.white,
        ),
        "cellHeadRight": ParagraphStyle(
            "cellHeadRight", parent=base["Normal"], fontName="Helvetica-Bold",
            fontSize=8, leading=10, textColor=colors.white, alignment=TA_RIGHT,
        ),
        "totalsLabel": ParagraphStyle(
            "totalsLabel", parent=base["Normal"], fontName="Helvetica",
            fontSize=9, leading=13, alignment=TA_RIGHT,
            textColor=colors.HexColor("#475569"),
        ),
        "totalsValue": ParagraphStyle(
            "totalsValue", parent=base["Normal"], fontName="Helvetica",
            fontSize=9, leading=13, alignment=TA_RIGHT,
            textColor=colors.HexColor("#0f172a"),
        ),
        "totalsGrand": ParagraphStyle(
            "totalsGrand", parent=base["Normal"], fontName="Helvetica-Bold",
            fontSize=12, leading=15, alignment=TA_RIGHT, textColor=colors.white,
        ),
        "notes": ParagraphStyle(
            "notes", parent=base["Normal"], fontName="Helvetica",
            fontSize=8.5, leading=12, textColor=colors.HexColor("#334155"),
        ),
    }


# ---------------------------------------------------------------------------
# Document sections
# ---------------------------------------------------------------------------

def _header(invoice: Dict[str, Any], styles: Dict[str, ParagraphStyle]) -> List[Any]:
    brand = hex_color(settings.brand_color, colors.HexColor("#1e3a5f"))

    company_name = invoice.get("company_name") or settings.company_name
    company = [Paragraph(escape(company_name), styles["company"])]
    if invoice.get("company_address"):
        company.append(Paragraph(multiline(invoice["company_address"]), styles["muted"]))
    if invoice.get("company_email"):
        company.append(Paragraph(escape(invoice["company_email"]), styles["muted"]))
    if invoice.get("company_tax_id"):
        company.append(Paragraph(f"Tax ID: {escape(invoice['company_tax_id'])}", styles["muted"]))

    label = TYPE_LABELS.get(invoice.get("type", "invoice"), "INVOICE")
    title_block = [
        Paragraph(label, styles["docTitle"]),
        Spacer(1, 2),
        Paragraph(f"<b>{escape(str(invoice.get('number', '')))}</b>", styles["docNumber"]),
    ]

    table = Table([[company, title_block]], colWidths=[CONTENT_WIDTH * 0.62, CONTENT_WIDTH * 0.38])
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ("LINEBELOW", (0, 0), (-1, -1), 1.25, brand),
            ]
        )
    )
    return [table, Spacer(1, 10)]


def _meta_row(invoice: Dict[str, Any], styles: Dict[str, ParagraphStyle]) -> List[Any]:
    currency = invoice.get("currency", settings.default_currency)
    due_label = "Due date" if invoice.get("type") == "invoice" else "Valid until"
    due_value = invoice.get("due_date") or "-"
    status = str(invoice.get("status", "draft"))

    fields = [
        ("Issue date", format_date(invoice.get("issue_date"))),
        (due_label, format_date(due_value)),
        ("Currency", currency),
        ("Status", status.upper()),
    ]

    cells: List[List[Paragraph]] = []
    for label, value in fields:
        cells.append(
            [
                Paragraph(f"<font color='#64748b'>{escape(label.upper())}</font>", styles["muted"]),
                Paragraph(f"<b>{escape(str(value))}</b>", styles["cell"]),
            ]
        )

    table = Table([cells], colWidths=[CONTENT_WIDTH / 4.0] * 4)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), hex_color(settings.brand_color_light, colors.HexColor("#eef3f9"))),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("LINEAFTER", (0, 0), (-2, -1), 0.5, colors.HexColor("#cbd5e1")),
            ]
        )
    )
    return [Spacer(1, 4), table, Spacer(1, 14)]


def _parties(invoice: Dict[str, Any], styles: Dict[str, ParagraphStyle]) -> List[Any]:
    from_block = [
        Paragraph("FROM", styles["blockTitle"]),
        Paragraph(f"<b>{escape(invoice.get('company_name') or settings.company_name)}</b>", styles["blockBody"]),
    ]
    for key in ("company_address", "company_email", "company_tax_id"):
        if invoice.get(key):
            text = escape(str(invoice[key]))
            if key == "company_tax_id":
                text = f"Tax ID: {text}"
            from_block.append(Paragraph(text, styles["blockBody"]))

    to_block = [
        Paragraph("BILLED TO", styles["blockTitle"]),
        Paragraph(f"<b>{escape(invoice.get('client_name', ''))}</b>", styles["blockBody"]),
    ]
    for key in ("client_address", "client_email", "client_tax_id"):
        if invoice.get(key):
            text = escape(str(invoice[key]))
            if key == "client_tax_id":
                text = f"Tax ID: {text}"
            to_block.append(Paragraph(text, styles["blockBody"]))

    table = Table([[from_block, to_block]], colWidths=[CONTENT_WIDTH * 0.5, CONTENT_WIDTH * 0.5])
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (0, 0), 0),
                ("RIGHTPADDING", (1, 0), (1, 0), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return [table, Spacer(1, 16)]


def _items_table(invoice: Dict[str, Any], styles: Dict[str, ParagraphStyle]) -> List[Any]:
    currency = invoice.get("currency", settings.default_currency)
    items = invoice.get("items", [])

    head = [
        Paragraph("#", styles["cellHead"]),
        Paragraph("DESCRIPTION", styles["cellHead"]),
        Paragraph("QTY", styles["cellHeadRight"]),
        Paragraph("UNIT PRICE", styles["cellHeadRight"]),
        Paragraph("VAT", styles["cellHeadRight"]),
        Paragraph("TOTAL", styles["cellHeadRight"]),
    ]
    rows = [head]

    for position, item in enumerate(items, start=1):
        quantity = float(item["quantity"])
        unit_price = float(item["unit_price"])
        vat_rate = float(item["vat_rate"])
        line_total = quantity * unit_price * (1 + vat_rate / 100.0)

        qty_display = f"{quantity:g}"
        rows.append(
            [
                Paragraph(str(item.get("position", position)), styles["cellRight"]),
                Paragraph(escape(item["description"]), styles["cell"]),
                Paragraph(qty_display, styles["cellRight"]),
                Paragraph(format_money(unit_price, currency), styles["cellRight"]),
                Paragraph(f"{vat_rate:g}%", styles["cellRight"]),
                Paragraph(f"<b>{format_money(line_total, currency)}</b>", styles["cellRight"]),
            ]
        )

    brand = hex_color(settings.brand_color, colors.HexColor("#1e3a5f"))
    col_widths = [
        CONTENT_WIDTH * 0.06,
        CONTENT_WIDTH * 0.36,
        CONTENT_WIDTH * 0.10,
        CONTENT_WIDTH * 0.17,
        CONTENT_WIDTH * 0.11,
        CONTENT_WIDTH * 0.20,
    ]

    table = Table(rows, colWidths=col_widths, repeatRows=1)
    style_commands = [
        # header
        ("BACKGROUND", (0, 0), (-1, 0), brand),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        # body zebra striping
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, colors.HexColor("#e2e8f0")),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
    ]
    for index in range(1, len(rows)):
        if index % 2 == 0:
            style_commands.append(("BACKGROUND", (0, index), (-1, index), colors.HexColor("#f8fafc")))

    table.setStyle(TableStyle(style_commands))
    return [table, Spacer(1, 12)]


def _totals_block(invoice: Dict[str, Any], styles: Dict[str, ParagraphStyle]) -> List[Any]:
    currency = invoice.get("currency", settings.default_currency)
    totals = invoice.get("totals") or compute_totals(invoice.get("items", []))

    breakdown = vat_breakdown(invoice.get("items", []))
    if breakdown:
        rows: List[List[Paragraph]] = []
        for rate, amount in breakdown:
            rows.append(
                [
                    Paragraph(f"VAT {rate:g}%", styles["totalsLabel"]),
                    Paragraph(format_money(amount, currency), styles["totalsValue"]),
                ]
            )
        rows.append(
            [
                Paragraph("Subtotal (excl. VAT)", styles["totalsLabel"]),
                Paragraph(format_money(totals["subtotal"], currency), styles["totalsValue"]),
            ]
        )
        rows.append(
            [
                Paragraph("Total VAT", styles["totalsLabel"]),
                Paragraph(format_money(totals["vat_total"], currency), styles["totalsValue"]),
            ]
        )
    else:
        rows = [
            [
                Paragraph("Subtotal", styles["totalsLabel"]),
                Paragraph(format_money(totals["subtotal"], currency), styles["totalsValue"]),
            ]
        ]

    brand = hex_color(settings.brand_color, colors.HexColor("#1e3a5f"))
    grand = Table(
        [[
            Paragraph("AMOUNT DUE", styles["totalsGrand"]),
            Paragraph(format_money(totals["total"], currency), styles["totalsGrand"]),
        ]],
        colWidths=[CONTENT_WIDTH * 0.34, CONTENT_WIDTH * 0.30],
    )
    grand.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), brand),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )

    stack = Table([[rows], [grand]], colWidths=[CONTENT_WIDTH * 0.64])
    stack.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (0, 0), (0, 0), "RIGHT"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )

    holder = Table([[Spacer(1, 0), stack]], colWidths=[CONTENT_WIDTH * 0.36, CONTENT_WIDTH * 0.64])
    holder.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return [holder, Spacer(1, 16)]


def _notes_block(invoice: Dict[str, Any], styles: Dict[str, ParagraphStyle]) -> List[Any]:
    notes = invoice.get("notes")
    terms = invoice.get("payment_terms")
    if not notes and not terms:
        return []

    blocks: List[Any] = []
    if notes:
        blocks.append(Paragraph("NOTES", styles["blockTitle"]))
        blocks.append(Paragraph(multiline(notes), styles["notes"]))
        blocks.append(Spacer(1, 8))
    if terms:
        blocks.append(Paragraph("PAYMENT TERMS", styles["blockTitle"]))
        blocks.append(Paragraph(multiline(terms), styles["notes"]))

    blocks.insert(0, HRFlowable(width="100%", thickness=0.6, color=colors.HexColor("#cbd5e1"), spaceAfter=10))
    blocks.append(Spacer(1, 10))
    return blocks


def _footer(canvas, doc) -> None:  # noqa: ANN001 - reportlab callback signature
    canvas.saveState()
    canvas.setStrokeColor(colors.HexColor("#cbd5e1"))
    canvas.setLineWidth(0.5)
    canvas.line(MARGIN, MARGIN - 6, PAGE_WIDTH - MARGIN, MARGIN - 6)

    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(colors.HexColor("#64748b"))
    canvas.drawString(MARGIN, MARGIN - 16, "Generated by Invoice PDF API")
    canvas.drawRightString(
        PAGE_WIDTH - MARGIN, MARGIN - 16, f"Page {canvas.getPageNumber()}"
    )
    canvas.restoreState()


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def generate_pdf(invoice: Dict[str, Any]) -> bytes:
    """Render an invoice dictionary (as returned by the database) to PDF bytes."""
    styles = _build_styles()
    brand = hex_color(settings.brand_color, colors.HexColor("#1e3a5f"))

    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN,
        bottomMargin=MARGIN + 6,
        title=f"{invoice.get('type', 'invoice').title()} {invoice.get('number', '')}".strip(),
        author=str(invoice.get("company_name") or settings.company_name),
        subject=f"{invoice.get('client_name', '')}",
        creator="Invoice PDF API",
    )

    story: List[Any] = []
    story += _header(invoice, styles)
    story += _meta_row(invoice, styles)
    story += _parties(invoice, styles)
    story += _items_table(invoice, styles)
    story += _totals_block(invoice, styles)
    story += _notes_block(invoice, styles)

    story.append(Spacer(1, 6))
    story.append(
        Paragraph(
            "Thank you for your business."
            if invoice.get("type") != "quote"
            else "This quote is valid until the date shown above.",
            ParagraphStyle(
                "closing",
                parent=styles["notes"],
                fontName="Helvetica-Oblique",
                textColor=brand,
                alignment=TA_CENTER,
            ),
        )
    )

    document.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buffer.getvalue()
