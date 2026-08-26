"""Deterministic fleet performance analytics for YourFleetO.
Point 2: converts company-scoped operational records into structured,
cross-module intelligence. Gemini may explain these results, but it does not
calculate the underlying business facts.
"""
from __future__ import annotations
from collections import defaultdict
from datetime import date, datetime
from typing import Any, Dict, List
import db as pgdb


def _num(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _day(v: Any):
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except Exception:
        return None


def _iso(d):
    return d.isoformat() if isinstance(d, date) else None


def _safe_div(a, b):
    return round(a / b, 4) if b else 0.0


def _period_key(v: Any):
    d = _day(v)
    return d.strftime("%Y-%m") if d else None


async def _load(company_id: str) -> Dict[str, List[dict]]:
    async def rows(table, order_by="created_at DESC"):
        return await pgdb.find_all(table, {"company_id": company_id}, order_by=order_by, limit=2000)
    return {
        "trucks": await rows("trucks"),
        "drivers": await rows("drivers"),
        "trips": await rows("trips", "start_date DESC"),
        "fuel": await rows("fuel", "date DESC"),
        "maintenance": await rows("maintenance", "date DESC"),
        "customers": await rows("customers"),
        "invoices": await rows("invoices", "issue_date DESC"),
        "income": await rows("other_income", "date DESC"),
        "expenses": await rows("other_expense", "date DESC"),
        "compliance": await rows("compliance", "expiry_date ASC"),
        "fastag": await rows("fastag", "date DESC"),
    }


def _truck_rows(data: Dict[str, List[dict]]) -> List[dict]:
    trucks = data["trucks"]
    trips_by = defaultdict(list)
    fuel_by = defaultdict(list)
    maint_by = defaultdict(list)
    docs_by = defaultdict(list)
    fastag_by = defaultdict(list)

    for x in data["trips"]: trips_by[str(x.get("truck_id"))].append(x)
    for x in data["fuel"]: fuel_by[str(x.get("truck_id"))].append(x)
    for x in data["maintenance"]: maint_by[str(x.get("truck_id"))].append(x)
    for x in data["compliance"]: docs_by[str(x.get("truck_id"))].append(x)
    for x in data["fastag"]: fastag_by[str(x.get("truck_id"))].append(x)

    today = datetime.utcnow().date()
    out = []
    for t in trucks:
        tid = str(t.get("id"))
        trips = trips_by[tid]
        fuel = fuel_by[tid]
        maint = maint_by[tid]
        docs = docs_by[tid]
        revenue = sum(_num(x.get("freight_amount")) for x in trips if x.get("status") != "cancelled")
        distance = sum(_num(x.get("distance_km")) for x in trips if x.get("status") != "cancelled")
        fuel_cost = sum(_num(x.get("total_cost")) for x in fuel)
        maintenance_cost = sum(_num(x.get("cost")) for x in maint)
        fastag_net = sum(_num(x.get("amount")) if str(x.get("type")).lower() == "recharge" else -_num(x.get("amount")) for x in fastag_by[tid])
        total_cost = fuel_cost + maintenance_cost + max(0.0, -fastag_net)
        profit = revenue - total_cost
        expired = 0
        expiring = 0
        for doc in docs:
            d = _day(doc.get("expiry_date"))
            if d:
                if d < today: expired += 1
                elif (d - today).days <= 30: expiring += 1
        mileages = [_num(x.get("mileage")) for x in fuel if _num(x.get("mileage")) > 0]
        anomalies = sum(1 for x in fuel if x.get("anomaly"))
        out.append({
            "truck_id": t.get("id"),
            "registration": t.get("reg_number"),
            "status": t.get("status"),
            "trip_count": len(trips),
            "completed_trips": sum(1 for x in trips if x.get("status") == "delivered"),
            "revenue": round(revenue, 2),
            "distance_km": round(distance, 2),
            "fuel_cost": round(fuel_cost, 2),
            "maintenance_cost": round(maintenance_cost, 2),
            "fastag_net": round(fastag_net, 2),
            "total_operating_cost": round(total_cost, 2),
            "estimated_profit": round(profit, 2),
            "revenue_per_km": round(_safe_div(revenue, distance), 2),
            "cost_per_km": round(_safe_div(total_cost, distance), 2),
            "profit_per_km": round(_safe_div(profit, distance), 2),
            "profit_margin_pct": round(_safe_div(profit * 100, revenue), 2),
            "average_mileage": round(sum(mileages)/len(mileages), 2) if mileages else None,
            "fuel_anomalies": anomalies,
            "expired_documents": expired,
            "expiring_documents": expiring,
        })
    return out


def _customer_rows(data: Dict[str, List[dict]]) -> List[dict]:
    trips_by = defaultdict(list)
    inv_by = defaultdict(list)
    for x in data["trips"]:
        if x.get("customer_id"): trips_by[str(x["customer_id"])].append(x)
    for x in data["invoices"]:
        if x.get("customer_id"): inv_by[str(x["customer_id"])].append(x)
    rows = []
    seen = {str(x.get("id")) for x in data["customers"]}
    for c in data["customers"]:
        cid = str(c.get("id"))
        trips, invs = trips_by[cid], inv_by[cid]
        revenue = sum(_num(x.get("freight_amount")) for x in trips if x.get("status") != "cancelled")
        billed = sum(_num(x.get("total")) for x in invs)
        paid = sum(_num(x.get("amount_paid")) for x in invs)
        rows.append({
            "customer_id": c.get("id"), "customer": c.get("name") or "Unnamed customer",
            "trip_count": len(trips), "trip_revenue": round(revenue, 2),
            "invoice_total": round(billed, 2), "amount_paid": round(paid, 2),
            "outstanding": round(max(0, billed-paid), 2),
        })
    # Do not silently drop orphan customer ids in historical data.
    for cid, trips in trips_by.items():
        if cid not in seen:
            revenue = sum(_num(x.get("freight_amount")) for x in trips if x.get("status") != "cancelled")
            rows.append({"customer_id": cid, "customer": "Unknown/removed customer",
                         "trip_count": len(trips), "trip_revenue": round(revenue,2),
                         "invoice_total": 0.0, "amount_paid": 0.0, "outstanding": 0.0})
    return rows


def _driver_rows(data: Dict[str, List[dict]]) -> List[dict]:
    trips_by = defaultdict(list)
    for x in data["trips"]:
        if x.get("driver_id"): trips_by[str(x["driver_id"])].append(x)
    truck_map = {str(x.get("id")): x.get("reg_number") for x in data["trucks"]}
    out = []
    for d in data["drivers"]:
        trips = trips_by[str(d.get("id"))]
        revenue = sum(_num(x.get("freight_amount")) for x in trips if x.get("status") != "cancelled")
        distance = sum(_num(x.get("distance_km")) for x in trips if x.get("status") != "cancelled")
        out.append({
            "driver_id": d.get("id"), "driver": d.get("name") or "Unnamed driver",
            "status": d.get("status"),
            "assigned_truck": truck_map.get(str(d.get("assigned_truck_id"))),
            "trip_count": len(trips),
            "completed_trips": sum(1 for x in trips if x.get("status") == "delivered"),
            "revenue_contribution": round(revenue, 2),
            "distance_km": round(distance, 2),
            "revenue_per_trip": round(_safe_div(revenue, len(trips)), 2),
        })
    return out


async def build_fleet_analytics(company_id: str) -> Dict[str, Any]:
    data = await _load(company_id)
    truck_rows = _truck_rows(data)
    customer_rows = _customer_rows(data)
    driver_rows = _driver_rows(data)

    revenue = sum(x["revenue"] for x in truck_rows)
    fuel_cost = sum(x["fuel_cost"] for x in truck_rows)
    maintenance_cost = sum(x["maintenance_cost"] for x in truck_rows)
    other_expenses = sum(_num(x.get("amount")) for x in data["expenses"])
    other_income = sum(_num(x.get("amount")) for x in data["income"])
    distance = sum(x["distance_km"] for x in truck_rows)
    operating_cost = fuel_cost + maintenance_cost + other_expenses
    estimated_profit = revenue + other_income - operating_cost
    outstanding = sum(x["outstanding"] for x in customer_rows)

    def top(rows, key, reverse=True, n=10):
        return sorted(rows, key=lambda x: (x.get(key) is not None, x.get(key, 0)), reverse=reverse)[:n]

    return {
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "fleet_financials": {
            "trip_revenue": round(revenue,2),
            "other_income": round(other_income,2),
            "fuel_cost": round(fuel_cost,2),
            "maintenance_cost": round(maintenance_cost,2),
            "other_expenses": round(other_expenses,2),
            "estimated_operating_profit": round(estimated_profit,2),
            "distance_km": round(distance,2),
            "revenue_per_km": round(_safe_div(revenue,distance),2),
            "cost_per_km": round(_safe_div(operating_cost,distance),2),
            "profit_per_km": round(_safe_div(estimated_profit,distance),2),
            "receivables": round(outstanding,2),
        },
        "trucks": truck_rows,
        "drivers": driver_rows,
        "customers": customer_rows,
        "leaders": {
            "highest_revenue_trucks": top(truck_rows,"revenue"),
            "highest_profit_trucks": top(truck_rows,"estimated_profit"),
            "highest_cost_trucks": top(truck_rows,"total_operating_cost"),
            "lowest_profit_trucks": top(truck_rows,"estimated_profit",reverse=False),
            "top_customers_by_revenue": top(customer_rows,"trip_revenue"),
            "highest_outstanding_customers": top(customer_rows,"outstanding"),
            "top_drivers_by_revenue": top(driver_rows,"revenue_contribution"),
        },
        "data_coverage": {
            "trucks": len(data["trucks"]), "drivers": len(data["drivers"]),
            "trips": len(data["trips"]), "fuel_entries": len(data["fuel"]),
            "maintenance_entries": len(data["maintenance"]),
            "customers": len(data["customers"]), "invoices": len(data["invoices"]),
        },
        "notes": [
            "Financial analytics are based only on records stored in YourFleetO.",
            "Truck profit currently includes recorded trip revenue, fuel and maintenance costs, plus recorded FASTag deductions where available.",
            "Other company expenses are included at fleet level but are not allocated to individual trucks.",
        ],
    }


def analytics_for_prompt(analytics: Dict[str, Any], prompt: str) -> Dict[str, Any]:
    """Return a bounded, relevant analytics payload for AI explanations."""
    p = (prompt or "").lower()
    if any(x in p for x in ("customer", "client", "outstanding", "receivable")):
        return {"fleet_financials": analytics["fleet_financials"],
                "customers": analytics["customers"][:20],
                "leaders": {k:v for k,v in analytics["leaders"].items() if "customer" in k}}
    if any(x in p for x in ("driver", "drivers")):
        return {"drivers": analytics["drivers"][:30],
                "leaders": {"top_drivers_by_revenue": analytics["leaders"]["top_drivers_by_revenue"]}}
    if any(x in p for x in ("truck", "vehicle", "fleet performance", "profitable", "profitability", "cost")):
        return {"fleet_financials": analytics["fleet_financials"],
                "trucks": analytics["trucks"][:100],
                "leaders": analytics["leaders"]}
    return {"fleet_financials": analytics["fleet_financials"], "leaders": analytics["leaders"],
            "data_coverage": analytics["data_coverage"]}
