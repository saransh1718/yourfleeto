"""Deterministic fuel and mileage intelligence for YourFleetO.

All calculations are company-scoped and based only on stored fuel/trip/truck/driver
records. No LLM is used for the underlying numbers.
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


def _safe(a, b):
    return round(a / b, 2) if b else 0.0


async def _rows(company_id: str, table: str, order_by: str = "created_at DESC"):
    return await pgdb.find_all(table, {"company_id": company_id}, order_by=order_by, limit=5000)


async def build_fuel_intelligence(company_id: str) -> Dict[str, Any]:
    trucks, fuel, drivers, trips = await __import__("asyncio").gather(
        _rows(company_id, "trucks"),
        _rows(company_id, "fuel", "date ASC"),
        _rows(company_id, "drivers"),
        _rows(company_id, "trips", "start_date ASC"),
    )
    truck_map = {str(t.get("id")): t for t in trucks}
    driver_map = {str(d.get("id")): d for d in drivers}

    # Recompute observed km/L from odometer sequence for intelligence. This avoids
    # depending on a stale mileage value if an old fuel entry was edited/deleted.
    by_truck = defaultdict(list)
    for f in fuel:
        by_truck[str(f.get("truck_id"))].append(f)

    truck_rows: List[dict] = []
    anomaly_rows: List[dict] = []
    driver_rows = defaultdict(lambda: {"entries": 0, "liters": 0.0, "cost": 0.0})
    monthly = defaultdict(lambda: {"liters": 0.0, "cost": 0.0, "entries": 0})
    linked_trip_count = 0

    for tid, entries in by_truck.items():
        entries.sort(key=lambda x: (str(x.get("date") or ""), str(x.get("created_at") or ""), _num(x.get("odometer"))))
        liters = sum(_num(x.get("liters")) for x in entries)
        cost = sum(_num(x.get("total_cost")) for x in entries)
        mileages = []
        last_odo = None
        for f in entries:
            odo = _num(f.get("odometer"))
            ltr = _num(f.get("liters"))
            stored_mileage = _num(f.get("mileage"))
            observed = None
            if odo > 0 and last_odo is not None and odo > last_odo and ltr > 0:
                observed = (odo - last_odo) / ltr
            elif stored_mileage > 0:
                observed = stored_mileage

            if observed is not None and observed > 0:
                mileages.append(observed)
                if observed < 3 or observed > 12 or bool(f.get("anomaly")):
                    anomaly_rows.append({
                        "fuel_id": f.get("id"),
                        "truck_id": tid,
                        "registration": truck_map.get(tid, {}).get("reg_number") or "Unknown truck",
                        "date": f.get("date"),
                        "mileage": round(observed, 2),
                        "reason": "Outside expected 3–12 km/L range",
                    })
            elif bool(f.get("anomaly")):
                anomaly_rows.append({
                    "fuel_id": f.get("id"),
                    "truck_id": tid,
                    "registration": truck_map.get(tid, {}).get("reg_number") or "Unknown truck",
                    "date": f.get("date"),
                    "mileage": round(stored_mileage, 2) if stored_mileage else None,
                    "reason": "Flagged fuel anomaly",
                })

            if odo > 0:
                last_odo = odo
            did = f.get("driver_id")
            if did:
                driver_rows[str(did)]["entries"] += 1
                driver_rows[str(did)]["liters"] += ltr
                driver_rows[str(did)]["cost"] += _num(f.get("total_cost"))
            key = str(f.get("date") or "")[:7]
            if key:
                monthly[key]["liters"] += ltr
                monthly[key]["cost"] += _num(f.get("total_cost"))
                monthly[key]["entries"] += 1
            if f.get("trip_id"):
                linked_trip_count += 1

        avg_mileage = sum(mileages) / len(mileages) if mileages else 0
        truck_rows.append({
            "truck_id": truck_map.get(tid, {}).get("id", tid),
            "registration": truck_map.get(tid, {}).get("reg_number") or "Unknown truck",
            "status": truck_map.get(tid, {}).get("status"),
            "fuel_entries": len(entries),
            "liters": round(liters, 2),
            "fuel_cost": round(cost, 2),
            "average_mileage": round(avg_mileage, 2) if avg_mileage else None,
            "cost_per_liter": round(_safe(cost, liters), 2),
            "mileage_samples": len(mileages),
            "anomalies": sum(1 for a in anomaly_rows if a["truck_id"] == tid),
        })

    # Add truck-level deviation anomalies only when there are enough observations.
    for row in truck_rows:
        if row["average_mileage"] and row["mileage_samples"] >= 3:
            row["efficiency_band"] = "healthy" if 4 <= row["average_mileage"] <= 9 else "review"
        else:
            row["efficiency_band"] = "insufficient_data"

    drivers_out = []
    for did, x in driver_rows.items():
        d = driver_map.get(did, {})
        drivers_out.append({
            "driver_id": d.get("id", did),
            "driver": d.get("name") or "Unknown driver",
            "fuel_entries": x["entries"],
            "liters": round(x["liters"], 2),
            "fuel_cost": round(x["cost"], 2),
            "cost_per_entry": round(_safe(x["cost"], x["entries"]), 2),
        })

    truck_rows.sort(key=lambda x: x["fuel_cost"], reverse=True)
    drivers_out.sort(key=lambda x: x["fuel_cost"], reverse=True)
    monthly_out = [{"month": k, **{kk: round(vv, 2) if isinstance(vv, float) else vv for kk, vv in v.items()}}
                   for k, v in sorted(monthly.items())]

    total_liters = sum(x["liters"] for x in truck_rows)
    total_cost = sum(x["fuel_cost"] for x in truck_rows)
    total_distance = sum(_num(t.get("distance_km")) for t in trips if t.get("status") != "cancelled")
    linked_liters = sum(_num(f.get("liters")) for f in fuel if f.get("trip_id"))

    return {
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "summary": {
            "fuel_entries": len(fuel),
            "total_liters": round(total_liters, 2),
            "total_cost": round(total_cost, 2),
            "average_rate": round(_safe(total_cost, total_liters), 2),
            "trip_linked_entries": linked_trip_count,
            "trip_linked_liters": round(linked_liters, 2),
            "fleet_trip_distance_km": round(total_distance, 2),
            "fuel_cost_per_trip_km": round(_safe(total_cost, total_distance), 2),
            "anomalies": len(anomaly_rows),
        },
        "trucks": truck_rows,
        "drivers": drivers_out,
        "monthly": monthly_out,
        "anomalies": anomaly_rows[:100],
        "notes": [
            "Mileage intelligence uses consecutive odometer readings for the same truck (with fallback to recorded entry mileage).",
            "A mileage sample is flagged when it is below 3 km/L or above 12 km/L, matching the existing Fuel Log anomaly rule.",
            "Trip-linked fuel is counted from the actual fuel.trip_id relationship; it is not duplicated into another fuel ledger.",
            "Fuel cost per trip km uses recorded fleet trip distance and is a fleet-level indicator, not a fabricated truck allocation.",
        ],
    }
