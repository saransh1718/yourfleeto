"""YourFleetAI v2 backend — Postgres/Supabase edition.
Multi-tenant via company_id scoping. JWT auth via bearer token.
"""
import os
import logging
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, Optional
import re
from calendar import monthrange
import json

from contextlib import asynccontextmanager
from fastapi import FastAPI, APIRouter, Depends, HTTPException, File, UploadFile, Response, Request
from starlette.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from pydantic import BaseModel
from fastapi.responses import RedirectResponse
from google_auth_oauthlib.flow import Flow
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests
import secrets
import jwt

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")

from models import (
    Company, User, RegisterIn, LoginIn, InviteIn,
    Truck, Driver, Staff, Trip, TripPayment, TripExpense,
    DriverSettlement, DriverSettlementPayment,
    FuelEntry, MaintenanceEntry,
    Contract, ContractPayment, FastagEntry, ComplianceDoc,
    Customer, Invoice, InvoiceItem, OtherIncome, OtherExpense,
)
from auth import hash_password, verify_password, create_token, get_current_user, require_roles
from ai_service import claude_summary, gemini_flash
from fleet_ai import (
    build_fleet_context, extract_registration, wants_pdf, looks_like_document_pack,
    report_kind, build_fleet_report_pdf, _title, deterministic_fleet_answer,
)
import db as pgdb
import storage
from fleet_intelligence import build_fleet_intelligence
from fuel_intelligence import build_fuel_intelligence
from fleet_analytics import build_fleet_analytics, analytics_for_prompt
from fleet_comparative import build_comparative_analytics
from trip_profitability import build_trip_profitability
from report_automation import build_account_report, start_scheduler, stop_scheduler
from period_report import build_period_snapshot
from notification_service import build_notifications
from truck_pnl import build_truck_pnl
from phase2_remaining import router as phase2_router
from phase3_platform import router as phase3_router, driver_router as phase3_driver_router, public_router as phase3_public_router, write_audit

@asynccontextmanager
async def lifespan(app: FastAPI):
    await pgdb.init_db()
    start_scheduler()
    await _seed_demo_if_missing()
    try:
        yield
    finally:
        stop_scheduler()
        await pgdb.close_db()


app = FastAPI(title="YourFleetAI v2 API", lifespan=lifespan)
api = APIRouter(prefix="/api")

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("yourfleetai")

GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET")

FRONTEND_URL = os.environ.get(
    "FRONTEND_URL",
    "https://yourfleeto-one.vercel.app"
)

GOOGLE_REDIRECT_URI = os.environ.get(
    "GOOGLE_REDIRECT_URI",
    "https://yourfleeto-backend.onrender.com/api/auth/google/callback"
)


def google_client_config():
    if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET:
        raise HTTPException(
            status_code=500,
            detail="Google authentication is not configured"
        )

    return {
        "web": {
            "client_id": GOOGLE_CLIENT_ID,
            "client_secret": GOOGLE_CLIENT_SECRET,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "auth_provider_x509_cert_url":
                "https://www.googleapis.com/oauth2/v1/certs",
            "redirect_uris": [GOOGLE_REDIRECT_URI],
        }
    }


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


def _clean_empty_strings(payload: Dict[str, Any], keep_empty: set[str] | None = None) -> Dict[str, Any]:
    """Convert empty string values from form inputs into None so optional numeric/FK fields validate cleanly."""
    keep = keep_empty or set()
    return {
        k: (None if (v == "" and k not in keep) else v)
        for k, v in payload.items()
    }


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


@api.get("/auth/google")
async def google_login():
    state = jwt.encode(
        {
            "state": secrets.token_urlsafe(24),
            "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
        },
        os.environ["JWT_SECRET"],
        algorithm="HS256",
    )

    flow = Flow.from_client_config(
        google_client_config(),
        scopes=[
            "openid",
            "https://www.googleapis.com/auth/userinfo.email",
            "https://www.googleapis.com/auth/userinfo.profile",
        ],
        state=state,
        autogenerate_code_verifier=False,
    )
    flow.redirect_uri = GOOGLE_REDIRECT_URI

    authorization_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="select_account",
    )
    return RedirectResponse(authorization_url)


@api.get("/auth/google/callback")
async def google_callback(request: Request):
    try:
        state = request.query_params.get("state")
        if not state:
            raise HTTPException(400, "Missing OAuth state")

        try:
            jwt.decode(
                state,
                os.environ["JWT_SECRET"],
                algorithms=["HS256"],
            )
        except jwt.PyJWTError:
            raise HTTPException(400, "Invalid or expired OAuth state")

        flow = Flow.from_client_config(
            google_client_config(),
            scopes=[
                "openid",
                "https://www.googleapis.com/auth/userinfo.email",
                "https://www.googleapis.com/auth/userinfo.profile",
            ],
            state=state,
            autogenerate_code_verifier=False,
        )
        flow.redirect_uri = GOOGLE_REDIRECT_URI
        flow.fetch_token(authorization_response=str(request.url))

        google_user = id_token.verify_oauth2_token(
            flow.credentials.id_token,
            google_requests.Request(),
            GOOGLE_CLIENT_ID,
        )

        email = google_user.get("email")
        email_verified = google_user.get("email_verified", False)
        name = google_user.get("name") or (email.split("@")[0] if email else "Google User")

        if not email or not email_verified:
            raise HTTPException(400, "Google account email could not be verified")

        email = email.lower()
        user = await pgdb.find_one("users", {"email": email})

        if user:
            company = await pgdb.find_one("companies", {"id": user["company_id"]})
            if not company:
                raise HTTPException(404, "Company not found")
            token = create_token(user["id"], user["company_id"], user["role"])
        else:
            company = Company(
                name=f"{name}'s Fleet",
                trial_ends_at=(
                    datetime.now(timezone.utc) + timedelta(days=14)
                ).isoformat(),
            )
            await pgdb.insert("companies", company.model_dump())

            user = User(
                company_id=company.id,
                name=name,
                email=email,
                password_hash=hash_password(secrets.token_urlsafe(32)),
                role="owner",
            )
            await pgdb.insert("users", user.model_dump())
            token = create_token(user.id, company.id, user.role)

        return RedirectResponse(
            f"{FRONTEND_URL}/login#google_token={token}"
        )

    except HTTPException:
        raise
    except Exception as exc:
        log.exception("Google OAuth failed: %s", exc)
        return RedirectResponse(
            f"{FRONTEND_URL}/login?google_error=authentication_failed"
        )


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
    if u.get("is_demo"):
        raise HTTPException(403, "Demo workspace cannot invite new users")
    if body.role == "owner" and u["role"] != "owner":
        raise HTTPException(403, "Only owners can invite another owner")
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
    await write_audit(u, "team.invite", "user", inserted.get("id"), {"role": body.role})
    inserted.pop("password_hash", None)
    return inserted


