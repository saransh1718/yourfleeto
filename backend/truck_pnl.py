"""Deterministic truck-level P&L calculations for YourFleetAI."""
from typing import Any, Dict, List, Optional


async def _sum(db, sql: str, *args) -> float:
    return float(await db.raw_fetchval(sql, *args) or 0)


async def build_truck_pnl(db, company_id: str, month: str, truck_id: Optional[str] = None) -> Dict[str, Any]:
    like = f"{month}%"
    if truck_id:
        trucks = await db.find_all("trucks", {"company_id": company_id, "id": truck_id})
    else:
        trucks = await db.find_all("trucks", {"company_id": company_id}, order_by="reg_number ASC")

    rows: List[Dict[str, Any]] = []
    for truck in trucks:
        tid = truck["id"]
        revenue = await _sum(db, "SELECT COALESCE(SUM(freight_amount),0) FROM trips WHERE company_id=$1 AND truck_id=$2 AND start_date LIKE $3", company_id, tid, like)
        trip_count = int(await db.raw_fetchval("SELECT COUNT(*) FROM trips WHERE company_id=$1 AND truck_id=$2 AND start_date LIKE $3 AND status <> 'cancelled'", company_id, tid, like) or 0)
        distance = await _sum(db, "SELECT COALESCE(SUM(distance_km),0) FROM trips WHERE company_id=$1 AND truck_id=$2 AND start_date LIKE $3 AND status <> 'cancelled'", company_id, tid, like)
        fuel = await _sum(db, "SELECT COALESCE(SUM(total_cost),0) FROM fuel WHERE company_id=$1 AND truck_id=$2 AND date LIKE $3", company_id, tid, like)
        maintenance = await _sum(db, "SELECT COALESCE(SUM(cost),0) FROM maintenance WHERE company_id=$1 AND truck_id=$2 AND date LIKE $3", company_id, tid, like)
        toll = await _sum(db, "SELECT COALESCE(SUM(amount),0) FROM fastag WHERE company_id=$1 AND truck_id=$2 AND date LIKE $3 AND type='toll'", company_id, tid, like)
        trip_expenses = await _sum(db, "SELECT COALESCE(SUM(amount),0) FROM trip_expenses te JOIN trips t ON t.id=te.trip_id AND t.company_id=te.company_id WHERE te.company_id=$1 AND t.truck_id=$2 AND te.date LIKE $3", company_id, tid, like)
        contract_revenue = await _sum(db, "SELECT COALESCE(SUM(cp.amount),0) FROM contract_payments cp JOIN contracts c ON c.id=cp.contract_id AND c.company_id=cp.company_id WHERE cp.company_id=$1 AND c.truck_id=$2 AND cp.date LIKE $3", company_id, tid, like)
        contract_investment = await _sum(db, "SELECT COALESCE(SUM(investment),0) FROM contracts WHERE company_id=$1 AND truck_id=$2 AND start_date LIKE $3", company_id, tid, like)

        driver = None
        driver_salary = 0.0
        if truck.get("id"):
            drows = await db.raw_fetch("SELECT id, name, salary FROM drivers WHERE company_id=$1 AND assigned_truck_id=$2 AND status='active' ORDER BY created_at DESC LIMIT 1", company_id, tid)
            if drows:
                driver = drows[0]
                driver_salary = float(driver.get("salary") or 0)

        operating_revenue = revenue + contract_revenue
        operating_expense = fuel + maintenance + toll + trip_expenses + driver_salary
        operating_profit = operating_revenue - operating_expense
        total_cost = operating_expense + contract_investment
        net_after_investment = operating_revenue - total_cost
        rows.append({
            "truck": {"id": tid, "reg_number": truck.get("reg_number"), "make": truck.get("make"), "model": truck.get("model"), "status": truck.get("status"), "ownership": truck.get("ownership")},
            "driver": driver,
            "trip_count": trip_count,
            "distance_km": round(distance, 2),
            "revenue": round(revenue, 2),
            "contract_revenue": round(contract_revenue, 2),
            "total_revenue": round(operating_revenue, 2),
            "fuel": round(fuel, 2),
            "maintenance": round(maintenance, 2),
            "toll": round(toll, 2),
            "trip_expenses": round(trip_expenses, 2),
            "driver_salary": round(driver_salary, 2),
            "contract_investment": round(contract_investment, 2),
            "operating_expense": round(operating_expense, 2),
            "total_cost": round(total_cost, 2),
            "operating_profit": round(operating_profit, 2),
            "net_after_investment": round(net_after_investment, 2),
            "revenue_per_km": round(operating_revenue / distance, 2) if distance > 0 else 0,
            "cost_per_km": round(operating_expense / distance, 2) if distance > 0 else 0,
            "profit_per_km": round(operating_profit / distance, 2) if distance > 0 else 0,
            "margin_pct": round((operating_profit / operating_revenue) * 100, 1) if operating_revenue else 0,
        })

    totals = {}
    for key in ["trip_count", "distance_km", "revenue", "contract_revenue", "total_revenue", "fuel", "maintenance", "toll", "trip_expenses", "driver_salary", "contract_investment", "operating_expense", "total_cost", "operating_profit", "net_after_investment"]:
        totals[key] = round(sum(float(r.get(key) or 0) for r in rows), 2)
    totals["revenue_per_km"] = round(totals["total_revenue"] / totals["distance_km"], 2) if totals["distance_km"] else 0
    totals["cost_per_km"] = round(totals["operating_expense"] / totals["distance_km"], 2) if totals["distance_km"] else 0
    totals["profit_per_km"] = round(totals["operating_profit"] / totals["distance_km"], 2) if totals["distance_km"] else 0
    totals["margin_pct"] = round((totals["operating_profit"] / totals["total_revenue"]) * 100, 1) if totals["total_revenue"] else 0

    selected = rows[0] if truck_id and rows else None
    return {
        "month": month,
        "truck_id": truck_id,
        "rows": rows,
        "selected": selected,
        "totals": totals,
        "notes": [
            "Trip freight is used as trip revenue to avoid double-counting invoice payments.",
            "Contract payments are attributed to the truck on the linked contract.",
            "Fuel, maintenance, FASTag tolls and trip expenses are attributed using their actual truck/trip relationships.",
            "Driver salary is attributed to the active driver assigned to the truck; trip allowances remain in trip expenses and are not duplicated.",
            "Unallocated company-level expenses are not artificially assigned to a truck.",
            "Contract investment is shown separately from operating expenses and included in net-after-investment.",
        ],
    }
