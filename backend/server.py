"""YourFleetAI v2 backend — Postgres/Supabase edition.
Multi-tenant via company_id scoping. JWT auth via bearer token.
"""
import os
import logging
from pathlib import Path
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from typing import Any, Dict, Optional
import re
from calendar import monthrange
import json

from fastapi import FastAPI, APIRouter, Depends, HTTPException, File, UploadFile, Response
from starlette.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from pydantic import BaseModel

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")

from models import (
    Company, User, RegisterIn, LoginIn, InviteIn,
    Truck, Driver, Staff, Trip, FuelEntry, MaintenanceEntry,
    Contract, ContractPayment, FastagEntry, ComplianceDoc,
    Customer, Invoice, InvoiceItem, OtherIncome, OtherExpense,
    TripPayment, TripExpense,
)
from auth import hash_password, verify_password, create_token, get_current_user
from ai_service import claude_summary, gemini_flash
from fleet_ai import (
    build_fleet_context, extract_registration, wants_pdf, looks_like_document_pack,
    report_kind, build_fleet_report_pdf, _title, deterministic_fleet_answer,
)
import db as pgdb
import storage
from fleet_intelligence import build_fleet_intelligence
from fleet_analytics import build_fleet_analytics, analytics_for_prompt
from fleet_comparative import build_comparative_analytics
from trip_profitability import build_trip_profitability
from report_automation import build_account_report, start_scheduler, stop_scheduler
from period_report import build_period_snapshot
from notification_service import build_notifications

app = FastAPI(title="YourFleetAI v2 API")
api = APIRouter(prefix="/api")

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("yourfleetai")
IST = ZoneInfo("Asia/Kolkata")


class ReportRangeRequest(BaseModel):
    report_type: str = "account"
    start_date: Optional[str] = None
    end_date: Optional[str] = None


def _date_range_from_prompt(prompt: str):
    """Recognise ISO date ranges and common relative periods without guessing."""
    p = (prompt or "").lower()
    dates = re.findall(r"\b(20\d{2}-\d{2}-\d{2})\b", prompt or "")
    if len(dates) >= 2:
        return dates[0], dates[1]
    today = datetime.now(timezone.utc).date()
    if "last 30 days" in p:
        return (today - timedelta(days=29)).isoformat(), today.isoformat()
    if "this month" in p:
        return today.replace(day=1).isoformat(), today.isoformat()
    if "last month" in p:
        first = today.replace(day=1); last = first - timedelta(days=1)
        return last.replace(day=1).isoformat(), last.isoformat()
    return None, None


# ============================================================
# AUTH
# ============================================================
@api.post("/auth/register")
async def register(body: RegisterIn):
    if await pgdb.find_one("users", {"email": body.email.lower()}):
        raise HTTPException(400, "Email already registered")
    company = Company(
        name=body.company_name,
        trial_ends_at=(datetime.now(timezone.utc) + timedelta(days=14)).isoformat(),
    )
    await pgdb.insert("companies", company.model_dump())
    user = User(
        company_id=company.id,
        name=body.name,
        email=body.email.lower(),
        password_hash=hash_password(body.password),
        role="owner",
    )
    await pgdb.insert("users", user.model_dump())
    token = create_token(user.id, company.id, user.role)
    return {
        "token": token,
        "user": {"id": user.id, "name": user.name, "email": user.email, "role": user.role},
        "company": company.model_dump(),
    }


@api.post("/auth/login")
async def login(body: LoginIn):
    user = await pgdb.find_one("users", {"email": body.email.lower()})
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(401, "Invalid credentials")
    company = await pgdb.find_one("companies", {"id": user["company_id"]})
    token = create_token(user["id"], user["company_id"], user["role"])
    return {
        "token": token,
        "user": {"id": user["id"], "name": user["name"], "email": user["email"], "role": user["role"]},
        "company": company,
    }


@api.get("/auth/me")
async def me(u: dict = Depends(get_current_user)):
    user = await pgdb.find_one("users", {"id": u["user_id"]})
    company = await pgdb.find_one("companies", {"id": u["company_id"]})
    if not user:
        raise HTTPException(404, "User not found")
    user.pop("password_hash", None)
    return {"user": user, "company": company}


# ============================================================
# TEAM
# ============================================================
@api.get("/team")
async def team_list(u: dict = Depends(get_current_user)):
    items = await pgdb.find_all("users", {"company_id": u["company_id"]}, order_by="created_at ASC")
    for i in items:
        i.pop("password_hash", None)
    return items


@api.post("/team/invite")
async def team_invite(body: InviteIn, u: dict = Depends(get_current_user)):
    if u["role"] not in ("owner", "manager"):
        raise HTTPException(403, "Forbidden")
    if await pgdb.find_one("users", {"email": body.email.lower()}):
        raise HTTPException(400, "Email already exists")
    new_user = User(
        company_id=u["company_id"],
        name=body.name,
        email=body.email.lower(),
        password_hash=hash_password(body.password),
        role=body.role,
    )
    inserted = await pgdb.insert("users", new_user.model_dump())
    inserted.pop("password_hash", None)
    return inserted


# ============================================================
# GENERIC CRUD builder
# ============================================================
def make_crud(name: str, table: str, Model):
    r = APIRouter(prefix=f"/{name}", tags=[name])

    @r.get("")
    async def list_all(u: dict = Depends(get_current_user), q: Optional[str] = None, limit: int = 500):
        docs = await pgdb.find_all(table, {"company_id": u["company_id"]}, limit=limit)
        if q:
            ql = q.lower()
            docs = [d for d in docs if any(ql in str(v).lower() for v in d.values())]
        return docs

    @r.post("")
    async def create(payload: Dict[str, Any], u: dict = Depends(get_current_user)):
        payload["company_id"] = u["company_id"]
        obj = Model(**payload)
        return await pgdb.insert(table, obj.model_dump())

    @r.get("/{item_id}")
    async def get_one(item_id: str, u: dict = Depends(get_current_user)):
        doc = await pgdb.find_one(table, {"id": item_id, "company_id": u["company_id"]})
        if not doc:
            raise HTTPException(404, "Not found")
        return doc

    @r.put("/{item_id}")
    async def update(item_id: str, payload: Dict[str, Any], u: dict = Depends(get_current_user)):
        payload = pgdb.filter_model_fields(Model, payload)
        payload.pop("id", None)
        payload.pop("company_id", None)
        payload["updated_at"] = datetime.now(timezone.utc).isoformat()
        row = await pgdb.update(table, {"id": item_id, "company_id": u["company_id"]}, payload)
        if not row:
            raise HTTPException(404, "Not found")
        return row

    @r.delete("/{item_id}")
    async def delete(item_id: str, u: dict = Depends(get_current_user)):
        await pgdb.delete(table, {"id": item_id, "company_id": u["company_id"]})
        return {"ok": True}

    return r


api.include_router(make_crud("trucks", "trucks", Truck))
api.include_router(make_crud("drivers", "drivers", Driver))
api.include_router(make_crud("staff", "staff", Staff))
api.include_router(make_crud("maintenance", "maintenance", MaintenanceEntry))
api.include_router(make_crud("contracts", "contracts", Contract))
api.include_router(make_crud("contract_payments", "contract_payments", ContractPayment))
api.include_router(make_crud("fastag", "fastag", FastagEntry))
api.include_router(make_crud("compliance", "compliance", ComplianceDoc))


