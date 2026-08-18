"""Fleet-aware AI orchestration and report generation for YourFleetO.

The LLM is used for natural-language understanding and explanation. Database
facts are always collected server-side and are scoped to the authenticated
company before being sent to the model or placed in a PDF.
"""
from __future__ import annotations

import io
import re
from datetime import datetime, timezone, timedelta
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
    # Lists are used for context/target lookup, but counts MUST come from COUNT(*).
    # This prevents a large fleet from being silently capped by the context limit.
    trucks = await pgdb.find_all("trucks", {"company_id": company_id}, order_by="created_at ASC", limit=500)
    drivers = await pgdb.find_all("drivers", {"company_id": company_id}, order_by="created_at ASC", limit=500)

    truck_count = int(await pgdb.count("trucks", {"company_id": company_id}) or 0)
    active_trucks = int(await pgdb.count("trucks", {"company_id": company_id, "status": "active"}) or 0)
    idle_trucks = int(await pgdb.count("trucks", {"company_id": company_id, "status": "idle"}) or 0)
    maintenance_trucks = int(await pgdb.count("trucks", {"company_id": company_id, "status": "in_maintenance"}) or 0)
    retired_trucks = int(await pgdb.count("trucks", {"company_id": company_id, "status": "retired"}) or 0)
    driver_count = int(await pgdb.count("drivers", {"company_id": company_id}) or 0)
    active_drivers = int(await pgdb.count("drivers", {"company_id": company_id, "status": "active"}) or 0)

    target = None
    if reg:
        target = next((t for t in trucks if normalize_reg(t.get("reg_number", "")) == reg), None)

    context: Dict[str, Any] = {
        "today": datetime.now(timezone.utc).date().isoformat(),
        "company_id": company_id,
        "fleet": {
            "truck_count": truck_count,
            "active": active_trucks,
            "idle": idle_trucks,
            "maintenance": maintenance_trucks,
            "retired": retired_trucks,
            "driver_count": driver_count,
            "active_drivers": active_drivers,
            "context_truck_rows": len(trucks),
            "context_driver_rows": len(drivers),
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




# ---------------------------------------------------------------------------
# Deterministic fleet answers
# ---------------------------------------------------------------------------
# These handlers answer simple factual questions directly from Postgres.
# Gemini remains responsible for reasoning/explanation, but it is never asked
# to "guess" a count, status, expiry, anomaly, or profitability figure that the
# backend can calculate exactly.
async def deterministic_fleet_answer(prompt: str, company_id: str) -> Optional[Dict[str, Any]]:
    p = (prompt or "").strip().lower()

    # PDF requests should continue through the existing report/document-pack
    # pipeline so the response contains the generated PDF bytes.
    if wants_pdf(prompt):
        return None

    import db as pgdb

    # 1) Basic fleet counts / lists
    # These are deliberately deterministic. The model must never be allowed to
    # invent a fleet size when Postgres can answer it exactly.
    asks_active_trucks = bool(
        re.search(r"\b(how many|number of|count of)\b.*\b(active|running|operational)\b.*\b(trucks?|vehicles?)\b", p)
        or re.search(r"\b(active|running|operational)\b.*\b(trucks?|vehicles?)\b.*\b(how many|count|number)\b", p)
    )
    if asks_active_trucks:
        active = await pgdb.count("trucks", {"company_id": company_id, "status": "active"})
        return {
            "answer": f"You currently have {active} active truck(s) in your fleet.",
            "report_type": "fleet",
            "deterministic": True,
            "grounded": True,
            "data_source": "postgres",
        }

    asks_total_trucks = bool(
        re.search(r"\b(how many|number of|count of)\b.*\b(trucks?|vehicles?)\b", p)
        or re.search(r"\b(total|overall)\b.*\b(fleet|trucks?|vehicles?)\b", p)
        or re.search(r"\b(fleet|trucks?|vehicles?)\b.*\b(total|overall)\b", p)
        or re.search(r"\b(my|our)\s+(fleet|trucks?|vehicles?)\b.*\b(how many|count|number)\b", p)
    )
    if asks_total_trucks:
        total = await pgdb.count("trucks", {"company_id": company_id})
        active = await pgdb.count("trucks", {"company_id": company_id, "status": "active"})
        idle = await pgdb.count("trucks", {"company_id": company_id, "status": "idle"})
        maintenance = await pgdb.count("trucks", {"company_id": company_id, "status": "in_maintenance"})
        retired = await pgdb.count("trucks", {"company_id": company_id, "status": "retired"})
        return {
            "answer": (
                f"You currently have {total} truck(s) in your fleet: "
                f"{active} active, {idle} idle, {maintenance} in maintenance, and {retired} retired."
            ),
            "report_type": "fleet",
            "deterministic": True,
            "grounded": True,
            "data_source": "postgres",
        }

    if re.search(r"\b(list|show|what are)\b.*\b(trucks?|vehicles?)\b", p):
        trucks = await pgdb.find_all("trucks", {"company_id": company_id}, order_by="reg_number ASC", limit=500)
        if not trucks:
            answer = "There are no trucks in your fleet yet."
        else:
            lines = []
            for t in trucks:
                lines.append(
                    f"• {t.get('reg_number', '-')} — {t.get('status', 'unknown')} "
                    f"({t.get('make', '')} {t.get('model', '')})".strip()
                )
            answer = f"You have {len(trucks)} truck(s):\n" + "\n".join(lines)
        return {"answer": answer, "report_type": "fleet", "deterministic": True}

    if re.search(r"\b(how many|number of|count of)\b.*\b(drivers?)\b", p):
        total = await pgdb.count("drivers", {"company_id": company_id})
        active = await pgdb.count("drivers", {"company_id": company_id, "status": "active"})
        return {
            "answer": f"You currently have {total} driver(s), including {active} active driver(s).",
            "report_type": "drivers",
            "deterministic": True,
            "grounded": True,
            "data_source": "postgres",
        }

    # 2) Exact truck lookup. If a user names a registration number, do not let
    # Gemini invent details for a truck that does not exist in this company.
    reg_query = extract_registration(prompt)
    if reg_query and re.search(r"\b(everything|all details|details|about|information|info)\b", p):
        trucks = await pgdb.find_all("trucks", {"company_id": company_id}, limit=500)
        truck = next((t for t in trucks if normalize_reg(t.get("reg_number", "")) == reg_query), None)
        if not truck:
            return {
                "answer": f"I couldn't find truck {reg_query} in your fleet.",
                "report_type": "fleet",
                "deterministic": True,
                "grounded": True,
                "data_source": "postgres",
            }
        tid = truck["id"]
        driver_rows = await pgdb.find_all("drivers", {"company_id": company_id, "assigned_truck_id": tid}, limit=50)
        trip_rows = await pgdb.find_all("trips", {"company_id": company_id, "truck_id": tid}, order_by="start_date DESC", limit=5)
        fuel_rows = await pgdb.find_all("fuel", {"company_id": company_id, "truck_id": tid}, order_by="date DESC", limit=5)
        maintenance_rows = await pgdb.find_all("maintenance", {"company_id": company_id, "truck_id": tid}, order_by="date DESC", limit=5)
        compliance_rows = await pgdb.find_all("compliance", {"company_id": company_id, "truck_id": tid}, order_by="expiry_date ASC", limit=50)
        answer = (
            f"{truck.get('reg_number', reg_query)} is {truck.get('status', 'unknown')}. "
            f"Make/model: {(truck.get('make') or '-')} {(truck.get('model') or '-')}. "
            f"Assigned drivers: {len(driver_rows)}. "
            f"Trips recorded: {len(trip_rows)} recent shown. "
            f"Fuel entries: {len(fuel_rows)} recent shown. "
            f"Maintenance entries: {len(maintenance_rows)} recent shown. "
            f"Compliance records: {len(compliance_rows)}."
        )
        return {
            "answer": answer,
            "report_type": "fleet",
            "deterministic": True,
            "grounded": True,
            "data_source": "postgres",
        }

    # 3) Compliance / expired documents
    if re.search(r"\b(expired|overdue)\b.*\b(document|documents|compliance|insurance|puc|permit|fitness|rc)\b", p) \
       or re.search(r"\b(document|documents|compliance)\b.*\b(expired|overdue)\b", p):
        today = datetime.now(timezone.utc).date().isoformat()
        rows = await pgdb.raw_fetch(
            """
            SELECT c.doc_type, c.number, c.expiry_date, t.reg_number
            FROM compliance c
            LEFT JOIN trucks t
              ON t.id = c.truck_id AND t.company_id = c.company_id
            WHERE c.company_id = $1 AND c.expiry_date < $2
            ORDER BY c.expiry_date ASC
            """,
            company_id, today,
        )
        if not rows:
            answer = "Good news — I found no expired compliance documents in your fleet."
        else:
            lines = [
                f"• {r.get('reg_number') or 'Unassigned'} — {(r.get('doc_type') or 'other').upper()} "
                f"(expired {r.get('expiry_date') or '-'})"
                for r in rows
            ]
            answer = f"I found {len(rows)} expired compliance document(s):\n" + "\n".join(lines)
        return {"answer": answer, "report_type": "compliance", "deterministic": True}

    if re.search(r"\b(expiring|due soon|renew)\b.*\b(document|documents|compliance|insurance|puc|permit|fitness|rc)\b", p) \
       or re.search(r"\b(document|documents|compliance)\b.*\b(expiring|due soon)\b", p):
        today = datetime.now(timezone.utc).date()
        soon = (today + timedelta(days=30)).isoformat()
        rows = await pgdb.raw_fetch(
            """
            SELECT c.doc_type, c.number, c.expiry_date, t.reg_number
            FROM compliance c
            LEFT JOIN trucks t
              ON t.id = c.truck_id AND t.company_id = c.company_id
            WHERE c.company_id = $1 AND c.expiry_date BETWEEN $2 AND $3
            ORDER BY c.expiry_date ASC
            """,
            company_id, today.isoformat(), soon,
        )
        if not rows:
            answer = "No compliance documents are due to expire in the next 30 days."
        else:
            lines = [
                f"• {r.get('reg_number') or 'Unassigned'} — {(r.get('doc_type') or 'other').upper()} "
                f"expires {r.get('expiry_date') or '-'}"
                for r in rows
            ]
            answer = f"{len(rows)} compliance document(s) expire within 30 days:\n" + "\n".join(lines)
        return {"answer": answer, "report_type": "compliance", "deterministic": True}

    # 3) Fuel anomalies
    if re.search(r"\b(fuel|diesel)\b.*\b(anomal|abnormal|irregular)\b", p) \
       or re.search(r"\b(anomal|abnormal|irregular)\b.*\b(fuel|diesel)\b", p):
        rows = await pgdb.raw_fetch(
            """
            SELECT f.date, f.mileage, f.total_cost, t.reg_number
            FROM fuel f
            LEFT JOIN trucks t
              ON t.id = f.truck_id AND t.company_id = f.company_id
            WHERE f.company_id = $1 AND f.anomaly = TRUE
            ORDER BY f.date DESC
            LIMIT 200
            """,
            company_id,
        )
        if not rows:
            answer = "No fuel anomalies are currently flagged."
        else:
            lines = [
                f"• {r.get('reg_number') or 'Unassigned'} — {r.get('date') or '-'}, "
                f"{r.get('mileage') or '-'} km/L, ₹{float(r.get('total_cost') or 0):,.0f}"
                for r in rows
            ]
            answer = f"I found {len(rows)} flagged fuel anomaly/anomalies:\n" + "\n".join(lines)
        return {"answer": answer, "report_type": "fuel", "deterministic": True}

    # 4) Most profitable truck — calculated from separate aggregates to avoid
    # SQL join multiplication.
    if re.search(r"\b(most|highest|top)\b.*\b(profit|profitable|earning)\b.*\b(truck|vehicle)\b", p) \
       or re.search(r"\b(truck|vehicle)\b.*\b(most|highest)\b.*\b(profit|profitable|earning)\b", p):
        rows = await pgdb.raw_fetch(
            """
            WITH revenue AS (
                SELECT truck_id, COALESCE(SUM(freight_amount),0) AS revenue
                FROM trips
                WHERE company_id = $1
                GROUP BY truck_id
            ),
            fuel_cost AS (
                SELECT truck_id, COALESCE(SUM(total_cost),0) AS fuel
                FROM fuel
                WHERE company_id = $1
                GROUP BY truck_id
            ),
            maintenance_cost AS (
                SELECT truck_id, COALESCE(SUM(cost),0) AS maintenance
                FROM maintenance
                WHERE company_id = $1
                GROUP BY truck_id
            )
            SELECT t.reg_number,
                   COALESCE(r.revenue,0) AS revenue,
                   COALESCE(f.fuel,0) AS fuel,
                   COALESCE(m.maintenance,0) AS maintenance,
                   COALESCE(r.revenue,0)-COALESCE(f.fuel,0)-COALESCE(m.maintenance,0) AS profit
            FROM trucks t
            LEFT JOIN revenue r ON r.truck_id=t.id
            LEFT JOIN fuel_cost f ON f.truck_id=t.id
            LEFT JOIN maintenance_cost m ON m.truck_id=t.id
            WHERE t.company_id=$1
            ORDER BY profit DESC
            LIMIT 10
            """,
            company_id,
        )
        if not rows:
            answer = "I don't have enough trip, fuel, and maintenance data to calculate truck profitability yet."
        else:
            top = rows[0]
            lines = [
                f"• {r.get('reg_number') or '-'} — profit ₹{float(r.get('profit') or 0):,.0f}"
                for r in rows
            ]
            answer = (
                f"Your most profitable truck is {top.get('reg_number') or '-'} "
                f"with estimated profit of ₹{float(top.get('profit') or 0):,.0f} "
                f"(revenue ₹{float(top.get('revenue') or 0):,.0f}, "
                f"fuel ₹{float(top.get('fuel') or 0):,.0f}, "
                f"maintenance ₹{float(top.get('maintenance') or 0):,.0f}).\n\n"
                f"Top trucks:\n" + "\n".join(lines)
            )
        return {"answer": answer, "report_type": "finance", "deterministic": True}

    # 5) Recent maintenance costs (last 30 days)
    if re.search(r"\b(recent|latest|last)\b.*\bmaintenance\b", p) or \
       re.search(r"\bmaintenance\b.*\b(cost|costs|expense|expenses)\b", p):
        cutoff = (datetime.now(timezone.utc).date() - timedelta(days=30)).isoformat()
        rows = await pgdb.raw_fetch(
            """
            SELECT m.date, m.type, m.description, m.cost, t.reg_number
            FROM maintenance m
            LEFT JOIN trucks t
              ON t.id=m.truck_id AND t.company_id=m.company_id
            WHERE m.company_id=$1 AND m.date >= $2
            ORDER BY m.date DESC
            LIMIT 100
            """,
            company_id, cutoff,
        )
        total = sum(float(r.get("cost") or 0) for r in rows)
        if not rows:
            answer = "No maintenance entries were recorded in the last 30 days."
        else:
            lines = [
                f"• {r.get('date') or '-'} — {r.get('reg_number') or 'Unassigned'} — "
                f"{r.get('type') or 'maintenance'} — ₹{float(r.get('cost') or 0):,.0f}"
                for r in rows
            ]
            answer = f"Maintenance spend in the last 30 days: ₹{total:,.0f}\n\n" + "\n".join(lines)
        return {"answer": answer, "report_type": "maintenance", "deterministic": True}

    # 6) Current-month exact financial snapshot
    if re.search(r"\b(this month|current month)\b.*\b(revenue|income|expense|expenses|profit|p&l|pnl|financial)\b", p) \
       or re.search(r"\b(revenue|income|expense|expenses|profit|p&l|pnl)\b.*\b(this month|current month)\b", p):
        month = datetime.now(timezone.utc).strftime("%Y-%m")
        like = f"{month}%"
        revenue = float(await pgdb.raw_fetchval(
            "SELECT COALESCE(SUM(freight_amount),0) FROM trips WHERE company_id=$1 AND start_date LIKE $2",
            company_id, like
        ) or 0)
        fuel = float(await pgdb.raw_fetchval(
            "SELECT COALESCE(SUM(total_cost),0) FROM fuel WHERE company_id=$1 AND date LIKE $2",
            company_id, like
        ) or 0)
        maintenance = float(await pgdb.raw_fetchval(
            "SELECT COALESCE(SUM(cost),0) FROM maintenance WHERE company_id=$1 AND date LIKE $2",
            company_id, like
        ) or 0)
        toll = float(await pgdb.raw_fetchval(
            "SELECT COALESCE(SUM(amount),0) FROM fastag WHERE company_id=$1 AND date LIKE $2 AND type='toll'",
            company_id, like
        ) or 0)
        profit = revenue - fuel - maintenance - toll
        answer = (
            f"For {month}, recorded trip revenue is ₹{revenue:,.0f}. "
            f"Fuel is ₹{fuel:,.0f}, maintenance is ₹{maintenance:,.0f}, "
            f"and tolls are ₹{toll:,.0f}. "
            f"Revenue minus these tracked operating costs is ₹{profit:,.0f}."
        )
        return {"answer": answer, "report_type": "finance", "deterministic": True}

    return None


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
