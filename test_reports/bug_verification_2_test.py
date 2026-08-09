#!/usr/bin/env python3
"""Focused bug-verification tests for YourFleetAI deployment portability.

Scope: backend-only checks for Postgres/Supabase portability, env-var-only
configuration, and representative end-to-end API regressions after the
MongoDB -> PostgreSQL deployment-fix changes.
"""
import asyncio
import importlib.util
import json
import os
import re
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests


ROOT = Path("/app")
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
RESULTS_PATH = ROOT / "test_reports" / "bug_verification_2_results.json"
API = os.environ.get("TEST_API_BASE", "http://localhost:8001/api").rstrip("/")


class TestRun:
    def __init__(self):
        self.results = []
        self.context = {"api": API, "started_at": datetime.now(timezone.utc).isoformat()}

    def record(self, name, ok, detail=""):
        self.results.append({"name": name, "ok": bool(ok), "detail": detail})
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")

    def assert_true(self, name, condition, detail=""):
        self.record(name, condition, detail)
        if not condition:
            raise AssertionError(f"{name}: {detail}")

    def finish(self):
        passed = sum(1 for r in self.results if r["ok"])
        total = len(self.results)
        payload = {
            "summary": {"passed": passed, "total": total, "success_rate": (passed / total * 100) if total else 0},
            "context": self.context,
            "results": self.results,
        }
        RESULTS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"Wrote {RESULTS_PATH}")
        return passed == total


T = TestRun()