# ============================================================
# COMPLIANCE DOCUMENT FILE STORAGE
# ============================================================
@api.post("/compliance/{item_id}/upload")
async def compliance_upload(
    item_id: str,
    file: UploadFile = File(...),
    u: dict = Depends(get_current_user),
):
    """Upload the actual compliance PDF/image into the private Supabase bucket."""
    doc = await pgdb.find_one("compliance", {"id": item_id, "company_id": u["company_id"]})
    if not doc:
        raise HTTPException(404, "Compliance document not found")

    content_type = (file.content_type or "application/octet-stream").lower()
    if content_type not in storage.ALLOWED_CONTENT_TYPES:
        raise HTTPException(415, "Only PDF, JPEG, PNG, and WEBP files are allowed")

    content = await file.read()
    if not content:
        raise HTTPException(400, "The uploaded file is empty")
    if len(content) > storage.MAX_FILE_SIZE:
        raise HTTPException(413, "File is larger than the 50 MB storage limit")

    filename = file.filename or "document"
    path = storage.make_path(
        company_id=u["company_id"],
        doc_type=doc.get("doc_type") or "other",
        truck_id=doc.get("truck_id"),
        driver_id=doc.get("driver_id"),
        filename=filename,
    )

    try:
        file_ref = await storage.upload(path, content, content_type)
    except RuntimeError as exc:
        log.exception("Compliance upload failed")
        raise HTTPException(502, str(exc))

    old_ref = doc.get("file_url")
    updated = await pgdb.update(
        "compliance",
        {"id": item_id, "company_id": u["company_id"]},
        {"file_url": file_ref, "updated_at": datetime.now(timezone.utc).isoformat()},
    )

    # Remove the previous private object only after the DB points to the new one.
    if old_ref and old_ref != file_ref and old_ref.startswith("storage://"):
        try:
            await storage.delete(old_ref)
        except Exception:
            log.warning("Could not remove previous compliance file", exc_info=True)

    return {
        "ok": True,
        "file_url": updated.get("file_url") if updated else file_ref,
        "filename": filename,
        "content_type": content_type,
        "size": len(content),
    }


@api.get("/compliance/{item_id}/file")
async def compliance_file(item_id: str, u: dict = Depends(get_current_user)):
    """Return a private compliance file through the authenticated API."""
    doc = await pgdb.find_one("compliance", {"id": item_id, "company_id": u["company_id"]})
    if not doc:
        raise HTTPException(404, "Compliance document not found")
    ref = doc.get("file_url")
    if not ref or not ref.startswith("storage://"):
        raise HTTPException(404, "No uploaded file for this compliance document")

    try:
        content = await storage.download(ref)
    except (RuntimeError, ValueError) as exc:
        log.exception("Compliance download failed")
        raise HTTPException(502, str(exc))

    # The storage layer currently has no separate metadata table, so infer the
    # content type from the stored path. This is enough for browser preview and
    # will also be replaced by the original upload metadata in the next UI step.
    lower = ref.lower()
    if lower.endswith(".pdf"):
        media_type = "application/pdf"
    elif lower.endswith(".png"):
        media_type = "image/png"
    elif lower.endswith(".webp"):
        media_type = "image/webp"
    else:
        media_type = "image/jpeg"

    return Response(content=content, media_type=media_type, headers={
        "Content-Disposition": "inline",
        "Cache-Control": "private, no-store",
    })


@api.delete("/compliance/{item_id}/file")
async def compliance_file_delete(item_id: str, u: dict = Depends(get_current_user)):
    """Delete only the uploaded file, keeping the compliance metadata record."""
    doc = await pgdb.find_one("compliance", {"id": item_id, "company_id": u["company_id"]})
    if not doc:
        raise HTTPException(404, "Compliance document not found")
    ref = doc.get("file_url")
    if not ref or not ref.startswith("storage://"):
        return {"ok": True, "file_url": None}

    try:
        await storage.delete(ref)
    except (RuntimeError, ValueError) as exc:
        log.exception("Compliance file delete failed")
        raise HTTPException(502, str(exc))

    await pgdb.update(
        "compliance",
        {"id": item_id, "company_id": u["company_id"]},
        {"file_url": None, "updated_at": datetime.now(timezone.utc).isoformat()},
    )
    return {"ok": True, "file_url": None}

api.include_router(make_crud("customers", "customers", Customer))
api.include_router(make_crud("other_income", "other_income", OtherIncome))
api.include_router(make_crud("other_expense", "other_expense", OtherExpense))


# ============================================================
# TRIPS — lifecycle, payments and trip-linked expenses
# ============================================================
@api.get("/trips")
async def trips_list(u: dict = Depends(get_current_user)):
    return await pgdb.find_all("trips", {"company_id": u["company_id"]}, order_by="created_at DESC")


def _trip_received(trip: dict, payments: list) -> float:
    """Advance is the legacy/initial customer payment; later payments live in trip_payments."""
    advance = float(trip.get("advance") or 0)
    later = sum(float(p.get("amount") or 0) for p in payments)
    return advance + later


async def _trip_balance(trip: dict, company_id: str) -> float:
    payments = await pgdb.find_all("trip_payments", {"company_id": company_id, "trip_id": trip["id"]})
    return max(0.0, float(trip.get("freight_amount") or 0) - _trip_received(trip, payments))


@api.post("/trips")
async def trips_create(payload: Dict[str, Any], u: dict = Depends(get_current_user)):
    payload["company_id"] = u["company_id"]
    if not payload.get("lr_number"):
        c = await pgdb.count("trips", {"company_id": u["company_id"]})
        payload["lr_number"] = f"LR-{datetime.now().year}-{c + 1:05d}"
    # start_date is retained for compatibility with the existing schema/analytics.
    # Actual operational start is written only when Start Trip is pressed.
    payload.setdefault("start_date", "")
    payload["balance"] = max(0.0, float(payload.get("freight_amount", 0)) - float(payload.get("advance", 0)))
    obj = Trip(**payload)
    return await pgdb.insert("trips", obj.model_dump())


@api.put("/trips/{trip_id}")
async def trips_update(trip_id: str, payload: Dict[str, Any], u: dict = Depends(get_current_user)):
    payload = pgdb.filter_model_fields(Trip, payload)
    payload.pop("id", None); payload.pop("company_id", None)
    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    current = await pgdb.find_one("trips", {"id": trip_id, "company_id": u["company_id"]})
    if not current:
        raise HTTPException(404, "Not found")
    if "freight_amount" in payload or "advance" in payload:
        f = float(payload.get("freight_amount", current.get("freight_amount") or 0))
        a = float(payload.get("advance", current.get("advance") or 0))
        payments = await pgdb.find_all("trip_payments", {"company_id": u["company_id"], "trip_id": trip_id})
        payload["balance"] = max(0.0, f - _trip_received({**current, **payload}, payments))
    row = await pgdb.update("trips", {"id": trip_id, "company_id": u["company_id"]}, payload)
    return row


@api.post("/trips/{trip_id}/start")
async def trips_start(trip_id: str, u: dict = Depends(get_current_user)):
    trip = await pgdb.find_one("trips", {"id": trip_id, "company_id": u["company_id"]})
    if not trip:
        raise HTTPException(404, "Trip not found")
    if trip.get("status") == "delivered":
        raise HTTPException(400, "Completed trips cannot be started again")
    if trip.get("status") == "cancelled":
        raise HTTPException(400, "Cancelled trips cannot be started")
    if trip.get("actual_start_at"):
        return trip
    now = datetime.now(timezone.utc)
    local_date = now.astimezone(IST).date().isoformat()
    row = await pgdb.update(
        "trips",
        {"id": trip_id, "company_id": u["company_id"]},
        {
            "status": "in_transit",
            "start_date": local_date,
            "actual_start_at": now.isoformat(),
            "updated_at": now.isoformat(),
        },
    )
    return row


@api.post("/trips/{trip_id}/complete")
async def trips_complete(trip_id: str, u: dict = Depends(get_current_user)):
    trip = await pgdb.find_one("trips", {"id": trip_id, "company_id": u["company_id"]})
    if not trip:
        raise HTTPException(404, "Trip not found")
    if trip.get("status") == "cancelled":
        raise HTTPException(400, "Cancelled trips cannot be completed")
    if trip.get("status") == "delivered":
        return trip
    if not trip.get("actual_start_at"):
        raise HTTPException(400, "Start the trip before completing it")
    now = datetime.now(timezone.utc)
    local_date = now.astimezone(IST).date().isoformat()
    row = await pgdb.update(
        "trips",
        {"id": trip_id, "company_id": u["company_id"]},
        {
            "status": "delivered",
            "end_date": local_date,
            "actual_end_at": now.isoformat(),
            "updated_at": now.isoformat(),
        },
    )
    return row