# ============================================================
# GENERIC CRUD builder
# ============================================================
BRANCH_SCOPED_TABLES = {"trucks", "drivers", "trips", "customers", "invoices"}
READ_ROLES_STANDARD = ("manager", "accountant", "dispatcher", "viewer")
WRITE_ROLES_BY_TABLE = {
    "trucks": ("manager", "accountant", "dispatcher"),
    "drivers": ("manager", "accountant", "dispatcher"),
    "customers": ("manager", "accountant", "dispatcher"),
    "fastag": ("manager", "accountant", "dispatcher"),
    "maintenance": ("manager", "accountant", "dispatcher"),
    "compliance": ("manager", "accountant", "dispatcher"),
    "staff": ("manager", "accountant"),
    "contracts": ("manager", "accountant"),
    "contract_payments": ("manager", "accountant"),
    "other_income": ("manager", "accountant"),
    "other_expense": ("manager", "accountant"),
}
FK_TABLE_MAP = {
    "truck_id": "trucks",
    "assigned_truck_id": "trucks",
    "driver_id": "drivers",
    "customer_id": "customers",
    "contract_id": "contracts",
    "trip_id": "trips",
    "branch_id": "branches",
}

async def _verify_fks(payload: Dict[str, Any], company_id: str):
    for fk_key, target_table in FK_TABLE_MAP.items():
        fk_val = payload.get(fk_key)
        if fk_val:
            exists = await pgdb.find_one(target_table, {"id": fk_val, "company_id": company_id})
            if not exists:
                raise HTTPException(400, f"Invalid reference for {fk_key}")

async def _next_seq_number(table: str, col: str, prefix: str, company_id: str, check_global: bool = False) -> str:
    year = datetime.now(timezone.utc).year
    pattern = f"{prefix}-{year}-"
    rows = await pgdb.raw_fetch(
        f"SELECT {col} FROM {table} WHERE company_id = $1 AND {col} LIKE $2",
        company_id, f"{pattern}%",
    )
    max_num = 0
    for r in rows:
        val = str(r.get(col) or "")
        tail = val[len(pattern):].split("-")[0]
        if tail.isdigit():
            max_num = max(max_num, int(tail))
    candidate = f"{pattern}{max_num + 1:05d}"
    if check_global:
        while await pgdb.find_one(table, {col: candidate}):
            candidate = f"{pattern}{max_num + 1:05d}-{secrets.token_hex(2).upper()}"
    return candidate

def _branch_where(table: str, u: dict) -> dict:
    where = {"company_id": u["company_id"]}
    branch_id = u.get("branch_id")
    if table in BRANCH_SCOPED_TABLES and branch_id and u.get("role") not in ("owner", "manager"):
        where["branch_id"] = branch_id
    return where

def make_crud(name: str, table: str, Model):
    r = APIRouter(prefix=f"/{name}", tags=[name])
    write_roles = WRITE_ROLES_BY_TABLE.get(table, ("manager", "accountant"))

    @r.get("")
    async def list_all(u: dict = Depends(get_current_user), q: Optional[str] = None, limit: int = 500):
        require_roles(u, *READ_ROLES_STANDARD)
        docs = await pgdb.find_all(table, _branch_where(table, u), limit=limit)
        if q:
            ql = q.lower()
            docs = [d for d in docs if any(ql in str(v).lower() for v in d.values())]
        return docs

    @r.post("")
    async def create(payload: Dict[str, Any], u: dict = Depends(get_current_user)):
        require_roles(u, *write_roles)
        payload = _clean_empty_strings(payload)
        payload["company_id"] = u["company_id"]
        if table in BRANCH_SCOPED_TABLES and u.get("branch_id") and u.get("role") not in ("owner", "manager"):
            payload["branch_id"] = u["branch_id"]
        if table == "other_income" and not payload.get("source") and payload.get("category"):
            payload["source"] = payload["category"]
        await _verify_fks(payload, u["company_id"])
        obj = Model(**payload)
        inserted = await pgdb.insert(table, obj.model_dump())
        await write_audit(u, f"{name}.create", name, inserted.get("id"))
        return inserted

    @r.get("/{item_id}")
    async def get_one(item_id: str, u: dict = Depends(get_current_user)):
        require_roles(u, *READ_ROLES_STANDARD)
        doc = await pgdb.find_one(table, {**_branch_where(table, u), "id": item_id})
        if not doc:
            raise HTTPException(404, "Not found")
        return doc

    @r.put("/{item_id}")
    async def update(item_id: str, payload: Dict[str, Any], u: dict = Depends(get_current_user)):
        require_roles(u, *write_roles)
        payload = _clean_empty_strings(payload)
        if table == "other_income" and not payload.get("source") and payload.get("category"):
            payload["source"] = payload["category"]
        payload = pgdb.filter_model_fields(Model, payload)
        payload.pop("id", None)
        payload.pop("company_id", None)
        await _verify_fks(payload, u["company_id"])
        payload["updated_at"] = datetime.now(timezone.utc).isoformat()
        row = await pgdb.update(table, {**_branch_where(table, u), "id": item_id}, payload)
        if not row:
            raise HTTPException(404, "Not found")
        await write_audit(u, f"{name}.update", name, item_id, {"fields": list(payload.keys())})
        return row

    @r.delete("/{item_id}")
    async def delete(item_id: str, u: dict = Depends(get_current_user)):
        require_roles(u, *write_roles)
        await pgdb.delete(table, {**_branch_where(table, u), "id": item_id})
        await write_audit(u, f"{name}.delete", name, item_id)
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
    require_roles(u, "manager", "accountant", "dispatcher")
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
    require_roles(u, "manager", "accountant", "dispatcher")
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
# TRIPS (custom: auto-LR number + balance + lifecycle + linked payments/expenses)
# ============================================================
async def _recalc_trip_balance(company_id: str, trip_id: str) -> Optional[dict]:
    trip = await pgdb.find_one("trips", {"id": trip_id, "company_id": company_id})
    if not trip:
        return None
    additional = float(await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(amount),0) FROM trip_payments WHERE company_id = $1 AND trip_id = $2",
        company_id, trip_id,
    ) or 0)
    freight = float(trip.get("freight_amount") or 0)
    advance = float(trip.get("advance") or 0)
    balance = round(max(0.0, freight - advance - additional), 2)
    return await pgdb.update(
        "trips",
        {"id": trip_id, "company_id": company_id},
        {"balance": balance, "updated_at": datetime.now(timezone.utc).isoformat()},
    )


