"""Deterministic truck-level P&L calculations for YourFleetAI."""
import asyncio
from typing import Any, Dict, List, Optional


async def build_truck_pnl(db, company_id: str, month: str, truck_id: Optional[str] = None) -> Dict[str, Any]:
    """Compute per-truck monthly P&L using grouped queries in parallel (no N+1)."""
    like = f"{month}%"
    truck_filter = {"company_id": company_id, "id": truck_id} if truck_id else {"company_id": company_id}

    trucks, trip_rows, fuel_rows, maint_rows, toll_rows, trip_exp_rows, contract_rev_rows, contract_inv_rows, driver_rows = await asyncio.gather(
        db.find_all("trucks", truck_filter, order_by="reg_number ASC"),
        db.raw_fetch(
            """
            SELECT truck_id,
                   COALESCE(SUM(freight_amount),0) AS revenue,
                   COUNT(*) FILTER (WHERE status <> 'cancelled') AS trip_count,
                   COALESCE(SUM(CASE WHEN status <> 'cancelled' THEN distance_km ELSE 0 END),0) AS distance_km
            FROM trips
            WHERE company_id=$1 AND start_date LIKE $2
            GROUP BY truck_id
            """,
            company_id, like,
        ),
        db.raw_fetch(
            "SELECT truck_id, COALESCE(SUM(total_cost),0) AS fuel FROM fuel WHERE company_id=$1 AND date LIKE $2 GROUP BY truck_id",
            company_id, like,
        ),
        db.raw_fetch(
            "SELECT truck_id, COALESCE(SUM(cost),0) AS maintenance FROM maintenance WHERE company_id=$1 AND date LIKE $2 GROUP BY truck_id",
            company_id, like,
        ),
        db.raw_fetch(
            "SELECT truck_id, COALESCE(SUM(amount),0) AS toll FROM fastag WHERE company_id=$1 AND date LIKE $2 AND type='toll' GROUP BY truck_id",
            company_id, like,
        ),
        db.raw_fetch(
            """
            SELECT t.truck_id, COALESCE(SUM(te.amount),0) AS trip_expenses
            FROM trip_expenses te
            JOIN trips t ON t.id=te.trip_id AND t.company_id=te.company_id
            WHERE te.company_id=$1 AND te.date LIKE $2
            GROUP BY t.truck_id
            """,
            company_id, like,
        ),
        db.raw_fetch(
            """
            SELECT c.truck_id, COALESCE(SUM(cp.amount),0) AS contract_revenue
            FROM contract_payments cp
            JOIN contracts c ON c.id=cp.contract_id AND c.company_id=cp.company_id
            WHERE cp.company_id=$1 AND cp.date LIKE $2
            GROUP BY c.truck_id
            """,
            company_id, like,
        ),
        db.raw_fetch(
            "SELECT truck_id, COALESCE(SUM(investment),0) AS contract_investment FROM contracts WHERE company_id=$1 AND start_date LIKE $2 GROUP BY truck_id",
            company_id, like,
        ),
        db.raw_fetch(
            "SELECT id, name, salary, assigned_truck_id FROM drivers WHERE company_id=$1 AND status='active' AND assigned_truck_id IS NOT NULL ORDER BY created_at DESC",
            company_id,
        ),
    )

    trip_map = {r["truck_id"]: r for r in trip_rows}
    fuel_map = {r["truck_id"]: float(r["fuel"] or 0) for r in fuel_rows}
    maint_map = {r["truck_id"]: float(r["maintenance"] or 0) for r in maint_rows}
    toll_map = {r["truck_id"]: float(r["toll"] or 0) for r in toll_rows}
    trip_exp_map = {r["truck_id"]: float(r["trip_expenses"] or 0) for r in trip_exp_rows}
    contract_rev_map = {r["truck_id"]: float(r["contract_revenue"] or 0) for r in contract_rev_rows}
    contract_inv_map = {r["truck_id"]: float(r["contract_investment"] or 0) for r in contract_inv_rows}
    driver_map: Dict[str, dict] = {}
    for d in driver_rows:
        tid = d.get("assigned_truck_id")
        if tid and tid not in driver_map:
            driver_map[tid] = {"id": d["id"], "name": d["name"], "salary": d["salary"]}

    rows: List[Dict[str, Any]] = []
    for truck in trucks:
        tid = truck["id"]
        tr = trip_map.get(tid) or {}
        revenue = float(tr.get("revenue") or 0)
        trip_count = int(tr.get("trip_count") or 0)
        distance = float(tr.get("distance_km") or 0)
        fuel = fuel_map.get(tid, 0.0)
        maintenance = maint_map.get(tid, 0.0)
        toll = toll_map.get(tid, 0.0)
        trip_expenses = trip_exp_map.get(tid, 0.0)
        contract_revenue = contract_rev_map.get(tid, 0.0)
        contract_investment = contract_inv_map.get(tid, 0.0)
        driver = driver_map.get(tid)
        driver_salary = float(driver.get("salary") or 0) if driver else 0.0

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
            "Driver salary is attributed to the active driver assigned to the truck; unassigned drivers remain in company-level Accounting payroll.",
            "Unallocated company-level expenses are not artificially assigned to a truck.",
            "Contract investment is shown separately from operating expenses and included in net-after-investment.",
        ],
    }