@api.get("/trips/{trip_id}/summary")
async def trip_summary(trip_id: str, u: dict = Depends(get_current_user)):
    trip = await pgdb.find_one("trips", {"id": trip_id, "company_id": u["company_id"]})
    if not trip:
        raise HTTPException(404, "Trip not found")
    payments = await pgdb.find_all("trip_payments", {"company_id": u["company_id"], "trip_id": trip_id}, order_by="date DESC")
    expenses = await pgdb.find_all("trip_expenses", {"company_id": u["company_id"], "trip_id": trip_id}, order_by="date DESC")
    fuel = await pgdb.find_all("fuel", {"company_id": u["company_id"], "trip_id": trip_id}, order_by="date DESC")
    maintenance = await pgdb.find_all("maintenance", {"company_id": u["company_id"], "truck_id": trip["truck_id"]}, order_by="date DESC")
    # Only maintenance recorded during the trip dates is attributed to this trip.
    trip_start = trip.get("start_date") or ""
    trip_end = trip.get("end_date") or trip_start
    maintenance = [
        m for m in maintenance
        if (not trip_start or not m.get("date") or m.get("date") >= trip_start)
        and (not trip_end or not m.get("date") or m.get("date") <= trip_end)
    ]
    tolls = await pgdb.raw_fetch(
        """SELECT * FROM fastag WHERE company_id = $1 AND truck_id = $2
           AND type = 'toll' AND date >= $3 AND date <= $4 ORDER BY date DESC""",
        u["company_id"], trip["truck_id"], trip_start or "0000-01-01", trip_end or "9999-12-31"
    )
    received = _trip_received(trip, payments)
    freight = float(trip.get("freight_amount") or 0)
    trip_expenses = sum(float(x.get("amount") or 0) for x in expenses)
    fuel_cost = sum(float(x.get("total_cost") or 0) for x in fuel)
    maintenance_cost = sum(float(x.get("cost") or 0) for x in maintenance)
    toll_cost = sum(float(x.get("amount") or 0) for x in tolls)
    total_expenses = trip_expenses + fuel_cost + maintenance_cost + toll_cost
    return {
        "trip": trip,
        "payments": payments,
        "expenses": expenses,
        "fuel": fuel,
        "maintenance": maintenance,
        "tolls": tolls,
        "financial": {
            "freight": freight,
            "advance": float(trip.get("advance") or 0),
            "additional_payments": sum(float(p.get("amount") or 0) for p in payments),
            "total_received": received,
            "balance_due": max(0.0, freight - received),
            "trip_expenses": trip_expenses,
            "fuel_cost": fuel_cost,
            "maintenance_cost": maintenance_cost,
            "toll_cost": toll_cost,
            "total_expenses": total_expenses,
            "estimated_profit": freight - total_expenses,
        },
    }


@api.post("/trips/{trip_id}/payments")
async def trip_payment_create(trip_id: str, payload: Dict[str, Any], u: dict = Depends(get_current_user)):
    trip = await pgdb.find_one("trips", {"id": trip_id, "company_id": u["company_id"]})
    if not trip:
        raise HTTPException(404, "Trip not found")
    amount = float(payload.get("amount") or 0)
    if amount <= 0:
        raise HTTPException(400, "Payment amount must be greater than zero")
    current = await trip_summary(trip_id, u)
    if amount > float(current["financial"]["balance_due"]):
        raise HTTPException(400, "Payment exceeds the current balance due")
    obj = TripPayment(
        company_id=u["company_id"],
        trip_id=trip_id,
        date=payload.get("date") or datetime.now(timezone.utc).date().isoformat(),
        amount=amount,
        mode=payload.get("mode") or "bank",
        notes=payload.get("notes"),
    )
    saved = await pgdb.insert("trip_payments", obj.model_dump())
    new_balance = await _trip_balance(trip, u["company_id"])
    await pgdb.update("trips", {"id": trip_id, "company_id": u["company_id"]}, {"balance": new_balance, "updated_at": datetime.now(timezone.utc).isoformat()})
    return saved


@api.post("/trips/{trip_id}/expenses")
async def trip_expense_create(trip_id: str, payload: Dict[str, Any], u: dict = Depends(get_current_user)):
    trip = await pgdb.find_one("trips", {"id": trip_id, "company_id": u["company_id"]})
    if not trip:
        raise HTTPException(404, "Trip not found")

    category = payload.get("category") or "other"
    date = payload.get("date") or datetime.now(timezone.utc).date().isoformat()

    # Fuel entered here is stored in the real Fuel table, so Fuel, Accounting,
    # analytics and the trip summary all update from the same source record.
    if category == "fuel":
        try:
            liters = float(payload.get("liters") or 0)
            rate = float(payload.get("rate_per_liter") or 0)
        except (TypeError, ValueError):
            raise HTTPException(400, "Enter valid liters and fuel rate")
        if liters <= 0 or rate <= 0:
            raise HTTPException(400, "Liters and fuel rate must be greater than zero")

        odometer = payload.get("odometer")
        if odometer not in (None, ""):
            try:
                odometer = float(odometer)
            except (TypeError, ValueError):
                raise HTTPException(400, "Enter a valid odometer reading")
        else:
            odometer = None

        fuel_payload = {
            "company_id": u["company_id"],
            "truck_id": trip["truck_id"],
            "driver_id": payload.get("driver_id") or trip.get("driver_id"),
            "trip_id": trip_id,
            "date": date,
            "liters": liters,
            "rate_per_liter": rate,
            "total_cost": round(liters * rate, 2),
            "odometer": odometer,
            "location": payload.get("location"),
            "notes": payload.get("description") or payload.get("notes"),
        }

        # Same mileage/anomaly calculation used by the normal Fuel endpoint.
        prior_rows = await pgdb.raw_fetch(
            "SELECT * FROM fuel WHERE company_id = $1 AND truck_id = $2 ORDER BY date DESC LIMIT 1",
            u["company_id"], trip["truck_id"],
        )
        prior = prior_rows[0] if prior_rows else None
        if prior and odometer is not None and prior.get("odometer") is not None:
            dist = odometer - float(prior["odometer"])
            if dist > 0:
                fuel_payload["mileage"] = round(dist / liters, 2)
                if fuel_payload["mileage"] < 3 or fuel_payload["mileage"] > 12:
                    fuel_payload["anomaly"] = True

        row = await pgdb.insert("fuel", FuelEntry(**fuel_payload).model_dump())
        return {"type": "fuel", "record": row}

    amount = float(payload.get("amount") or 0)
    if amount <= 0:
        raise HTTPException(400, "Expense amount must be greater than zero")
    allowed = {"driver_allowance", "loading_unloading", "parking", "food", "other"}
    if category not in allowed:
        raise HTTPException(400, "Invalid trip expense category")
    obj = TripExpense(
        company_id=u["company_id"],
        trip_id=trip_id,
        date=date,
        category=category,
        amount=amount,
        description=payload.get("description"),
    )
    return {"type": "expense", "record": await pgdb.insert("trip_expenses", obj.model_dump())}


@api.delete("/trips/{trip_id}/expenses/{expense_id}")
async def trip_expense_delete(trip_id: str, expense_id: str, u: dict = Depends(get_current_user)):
    await pgdb.delete("trip_expenses", {"id": expense_id, "trip_id": trip_id, "company_id": u["company_id"]})
    return {"ok": True}


@api.delete("/trips/{trip_id}/fuel/{fuel_id}")
async def trip_fuel_delete(trip_id: str, fuel_id: str, u: dict = Depends(get_current_user)):
    await pgdb.delete("fuel", {"id": fuel_id, "trip_id": trip_id, "company_id": u["company_id"]})
    return {"ok": True}


@api.delete("/trips/{trip_id}/payments/{payment_id}")
async def trip_payment_delete(trip_id: str, payment_id: str, u: dict = Depends(get_current_user)):
    await pgdb.delete("trip_payments", {"id": payment_id, "trip_id": trip_id, "company_id": u["company_id"]})
    trip = await pgdb.find_one("trips", {"id": trip_id, "company_id": u["company_id"]})
    if trip:
        await pgdb.update("trips", {"id": trip_id, "company_id": u["company_id"]}, {"balance": await _trip_balance(trip, u["company_id"]), "updated_at": datetime.now(timezone.utc).isoformat()})
    return {"ok": True}


