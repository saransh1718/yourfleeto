"""Phase 3 platform layer for YourFleetAI.

Adds production-oriented foundations without pretending to integrate external
GST/e-invoice/WhatsApp providers that are not configured: role controls,
audit trail, branch registry, GST reporting, customer share portals, driver
self-service, exports, and platform health.
"""
import csv
import hashlib
import io
import os
import secrets
import smtplib
from email.message import EmailMessage
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, Any

import asyncio
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, EmailStr

import db as pgdb
from auth import get_current_user

router = APIRouter(prefix="/platform", tags=["platform"])

ROLES = ["owner", "manager", "accountant", "dispatcher", "driver", "viewer"]
PERMISSIONS = {
    "owner": ["*"],
    "manager": ["dashboard", "operations", "finance", "customers", "compliance", "reports", "team"],
    "accountant": ["dashboard", "finance", "customers", "reports"],
    "dispatcher": ["dashboard", "operations", "customers", "tracking"],
    "driver": ["driver_portal", "tracking"],
    "viewer": ["dashboard", "reports"],
}


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def _require(u, roles):
    if u["role"] != "owner" and u["role"] not in roles:
        raise HTTPException(403, "Forbidden")


async def write_audit(u: dict, action: str, entity_type: str, entity_id: Optional[str] = None,
                     details: Optional[Dict[str, Any]] = None):
    try:
        await pgdb.insert("audit_logs", {
            "id": secrets.token_hex(16),
            "company_id": u["company_id"],
            "user_id": u.get("user_id"),
            "action": action,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "details": details or {},
            "created_at": now_iso(),
        })
    except Exception:
        # Audit logging must never break the business operation.
        pass


class CompanyPatch(BaseModel):
    name: Optional[str] = None
    gstin: Optional[str] = None
    address: Optional[str] = None
    phone: Optional[str] = None


class BranchIn(BaseModel):
    name: str
    code: str
    address: Optional[str] = None
    phone: Optional[str] = None
    active: bool = True


class DriverLinkIn(BaseModel):
    driver_id: Optional[str] = None


class ShareLinkIn(BaseModel):
    resource_type: str
    resource_id: str
    expires_days: int = 30


@router.get("/overview")
async def platform_overview(u: dict = Depends(get_current_user)):
    cid = u["company_id"]
    company = await pgdb.find_one("companies", {"id": cid}) or {}
    users = await pgdb.count("users", {"company_id": cid})
    branches = await pgdb.count("branches", {"company_id": cid, "active": True})
    audit_count = await pgdb.count("audit_logs", {"company_id": cid})
    open_invoices = await pgdb.raw_fetchval(
        "SELECT COUNT(*) FROM invoices WHERE company_id=$1 AND status <> 'paid'", cid
    )
    return {
        "company": {k: company.get(k) for k in ("id", "name", "gstin", "address", "phone", "plan")},
        "users": users,
        "active_branches": branches,
        "audit_events": audit_count,
        "open_invoices": int(open_invoices or 0),
        "role": u["role"],
        "permissions": PERMISSIONS.get(u["role"], []),
    }


@router.get("/company")
async def get_company(u: dict = Depends(get_current_user)):
    return await pgdb.find_one("companies", {"id": u["company_id"]})


@router.put("/company")
async def update_company(body: CompanyPatch, u: dict = Depends(get_current_user)):
    _require(u, ["owner"])
    if u.get("is_demo"):
        raise HTTPException(403, "Demo workspace profile cannot be modified")
    data = {k: v for k, v in body.model_dump().items() if v is not None}
    if data:
        data["updated_at"] = now_iso()
    row = await pgdb.update("companies", {"id": u["company_id"]}, data)
    await write_audit(u, "company.update", "company", u["company_id"], {"fields": list(data.keys())})
    return row


@router.get("/permissions")
async def permissions(u: dict = Depends(get_current_user)):
    return {"roles": ROLES, "permissions": PERMISSIONS, "current_role": u["role"]}