@api.get("/trips")
async def trips_list(u: dict = Depends(get_current_user)):
    return await pgdb.find_all("trips", _branch_where("trips", u), order_by="start_date DESC")


@api.post("/trips")
async def trips_create(payload: Dict[str, Any], u: dict = Depends(get_current_user)):
    require_roles(u, "manager", "accountant", "dispatcher")
    payload = _clean_empty_strings(payload)
    payload["company_id"] = u["company_id"]
    if u.get("branch_id") and u.get("role") not in ("owner", "manager"):
        payload["branch_id"] = u["branch_id"]
    await _verify_fks(payload, u["company_id"])
    if not payload.get("start_date"):
        payload["start_date"] = payload.get("scheduled_start_date") or datetime.now(timezone.utc).date().isoformat()
    if not payload.get("lr_number"):
        payload["lr_number"] = await _next_seq_number("trips", "lr_number", "LR", u["company_id"], check_global=True)
    freight = float(payload.get("freight_amount") or 0)
    advance = float(payload.get("advance") or 0)
    payload["freight_amount"] = freight
    payload["advance"] = advance
    payload["balance"] = round(max(0.0, freight - advance), 2)
    obj = Trip(**payload)
    inserted = await pgdb.insert("trips", obj.model_dump())
    await write_audit(u, "trips.create", "trips", inserted.get("id"))
    return inserted


@api.put("/trips/{trip_id}")
async def trips_update(trip_id: str, payload: Dict[str, Any], u: dict = Depends(get_current_user)):
    require_roles(u, "manager", "accountant", "dispatcher")
    payload = _clean_empty_strings(payload)
    payload = pgdb.filter_model_fields(Trip, payload)
    payload.pop("id", None); payload.pop("company_id", None)
    await _verify_fks(payload, u["company_id"])
    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    if "freight_amount" in payload or "advance" in payload:
        current = await pgdb.find_one("trips", {**_branch_where("trips", u), "id": trip_id})
        if current:
            f = float(payload.get("freight_amount", current.get("freight_amount") or 0) or 0)
            a = float(payload.get("advance", current.get("advance") or 0) or 0)
            additional = float(await pgdb.raw_fetchval(
                "SELECT COALESCE(SUM(amount),0) FROM trip_payments WHERE company_id = $1 AND trip_id = $2",
                u["company_id"], trip_id,
            ) or 0)
            payload["balance"] = round(max(0.0, f - a - additional), 2)
    row = await pgdb.update("trips", {**_branch_where("trips", u), "id": trip_id}, payload)
    if not row:
        raise HTTPException(404, "Not found")
    await write_audit(u, "trips.update", "trips", trip_id, {"fields": list(payload.keys())})
    return row


@api.delete("/trips/{trip_id}")
async def trips_delete(trip_id: str, u: dict = Depends(get_current_user)):
    require_roles(u, "manager", "accountant", "dispatcher")
    trip = await pgdb.find_one("trips", {**_branch_where("trips", u), "id": trip_id})
    if not trip:
        raise HTTPException(404, "Not found")
    cid = u["company_id"]
    await pgdb.delete("trip_payments", {"company_id": cid, "trip_id": trip_id})
    await pgdb.delete("trip_expenses", {"company_id": cid, "trip_id": trip_id})
    await pgdb.pool().execute(
        "UPDATE fuel SET trip_id = NULL WHERE company_id = $1 AND trip_id = $2",
        cid, trip_id,
    )
    await pgdb.delete("trips", {**_branch_where("trips", u), "id": trip_id})
    await write_audit(u, "trips.delete", "trips", trip_id)
    return {"ok": True}


@api.post("/trips/{trip_id}/start")
async def trips_start(trip_id: str, u: dict = Depends(get_current_user)):
    require_roles(u, "manager", "accountant", "dispatcher")
    trip = await pgdb.find_one("trips", {**_branch_where("trips", u), "id": trip_id})
    if not trip:
        raise HTTPException(404, "Trip not found")
    now = datetime.now(timezone.utc)
    patch = {
        "status": "in_transit",
        "actual_start_at": now.isoformat(),
        "start_date": trip.get("start_date") or now.date().isoformat(),
        "updated_at": now.isoformat(),
    }
    row = await pgdb.update("trips", {"id": trip_id, "company_id": u["company_id"]}, patch)
    await write_audit(u, "trips.start", "trips", trip_id)
    return row