@api.delete("/trips/{trip_id}")
async def trips_delete(trip_id: str, u: dict = Depends(get_current_user)):
    # Remove every record created/linked specifically to this trip.
    await pgdb.delete("trip_expenses", {"trip_id": trip_id, "company_id": u["company_id"]})
    await pgdb.delete("trip_payments", {"trip_id": trip_id, "company_id": u["company_id"]})
    await pgdb.delete("fuel", {"trip_id": trip_id, "company_id": u["company_id"]})
    await pgdb.delete("trips", {"id": trip_id, "company_id": u["company_id"]})
    return {"ok": True}


@api.get("/trips/{trip_id}/lr")
async def trips_lr(trip_id: str, u: dict = Depends(get_current_user)):
    trip = await pgdb.find_one("trips", {"id": trip_id, "company_id": u["company_id"]})
    if not trip:
        raise HTTPException(404, "Trip not found")
    truck = await pgdb.find_one("trucks", {"id": trip["truck_id"], "company_id": u["company_id"]}) or {}
    driver = None
    if trip.get("driver_id"):
        driver = await pgdb.find_one("drivers", {"id": trip["driver_id"], "company_id": u["company_id"]})
    customer = None
    if trip.get("customer_id"):
        customer = await pgdb.find_one("customers", {"id": trip["customer_id"], "company_id": u["company_id"]})
    company = await pgdb.find_one("companies", {"id": u["company_id"]}) or {}
    return {"trip": trip, "truck": truck, "driver": driver, "customer": customer, "company": company}


# ============================================================
# FUEL (custom: mileage + anomaly)
# ============================================================
@api.get("/fuel")
async def fuel_list(u: dict = Depends(get_current_user)):
    return await pgdb.find_all("fuel", {"company_id": u["company_id"]}, order_by="date DESC")


@api.post("/fuel")
async def fuel_create(payload: Dict[str, Any], u: dict = Depends(get_current_user)):
    payload["company_id"] = u["company_id"]
    # Find prior fuel entry for this truck
    prior_rows = await pgdb.raw_fetch(
        "SELECT * FROM fuel WHERE company_id = $1 AND truck_id = $2 ORDER BY date DESC LIMIT 1",
        u["company_id"], payload["truck_id"],
    )
    prior = prior_rows[0] if prior_rows else None
    if prior and payload.get("odometer") and prior.get("odometer") and payload.get("liters"):
        dist = float(payload["odometer"]) - float(prior["odometer"])
        if dist > 0 and float(payload["liters"]) > 0:
            payload["mileage"] = round(dist / float(payload["liters"]), 2)
            if payload["mileage"] < 3 or payload["mileage"] > 12:
                payload["anomaly"] = True
    payload["total_cost"] = float(payload.get("liters", 0)) * float(payload.get("rate_per_liter", 0))
    obj = FuelEntry(**payload)
    return await pgdb.insert("fuel", obj.model_dump())


@api.put("/fuel/{fid}")
async def fuel_update(fid: str, payload: Dict[str, Any], u: dict = Depends(get_current_user)):
    payload = pgdb.filter_model_fields(FuelEntry, payload)
    payload.pop("id", None); payload.pop("company_id", None)
    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    if "liters" in payload and "rate_per_liter" in payload:
        payload["total_cost"] = float(payload["liters"]) * float(payload["rate_per_liter"])
    row = await pgdb.update("fuel", {"id": fid, "company_id": u["company_id"]}, payload)
    if not row:
        raise HTTPException(404, "Not found")
    return row


@api.delete("/fuel/{fid}")
async def fuel_delete(fid: str, u: dict = Depends(get_current_user)):
    await pgdb.delete("fuel", {"id": fid, "company_id": u["company_id"]})
    return {"ok": True}


# ============================================================
# INVOICES (custom: GST + numbering + aging)
# ============================================================
@api.get("/invoices")
async def inv_list(u: dict = Depends(get_current_user)):
    return await pgdb.find_all("invoices", {"company_id": u["company_id"]}, order_by="issue_date DESC")


@api.post("/invoices")
async def inv_create(payload: Dict[str, Any], u: dict = Depends(get_current_user)):
    payload["company_id"] = u["company_id"]
    if not payload.get("invoice_number"):
        c = await pgdb.count("invoices", {"company_id": u["company_id"]})
        payload["invoice_number"] = f"INV-{datetime.now().year}-{c + 1:05d}"
    items = payload.get("items", []) or []
    subtotal = sum(float(i.get("amount", 0)) for i in items)
    gst_rate = float(payload.get("gst_rate", 5))
    interstate = bool(payload.get("interstate", False))
    payload["subtotal"] = round(subtotal, 2)
    if interstate:
        payload["igst"] = round(subtotal * gst_rate / 100, 2)
        payload["cgst"] = 0
        payload["sgst"] = 0
    else:
        payload["cgst"] = round(subtotal * gst_rate / 200, 2)
        payload["sgst"] = round(subtotal * gst_rate / 200, 2)
        payload["igst"] = 0
    payload["total"] = round(payload["subtotal"] + payload["cgst"] + payload["sgst"] + payload["igst"], 2)
    filtered = pgdb.filter_model_fields(Invoice, payload)
    obj = Invoice(**filtered)
    return await pgdb.insert("invoices", obj.model_dump())


@api.put("/invoices/{iid}")
async def inv_update(iid: str, payload: Dict[str, Any], u: dict = Depends(get_current_user)):
    payload = pgdb.filter_model_fields(Invoice, payload)
    payload.pop("id", None); payload.pop("company_id", None)
    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    row = await pgdb.update("invoices", {"id": iid, "company_id": u["company_id"]}, payload)
    if not row:
        raise HTTPException(404, "Not found")
    return row


@api.delete("/invoices/{iid}")
async def inv_delete(iid: str, u: dict = Depends(get_current_user)):
    await pgdb.delete("invoices", {"id": iid, "company_id": u["company_id"]})
    return {"ok": True}


@api.get("/invoices/aging/report")
async def inv_aging(u: dict = Depends(get_current_user)):
    invs = await pgdb.find_all("invoices", {"company_id": u["company_id"]})
    today = datetime.now(timezone.utc).date()
    buckets = {"current": 0.0, "30": 0.0, "60": 0.0, "90": 0.0, "90+": 0.0}
    for i in invs:
        if i["status"] == "paid":
            continue
        outstanding = float(i["total"] or 0) - float(i.get("amount_paid") or 0)
        try:
            due = datetime.fromisoformat(i["due_date"]).date()
        except Exception:
            continue
        days = (today - due).days
        if days <= 0:
            buckets["current"] += outstanding
        elif days <= 30:
            buckets["30"] += outstanding
        elif days <= 60:
            buckets["60"] += outstanding
        elif days <= 90:
            buckets["90"] += outstanding
        else:
            buckets["90+"] += outstanding
    return buckets


# ============================================================
# DASHBOARD
# ============================================================
@api.get("/dashboard/summary")
async def dashboard(u: dict = Depends(get_current_user)):
    cid = u["company_id"]
    now = datetime.now(timezone.utc)
    month_key = f"{now.year:04d}-{now.month:02d}"
    month_start = now.replace(day=1).date().isoformat()
    soon = (now + timedelta(days=30)).date().isoformat()
    today = now.date().isoformat()

    trucks_total = await pgdb.count("trucks", {"company_id": cid})
    trucks_active = await pgdb.count("trucks", {"company_id": cid, "status": "active"})
    drivers_total = await pgdb.count("drivers", {"company_id": cid})
    trips_this_month = await pgdb.raw_fetchval(
        "SELECT COUNT(*) FROM trips WHERE company_id = $1 AND start_date >= $2",
        cid, month_start,
    )

    revenue_row = await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(freight_amount),0) FROM trips WHERE company_id = $1 AND start_date LIKE $2",
        cid, f"{month_key}%",
    )
    fuel_row = await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(total_cost),0) FROM fuel WHERE company_id = $1 AND date LIKE $2",
        cid, f"{month_key}%",
    )

    expiring = await pgdb.raw_fetch(
        "SELECT * FROM compliance WHERE company_id = $1 AND expiry_date BETWEEN $2 AND $3 ORDER BY expiry_date ASC LIMIT 10",
        cid, today, soon,
    )
    expired = await pgdb.raw_fetch(
        "SELECT * FROM compliance WHERE company_id = $1 AND expiry_date < $2 ORDER BY expiry_date DESC LIMIT 10",
        cid, today,
    )

    receivables = await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(total - COALESCE(amount_paid,0)),0) FROM invoices WHERE company_id = $1 AND status <> 'paid'",
        cid,
    )

    fastag_rows = await pgdb.raw_fetch(
        """
        SELECT truck_id,
               SUM(CASE WHEN type='recharge' THEN amount ELSE -amount END) AS balance
          FROM fastag WHERE company_id = $1 GROUP BY truck_id
        """,
        cid,
    )
    low_fastag = [{"truck_id": r["truck_id"], "balance": float(r["balance"] or 0)} for r in fastag_rows if float(r["balance"] or 0) < 1000][:10]

    return {
        "trucks_total": trucks_total,
        "trucks_active": trucks_active,
        "drivers_total": drivers_total,
        "trips_this_month": trips_this_month or 0,
        "revenue_this_month": float(revenue_row or 0),
        "fuel_this_month": float(fuel_row or 0),
        "expiring_docs": expiring,
        "expired_docs": expired,
        "receivables_outstanding": float(receivables or 0),
        "low_fastag_trucks": low_fastag,
    }


