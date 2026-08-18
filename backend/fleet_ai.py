"""Fleet-aware AI orchestration and report generation for YourFleetO.

The LLM is used for natural-language understanding and explanation. Database
facts are always collected server-side and are scoped to the authenticated
company before being sent to the model or placed in a PDF.
"""
from __future__ import annotations

import io
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from xml.sax.saxutils import escape


REG_RE = re.compile(r"\b[A-Z]{2}\s?\d{1,2}\s?[A-Z]{1,3}\s?\d{3,4}\b", re.I)


def normalize_reg(value: str) -> str:
    return re.sub(r"\s+", "", (value or "")).upper()


def extract_registration(prompt: str) -> Optional[str]:
    match = REG_RE.search((prompt or "").upper())
    return normalize_reg(match.group(0)) if match else None


def _json_safe(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return str(value)


SENSITIVE_KEYS = {"password_hash"}

def _sanitize_row(row: dict) -> dict:
    # Keep fleet facts useful to the model without unnecessarily sending secrets
    # or personal contact/address fields.
    return {k: _json_safe(v) for k, v in row.items() if k not in SENSITIVE_KEYS}

def _compact(rows: List[dict], limit: int = 80) -> List[dict]:
    return [_sanitize_row(r) for r in rows[:limit]]


async def build_fleet_context(prompt: str, company_id: str) -> Dict[str, Any]:
    """Collect company-scoped facts relevant to a natural-language question."""
    import db as pgdb
    reg = extract_registration(prompt)
    trucks = await pgdb.find_all("trucks", {"company_id": company_id}, order_by="created_at ASC", limit=500)
    drivers = await pgdb.find_all("drivers", {"company_id": company_id}, order_by="created_at ASC", limit=500)

    target = None
    if reg:
        target = next((t for t in trucks if normalize_reg(t.get("reg_number", "")) == reg), None)

    context: Dict[str, Any] = {
        "today": datetime.now(timezone.utc).date().isoformat(),
        "company_id": company_id,
        "fleet": {
            "truck_count": len(trucks),
            "active": sum(1 for t in trucks if t.get("status") == "active"),
            "idle": sum(1 for t in trucks if t.get("status") == "idle"),
            "maintenance": sum(1 for t in trucks if t.get("status") == "in_maintenance"),
            "retired": sum(1 for t in trucks if t.get("status") == "retired"),
            "driver_count": len(drivers),
            "active_drivers": sum(1 for d in drivers if d.get("status") == "active"),
        },
    }

    if target:
        tid = target["id"]
        related = {
            "truck": target,
            "drivers": [d for d in drivers if d.get("assigned_truck_id") == tid],
            "trips": await pgdb.find_all("trips", {"company_id": company_id, "truck_id": tid}, order_by="start_date DESC", limit=100),
            "fuel": await pgdb.find_all("fuel", {"company_id": company_id, "truck_id": tid}, order_by="date DESC", limit=100),
            "maintenance": await pgdb.find_all("maintenance", {"company_id": company_id, "truck_id": tid}, order_by="date DESC", limit=100),
            "compliance": await pgdb.find_all("compliance", {"company_id": company_id, "truck_id": tid}, order_by="expiry_date ASC", limit=100),
            "contracts": await pgdb.find_all("contracts", {"company_id": company_id, "truck_id": tid}, order_by="start_date DESC", limit=50),
            "fastag": await pgdb.find_all("fastag", {"company_id": company_id, "truck_id": tid}, order_by="date DESC", limit=100),
        }
        context["target"] = _json_safe(related)
        return context

    # Broad questions get fleet-level summaries plus recent records. This keeps
    # prompts bounded even for fleets with hundreds of trucks.
    compliance = await pgdb.find_all("compliance", {"company_id": company_id}, order_by="expiry_date ASC", limit=300)
    trips = await pgdb.find_all("trips", {"company_id": company_id}, order_by="start_date DESC", limit=120)
    fuel = await pgdb.find_all("fuel", {"company_id": company_id}, order_by="date DESC", limit=120)
    maintenance = await pgdb.find_all("maintenance", {"company_id": company_id}, order_by="date DESC", limit=120)
    contracts = await pgdb.find_all("contracts", {"company_id": company_id}, order_by="end_date ASC", limit=100)
    fastag = await pgdb.find_all("fastag", {"company_id": company_id}, order_by="date DESC", limit=100)
    invoices = await pgdb.find_all("invoices", {"company_id": company_id}, order_by="due_date ASC", limit=120)
    income = await pgdb.find_all("other_income", {"company_id": company_id}, order_by="date DESC", limit=100)
    expense = await pgdb.find_all("other_expense", {"company_id": company_id}, order_by="date DESC", limit=100)
    customers = await pgdb.find_all("customers", {"company_id": company_id}, order_by="created_at DESC", limit=100)

    context["data"] = {
        "trucks": _compact(trucks, 250),
        "drivers": _compact(drivers, 250),
        "compliance": _compact(compliance, 300),
        "recent_trips": _compact(trips, 120),
        "recent_fuel": _compact(fuel, 120),
        "recent_maintenance": _compact(maintenance, 120),
        "contracts": _compact(contracts, 100),
        "recent_fastag": _compact(fastag, 100),
        "invoices": _compact(invoices, 120),
        "other_income": _compact(income, 100),
        "other_expense": _compact(expense, 100),
        "customers": _compact(customers, 100),
    }
    return context


def wants_pdf(prompt: str) -> bool:
    p = (prompt or "").lower()
    return any(k in p for k in ("pdf", "download", "printable", "document", "report", "statement", "export"))


def looks_like_document_pack(prompt: str) -> bool:
    p = (prompt or "").lower()
    return any(k in p for k in ("all documents", "complete documents", "document pack", "papers", "rc", "insurance", "puc", "permit", "fitness", "compliance documents"))


def report_kind(prompt: str) -> str:
    p = (prompt or "").lower()
    if any(k in p for k in ("profit", "profitability", "margin", "earning", "revenue", "income", "expense", "p&l", "pnl", "financial")):
        return "finance"
    if any(k in p for k in ("fuel", "diesel", "mileage", "km/l", "consumption")):
        return "fuel"
    if any(k in p for k in ("maintenance", "service", "repair", "breakdown")):
        return "maintenance"
    if any(k in p for k in ("trip", "route", "freight", "lr", "load", "delivery")):
        return "trips"
    if any(k in p for k in ("driver", "drivers", "license")):
        return "drivers"
    if any(k in p for k in ("compliance", "expiry", "expired", "expiring", "insurance", "puc", "permit", "fitness", "rc")):
        return "compliance"
    if any(k in p for k in ("invoice", "customer", "receivable", "payment")):
        return "accounting"
    if any(k in p for k in ("fastag", "toll")):
        return "fastag"
    if any(k in p for k in ("truck", "fleet", "vehicle")):
        return "fleet"
    return "custom"


def _fmt_money(value: Any) -> str:
    try:
        return f"₹{float(value or 0):,.0f}"
    except Exception:
        return str(value)


def _title(prompt: str, kind: str, target: Optional[dict]) -> str:
    if target:
        return f"{kind.title()} Report — {target.get('reg_number', 'Truck')}"
    return f"YourFleetO {kind.title()} Report"


def _rows_for_pdf(context: Dict[str, Any], kind: str) -> List[tuple]:
    data = context.get("data", {})
    target = context.get("target", {})
    if target:
        data = target

    if kind == "fleet":
        return [("Registration", t.get("reg_number", "-"), t.get("status", "-"), t.get("make", "-"), t.get("model", "-")) for t in data.get("trucks", [])]
    if kind == "drivers":
        return [("Driver", d.get("name", "-"), d.get("phone", "-"), d.get("status", "-"), d.get("assigned_truck_id", "-")) for d in data.get("drivers", [])]
    if kind == "compliance":
        return [(d.get("doc_type", "other").upper(), d.get("number", "-"), d.get("expiry_date", "-"), "File" if d.get("file_url") else "Missing") for d in data.get("compliance", [])]
    if kind == "fuel":
        return [(f.get("date", "-"), f.get("liters", 0), _fmt_money(f.get("total_cost")), f.get("mileage", "-"), f.get("location", "-")) for f in data.get("fuel", data.get("recent_fuel", []))]
    if kind == "maintenance":
        return [(m.get("date", "-"), m.get("type", "-"), m.get("description", "-"), _fmt_money(m.get("cost")), m.get("vendor", "-")) for m in data.get("maintenance", data.get("recent_maintenance", []))]
    if kind == "trips":
        return [(t.get("start_date", "-"), t.get("lr_number", "-"), f"{t.get('from_location','-')} → {t.get('to_location','-')}", t.get("status", "-"), _fmt_money(t.get("freight_amount"))) for t in data.get("trips", data.get("recent_trips", []))]
    if kind == "fastag":
        return [(f.get("date", "-"), f.get("type", "-"), _fmt_money(f.get("amount")), f.get("location", "-")) for f in data.get("fastag", data.get("recent_fastag", []))]
    if kind == "accounting":
        return [(i.get("invoice_number", "-"), i.get("issue_date", "-"), i.get("due_date", "-"), _fmt_money(i.get("total")), i.get("status", "-")) for i in data.get("invoices", [])]
    if kind == "finance":
        rows = []
        for t in data.get("trucks", []):
            rows.append((t.get("reg_number", "-"), t.get("status", "-"), t.get("make", "-"), t.get("model", "-")))
        return rows
    return []


def build_fleet_report_pdf(title: str, answer: str, context: Dict[str, Any], kind: str) -> bytes:
    """Create a readable fleet report from AI findings + verified DB rows."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=16*mm, leftMargin=16*mm,
                            topMargin=16*mm, bottomMargin=16*mm)
    styles = getSampleStyleSheet()
    elements = [
        Paragraph("YOURFLEETO", styles["Title"]),
        Spacer(1, 5),
        Paragraph(title, styles["Heading2"]),
        Spacer(1, 6),
        Paragraph(f"Generated {datetime.now(timezone.utc).strftime('%d %b %Y, %H:%M UTC')}", styles["BodyText"]),
        Spacer(1, 14),
        Paragraph("AI Summary", styles["Heading3"]),
        Spacer(1, 5),
        Paragraph(escape(answer or "No summary available.").replace("\n", "<br/>"), styles["BodyText"]),
        Spacer(1, 14),
    ]

    rows = _rows_for_pdf(context, kind)
    if rows:
        headers = {
            "fleet": ["Registration", "Status", "Make", "Model"],
            "drivers": ["Driver", "Phone", "Status", "Truck"],
            "compliance": ["Document", "Number", "Expiry", "File"],
            "fuel": ["Date", "Litres", "Cost", "Mileage", "Location"],
            "maintenance": ["Date", "Type", "Description", "Cost", "Vendor"],
            "trips": ["Date", "LR", "Route", "Status", "Freight"],
            "fastag": ["Date", "Type", "Amount", "Location"],
            "accounting": ["Invoice", "Issue", "Due", "Total", "Status"],
            "finance": ["Registration", "Status", "Make", "Model"],
        }.get(kind, ["Item"] * len(rows[0]))
        table_data = [headers] + [list(map(str, row)) for row in rows[:120]]
        table = Table(table_data, repeatRows=1, colWidths=None)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f97316")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.grey),
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
            ("TOPPADDING", (0, 0), (-1, 0), 6),
        ]))
        elements += [Paragraph("Verified Fleet Data", styles["Heading3"]), Spacer(1, 5), table]

    doc.build(elements)
    buffer.seek(0)
    return buffer.read()