@api.post("/trips/{trip_id}/complete")
async def trips_complete(trip_id: str, u: dict = Depends(get_current_user)):
    require_roles(u, "manager", "accountant", "dispatcher")
    trip = await pgdb.find_one("trips", {**_branch_where("trips", u), "id": trip_id})
    if not trip:
        raise HTTPException(404, "Trip not found")
    now = datetime.now(timezone.utc)
    patch = {
        "status": "delivered",
        "actual_end_at": now.isoformat(),
        "end_date": now.date().isoformat(),
        "updated_at": now.isoformat(),
    }
    row = await pgdb.update("trips", {"id": trip_id, "company_id": u["company_id"]}, patch)
    await write_audit(u, "trips.complete", "trips", trip_id)
    return row


@api.get("/trips/{trip_id}/summary")
async def trips_summary(trip_id: str, u: dict = Depends(get_current_user)):
    cid = u["company_id"]
    trip = await pgdb.find_one("trips", {"id": trip_id, "company_id": cid})
    if not trip:
        raise HTTPException(404, "Trip not found")

    payments = await pgdb.find_all("trip_payments", {"company_id": cid, "trip_id": trip_id}, order_by="date DESC")
    expenses = await pgdb.find_all("trip_expenses", {"company_id": cid, "trip_id": trip_id}, order_by="date DESC")
    fuel = await pgdb.find_all("fuel", {"company_id": cid, "trip_id": trip_id}, order_by="date DESC")

    start_d = trip.get("start_date") or trip.get("scheduled_start_date")
    end_d = trip.get("end_date") or start_d
    maintenance = []
    tolls = []
    if trip.get("truck_id") and start_d and end_d:
        maintenance = await pgdb.raw_fetch(
            "SELECT * FROM maintenance WHERE company_id = $1 AND truck_id = $2 AND date >= $3 AND date <= $4 ORDER BY date DESC",
            cid, trip["truck_id"], start_d, end_d,
        )
        tolls = await pgdb.raw_fetch(
            "SELECT * FROM fastag WHERE company_id = $1 AND truck_id = $2 AND type = 'toll' AND date >= $3 AND date <= $4 ORDER BY date DESC",
            cid, trip["truck_id"], start_d, end_d,
        )

    freight = round(float(trip.get("freight_amount") or 0), 2)
    advance = round(float(trip.get("advance") or 0), 2)
    additional_payments = round(sum(float(p.get("amount") or 0) for p in payments), 2)
    total_received = round(advance + additional_payments, 2)
    balance_due = round(max(0.0, freight - total_received), 2)

    fuel_cost = round(sum(float(f.get("total_cost") or 0) for f in fuel), 2)
    maintenance_cost = round(sum(float(m.get("cost") or 0) for m in maintenance), 2)
    toll_cost = round(sum(float(t.get("amount") or 0) for t in tolls), 2)
    trip_exp_cost = round(sum(float(e.get("amount") or 0) for e in expenses), 2)
    total_expenses = round(fuel_cost + maintenance_cost + toll_cost + trip_exp_cost, 2)
    estimated_profit = round(freight - total_expenses, 2)

    return {
        "trip": trip,
        "financial": {
            "freight": freight,
            "advance": advance,
            "additional_payments": additional_payments,
            "total_received": total_received,
            "balance_due": balance_due,
            "fuel_cost": fuel_cost,
            "maintenance_cost": maintenance_cost,
            "toll_cost": toll_cost,
            "trip_expenses": trip_exp_cost,
            "total_expenses": total_expenses,
            "estimated_profit": estimated_profit,
        },
        "payments": payments,
        "expenses": expenses,
        "fuel": fuel,
        "maintenance": maintenance,
        "tolls": tolls,
    }


@api.post("/trips/{trip_id}/payments")
async def trip_payment_create(trip_id: str, payload: Dict[str, Any], u: dict = Depends(get_current_user)):
    require_roles(u, "manager", "accountant", "dispatcher")
    cid = u["company_id"]
    trip = await pgdb.find_one("trips", {"id": trip_id, "company_id": cid})
    if not trip:
        raise HTTPException(404, "Trip not found")
    amount = round(float(payload.get("amount") or 0), 2)
    if amount <= 0:
        raise HTTPException(400, "Payment amount must be greater than 0")
    obj = TripPayment(
        company_id=cid,
        trip_id=trip_id,
        date=payload.get("date") or datetime.now(timezone.utc).date().isoformat(),
        amount=amount,
        mode=payload.get("mode") or "bank",
        notes=payload.get("notes"),
    )
    inserted = await pgdb.insert("trip_payments", obj.model_dump())
    await _recalc_trip_balance(cid, trip_id)
    await write_audit(u, "trip_payment.create", "trip_payments", inserted.get("id"), {"trip_id": trip_id, "amount": amount})
    return inserted


@api.post("/trips/{trip_id}/expenses")
async def trip_expense_create(trip_id: str, payload: Dict[str, Any], u: dict = Depends(get_current_user)):
    require_roles(u, "manager", "accountant", "dispatcher")
    cid = u["company_id"]
    trip = await pgdb.find_one("trips", {"id": trip_id, "company_id": cid})
    if not trip:
        raise HTTPException(404, "Trip not found")

    category = payload.get("category") or "other"
    exp_date = payload.get("date") or datetime.now(timezone.utc).date().isoformat()
    if category == "fuel":
        liters = float(payload.get("liters") or 0)
        rate = float(payload.get("rate_per_liter") or 0)
        if liters <= 0 or rate <= 0:
            raise HTTPException(400, "Valid fuel liters and rate per liter are required")
        fuel_payload = {
            "company_id": cid,
            "truck_id": trip["truck_id"],
            "driver_id": trip.get("driver_id"),
            "trip_id": trip_id,
            "date": exp_date,
            "liters": liters,
            "rate_per_liter": rate,
            "odometer": float(payload["odometer"]) if payload.get("odometer") not in (None, "") else None,
            "location": payload.get("location") or None,
            "notes": payload.get("description") or None,
        }
        return await fuel_create(fuel_payload, u)

    amount = round(float(payload.get("amount") or 0), 2)
    if amount <= 0:
        raise HTTPException(400, "Expense amount must be greater than 0")
    obj = TripExpense(
        company_id=cid,
        trip_id=trip_id,
        date=exp_date,
        category=category,
        amount=amount,
        description=payload.get("description") or None,
    )
    inserted = await pgdb.insert("trip_expenses", obj.model_dump())
    await write_audit(u, "trip_expense.create", "trip_expenses", inserted.get("id"), {"trip_id": trip_id, "category": category, "amount": amount})
    return inserted