@api.get("/dashboard/monthly_pnl")
async def monthly_pnl(u: dict = Depends(get_current_user), months: int = 6):
    cid = u["company_id"]
    now = datetime.now(timezone.utc)
    keys = []
    for i in range(months - 1, -1, -1):
        m = now.month - i
        y = now.year
        while m <= 0:
            m += 12; y -= 1
        keys.append(f"{y:04d}-{m:02d}")
    result = []
    for k in keys:
        rev = await pgdb.raw_fetchval(
            "SELECT COALESCE(SUM(freight_amount),0) FROM trips WHERE company_id = $1 AND start_date LIKE $2",
            cid, f"{k}%",
        )
        fu = await pgdb.raw_fetchval(
            "SELECT COALESCE(SUM(total_cost),0) FROM fuel WHERE company_id = $1 AND date LIKE $2",
            cid, f"{k}%",
        )
        mn = await pgdb.raw_fetchval(
            "SELECT COALESCE(SUM(cost),0) FROM maintenance WHERE company_id = $1 AND date LIKE $2",
            cid, f"{k}%",
        )
        rev = float(rev or 0); fu = float(fu or 0); mn = float(mn or 0)
        result.append({"month": k, "revenue": rev, "fuel": fu, "maintenance": mn, "profit": rev - fu - mn})
    return result


# ============================================================
# ACCOUNTING
# ============================================================
@api.get("/accounting/{month}")
async def accounting_month(month: str, u: dict = Depends(get_current_user)):
    cid = u["company_id"]
    like = f"{month}%"

    trip_rev = float(await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(freight_amount),0) FROM trips WHERE company_id = $1 AND start_date LIKE $2", cid, like) or 0)
    contract_rev = float(await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(amount),0) FROM contract_payments WHERE company_id = $1 AND date LIKE $2", cid, like) or 0)
    other_income_total = float(await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(amount),0) FROM other_income WHERE company_id = $1 AND month = $2", cid, month) or 0)

    fuel_cost = float(await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(total_cost),0) FROM fuel WHERE company_id = $1 AND date LIKE $2", cid, like) or 0)
    maint_cost = float(await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(cost),0) FROM maintenance WHERE company_id = $1 AND date LIKE $2", cid, like) or 0)
    toll_cost = float(await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(amount),0) FROM fastag WHERE company_id = $1 AND date LIKE $2 AND type = 'toll'", cid, like) or 0)
    driver_sal = float(await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(salary),0) FROM drivers WHERE company_id = $1 AND status = 'active'", cid) or 0)
    staff_sal = float(await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(salary),0) FROM staff WHERE company_id = $1 AND status = 'active'", cid) or 0)
    contract_inv = float(await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(investment),0) FROM contracts WHERE company_id = $1", cid) or 0)
    other_exp_total = float(await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(amount),0) FROM other_expense WHERE company_id = $1 AND month = $2", cid, month) or 0)
    trip_expense_total = float(await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(amount),0) FROM trip_expenses WHERE company_id = $1 AND date LIKE $2", cid, like) or 0)

    other_inc_rows = await pgdb.find_all("other_income", {"company_id": cid, "month": month})
    other_exp_rows = await pgdb.find_all("other_expense", {"company_id": cid, "month": month})

    total_income = trip_rev + contract_rev + other_income_total
    total_expense = fuel_cost + maint_cost + toll_cost + driver_sal + staff_sal + contract_inv + other_exp_total + trip_expense_total
    return {
        "month": month,
        "income": {
            "trip_revenue": trip_rev,
            "contract_payments": contract_rev,
            "other_income": other_income_total,
            "total": total_income,
        },
        "expense": {
            "fuel": fuel_cost,
            "maintenance": maint_cost,
            "toll": toll_cost,
            "driver_salaries": driver_sal,
            "staff_salaries": staff_sal,
            "contract_investment": contract_inv,
            "other_expenses": other_exp_total,
            "trip_expenses": trip_expense_total,
            "total": total_expense,
        },
        "profit": total_income - total_expense,
        "other_income_entries": other_inc_rows,
        "other_expense_entries": other_exp_rows,
    }


# ============================================================
# AI INSIGHTS
# ============================================================
class AIRequest(BaseModel):
    prompt: Optional[str] = None


@api.post("/ai/monthly_summary")
async def ai_monthly_summary(u: dict = Depends(get_current_user)):
    cid = u["company_id"]
    now = datetime.now(timezone.utc)
    month = f"{now.year:04d}-{now.month:02d}"
    pnl = await accounting_month(month, u)
    company = await pgdb.find_one("companies", {"id": cid}) or {}
    system = (
        "You are the AI CFO for an Indian trucking business. Write a warm, "
        "insightful monthly business summary in plain English (~200 words). "
        "Highlight the top 2 wins, top 2 risks, and one specific action. "
        "Use INR ₹ format. No markdown headers, just crisp paragraphs."
    )
    prompt = (
        f"Company: {company.get('name', 'Fleet')}\n"
        f"Month: {month}\n"
        f"Income breakdown: {pnl['income']}\n"
        f"Expense breakdown: {pnl['expense']}\n"
        f"Net Profit: ₹{pnl['profit']:.0f}\n"
    )
    try:
        text = await claude_summary(system, prompt, f"ai-summary-{cid}-{month}")
    except Exception as e:
        log.exception("Claude failed")
        raise HTTPException(500, f"AI summary failed: {e}")
    return {"summary": text, "month": month, "pnl": pnl}


@api.get("/ai/truck_profitability")
async def truck_profitability(u: dict = Depends(get_current_user)):
    cid = u["company_id"]
    trucks = await pgdb.find_all("trucks", {"company_id": cid})
    result = []
    for t in trucks:
        rev = float(await pgdb.raw_fetchval(
            "SELECT COALESCE(SUM(freight_amount),0) FROM trips WHERE company_id = $1 AND truck_id = $2", cid, t["id"]) or 0)
        km = float(await pgdb.raw_fetchval(
            "SELECT COALESCE(SUM(distance_km),0) FROM trips WHERE company_id = $1 AND truck_id = $2", cid, t["id"]) or 0)
        fu = float(await pgdb.raw_fetchval(
            "SELECT COALESCE(SUM(total_cost),0) FROM fuel WHERE company_id = $1 AND truck_id = $2", cid, t["id"]) or 0)
        mn = float(await pgdb.raw_fetchval(
            "SELECT COALESCE(SUM(cost),0) FROM maintenance WHERE company_id = $1 AND truck_id = $2", cid, t["id"]) or 0)
        profit = rev - fu - mn
        result.append({
            "truck_id": t["id"],
            "reg_number": t.get("reg_number"),
            "revenue": rev, "fuel": fu, "maintenance": mn, "profit": profit,
            "km": km,
            "profit_per_km": (profit / km) if km else 0,
        })
    result.sort(key=lambda x: x["profit"], reverse=True)
    return result


