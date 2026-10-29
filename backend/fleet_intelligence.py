"""Deterministic proactive fleet intelligence for YourFleetO.
All findings are calculated from company-scoped database records; an LLM may
summarise these findings but does not decide the underlying facts.
"""
from __future__ import annotations
from datetime import date, datetime, timedelta
from typing import Any, Dict, List
import db as pgdb


def _today() -> date:
    return datetime.utcnow().date()


def _parse_date(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except Exception:
        return None


def _money(v):
    try:
        return round(float(v or 0), 2)
    except Exception:
        return 0.0


def _issue(severity, category, title, details, **extra):
    return {"severity": severity, "category": category, "title": title, "details": details, **extra}


async def build_fleet_intelligence(company_id: str) -> Dict[str, Any]:
    """Return deterministic fleet risks, metrics and priorities."""
    today = _today()
    soon = today + timedelta(days=30)

    tables = await _load(company_id)
    trucks = tables["trucks"]
    drivers = tables["drivers"]
    compliance = tables["compliance"]
    invoices = tables["invoices"]
    fuel = tables["fuel"]
    maintenance = tables["maintenance"]
    fastag = tables["fastag"]
    trips = tables["trips"]

    truck_map = {str(t.get("id")): t for t in trucks}
    issues: List[Dict[str, Any]] = []

    # Compliance and licence risk.
    for d in compliance:
        expiry = _parse_date(d.get("expiry_date"))
        if not expiry:
            continue
        target = truck_map.get(str(d.get("truck_id")), {})
        target_name = target.get("reg_number") or "Fleet record"
        doc = str(d.get("doc_type") or "document").replace("_", " ").title()
        days = (expiry - today).days
        if days < 0:
            issues.append(_issue("critical", "compliance", f"{doc} expired", f"{target_name}: expired {abs(days)} day(s) ago on {expiry.isoformat()}.", truck_id=d.get("truck_id"), truck_reg=target.get("reg_number"), document_type=d.get("doc_type"), expiry_date=expiry.isoformat(), days_overdue=abs(days)))
        elif days <= 7:
            issues.append(_issue("important", "compliance", f"{doc} expires within 7 days", f"{target_name}: expires on {expiry.isoformat()} ({days} day(s) remaining).", truck_id=d.get("truck_id"), truck_reg=target.get("reg_number"), document_type=d.get("doc_type"), expiry_date=expiry.isoformat(), days_remaining=days))
        elif expiry <= soon:
            issues.append(_issue("warning", "compliance", f"{doc} expires soon", f"{target_name}: expires on {expiry.isoformat()} ({days} day(s) remaining).", truck_id=d.get("truck_id"), truck_reg=target.get("reg_number"), document_type=d.get("doc_type"), expiry_date=expiry.isoformat(), days_remaining=days))

    for driver in drivers:
        expiry = _parse_date(driver.get("license_expiry"))
        if not expiry:
            continue
        days = (expiry - today).days
        if days < 0 or days <= 30:
            sev = "critical" if days < 0 else ("important" if days <= 7 else "warning")
            state = f"expired {abs(days)} day(s) ago" if days < 0 else f"expires in {days} day(s)"
            issues.append(_issue(sev, "driver", "Driver licence attention required", f"{driver.get('name') or 'Driver'}: licence {state} ({expiry.isoformat()}).", driver_id=driver.get("id"), expiry_date=expiry.isoformat()))

    # Operational status.
    for truck in trucks:
        status = truck.get("status")
        if status == "idle":
            issues.append(_issue("warning", "operations", "Truck is idle", f"{truck.get('reg_number')}: currently marked idle.", truck_id=truck.get("id"), truck_reg=truck.get("reg_number")))
        elif status == "in_maintenance":
            issues.append(_issue("important", "operations", "Truck under maintenance", f"{truck.get('reg_number')}: currently unavailable due to maintenance.", truck_id=truck.get("id"), truck_reg=truck.get("reg_number")))

    # Receivables.
    for inv in invoices:
        due = _parse_date(inv.get("due_date"))
        outstanding = max(0.0, _money(inv.get("total")) - _money(inv.get("amount_paid")))
        if outstanding <= 0:
            continue
        overdue = (today - due).days if due else 0
        if str(inv.get("status", "")).lower() == "overdue" or (due and due < today):
            issues.append(_issue("important", "finance", "Invoice overdue", f"Invoice {inv.get('invoice_number') or inv.get('id')}: ₹{outstanding:,.2f} outstanding" + (f", overdue by {overdue} day(s)." if overdue > 0 else "."), invoice_id=inv.get("id"), amount=outstanding, due_date=due.isoformat() if due else None))

    # Fuel anomalies already calculated by existing application logic.
    anomalies = [f for f in fuel if f.get("anomaly")]
    for entry in anomalies[-20:]:
        truck = truck_map.get(str(entry.get("truck_id")), {})
        issues.append(_issue("important", "fuel", "Fuel anomaly detected", f"{truck.get('reg_number') or 'Truck'}: recorded mileage {entry.get('mileage')} km/L on {entry.get('date') or 'unknown date'}.", truck_id=entry.get("truck_id"), truck_reg=truck.get("reg_number"), fuel_entry_id=entry.get("id"), mileage=entry.get("mileage")))

    # Maintenance concentration: only flag if a truck's maintenance is materially above the fleet average.
    costs = {}
    for m in maintenance:
        costs[m.get("truck_id")] = costs.get(m.get("truck_id"), 0.0) + _money(m.get("cost"))
    if costs:
        average = sum(costs.values()) / max(1, len(costs))
        threshold = max(average * 1.75, 10000.0)
        for truck_id, total in costs.items():
            if total >= threshold:
                truck = truck_map.get(str(truck_id), {})
                issues.append(_issue("warning", "maintenance", "High maintenance expenditure", f"{truck.get('reg_number') or 'Truck'} has recorded maintenance cost of ₹{total:,.2f}, above the current fleet baseline.", truck_id=truck_id, truck_reg=truck.get("reg_number"), maintenance_cost=round(total, 2)))

    # FASTag running balance from recharge - toll records.
    balances = {}
    for e in fastag:
        tid = e.get("truck_id")
        amount = _money(e.get("amount"))
        balances[tid] = balances.get(tid, 0.0) + (amount if e.get("type") == "recharge" else -amount)
    for tid, balance in balances.items():
        if balance < 500:
            truck = truck_map.get(str(tid), {})
            issues.append(_issue("warning" if balance >= 0 else "important", "fastag", "Low FASTag balance", f"{truck.get('reg_number') or 'Truck'} has an estimated FASTag balance of ₹{balance:,.2f} based on recorded recharges and tolls.", truck_id=tid, truck_reg=truck.get("reg_number"), estimated_balance=round(balance, 2)))

    rank = {"critical": 0, "important": 1, "warning": 2, "info": 3}
    issues.sort(key=lambda x: (rank.get(x["severity"], 9), x["category"], x["title"]))
    counts = {k: sum(1 for i in issues if i["severity"] == k) for k in ("critical", "important", "warning", "info")}
    counts["warnings"] = counts["warning"]
    penalty = counts["critical"] * 18 + counts["important"] * 8 + counts["warning"] * 3
    health_score = max(0, min(100, 100 - penalty))

    metrics = {
        "total_trucks": len(trucks),
        "active_trucks": sum(1 for t in trucks if t.get("status") == "active"),
        "idle_trucks": sum(1 for t in trucks if t.get("status") == "idle"),
        "trucks_in_maintenance": sum(1 for t in trucks if t.get("status") == "in_maintenance"),
        "active_trips": sum(1 for t in trips if t.get("status") == "in_transit"),
        "outstanding_invoices": round(sum(max(0.0, _money(i.get("total")) - _money(i.get("amount_paid"))) for i in invoices if i.get("status") != "paid"), 2),
        "fuel_anomalies": len(anomalies),
    }

    return {
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "health_score": health_score,
        "summary": counts,
        "metrics": metrics,
        "issues": issues,
        "top_priorities": issues[:10],
    }


async def _load(company_id: str) -> Dict[str, List[dict]]:
    names = ["trucks", "drivers", "compliance", "invoices", "fuel", "maintenance", "fastag", "trips"]
    results = await __import__("asyncio").gather(*[pgdb.find_all(name, {"company_id": company_id}, limit=5000) for name in names])
    return dict(zip(names, results))