@api.delete("/trips/{trip_id}/{item_type}/{item_id}")
async def trip_linked_delete(trip_id: str, item_type: str, item_id: str, u: dict = Depends(get_current_user)):
    require_roles(u, "manager", "accountant", "dispatcher")
    cid = u["company_id"]
    if item_type == "payments":
        await pgdb.delete("trip_payments", {"id": item_id, "trip_id": trip_id, "company_id": cid})
        await _recalc_trip_balance(cid, trip_id)
    elif item_type == "expenses":
        await pgdb.delete("trip_expenses", {"id": item_id, "trip_id": trip_id, "company_id": cid})
    elif item_type == "fuel":
        await pgdb.delete("fuel", {"id": item_id, "trip_id": trip_id, "company_id": cid})
    else:
        raise HTTPException(400, "Unsupported linked item type")
    await write_audit(u, f"trip_{item_type}.delete", item_type, item_id, {"trip_id": trip_id})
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
# DRIVER SETTLEMENTS (monthly payroll + allowances + payments)
# ============================================================
async def _enrich_settlements(company_id: str, settlements: list[dict]) -> list[dict]:
    if not settlements:
        return []
    drivers = {d["id"]: d for d in await pgdb.find_all("drivers", {"company_id": company_id}, limit=1000)}
    payments = await pgdb.find_all("driver_settlement_payments", {"company_id": company_id}, order_by="date DESC", limit=5000)
    by_sid: Dict[str, list[dict]] = {}
    for p in payments:
        by_sid.setdefault(p["settlement_id"], []).append(p)

    out = []
    for s in settlements:
        sid = s["id"]
        spayments = by_sid.get(sid, [])
        paid_amount = round(sum(float(p.get("amount") or 0) for p in spayments), 2)
        net_pay = round(float(s.get("net_pay") or 0), 2)
        outstanding = round(max(0.0, net_pay - paid_amount), 2)
        driver = drivers.get(s.get("driver_id")) or {}
        out.append({
            **s,
            "driver_name": driver.get("name") or "Unknown Driver",
            "paid_amount": paid_amount,
            "outstanding": outstanding,
            "payments": spayments,
        })
    return out


@api.get("/driver-settlements")
async def driver_settlements_list(month: Optional[str] = None, u: dict = Depends(get_current_user)):
    where: Dict[str, Any] = {"company_id": u["company_id"]}
    if month:
        where["month"] = month
    rows = await pgdb.find_all("driver_settlements", where, order_by="created_at ASC", limit=1000)
    return await _enrich_settlements(u["company_id"], rows)


@api.post("/driver-settlements/generate")
async def driver_settlements_generate(month: str, u: dict = Depends(get_current_user)):
    require_roles(u, "manager", "accountant")
    if not re.fullmatch(r"20\d{2}-\d{2}", month or ""):
        raise HTTPException(400, "month must be YYYY-MM")
    cid = u["company_id"]
    drivers = await pgdb.find_all("drivers", {"company_id": cid, "status": "active"}, limit=1000)
    existing = await pgdb.find_all("driver_settlements", {"company_id": cid, "month": month}, limit=1000)
    existing_driver_ids = {s["driver_id"] for s in existing}

    like = f"{month}%"
    created = 0
    for d in drivers:
        if d["id"] in existing_driver_ids:
            continue
        allowance = float(await pgdb.raw_fetchval(
            """
            SELECT COALESCE(SUM(te.amount), 0)
            FROM trip_expenses te
            JOIN trips t ON t.id = te.trip_id AND t.company_id = te.company_id
            WHERE te.company_id = $1 AND t.driver_id = $2 AND te.category = 'driver_allowance' AND te.date LIKE $3
            """,
            cid, d["id"], like,
        ) or 0)
        base_salary = float(d.get("salary") or 0)
        net_pay = round(base_salary + allowance, 2)
        obj = DriverSettlement(
            company_id=cid,
            driver_id=d["id"],
            month=month,
            base_salary=base_salary,
            trip_allowance=round(allowance, 2),
            bonus=0,
            deductions=0,
            advance_recovery=0,
            net_pay=net_pay,
            status="draft",
        )
        await pgdb.insert("driver_settlements", obj.model_dump())
        created += 1

    await write_audit(u, "driver_settlements.generate", "driver_settlements", None, {"month": month, "created": created})
    return {"created": created, "month": month}


@api.get("/driver-settlements/{settlement_id}")
async def driver_settlement_get(settlement_id: str, u: dict = Depends(get_current_user)):
    s = await pgdb.find_one("driver_settlements", {"id": settlement_id, "company_id": u["company_id"]})
    if not s:
        raise HTTPException(404, "Settlement not found")
    enriched = await _enrich_settlements(u["company_id"], [s])
    return enriched[0]