@api.get("/ai/fuel_anomalies")
async def fuel_anomalies(u: dict = Depends(get_current_user)):
    return await pgdb.raw_fetch(
        "SELECT * FROM fuel WHERE company_id = $1 AND anomaly = TRUE ORDER BY date DESC LIMIT 200",
        u["company_id"],
    )


import re
import base64
import io
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from pypdf import PdfReader, PdfWriter
from PIL import Image


def _build_pack_cover(truck, included, missing):
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=18*mm, leftMargin=18*mm,
                            topMargin=18*mm, bottomMargin=18*mm)
    styles = getSampleStyleSheet()
    elements = [
        Paragraph("YOURFLEETO", styles["Title"]),
        Spacer(1, 8),
        Paragraph(f"Complete Truck Document Pack — {truck.get('reg_number', '-')}", styles["Heading2"]),
        Spacer(1, 12),
    ]
    details = [
        ["Truck Registration", truck.get("reg_number") or "-"],
        ["Generated", datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")],
        ["Documents Included", str(len(included))],
        ["Documents Missing", str(len(missing))],
    ]
    info = Table(details, colWidths=[130, 320])
    info.setStyle(TableStyle([
        ("GRID",(0,0),(-1,-1),0.5,colors.grey),
        ("FONTNAME",(0,0),(0,-1),"Helvetica-Bold"),
        ("FONTSIZE",(0,0),(-1,-1),9),
        ("BOTTOMPADDING",(0,0),(-1,-1),7),
        ("TOPPADDING",(0,0),(-1,-1),7),
    ]))
    elements += [info, Spacer(1, 16), Paragraph("Document Index", styles["Heading3"]), Spacer(1, 6)]
    rows = [["#", "Document", "Number", "Expiry", "Status"]]
    for i, item in enumerate(included, 1):
        d = item["doc"]
        rows.append([str(i), (d.get("doc_type") or "Other").upper(), d.get("number") or "-",
                     d.get("expiry_date") or "-", "Included"])
    for i, item in enumerate(missing, len(included)+1):
        d = item["doc"]
        rows.append([str(i), (d.get("doc_type") or "Other").upper(), d.get("number") or "-",
                     d.get("expiry_date") or "-", "File not uploaded"])
    table = Table(rows, colWidths=[28,100,125,100,117])
    table.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,0),colors.HexColor("#f97316")),
        ("TEXTCOLOR",(0,0),(-1,0),colors.white),
        ("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),
        ("GRID",(0,0),(-1,-1),0.5,colors.grey),
        ("FONTSIZE",(0,0),(-1,-1),8),
        ("VALIGN",(0,0),(-1,-1),"MIDDLE"),
        ("BOTTOMPADDING",(0,0),(-1,0),7),
        ("TOPPADDING",(0,0),(-1,0),7),
    ]))
    elements.append(table)
    if missing:
        elements += [Spacer(1, 14), Paragraph(
            "Some compliance records do not have an uploaded file. They are listed above but are not appended.",
            styles["BodyText"])]
    doc.build(elements)
    return buffer.getvalue()


def _image_to_pdf(image_bytes):
    image = Image.open(io.BytesIO(image_bytes))
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    out = io.BytesIO()
    image.save(out, format="PDF", resolution=150.0)
    return out.getvalue()


async def generate_compliance_document_pack(truck, docs):
    included, missing = [], []
    for d in docs:
        ref = d.get("file_url")
        if not ref or not ref.startswith("storage://"):
            missing.append({"doc": d, "reason": "File not uploaded"})
            continue
        try:
            content = await storage.download(ref)
            if not content:
                raise RuntimeError("Stored file is empty")
            lower = ref.lower()
            if lower.endswith(".pdf"):
                pdf_bytes = content
            elif lower.endswith((".jpg", ".jpeg", ".png", ".webp")):
                pdf_bytes = _image_to_pdf(content)
            else:
                raise RuntimeError("Unsupported stored file format")
            included.append({"doc": d, "pdf_bytes": pdf_bytes})
        except Exception as exc:
            log.warning("Could not include compliance file %s: %s", d.get("id"), exc, exc_info=True)
            missing.append({"doc": d, "reason": "File could not be retrieved"})

    writer = PdfWriter()
    for page in PdfReader(io.BytesIO(_build_pack_cover(truck, included, missing))).pages:
        writer.add_page(page)
    for item in included:
        for page in PdfReader(io.BytesIO(item["pdf_bytes"])).pages:
            writer.add_page(page)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue(), included, missing