@router.get("/branches")
async def branches(u: dict = Depends(get_current_user)):
    _require(u, ["manager", "accountant", "dispatcher", "viewer"])
    return await pgdb.find_all("branches", {"company_id": u["company_id"]}, order_by="name ASC")


@router.post("/branches")
async def branch_create(body: BranchIn, u: dict = Depends(get_current_user)):
    _require(u, ["manager"])
    exists = await pgdb.find_one("branches", {"company_id": u["company_id"], "code": body.code.upper()})
    if exists:
        raise HTTPException(409, "Branch code already exists")
    row = await pgdb.insert("branches", {
        "id": secrets.token_hex(16), "company_id": u["company_id"],
        **body.model_dump(), "code": body.code.upper(), "created_at": now_iso(), "updated_at": now_iso()
    })
    await write_audit(u, "branch.create", "branch", row["id"], {"name": body.name, "code": body.code.upper()})
    return row


@router.put("/branches/{branch_id}")
async def branch_update(branch_id: str, body: BranchIn, u: dict = Depends(get_current_user)):
    _require(u, ["manager"])
    row = await pgdb.update("branches", {"id": branch_id, "company_id": u["company_id"]},
                            {**body.model_dump(), "code": body.code.upper(), "updated_at": now_iso()})
    if not row:
        raise HTTPException(404, "Branch not found")
    await write_audit(u, "branch.update", "branch", branch_id)
    return row


@router.get("/audit")
async def audit(limit: int = 200, u: dict = Depends(get_current_user)):
    _require(u, ["manager"])
    return await pgdb.find_all("audit_logs", {"company_id": u["company_id"]}, order_by="created_at DESC", limit=min(limit, 500))


@router.get("/gst/summary")
async def gst_summary(start_date: str, end_date: str, u: dict = Depends(get_current_user)):
    """GST working summary from actual invoices. This is a reporting aid, not a government filing."""
    _require(u, ["manager", "accountant", "viewer"])
    rows = await pgdb.raw_fetch(
        """SELECT invoice_number, issue_date, customer_id, subtotal, cgst, sgst, igst, total, status
           FROM invoices WHERE company_id=$1 AND issue_date >= $2 AND issue_date <= $3 ORDER BY issue_date""",
        u["company_id"], start_date, end_date,
    )
    return {
        "period": {"start": start_date, "end": end_date},
        "invoice_count": len(rows),
        "taxable_value": round(sum(float(r.get("subtotal") or 0) for r in rows), 2),
        "cgst": round(sum(float(r.get("cgst") or 0) for r in rows), 2),
        "sgst": round(sum(float(r.get("sgst") or 0) for r in rows), 2),
        "igst": round(sum(float(r.get("igst") or 0) for r in rows), 2),
        "invoice_value": round(sum(float(r.get("total") or 0) for r in rows), 2),
        "rows": rows,
        "note": "Working report based on invoices recorded in YourFleetO; verify against your books/GST portal before filing.",
    }