@api.put("/driver-settlements/{settlement_id}")
async def driver_settlement_update(settlement_id: str, payload: Dict[str, Any], u: dict = Depends(get_current_user)):
    require_roles(u, "manager", "accountant")
    cid = u["company_id"]
    existing = await pgdb.find_one("driver_settlements", {"id": settlement_id, "company_id": cid})
    if not existing:
        raise HTTPException(404, "Settlement not found")

    base_salary = float(payload.get("base_salary", existing.get("base_salary") or 0) or 0)
    trip_allowance = float(payload.get("trip_allowance", existing.get("trip_allowance") or 0) or 0)
    bonus = float(payload.get("bonus", existing.get("bonus") or 0) or 0)
    deductions = float(payload.get("deductions", existing.get("deductions") or 0) or 0)
    advance_recovery = float(payload.get("advance_recovery", existing.get("advance_recovery") or 0) or 0)
    net_pay = round(max(0.0, base_salary + trip_allowance + bonus - deductions - advance_recovery), 2)

    paid = float(await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(amount),0) FROM driver_settlement_payments WHERE company_id = $1 AND settlement_id = $2",
        cid, settlement_id,
    ) or 0)
    status = payload.get("status") or existing.get("status") or "draft"
    if paid >= net_pay and net_pay > 0:
        status = "paid"

    patch = {
        "base_salary": round(base_salary, 2),
        "trip_allowance": round(trip_allowance, 2),
        "bonus": round(bonus, 2),
        "deductions": round(deductions, 2),
        "advance_recovery": round(advance_recovery, 2),
        "net_pay": net_pay,
        "status": status,
        "notes": payload.get("notes", existing.get("notes")),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    row = await pgdb.update("driver_settlements", {"id": settlement_id, "company_id": cid}, patch)
    await write_audit(u, "driver_settlements.update", "driver_settlements", settlement_id)
    enriched = await _enrich_settlements(cid, [row])
    return enriched[0]


@api.post("/driver-settlements/{settlement_id}/payments")
async def driver_settlement_payment_create(settlement_id: str, payload: Dict[str, Any], u: dict = Depends(get_current_user)):
    require_roles(u, "manager", "accountant")
    cid = u["company_id"]
    s = await pgdb.find_one("driver_settlements", {"id": settlement_id, "company_id": cid})
    if not s:
        raise HTTPException(404, "Settlement not found")
    amount = round(float(payload.get("amount") or 0), 2)
    if amount <= 0:
        raise HTTPException(400, "Payment amount must be greater than 0")
    obj = DriverSettlementPayment(
        company_id=cid,
        settlement_id=settlement_id,
        date=payload.get("date") or datetime.now(timezone.utc).date().isoformat(),
        amount=amount,
        mode=payload.get("mode") or "bank",
        notes=payload.get("notes"),
    )
    inserted = await pgdb.insert("driver_settlement_payments", obj.model_dump())
    paid = float(await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(amount),0) FROM driver_settlement_payments WHERE company_id = $1 AND settlement_id = $2",
        cid, settlement_id,
    ) or 0)
    new_status = "paid" if paid >= float(s.get("net_pay") or 0) else ("approved" if s.get("status") == "draft" else s.get("status"))
    await pgdb.update("driver_settlements", {"id": settlement_id, "company_id": cid}, {
        "status": new_status,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    })
    await write_audit(u, "driver_settlement_payment.create", "driver_settlement_payments", inserted.get("id"), {"settlement_id": settlement_id, "amount": amount})
    return inserted


@api.delete("/driver-settlements/{settlement_id}/payments/{payment_id}")
async def driver_settlement_payment_delete(settlement_id: str, payment_id: str, u: dict = Depends(get_current_user)):
    require_roles(u, "manager", "accountant")
    cid = u["company_id"]
    await pgdb.delete("driver_settlement_payments", {"id": payment_id, "settlement_id": settlement_id, "company_id": cid})
    s = await pgdb.find_one("driver_settlements", {"id": settlement_id, "company_id": cid})
    if s:
        paid = float(await pgdb.raw_fetchval(
            "SELECT COALESCE(SUM(amount),0) FROM driver_settlement_payments WHERE company_id = $1 AND settlement_id = $2",
            cid, settlement_id,
        ) or 0)
        if s.get("status") == "paid" and paid < float(s.get("net_pay") or 0):
            await pgdb.update("driver_settlements", {"id": settlement_id, "company_id": cid}, {
                "status": "approved",
                "updated_at": datetime.now(timezone.utc).isoformat(),
            })
    await write_audit(u, "driver_settlement_payment.delete", "driver_settlement_payments", payment_id, {"settlement_id": settlement_id})
    return {"ok": True}


# ============================================================
# FUEL (custom: mileage + anomaly)
# ============================================================
@api.get("/fuel")
async def fuel_list(u: dict = Depends(get_current_user)):
    return await pgdb.find_all("fuel", {"company_id": u["company_id"]}, order_by="date DESC")