def generate_compliance_pdf(truck, docs):
    """Backward-compatible metadata-only compliance report."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4)
    styles = getSampleStyleSheet()
    elements = [Paragraph(f"Compliance Report — {truck['reg_number']}", styles["Title"]),
                Spacer(1, 12)]
    table_data = [["Doc Type", "Number", "Issue Date", "Expiry Date"]]
    for d in docs:
        table_data.append([(d.get("doc_type") or "-").upper(), d.get("number") or "-",
                           d.get("issue_date") or "-", d.get("expiry_date") or "-"])
    table = Table(table_data, colWidths=[100,140,100,100])
    table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#f97316")),
                               ("TEXTCOLOR",(0,0),(-1,0),colors.white),
                               ("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),
                               ("GRID",(0,0),(-1,-1),0.5,colors.grey),
                               ("FONTSIZE",(0,0),(-1,-1),9)]))
    elements.append(table)
    doc.build(elements)
    buffer.seek(0)
    return buffer.read()


@api.get("/ai/fleet-health")
async def fleet_health(u: dict = Depends(get_current_user)):
    """Deterministic, proactive fleet health and risk analysis."""
    try:
        return await build_fleet_intelligence(u["company_id"])
    except Exception as exc:
        log.exception("Fleet intelligence failed")
        raise HTTPException(500, f"Fleet intelligence failed: {exc}")


@api.get("/notifications")
async def notifications(u: dict = Depends(get_current_user)):
    """Derived, company-scoped operational notifications from fleet intelligence."""
    try:
        return await build_notifications(u["company_id"], build_fleet_intelligence)
    except Exception as exc:
        log.exception("Notification build failed")
        raise HTTPException(500, f"Notification build failed: {exc}")


@api.get("/ai/fleet-analytics")
async def fleet_analytics(u: dict = Depends(get_current_user)):
    """Deterministic cross-module fleet performance analytics."""
    try:
        return await build_fleet_analytics(u["company_id"])
    except Exception as exc:
        log.exception("Fleet analytics failed")
        raise HTTPException(500, f"Fleet analytics failed: {exc}")


@api.get("/ai/comparative-analytics")
async def comparative_analytics(start_date: Optional[str] = None, end_date: Optional[str] = None, u: dict = Depends(get_current_user)):
    try:
        return await build_comparative_analytics(u["company_id"], start_date, end_date)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@api.get("/ai/trip-profitability")
async def trip_profitability(start_date: Optional[str] = None, end_date: Optional[str] = None, u: dict = Depends(get_current_user)):
    return await build_trip_profitability(u["company_id"], start_date, end_date)


@api.post("/ai/account-report")
async def account_report(body: ReportRangeRequest, u: dict = Depends(get_current_user)):
    report = await build_account_report(u["company_id"], body.start_date, body.end_date)
    return {
        "answer": report["answer"],
        "report_type": body.report_type or "account",
        "pdf_base64": base64.b64encode(report["pdf_bytes"]).decode("utf-8"),
        "pdf_filename": "yourfleeto_account_report.pdf",
    }


@api.post("/ai/monthly-account-report")
async def monthly_account_report(u: dict = Depends(get_current_user)):
    today = datetime.now(timezone.utc).date(); first = today.replace(day=1); last = first - timedelta(days=1)
    report = await build_account_report(u["company_id"], last.replace(day=1).isoformat(), last.isoformat())
    return {"answer": report["answer"], "report_type": "monthly_account", "pdf_base64": base64.b64encode(report["pdf_bytes"]).decode("utf-8"), "pdf_filename": f"yourfleeto_account_report_{last.strftime('%Y_%m')}.pdf"}


@api.post("/ai/quick_alert")
async def ai_quick_alert(body: AIRequest, u: dict = Depends(get_current_user)):
    """Fleet-aware natural-language assistant.

    Every answer is grounded in company-scoped Postgres data. PDF requests are
    handled server-side: document-pack requests merge the real private files,
    while other requests generate a verified fleet report from the same facts.
    """
    prompt_text = (body.prompt or "Give me a quick fleet ops tip").strip()
    if not prompt_text:
        prompt_text = "Give me a quick fleet ops tip"

    # Answer exact database questions BEFORE building the broad AI context.
    # This is important: a simple question such as "How many trucks do I have?"
    # must not depend on unrelated tables, context limits, or Gemini.
    try:
        deterministic = await deterministic_fleet_answer(prompt_text, u["company_id"])
    except Exception as exc:
        log.exception("Deterministic fleet lookup failed")
        raise HTTPException(500, f"Fleet data lookup failed: {exc}")
    if deterministic is not None:
        return deterministic

    lower_prompt = prompt_text.lower()
    range_start, range_end = _date_range_from_prompt(prompt_text)
    period_snapshot = None
    if range_start and range_end:
        try:
            period_snapshot = await build_period_snapshot(u["company_id"], range_start, range_end)
        except Exception:
            log.exception("Could not build date-range snapshot")
    comparative = None
    trip_profit = None
    comparative_keywords = ("compare", "vs ", "versus", "month over month", "performance trend", "trend")
    trip_profit_keywords = ("trip profitability", "trip profit", "profit per trip", "route profitability", "most profitable route")
    if any(k in lower_prompt for k in comparative_keywords) or (range_start and range_end and any(k in lower_prompt for k in ("revenue", "profit", "expense", "fuel", "report", "account"))):
        try:
            comparative = await build_comparative_analytics(u["company_id"], range_start, range_end)
        except Exception:
            log.exception("Comparative analytics failed")
    if any(k in lower_prompt for k in trip_profit_keywords):
        try:
            trip_profit = await build_trip_profitability(u["company_id"], range_start, range_end)
        except Exception:
            log.exception("Trip profitability analytics failed")
    intelligence_keywords = (
        "biggest problem", "biggest problems", "what needs my attention",
        "fleet health", "fleet risk", "fleet risks", "attention today",
        "priorities today", "priority today", "operational risk", "operational risks"
    )
    intelligence = None
    if any(key in lower_prompt for key in intelligence_keywords):
        try:
            intelligence = await build_fleet_intelligence(u["company_id"])
        except Exception:
            log.exception("Could not build proactive fleet intelligence")

    analytics_keywords = (
        "performance", "performing", "profitable", "profitability", "highest revenue",
        "highest cost", "most profitable", "least profitable", "customer revenue",
        "best customer", "top customer", "driver performance", "fleet analysis",
        "fleet analytics", "cost per km", "revenue per km", "why is", "why did",
        "financial performance", "receivables", "outstanding"
    )
    analytics = None
    if any(key in lower_prompt for key in analytics_keywords):
        try:
            analytics = await build_fleet_analytics(u["company_id"])
        except Exception:
            log.exception("Could not build fleet analytics")

    try:
        context = await build_fleet_context(prompt_text, u["company_id"])
    except Exception as exc:
        log.exception("Could not build fleet AI context")
        raise HTTPException(500, f"Fleet data lookup failed: {exc}")

    reg_query = extract_registration(prompt_text)
    target = context.get("target", {}).get("truck") if context.get("target") else None
    pdf_requested = wants_pdf(prompt_text)
    kind = report_kind(prompt_text)

    # Existing, working feature: merge the real private compliance files for a
    # specific truck. This is intentionally separate from the generic report
    # path so the AI never fabricates or reproduces document contents.
    if pdf_requested and reg_query and looks_like_document_pack(prompt_text):
        trucks = await pgdb.find_all("trucks", {"company_id": u["company_id"]}, limit=500)
        truck = next((t for t in trucks if t.get("reg_number", "").replace(" ", "").upper() == reg_query), None)
        if not truck:
            return {"answer": f"I couldn't find a truck matching '{reg_query}'. Please check the registration number."}

        docs = await pgdb.find_all("compliance", {"company_id": u["company_id"], "truck_id": truck["id"]}, order_by="expiry_date ASC", limit=200)
        if not docs:
            return {"answer": f"No compliance records exist for {truck['reg_number']} yet."}

        pdf_bytes, included, missing = await generate_compliance_document_pack(truck, docs)
        answer = (
            f"Here's the complete document pack for {truck['reg_number']} — "
            f"{len(included)} actual document(s) included."
        )
        if not included:
            answer = f"I found {len(docs)} compliance record(s) for {truck['reg_number']}, but no uploaded document files are available yet."
        if missing:
            answer += f" {len(missing)} document record(s) are missing an uploaded file or could not be retrieved."

        return {
            "answer": answer,
            "pdf_base64": base64.b64encode(pdf_bytes).decode("utf-8"),
            "pdf_filename": f"document_pack_{truck['reg_number']}.pdf",
            "report_type": "document_pack",
        }

    # For every other question, let Gemini understand the user's language but
    # force it to answer from verified company-scoped facts supplied below.
    if intelligence is not None:
        context["fleet_intelligence"] = intelligence
    if period_snapshot is not None:
        context["requested_date_range"] = period_snapshot
    if comparative is not None:
        context["comparative_analytics"] = comparative
    if trip_profit is not None:
        context["trip_profitability"] = trip_profit
    if analytics is not None:
        # Pass a bounded, deterministic performance view to the LLM instead of
        # asking it to reconstruct cross-module metrics from raw rows.
        context["fleet_analytics"] = analytics_for_prompt(analytics, prompt_text)
    context_json = json.dumps(context, ensure_ascii=False, default=str)
    # Avoid pathological prompts on very large fleets while retaining the most
    # useful server-side summaries and recent/targeted records.
    if len(context_json) > 90000:
        context_json = context_json[:90000] + "\n[Context truncated by server]"

    system = (
        "You are YourFleetO Fleet AI, the internal operations assistant for an Indian trucking company. "
        "Answer questions about trucks, drivers, trips, fuel, mileage, maintenance, compliance, permits, "
        "insurance, PUC, fitness, Fastag, contracts, customers, invoices, income, expenses, profitability, "
        "and fleet operations. Use ONLY the verified fleet data in the context. Never invent a number, date, "
        "document, truck, driver, or financial figure. If the requested fact is not present, say so clearly. "
        "When the user asks for analysis, calculate from the supplied data when possible and explain the basis. "
        "When the user asks for a list, give a concise useful list. Use Indian English and INR ₹ formatting. "
        "When a requested date range is supplied, use the requested_date_range facts as the authoritative scope and do not mix figures from outside that range. Do not claim to send WhatsApp/email or perform actions that the API has not performed."
    )
    prompt = (
        f"User request:\n{prompt_text}\n\n"
        f"Detected report category: {kind}\n"
        f"Fleet data (already company-scoped by the server):\n{context_json}"
    )
    try:
        text = await gemini_flash(system, prompt, f"gemini-fleet-{u['company_id']}")
    except Exception as e:
        log.exception("Gemini fleet AI failed")
        raise HTTPException(500, f"Gemini failed: {e}")

    result = {"answer": text, "report_type": kind}

    if pdf_requested:
        title = _title(prompt_text, kind, target)
        try:
            pdf_bytes = build_fleet_report_pdf(title, text, context, kind)
            result.update({
                "pdf_base64": base64.b64encode(pdf_bytes).decode("utf-8"),
                "pdf_filename": f"yourfleeto_{kind}_report.pdf",
            })
        except Exception as exc:
            log.exception("Fleet report PDF generation failed")
            # The answer is still useful even if PDF rendering fails.
            result["pdf_error"] = str(exc)

    return result

# ============================================================
# PUBLIC TRACKING
# ============================================================
@api.get("/public/track/{lr_number}")
async def public_track(lr_number: str):
    trip = await pgdb.find_one("trips", {"lr_number": lr_number})
    if not trip:
        raise HTTPException(404, "LR not found")
    truck = await pgdb.find_one("trucks", {"id": trip["truck_id"]}) if trip.get("truck_id") else None
    driver = None
    if trip.get("driver_id"):
        d = await pgdb.find_one("drivers", {"id": trip["driver_id"]})
        if d:
            driver = {"name": d.get("name"), "phone": d.get("phone")}
    company = await pgdb.find_one("companies", {"id": trip["company_id"]})
    return {
        "lr_number": trip["lr_number"],
        "from": trip["from_location"],
        "to": trip["to_location"],
        "status": trip["status"],
        "start_date": trip["start_date"],
        "end_date": trip.get("end_date"),
        "goods": trip.get("goods"),
        "weight_tons": trip.get("weight_tons"),
        "truck_reg": truck.get("reg_number") if truck else None,
        "driver": driver,
        "carrier": company.get("name") if company else None,
    }


# ============================================================
# HEALTH
# ============================================================
@api.get("/")
async def root():
    return {"message": "Hello World"}


# ============================================================
# STARTUP: init DB + seed demo data
# ============================================================
@app.on_event("startup")
async def startup():
    await pgdb.init_db()
    start_scheduler()
    if await pgdb.find_one("users", {"email": "demo@yourfleetai.com"}):
        return
    now = datetime.now(timezone.utc)
    company = Company(
        name="Demo Transport Co.", gstin="27ABCDE1234F1Z5",
        address="Mumbai, Maharashtra", phone="+91-9876543210",
        trial_ends_at=(now + timedelta(days=14)).isoformat(),
    )
    await pgdb.insert("companies", company.model_dump())
    owner = User(company_id=company.id, name="Demo Owner", email="demo@yourfleetai.com",
                 password_hash=hash_password("Demo@123"), role="owner")
    await pgdb.insert("users", owner.model_dump())
    trucks = [
        Truck(company_id=company.id, reg_number="MH12AB1234", make="Tata", model="Signa 4025", year=2022, truck_type="10-wheeler", capacity_tons=25, current_odometer=145000),
        Truck(company_id=company.id, reg_number="MH14CD5678", make="Ashok Leyland", model="U-3718", year=2021, truck_type="12-wheeler", capacity_tons=28, current_odometer=210000),
        Truck(company_id=company.id, reg_number="GJ01EF9012", make="BharatBenz", model="3123R", year=2023, truck_type="14-wheeler", capacity_tons=30, current_odometer=68000, status="idle"),
    ]
    for t in trucks:
        await pgdb.insert("trucks", t.model_dump())
    drivers = [
        Driver(company_id=company.id, name="Ramesh Kumar", phone="+91-9111111111", license_number="MH1420190001234", license_expiry="2027-05-15", salary=25000, assigned_truck_id=trucks[0].id),
        Driver(company_id=company.id, name="Sunil Yadav", phone="+91-9222222222", license_number="MH1420180002345", license_expiry="2026-08-20", salary=27000, assigned_truck_id=trucks[1].id),
    ]
    for d in drivers:
        await pgdb.insert("drivers", d.model_dump())
    cust = Customer(company_id=company.id, name="Reliance Retail Ltd.", contact_person="Amit Shah",
                    phone="+91-9333333333", email="amit@reliance.com", gstin="27AABCR1234R1ZS", type="customer")
    await pgdb.insert("customers", cust.model_dump())
    trips = [
        Trip(company_id=company.id, truck_id=trucks[0].id, driver_id=drivers[0].id, customer_id=cust.id,
             from_location="Mumbai", to_location="Delhi", start_date=(now - timedelta(days=5)).date().isoformat(),
             end_date=(now - timedelta(days=3)).date().isoformat(), distance_km=1400, freight_amount=85000,
             advance=25000, balance=60000, status="delivered", goods="Electronics", weight_tons=22, lr_number="LR-2026-00001"),
        Trip(company_id=company.id, truck_id=trucks[1].id, driver_id=drivers[1].id, customer_id=cust.id,
             from_location="Ahmedabad", to_location="Bangalore", start_date=now.date().isoformat(),
             distance_km=1500, freight_amount=95000, advance=30000, balance=65000, status="in_transit",
             goods="FMCG", weight_tons=25, lr_number="LR-2026-00002"),
        Trip(company_id=company.id, truck_id=trucks[0].id, driver_id=drivers[0].id, customer_id=cust.id,
             from_location="Pune", to_location="Chennai", start_date=(now - timedelta(days=20)).date().isoformat(),
             end_date=(now - timedelta(days=18)).date().isoformat(), distance_km=1200, freight_amount=72000,
             advance=20000, balance=52000, status="delivered", goods="Textiles", weight_tons=20, lr_number="LR-2026-00003"),
    ]
    for tr in trips:
        await pgdb.insert("trips", tr.model_dump())
    fuel_entries = [
        FuelEntry(company_id=company.id, truck_id=trucks[0].id, driver_id=drivers[0].id,
                  date=(now - timedelta(days=5)).date().isoformat(), liters=200, rate_per_liter=95,
                  total_cost=19000, odometer=144000, location="Mumbai", mileage=5.5),
        FuelEntry(company_id=company.id, truck_id=trucks[0].id, driver_id=drivers[0].id,
                  date=(now - timedelta(days=3)).date().isoformat(), liters=180, rate_per_liter=96,
                  total_cost=17280, odometer=145000, location="Delhi", mileage=5.5),
        FuelEntry(company_id=company.id, truck_id=trucks[1].id, driver_id=drivers[1].id,
                  date=now.date().isoformat(), liters=220, rate_per_liter=95.5,
                  total_cost=21010, odometer=210000, location="Ahmedabad", mileage=5.2),
    ]
    for f in fuel_entries:
        await pgdb.insert("fuel", f.model_dump())
    m = MaintenanceEntry(company_id=company.id, truck_id=trucks[0].id,
                         date=(now - timedelta(days=10)).date().isoformat(), type="service",
                         description="Full service + oil change", cost=8500, odometer=143500)
    await pgdb.insert("maintenance", m.model_dump())
    ft = [
        FastagEntry(company_id=company.id, truck_id=trucks[0].id,
                    date=(now - timedelta(days=15)).date().isoformat(), type="recharge", amount=5000),
        FastagEntry(company_id=company.id, truck_id=trucks[0].id,
                    date=(now - timedelta(days=5)).date().isoformat(), type="toll", amount=1200, location="Mumbai-Delhi Expy"),
        FastagEntry(company_id=company.id, truck_id=trucks[1].id,
                    date=now.date().isoformat(), type="recharge", amount=3000),
    ]
    for f in ft:
        await pgdb.insert("fastag", f.model_dump())
    comps = [
        ComplianceDoc(company_id=company.id, truck_id=trucks[0].id, doc_type="rc", number="MH12AB1234-RC",
                      expiry_date=(now + timedelta(days=200)).date().isoformat()),
        ComplianceDoc(company_id=company.id, truck_id=trucks[0].id, doc_type="insurance", number="INS-2024-001",
                      expiry_date=(now + timedelta(days=25)).date().isoformat()),
        ComplianceDoc(company_id=company.id, truck_id=trucks[1].id, doc_type="puc", number="PUC-1234",
                      expiry_date=(now + timedelta(days=10)).date().isoformat()),
        ComplianceDoc(company_id=company.id, truck_id=trucks[2].id, doc_type="permit", number="PRM-99",
                      expiry_date=(now - timedelta(days=5)).date().isoformat()),
    ]
    for c in comps:
        await pgdb.insert("compliance", c.model_dump())
    inv = Invoice(company_id=company.id, invoice_number="INV-2026-00001", customer_id=cust.id,
                  trip_id=trips[0].id, issue_date=now.date().isoformat(),
                  due_date=(now + timedelta(days=30)).date().isoformat(),
                  items=[InvoiceItem(description="Freight Mumbai to Delhi (LR-2026-00001)", quantity=1, rate=85000, amount=85000)],
                  subtotal=85000, cgst=2125, sgst=2125, igst=0, total=89250, status="sent")
    await pgdb.insert("invoices", inv.model_dump())
    log.info("Seeded demo company + user demo@yourfleetai.com / Demo@123 (Postgres)")


@app.on_event("shutdown")
async def shutdown():
    stop_scheduler()
    await pgdb.close_db()


# --- Router + CORS ---
app.include_router(api)
app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)