@router.get("/export/{resource}")
async def export_csv(resource: str, u: dict = Depends(get_current_user)):
    _require(u, ["manager", "accountant", "dispatcher"])
    allowed = {
        "trips": ("trips", ["id", "start_date", "from_location", "to_location", "truck_id", "driver_id", "customer_id", "freight_amount", "status", "lr_number"]),
        "invoices": ("invoices", ["id", "invoice_number", "issue_date", "due_date", "customer_id", "subtotal", "cgst", "sgst", "igst", "total", "amount_paid", "status"]),
        "fuel": ("fuel", ["id", "date", "truck_id", "driver_id", "trip_id", "liters", "rate_per_liter", "total_cost", "odometer", "mileage", "anomaly"]),
        "customers": ("customers", ["id", "name", "contact_person", "phone", "email", "gstin", "address", "type"]),
    }
    if resource not in allowed:
        raise HTTPException(404, "Export not available")
    table, cols = allowed[resource]
    rows = await pgdb.raw_fetch(
        f"SELECT {', '.join(cols)} FROM {table} WHERE company_id=$1 ORDER BY created_at DESC LIMIT 10000",
        u["company_id"],
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(cols)
    for r in rows:
        writer.writerow([r.get(c) for c in cols])
    await write_audit(u, "export.csv", resource, None, {"rows": len(rows)})
    return Response(content=buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename=yourfleeto_{resource}.csv"})


@router.post("/driver-link/{user_id}")
async def link_driver(user_id: str, body: DriverLinkIn, u: dict = Depends(get_current_user)):
    _require(u, ["manager"])
    user = await pgdb.find_one("users", {"id": user_id, "company_id": u["company_id"]})
    if not user:
        raise HTTPException(404, "User not found")
    if user.get("role") != "driver":
        raise HTTPException(400, "Only driver users can be linked")
    if body.driver_id:
        driver = await pgdb.find_one("drivers", {"id": body.driver_id, "company_id": u["company_id"]})
        if not driver:
            raise HTTPException(404, "Driver not found")
    row = await pgdb.update("users", {"id": user_id, "company_id": u["company_id"]}, {"driver_id": body.driver_id})
    if row:
        row.pop("password_hash", None)
    await write_audit(u, "driver.link", "user", user_id, {"driver_id": body.driver_id})
    return {"ok": True, "user": row}


@router.post("/driver-link")
async def link_driver_compat(body: Dict[str, str], u: dict = Depends(get_current_user)):
    """Compatibility form of driver-linking for older frontend builds.

    Accepts {user_id, driver_id} in the request body and delegates to the same
    company-scoped validation used by the path-based endpoint.
    """
    _require(u, ["manager"])
    user_id = (body.get("user_id") or "").strip()
    driver_id = (body.get("driver_id") or "").strip()
    if not user_id:
        raise HTTPException(400, "Driver login is required")
    user = await pgdb.find_one("users", {"id": user_id, "company_id": u["company_id"]})
    if not user:
        raise HTTPException(404, "Driver login not found")
    if user.get("role") != "driver":
        raise HTTPException(400, "Selected login is not a driver account")
    if driver_id:
        driver = await pgdb.find_one("drivers", {"id": driver_id, "company_id": u["company_id"]})
        if not driver:
            raise HTTPException(404, "Driver record not found")
    row = await pgdb.update(
        "users",
        {"id": user_id, "company_id": u["company_id"]},
        {"driver_id": driver_id or None},
    )
    if row:
        row.pop("password_hash", None)
    await write_audit(u, "driver.link", "user", user_id, {"driver_id": driver_id or None})
    return {"ok": True, "user": row}

@router.post("/share-links")
async def create_share_link(body: ShareLinkIn, u: dict = Depends(get_current_user)):
    _require(u, ["dispatcher", "manager"])
    if body.resource_type not in {"trip", "invoice", "customer"}:
        raise HTTPException(400, "Unsupported resource type")
    table = {"trip": "trips", "invoice": "invoices", "customer": "customers"}[body.resource_type]
    item = await pgdb.find_one(table, {"id": body.resource_id, "company_id": u["company_id"]})
    if not item:
        raise HTTPException(404, "Resource not found")
    token = secrets.token_urlsafe(28)
    expires = datetime.now(timezone.utc) + timedelta(days=max(1, min(body.expires_days, 365)))
    row = await pgdb.insert("share_links", {
        "id": secrets.token_hex(16), "company_id": u["company_id"], "token_hash": hashlib.sha256(token.encode()).hexdigest(),
        "resource_type": body.resource_type, "resource_id": body.resource_id, "expires_at": expires.isoformat(), "created_by": u["user_id"], "created_at": now_iso()
    })
    await write_audit(u, "share.create", body.resource_type, body.resource_id)
    # Token itself is returned once and is never stored in plaintext.
    return {"token": token, "expires_at": row["expires_at"], "resource_type": body.resource_type, "resource_id": body.resource_id}



@router.get("/subscription")
async def subscription(u: dict = Depends(get_current_user)):
    company = await pgdb.find_one("companies", {"id": u["company_id"]}) or {}
    limits = {"trial": {"users": 3, "trucks": 10}, "starter": {"users": 5, "trucks": 25}, "growth": {"users": 15, "trucks": 100}, "pro": {"users": 50, "trucks": 500}, "enterprise": {"users": 1000, "trucks": 10000}}
    plan = company.get("plan", "trial")
    usage = {"users": await pgdb.count("users", {"company_id": u["company_id"]}), "trucks": await pgdb.count("trucks", {"company_id": u["company_id"]})}
    return {"plan": plan, "trial_ends_at": company.get("trial_ends_at"), "usage": usage, "limits": limits.get(plan, limits["trial"])}

@router.get("/health")
async def platform_health(u: dict = Depends(get_current_user)):
    db_ok = await pgdb.ping()
    checks = {
        "database": db_ok,
        "jwt_secret_configured": bool(os.environ.get("JWT_SECRET")),
        "llm_key_configured": bool(os.environ.get("EMERGENT_LLM_KEY")),
        "supabase_storage_configured": bool(os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_SERVICE_ROLE_KEY")),
        "smtp_configured": bool(os.environ.get("SMTP_HOST") and os.environ.get("SMTP_USER") and os.environ.get("SMTP_PASSWORD")),
        "google_login_configured": bool(os.environ.get("GOOGLE_CLIENT_ID") and os.environ.get("GOOGLE_CLIENT_SECRET")),
    }
    required_keys = ("database", "jwt_secret_configured", "supabase_storage_configured", "google_login_configured")
    return {"checks": checks, "timestamp": now_iso(), "ok": all(checks[k] for k in required_keys)}


def _send_smtp_sync(host: str, port: int, user: str, password: str, sender: str, recipient: str, subject: str, message: str):
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.set_content(message)
    with smtplib.SMTP_SSL(host, port, timeout=20) as smtp:
        smtp.login(user, password)
        smtp.send_message(msg)


@router.post("/communications/email")
async def send_email(body: Dict[str, str], u: dict = Depends(get_current_user)):
    """Send a real email only when SMTP is explicitly configured."""
    _require(u, ["manager", "accountant", "dispatcher"])
    if u.get("is_demo"):
        raise HTTPException(403, "Demo workspace cannot send outbound emails")
    recipient = (body.get("recipient") or "").strip()
    subject = (body.get("subject") or "YourFleetO").strip()
    message = body.get("message") or ""
    if not recipient or not message:
        raise HTTPException(400, "Recipient and message are required")
    host = os.environ.get("SMTP_HOST")
    user = os.environ.get("SMTP_USER")
    password = os.environ.get("SMTP_PASSWORD")
    port = int(os.environ.get("SMTP_PORT", "465"))
    sender = os.environ.get("REPORT_FROM") or user
    if not host or not user or not password or not sender:
        raise HTTPException(503, "SMTP is not configured")
    log_id = secrets.token_hex(16)
    try:
        await asyncio.to_thread(_send_smtp_sync, host, port, user, password, sender, recipient, subject, message)
        await pgdb.insert("communication_logs", {"id": log_id, "company_id": u["company_id"], "channel": "email", "recipient": recipient, "subject": subject, "status": "sent", "created_by": u["user_id"], "created_at": now_iso()})
        await write_audit(u, "communication.email", "communication", log_id, {"recipient": recipient, "subject": subject})
        return {"ok": True, "status": "sent", "id": log_id}
    except Exception as exc:
        await pgdb.insert("communication_logs", {"id": log_id, "company_id": u["company_id"], "channel": "email", "recipient": recipient, "subject": subject, "status": "failed", "error": str(exc)[:500], "created_by": u["user_id"], "created_at": now_iso()})
        raise HTTPException(502, "Email delivery failed")


@router.get("/communications")
async def communication_logs(limit: int = 100, u: dict = Depends(get_current_user)):
    _require(u, ["manager", "accountant", "dispatcher"])
    return await pgdb.find_all("communication_logs", {"company_id": u["company_id"]}, order_by="created_at DESC", limit=min(limit, 300))


# Driver self-service: authenticated driver sees only their linked records.
driver_router = APIRouter(prefix="/driver", tags=["driver-portal"])


@driver_router.get("/me")
async def driver_me(u: dict = Depends(get_current_user)):
    if u["role"] != "driver":
        raise HTTPException(403, "Driver role required")
    user = await pgdb.find_one("users", {"id": u["user_id"], "company_id": u["company_id"]})
    if not user or not user.get("driver_id"):
        return {"linked": False, "driver": None, "trips": []}
    driver = await pgdb.find_one("drivers", {"id": user["driver_id"], "company_id": u["company_id"]})
    trips = await pgdb.raw_fetch(
        "SELECT id, lr_number, from_location, to_location, start_date, end_date, status, goods, weight_tons, notes FROM trips WHERE company_id=$1 AND driver_id=$2 ORDER BY start_date DESC LIMIT 50",
        u["company_id"], user["driver_id"]
    )
    return {"linked": bool(driver), "driver": driver, "trips": trips}


@driver_router.post("/trip/{trip_id}/status")
async def driver_trip_status(trip_id: str, body: Dict[str, str], u: dict = Depends(get_current_user)):
    if u["role"] != "driver":
        raise HTTPException(403, "Driver role required")
    user = await pgdb.find_one("users", {"id": u["user_id"], "company_id": u["company_id"]})
    allowed = {"planned", "in_transit", "delivered", "cancelled"}
    status = body.get("status")
    if status not in allowed or not user or not user.get("driver_id"):
        raise HTTPException(400, "Invalid driver status update")
    trip = await pgdb.find_one("trips", {"id": trip_id, "company_id": u["company_id"], "driver_id": user["driver_id"]})
    if not trip:
        raise HTTPException(404, "Trip not assigned to you")
    patch = {"status": status, "updated_at": now_iso()}
    if status == "in_transit" and not trip.get("actual_start_at"):
        patch["actual_start_at"] = now_iso()
    if status == "delivered":
        patch["actual_end_at"] = now_iso()
    row = await pgdb.update("trips", {"id": trip_id, "company_id": u["company_id"]}, patch)
    await write_audit(u, "driver.trip_status", "trip", trip_id, {"status": status})
    return row


public_router = APIRouter(prefix="/public", tags=["public-portal"])


@public_router.get("/share/{token}")
async def public_share(token: str):
    digest = hashlib.sha256(token.encode()).hexdigest()
    link = await pgdb.find_one("share_links", {"token_hash": digest})
    if not link:
        raise HTTPException(404, "Share link not found")
    try:
        if datetime.fromisoformat(link["expires_at"]) < datetime.now(timezone.utc):
            raise HTTPException(410, "Share link expired")
    except ValueError:
        raise HTTPException(410, "Share link expired")
    cid = link["company_id"]
    rtype = link["resource_type"]
    rid = link["resource_id"]
    if rtype == "trip":
        trip = await pgdb.find_one("trips", {"id": rid, "company_id": cid})
        if not trip: raise HTTPException(404, "Trip not found")
        truck = await pgdb.find_one("trucks", {"id": trip["truck_id"], "company_id": cid}) or {}
        company = await pgdb.find_one("companies", {"id": cid}) or {}
        return {"type": "trip", "company": {"name": company.get("name"), "phone": company.get("phone")}, "trip": {k: trip.get(k) for k in ("lr_number", "from_location", "to_location", "start_date", "end_date", "status", "goods", "weight_tons")}, "truck": {"reg_number": truck.get("reg_number")}}
    if rtype == "invoice":
        inv = await pgdb.find_one("invoices", {"id": rid, "company_id": cid})
        if not inv: raise HTTPException(404, "Invoice not found")
        customer = await pgdb.find_one("customers", {"id": inv["customer_id"], "company_id": cid}) or {}
        return {"type": "invoice", "invoice": {k: inv.get(k) for k in ("invoice_number", "issue_date", "due_date", "subtotal", "cgst", "sgst", "igst", "total", "amount_paid", "status", "items")}, "customer": {"name": customer.get("name")}}
    customer = await pgdb.find_one("customers", {"id": rid, "company_id": cid})
    if not customer: raise HTTPException(404, "Customer not found")
    return {"type": "customer", "customer": {k: customer.get(k) for k in ("name", "contact_person", "phone", "email", "gstin", "address")}}