@api.post("/fuel")
async def fuel_create(payload: Dict[str, Any], u: dict = Depends(get_current_user)):
    require_roles(u, "manager", "accountant", "dispatcher")
    payload = _clean_empty_strings(payload)
    payload["company_id"] = u["company_id"]
    await _verify_fks(payload, u["company_id"])
    # Find prior fuel entry for this truck
    prior_rows = await pgdb.raw_fetch(
        "SELECT * FROM fuel WHERE company_id = $1 AND truck_id = $2 ORDER BY date DESC, created_at DESC LIMIT 1",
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
    inserted = await pgdb.insert("fuel", obj.model_dump())
    await write_audit(u, "fuel.create", "fuel", inserted.get("id"))
    return inserted


@api.put("/fuel/{fid}")
async def fuel_update(fid: str, payload: Dict[str, Any], u: dict = Depends(get_current_user)):
    require_roles(u, "manager", "accountant", "dispatcher")
    payload = _clean_empty_strings(payload)
    payload = pgdb.filter_model_fields(FuelEntry, payload)
    payload.pop("id", None); payload.pop("company_id", None)
    await _verify_fks(payload, u["company_id"])
    existing = await pgdb.find_one("fuel", {"id": fid, "company_id": u["company_id"]})
    if not existing:
        raise HTTPException(404, "Not found")
    merged = {**existing, **payload}
    prior_rows = await pgdb.raw_fetch(
        "SELECT * FROM fuel WHERE company_id = $1 AND truck_id = $2 AND id <> $3 ORDER BY date DESC, created_at DESC LIMIT 1",
        u["company_id"], merged["truck_id"], fid,
    )
    prior = prior_rows[0] if prior_rows else None
    merged["total_cost"] = float(merged.get("liters", 0) or 0) * float(merged.get("rate_per_liter", 0) or 0)
    merged["mileage"] = None
    merged["anomaly"] = False
    if prior and merged.get("odometer") and prior.get("odometer") and merged.get("liters"):
        dist = float(merged["odometer"]) - float(prior["odometer"])
        if dist > 0 and float(merged["liters"]) > 0:
            merged["mileage"] = round(dist / float(merged["liters"]), 2)
            merged["anomaly"] = merged["mileage"] < 3 or merged["mileage"] > 12
    payload["total_cost"] = merged["total_cost"]
    payload["mileage"] = merged["mileage"]
    payload["anomaly"] = merged["anomaly"]
    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    row = await pgdb.update("fuel", {"id": fid, "company_id": u["company_id"]}, payload)
    await write_audit(u, "fuel.update", "fuel", fid, {"fields": list(payload.keys())})
    return row


@api.delete("/fuel/{fid}")
async def fuel_delete(fid: str, u: dict = Depends(get_current_user)):
    require_roles(u, "manager", "accountant", "dispatcher")
    await pgdb.delete("fuel", {"id": fid, "company_id": u["company_id"]})
    await write_audit(u, "fuel.delete", "fuel", fid)
    return {"ok": True}


# ============================================================
# INVOICES (custom: GST + numbering + aging)
# ============================================================
@api.get("/invoices")
async def inv_list(u: dict = Depends(get_current_user)):
    return await pgdb.find_all("invoices", _branch_where("invoices", u), order_by="issue_date DESC")


@api.post("/invoices")
async def inv_create(payload: Dict[str, Any], u: dict = Depends(get_current_user)):
    require_roles(u, "manager", "accountant")
    payload = _clean_empty_strings(payload)
    payload["company_id"] = u["company_id"]
    if u.get("branch_id") and u.get("role") not in ("owner", "manager"):
        payload["branch_id"] = u["branch_id"]
    await _verify_fks(payload, u["company_id"])
    if not payload.get("invoice_number"):
        payload["invoice_number"] = await _next_seq_number("invoices", "invoice_number", "INV", u["company_id"])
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
    inserted = await pgdb.insert("invoices", obj.model_dump())
    await write_audit(u, "invoices.create", "invoice", inserted.get("id"))
    return inserted


@api.put("/invoices/{iid}")
async def inv_update(iid: str, payload: Dict[str, Any], u: dict = Depends(get_current_user)):
    require_roles(u, "manager", "accountant")
    payload = _clean_empty_strings(payload)
    interstate = payload.get("interstate")
    payload = pgdb.filter_model_fields(Invoice, payload)
    payload.pop("id", None); payload.pop("company_id", None)
    await _verify_fks(payload, u["company_id"])
    if "items" in payload or "gst_rate" in payload or interstate is not None:
        current = await pgdb.find_one("invoices", {**_branch_where("invoices", u), "id": iid})
        if not current:
            raise HTTPException(404, "Not found")
        items = payload.get("items", current.get("items")) or []
        subtotal = round(sum(float(i.get("amount", 0)) for i in items), 2)
        gst_rate = float(payload.get("gst_rate", current.get("gst_rate", 5)) or 0)
        is_interstate = bool(interstate) if interstate is not None else float(current.get("igst") or 0) > 0
        payload["subtotal"] = subtotal
        if is_interstate:
            payload["igst"] = round(subtotal * gst_rate / 100, 2)
            payload["cgst"] = 0
            payload["sgst"] = 0
        else:
            payload["cgst"] = round(subtotal * gst_rate / 200, 2)
            payload["sgst"] = round(subtotal * gst_rate / 200, 2)
            payload["igst"] = 0
        payload["total"] = round(payload["subtotal"] + payload["cgst"] + payload["sgst"] + payload["igst"], 2)
    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    row = await pgdb.update("invoices", {**_branch_where("invoices", u), "id": iid}, payload)
    if not row:
        raise HTTPException(404, "Not found")
    await write_audit(u, "invoices.update", "invoice", iid, {"fields": list(payload.keys())})
    return row


@api.delete("/invoices/{iid}")
async def inv_delete(iid: str, u: dict = Depends(get_current_user)):
    require_roles(u, "manager", "accountant")
    await pgdb.delete("invoices", {**_branch_where("invoices", u), "id": iid})
    await write_audit(u, "invoices.delete", "invoice", iid)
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

    trucks_all = await pgdb.find_all("trucks", {"company_id": cid}, limit=1000)
    truck_reg_map = {t["id"]: t.get("reg_number") for t in trucks_all}

    expiring = [
        {**d, "truck_reg": truck_reg_map.get(d.get("truck_id"))}
        for d in await pgdb.raw_fetch(
            "SELECT * FROM compliance WHERE company_id = $1 AND expiry_date BETWEEN $2 AND $3 ORDER BY expiry_date ASC LIMIT 10",
            cid, today, soon,
        )
    ]
    expired = [
        {**d, "truck_reg": truck_reg_map.get(d.get("truck_id"))}
        for d in await pgdb.raw_fetch(
            "SELECT * FROM compliance WHERE company_id = $1 AND expiry_date < $2 ORDER BY expiry_date DESC LIMIT 10",
            cid, today,
        )
    ]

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
    low_fastag = [
        {
            "truck_id": r["truck_id"],
            "reg_number": truck_reg_map.get(r["truck_id"]),
            "balance": float(r["balance"] or 0),
        }
        for r in fastag_rows
        if float(r["balance"] or 0) < 1000
    ][:10]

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
    trip_exp_total = float(await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(amount),0) FROM trip_expenses WHERE company_id = $1 AND date LIKE $2", cid, like) or 0)

    settlement_count = int(await pgdb.raw_fetchval(
        "SELECT COUNT(*) FROM driver_settlements WHERE company_id = $1 AND month = $2 AND status IN ('approved', 'paid')",
        cid, month,
    ) or 0)
    if settlement_count > 0:
        driver_sal = float(await pgdb.raw_fetchval(
            "SELECT COALESCE(SUM(GREATEST(0, base_salary + bonus - deductions - advance_recovery)),0) FROM driver_settlements WHERE company_id = $1 AND month = $2 AND status IN ('approved', 'paid')",
            cid, month,
        ) or 0)
    else:
        driver_sal = float(await pgdb.raw_fetchval(
            "SELECT COALESCE(SUM(salary),0) FROM drivers WHERE company_id = $1 AND status = 'active'", cid) or 0)

    staff_sal = float(await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(salary),0) FROM staff WHERE company_id = $1 AND status = 'active'", cid) or 0)
    contract_inv = float(await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(investment),0) FROM contracts WHERE company_id = $1 AND start_date LIKE $2", cid, like) or 0)
    other_exp_total = float(await pgdb.raw_fetchval(
        "SELECT COALESCE(SUM(amount),0) FROM other_expense WHERE company_id = $1 AND month = $2", cid, month) or 0)

    other_inc_rows = await pgdb.find_all("other_income", {"company_id": cid, "month": month})
    other_exp_rows = await pgdb.find_all("other_expense", {"company_id": cid, "month": month})

    total_income = trip_rev + contract_rev + other_income_total
    total_expense = fuel_cost + maint_cost + toll_cost + driver_sal + staff_sal + contract_inv + trip_exp_total + other_exp_total
    return {
        "month": month,
        "income": {
            "trip_revenue": trip_rev,
            "contract_payments": contract_rev,
            "other_income": other_income_total,
            "other_income_entries": other_inc_rows,
            "total": total_income,
        },
        "expense": {
            "fuel": fuel_cost,
            "maintenance": maint_cost,
            "toll": toll_cost,
            "driver_salaries": driver_sal,
            "staff_salaries": staff_sal,
            "contract_investment": contract_inv,
            "trip_expenses": trip_exp_total,
            "other_expenses": other_exp_total,
            "other_expense_entries": other_exp_rows,
            "total": total_expense,
        },
        "profit": total_income - total_expense,
        "other_income_entries": other_inc_rows,
        "other_expense_entries": other_exp_rows,
    }


# ============================================================
# TRUCK P&L
# ============================================================
@api.get("/ai/truck-pnl")
async def truck_pnl(
    month: str,
    truck_id: Optional[str] = None,
    u: dict = Depends(get_current_user),
):
    if not re.fullmatch(r"20\d{2}-\d{2}", month or ""):
        raise HTTPException(400, "month must be YYYY-MM")
    if truck_id:
        truck = await pgdb.find_one("trucks", {"id": truck_id, "company_id": u["company_id"]})
        if not truck:
            raise HTTPException(404, "Truck not found")
    return await build_truck_pnl(pgdb, u["company_id"], month, truck_id)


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


@api.get("/ai/fuel-intelligence")
async def fuel_intelligence(u: dict = Depends(get_current_user)):
    """Deterministic fuel efficiency, cost, linkage and anomaly intelligence."""
    try:
        return await build_fuel_intelligence(u["company_id"])
    except Exception as exc:
        log.exception("Fuel intelligence failed")
        # Keep the actual database/calculation failure visible to the authenticated
        # frontend so deployment/schema mismatches can be diagnosed immediately.
        raise HTTPException(500, f"Fuel intelligence failed: {type(exc).__name__}: {exc}")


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

    if intelligence is not None:
        context["fleet_intelligence"] = intelligence
    if period_snapshot is not None:
        context["requested_date_range"] = period_snapshot
    if comparative is not None:
        context["comparative_analytics"] = comparative
    if trip_profit is not None:
        context["trip_profitability"] = trip_profit
    if analytics is not None:
        context["fleet_analytics"] = analytics_for_prompt(analytics, prompt_text)
    context_json = json.dumps(context, ensure_ascii=False, default=str)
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
    driver = await pgdb.find_one("drivers", {"id": trip["driver_id"]}) if trip.get("driver_id") else None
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
        "driver": {"name": driver.get("name")} if driver else None,
        "carrier": company.get("name") if company else None,
    }


# ============================================================
# HEALTH
# ============================================================
@api.get("/")
async def root():
    return {"message": "Hello World"}


@api.get("/health")
async def health():
    db_ok = await pgdb.ping()
    if not db_ok:
        raise HTTPException(status_code=503, detail="Database unavailable")
    return {"ok": True, "database": True}


# ============================================================
# STARTUP: seed demo data (called from lifespan)
# ============================================================
async def _seed_demo_if_missing():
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


# --- Router + CORS ---
api.include_router(phase2_router)
api.include_router(phase3_router)
api.include_router(phase3_driver_router)
api.include_router(phase3_public_router)
app.include_router(api)
raw_origins = os.environ.get("CORS_ORIGINS", "").strip()
if not raw_origins:
    cors_origins = [FRONTEND_URL, "http://localhost:3000"]
    cors_credentials = True
elif raw_origins == "*":
    cors_origins = ["*"]
    cors_credentials = False
else:
    cors_origins = [o.strip() for o in raw_origins.split(",") if o.strip()]
    cors_credentials = True

app.add_middleware(
    CORSMiddleware,
    allow_credentials=cors_credentials,
    allow_origins=cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