def req(method, path, *, token=None, expected=None, timeout=20, **kwargs):
    headers = kwargs.pop("headers", {}) or {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if "json" in kwargs:
        headers.setdefault("Content-Type", "application/json")
    r = requests.request(method, f"{API}{path}", headers=headers, timeout=timeout, **kwargs)
    if expected is not None and r.status_code not in ([expected] if isinstance(expected, int) else expected):
        raise AssertionError(f"{method} {path} expected {expected}, got {r.status_code}: {r.text[:500]}")
    return r


def static_portability_checks():
    # Health check confirms the supervisor-managed backend is reachable.
    r = req("GET", "/", expected=200)
    T.assert_true("backend health", r.json().get("message") == "Hello World", r.text)

    req_txt = (BACKEND / "requirements.txt").read_text(encoding="utf-8")
    first_line = req_txt.splitlines()[0].strip()
    T.assert_true(
        "requirements extra-index-url is first line",
        first_line == "--extra-index-url https://d33sy5i8bnduwe.cloudfront.net/simple/",
        first_line,
    )
    T.assert_true("requirements removed motor", "motor" not in req_txt.lower(), "motor absent")
    T.assert_true("requirements removed pymongo", "pymongo" not in req_txt.lower(), "pymongo absent")

    db_py = (BACKEND / "db.py").read_text(encoding="utf-8")
    T.assert_true("db.py reads DATABASE_URL via os.environ", 'os.environ["DATABASE_URL"]' in db_py, "DATABASE_URL required")
    T.assert_true("db.py enables SSL require for remote DSNs", 'ssl_mode = None if is_local else "require"' in db_py, "remote ssl=require")
    T.assert_true("db.py passes ssl to asyncpg", "ssl=ssl_mode" in db_py, "ssl arg present")
    T.assert_true("db.py uses Supabase-safe command timeout", "command_timeout=30" in db_py, "command_timeout present")
    T.assert_true("db.py disables statement cache for pooler", "statement_cache_size=0" in db_py, "statement_cache_size=0 present")

    auth_py = (BACKEND / "auth.py").read_text(encoding="utf-8")
    ai_py = (BACKEND / "ai_service.py").read_text(encoding="utf-8")
    T.assert_true("auth.py reads JWT_SECRET from env", 'os.environ["JWT_SECRET"]' in auth_py, "JWT_SECRET required")
    T.assert_true("ai_service.py reads EMERGENT_LLM_KEY from env", 'os.environ["EMERGENT_LLM_KEY"]' in ai_py, "EMERGENT_LLM_KEY required")

    backend_text = "\n".join(
        p.read_text(encoding="utf-8", errors="ignore")
        for p in BACKEND.rglob("*")
        if p.is_file() and p.suffix in {".py", ".txt", ".yaml", ".yml", ".sql"}
    )
    T.assert_true("backend code has no emergentagent preview URL", "emergentagent.com" not in backend_text and "preview.emergent" not in backend_text, "no backend preview URL")
    T.assert_true(
        "backend code has no Mongo client dependencies",
        not re.search(r"(^|\n)\s*(from\s+(motor|pymongo)|import\s+(motor|pymongo)|.*MongoClient)", backend_text, re.I),
        "no Mongo import/client usage",
    )

    # MONGO_URL can remain only in local .env compatibility files, not in executable backend code.
    executable_backend = "\n".join(
        p.read_text(encoding="utf-8", errors="ignore")
        for p in BACKEND.rglob("*.py")
        if "/__pycache__/" not in str(p)
    )
    T.assert_true("backend Python code has no MONGO_URL", "MONGO_URL" not in executable_backend, "MONGO_URL absent from Python code")

    api_js = (FRONTEND / "src" / "lib" / "api.js").read_text(encoding="utf-8")
    T.assert_true("frontend api.js uses REACT_APP_BACKEND_URL", "process.env.REACT_APP_BACKEND_URL" in api_js, "env-based backend URL")
    T.assert_true("frontend api.js has no hardcoded preview URL", "emergentagent.com" not in api_js and "preview.emergent" not in api_js, "no hardcoded preview URL")


async def _exercise_db_module(dsn):
    spec = importlib.util.spec_from_file_location(f"db_under_test_{uuid.uuid4().hex}", BACKEND / "db.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    captured = {}

    class FakeConn:
        async def execute(self, _sql):
            return "OK"

    class FakeAcquire:
        async def __aenter__(self):
            return FakeConn()

        async def __aexit__(self, exc_type, exc, tb):
            return False

    class FakePool:
        def acquire(self):
            return FakeAcquire()

    async def fake_create_pool(**kwargs):
        captured.update(kwargs)
        return FakePool()

    old_dsn = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = dsn
    module.asyncpg.create_pool = fake_create_pool
    try:
        await module.init_db()
    finally:
        if old_dsn is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = old_dsn
    return captured


def dynamic_env_checks():
    remote = asyncio.run(_exercise_db_module("postgresql://user:pass@aws-0-ap-south-1.pooler.supabase.com:6543/postgres"))
    local = asyncio.run(_exercise_db_module("postgresql://postgres:postgres@localhost:5432/yourfleetai"))
    T.assert_true("db.py sends ssl=require for non-localhost DATABASE_URL", remote.get("ssl") == "require", str(remote))
    T.assert_true("db.py disables SSL for localhost DATABASE_URL", local.get("ssl") is None, str(local))
    T.assert_true("db.py reads DSN from env during init", remote.get("dsn", "").startswith("postgresql://user:"), remote.get("dsn", ""))

    # Missing DATABASE_URL should fail immediately instead of falling back to a hardcoded host.
    spec = importlib.util.spec_from_file_location(f"db_missing_env_{uuid.uuid4().hex}", BACKEND / "db.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    old_dsn = os.environ.pop("DATABASE_URL", None)
    try:
        try:
            asyncio.run(module.init_db())
        except KeyError as e:
            T.record("db.py refuses to start without DATABASE_URL", str(e).strip("'") == "DATABASE_URL", "raised KeyError DATABASE_URL")
        else:
            T.record("db.py refuses to start without DATABASE_URL", False, "did not raise")
    finally:
        if old_dsn is not None:
            os.environ["DATABASE_URL"] = old_dsn


def register_company(prefix):
    email = f"{prefix}_{uuid.uuid4().hex[:10]}@example.com"
    password = "Test@12345"
    r = req(
        "POST",
        "/auth/register",
        expected=200,
        json={"company_name": f"QA {prefix}", "name": "QA Owner", "email": email, "password": password},
    )
    data = r.json()
    T.assert_true(f"register {prefix} returns token", bool(data.get("token")), email)
    r = req("POST", "/auth/login", expected=200, json={"email": email, "password": password})
    login_data = r.json()
    T.assert_true(f"login {prefix} works", login_data["user"]["email"] == email, email)
    r = req("GET", "/auth/me", token=login_data["token"], expected=200)
    T.assert_true(f"auth/me {prefix} works", r.json()["user"]["email"] == email, email)
    return {"email": email, "password": password, "token": login_data["token"], "company_id": login_data["company"]["id"]}


def create(token, endpoint, payload):
    r = req("POST", endpoint, token=token, expected=200, json=payload)
    return r.json()


def crud_lifecycle(token, endpoint, payload, update_payload, verify_key=None, verify_value=None):
    item = create(token, endpoint, payload)
    item_id = item["id"]
    listed = req("GET", endpoint, token=token, expected=200).json()
    T.assert_true(f"{endpoint} list includes created", any(x["id"] == item_id for x in listed), item_id)
    got = req("GET", f"{endpoint}/{item_id}", token=token, expected=200).json()
    T.assert_true(f"{endpoint} get created", got["id"] == item_id, item_id)
    upd = req("PUT", f"{endpoint}/{item_id}", token=token, expected=200, json=update_payload).json()
    if verify_key:
        T.assert_true(f"{endpoint} update works", upd.get(verify_key) == verify_value, f"{verify_key}={upd.get(verify_key)}")
    else:
        T.record(f"{endpoint} update works", True, item_id)
    req("DELETE", f"{endpoint}/{item_id}", token=token, expected=200)
    req("GET", f"{endpoint}/{item_id}", token=token, expected=404)
    T.record(f"{endpoint} delete hides item", True, item_id)


def api_regression_checks():
    # Demo seed data exists on the active Postgres DB.
    demo_login = req("POST", "/auth/login", expected=200, json={"email": "demo@yourfleetai.com", "password": "Demo@123"}).json()
    demo_token = demo_login["token"]
    T.assert_true("demo seed login works", demo_login["company"]["name"] == "Demo Transport Co.", demo_login["company"]["name"])
    demo_trucks = req("GET", "/trucks", token=demo_token, expected=200).json()
    T.assert_true("demo seed trucks exist", len(demo_trucks) >= 3, f"count={len(demo_trucks)}")

    tenant = register_company("tenant_a")
    token = tenant["token"]
    today = datetime.now(timezone.utc).date()
    today_s = today.isoformat()
    month = today_s[:7]
    past_due = (today - timedelta(days=40)).isoformat()
    soon = (today + timedelta(days=10)).isoformat()
    expired = (today - timedelta(days=3)).isoformat()

    # Controlled baseline data used for dashboard/accounting assertions.
    truck = create(token, "/trucks", {"reg_number": f"QA{uuid.uuid4().hex[:6].upper()}", "make": "Tata", "status": "active", "current_odometer": 1000})
    driver = create(token, "/drivers", {"name": "QA Driver", "phone": "+91-9000000000", "salary": 25000, "assigned_truck_id": truck["id"], "status": "active"})
    staff = create(token, "/staff", {"name": "QA Staff", "role": "dispatcher", "salary": 12000, "status": "active", "joining_date": today_s})
    customer = create(token, "/customers", {"name": "QA Customer", "contact_person": "Tester", "type": "customer"})
    contract = create(token, "/contracts", {"truck_id": truck["id"], "customer_id": customer["id"], "title": "QA Contract", "start_date": today_s, "monthly_amount": 50000, "investment": 1000})
    create(token, "/contract_payments", {"contract_id": contract["id"], "date": today_s, "amount": 5000, "mode": "bank"})
    create(token, "/maintenance", {"truck_id": truck["id"], "date": today_s, "type": "service", "description": "QA Service", "cost": 2000})
    create(token, "/fastag", {"truck_id": truck["id"], "date": today_s, "type": "toll", "amount": 800, "location": "QA Toll"})
    create(token, "/compliance", {"truck_id": truck["id"], "doc_type": "insurance", "number": "QA-INS", "expiry_date": soon})
    create(token, "/compliance", {"truck_id": truck["id"], "doc_type": "permit", "number": "QA-EXP", "expiry_date": expired})
    create(token, "/other_income", {"month": month, "date": today_s, "source": "QA Rent", "amount": 700})
    create(token, "/other_expense", {"month": month, "date": today_s, "category": "QA Admin", "amount": 300})

    # All 11 generic CRUD modules.
    crud_lifecycle(token, "/trucks", {"reg_number": f"CRUD{uuid.uuid4().hex[:4].upper()}"}, {"status": "idle"}, "status", "idle")
    crud_lifecycle(token, "/drivers", {"name": "CRUD Driver", "salary": 1000}, {"status": "inactive"}, "status", "inactive")
    crud_lifecycle(token, "/staff", {"name": "CRUD Staff", "role": "clerk", "salary": 1000}, {"status": "inactive"}, "status", "inactive")
    crud_lifecycle(token, "/maintenance", {"truck_id": truck["id"], "date": today_s, "type": "repair", "description": "CRUD Maint", "cost": 111}, {"cost": 222}, "cost", 222)
    crud_lifecycle(token, "/contracts", {"truck_id": truck["id"], "customer_id": customer["id"], "title": "CRUD Contract", "start_date": today_s, "monthly_amount": 1234}, {"status": "paused"}, "status", "paused")
    crud_lifecycle(token, "/contract_payments", {"contract_id": contract["id"], "date": today_s, "amount": 123, "mode": "upi"}, {"amount": 456}, "amount", 456)
    crud_lifecycle(token, "/fastag", {"truck_id": truck["id"], "date": today_s, "type": "recharge", "amount": 123}, {"amount": 456}, "amount", 456)
    crud_lifecycle(token, "/compliance", {"truck_id": truck["id"], "doc_type": "puc", "number": "CRUD", "expiry_date": soon}, {"number": "CRUD2"}, "number", "CRUD2")
    crud_lifecycle(token, "/customers", {"name": "CRUD Customer", "type": "broker"}, {"contact_person": "Updated"}, "contact_person", "Updated")
    crud_lifecycle(token, "/other_income", {"month": month, "date": today_s, "source": "CRUD", "amount": 10}, {"amount": 20}, "amount", 20)
    crud_lifecycle(token, "/other_expense", {"month": month, "date": today_s, "category": "CRUD", "amount": 10}, {"amount": 20}, "amount", 20)

    # Custom modules.
    trip = create(token, "/trips", {"truck_id": truck["id"], "driver_id": driver["id"], "customer_id": customer["id"], "from_location": "Mumbai", "to_location": "Delhi", "start_date": today_s, "distance_km": 1000, "freight_amount": 40000, "advance": 10000, "goods": "QA Goods"})
    T.assert_true("trips auto-generates LR number", trip["lr_number"].startswith(f"LR-{today.year}-"), trip["lr_number"])
    T.assert_true("trips calculates balance", trip["balance"] == 30000, str(trip["balance"]))
    lr_doc = req("GET", f"/trips/{trip['id']}/lr", token=token, expected=200).json()
    T.assert_true("trip LR document joins truck/customer/company", lr_doc["trip"]["id"] == trip["id"] and lr_doc["truck"]["id"] == truck["id"], "joined LR payload")

    fuel1 = create(token, "/fuel", {"truck_id": truck["id"], "driver_id": driver["id"], "date": today_s, "liters": 20, "rate_per_liter": 100, "odometer": 1000})
    fuel2 = create(token, "/fuel", {"truck_id": truck["id"], "driver_id": driver["id"], "date": today_s, "liters": 10, "rate_per_liter": 100, "odometer": 1060})
    fuel3 = create(token, "/fuel", {"truck_id": truck["id"], "driver_id": driver["id"], "date": today_s, "liters": 100, "rate_per_liter": 100, "odometer": 1070})
    T.assert_true("fuel computes total_cost", fuel1["total_cost"] == 2000, str(fuel1))
    T.assert_true("fuel computes mileage from prior entry", fuel2.get("mileage") == 6, str(fuel2))
    T.assert_true("fuel flags mileage anomaly", fuel3.get("anomaly") is True, str(fuel3))

    invoice = create(token, "/invoices", {"customer_id": customer["id"], "trip_id": trip["id"], "issue_date": today_s, "due_date": past_due, "items": [{"description": "Freight", "quantity": 1, "rate": 10000, "amount": 10000}], "interstate": False, "gst_rate": 5, "amount_paid": 1000, "status": "sent"})
    T.assert_true("invoice auto-number and GST total", invoice["invoice_number"].startswith(f"INV-{today.year}-") and invoice["cgst"] == 250 and invoice["sgst"] == 250 and invoice["total"] == 10500, str(invoice))
    aging = req("GET", "/invoices/aging/report", token=token, expected=200).json()
    T.assert_true("invoice aging report includes 60-day bucket", aging.get("60", 0) >= 9500, str(aging))

    dashboard = req("GET", "/dashboard/summary", token=token, expected=200).json()
    T.assert_true("dashboard truck/driver counts correct", dashboard["trucks_total"] == 1 and dashboard["trucks_active"] == 1 and dashboard["drivers_total"] == 1, str(dashboard))
    T.assert_true("dashboard revenue/fuel/receivables aggregates correct", dashboard["revenue_this_month"] == 40000 and dashboard["fuel_this_month"] == 13000 and dashboard["receivables_outstanding"] == 9500, str(dashboard))
    T.assert_true("dashboard compliance and low FASTag aggregates correct", len(dashboard["expiring_docs"]) == 1 and len(dashboard["expired_docs"]) == 1 and any(x["truck_id"] == truck["id"] for x in dashboard["low_fastag_trucks"]), str(dashboard))

    pnl = req("GET", f"/accounting/{month}", token=token, expected=200).json()
    T.assert_true("accounting income breakdown correct", pnl["income"]["trip_revenue"] == 40000 and pnl["income"]["contract_payments"] == 5000 and pnl["income"]["other_income"] == 700, str(pnl))
    expected_expense = 13000 + 2000 + 800 + 25000 + 12000 + 1000 + 300
    T.assert_true("accounting expense breakdown correct", pnl["expense"]["total"] == expected_expense, str(pnl))

    public_demo = req("GET", "/public/track/LR-2026-00001", expected=200).json()
    T.assert_true("public tracking works without auth", public_demo["lr_number"] == "LR-2026-00001" and public_demo["carrier"] == "Demo Transport Co.", str(public_demo))

    # Multi-tenant isolation: tenant B cannot list/get tenant A's truck.
    tenant_b = register_company("tenant_b")
    b_trucks = req("GET", "/trucks", token=tenant_b["token"], expected=200).json()
    T.assert_true("tenant B starts isolated from tenant A truck", not any(x["id"] == truck["id"] for x in b_trucks), str(b_trucks))
    req("GET", f"/trucks/{truck['id']}", token=tenant_b["token"], expected=404)
    T.record("tenant B cannot fetch tenant A truck by id", True, truck["id"])

    # AI endpoints: two are deterministic DB analytics, two exercise external LLM integration.
    profitability = req("GET", "/ai/truck_profitability", token=token, expected=200).json()
    T.assert_true("AI truck_profitability works", len(profitability) == 1 and profitability[0]["truck_id"] == truck["id"] and "profit_per_km" in profitability[0], str(profitability))
    anomalies = req("GET", "/ai/fuel_anomalies", token=token, expected=200).json()
    T.assert_true("AI fuel_anomalies works", any(x["id"] == fuel3["id"] for x in anomalies), str(anomalies))

    for name, method, path, kwargs, key in [
        ("AI monthly_summary Claude works", "POST", "/ai/monthly_summary", {}, "summary"),
        ("AI quick_alert Gemini works", "POST", "/ai/quick_alert", {"json": {"prompt": "One short fuel saving tip?"}}, "answer"),
    ]:
        try:
            r = req(method, path, token=token, expected=200, timeout=90, **kwargs)
            data = r.json()
            T.assert_true(name, isinstance(data.get(key), str) and len(data[key]) > 5, data.get(key, "")[:120])
        except Exception as e:
            T.record(name, False, str(e))


def main():
    try:
        static_portability_checks()
        dynamic_env_checks()
        api_regression_checks()
    except Exception as e:
        T.record("test runner fatal", False, repr(e))
    ok = T.finish()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()