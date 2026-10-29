"""Point 4: deterministic trip profitability calculations."""
from __future__ import annotations
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List
import db as pgdb


def _n(v):
    try:
        return float(v or 0)
    except Exception:
        return 0.0


def _d(v):
    from datetime import date
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except Exception:
        return None


async def build_trip_profitability(company_id: str, start_date: str | None = None, end_date: str | None = None) -> Dict[str, Any]:
    trips = await pgdb.find_all('trips', {'company_id': company_id}, order_by='start_date DESC', limit=5000)
    fuel = await pgdb.find_all('fuel', {'company_id': company_id}, order_by='date DESC', limit=5000)
    fastag = await pgdb.find_all('fastag', {'company_id': company_id}, order_by='date DESC', limit=5000)
    maintenance = await pgdb.find_all('maintenance', {'company_id': company_id}, order_by='date DESC', limit=5000)
    trip_expenses = await pgdb.find_all('trip_expenses', {'company_id': company_id}, order_by='date DESC', limit=5000)
    trucks = await pgdb.find_all('trucks', {'company_id': company_id}, limit=5000)
    tmap = {str(x.get('id')): x.get('reg_number') for x in trucks}
    start = _d(start_date) if start_date else None
    end = _d(end_date) if end_date else None
    selected = []
    for t in trips:
        day = _d(t.get('start_date'))
        if start and (not day or day < start):
            continue
        if end and (not day or day > end):
            continue
        if t.get('status') == 'cancelled':
            continue
        selected.append(t)
    fuel_by = defaultdict(list)
    for x in fuel:
        if x.get('trip_id'):
            fuel_by[str(x['trip_id'])].append(x)
    trip_exp_by = defaultdict(list)
    for x in trip_expenses:
        if x.get('trip_id'):
            trip_exp_by[str(x['trip_id'])].append(x)
    # FASTag and maintenance have no trip_id in the current schema. We allocate
    # same-day entries to a trip only when there is a unique active trip for that truck/date.
    trip_days = defaultdict(list)
    for t in selected:
        trip_days[(str(t.get('truck_id')), str(t.get('start_date'))[:10])].append(str(t.get('id')))
    fastag_by = defaultdict(float)
    maint_by = defaultdict(float)
    for x in fastag:
        key = (str(x.get('truck_id')), str(x.get('date'))[:10])
        ids = trip_days.get(key, [])
        if len(ids) == 1 and x.get('type') == 'toll':
            fastag_by[ids[0]] += _n(x.get('amount'))
    for x in maintenance:
        key = (str(x.get('truck_id')), str(x.get('date'))[:10])
        ids = trip_days.get(key, [])
        if len(ids) == 1:
            maint_by[ids[0]] += _n(x.get('cost'))
    rows = []
    for t in selected:
        tid = str(t.get('id'))
        revenue = _n(t.get('freight_amount'))
        distance = _n(t.get('distance_km'))
        fuel_cost = sum(_n(x.get('total_cost')) for x in fuel_by[tid])
        trip_exp_cost = sum(_n(x.get('amount')) for x in trip_exp_by[tid])
        toll = fastag_by[tid]
        maint = maint_by[tid]
        known_cost = fuel_cost + trip_exp_cost + toll + maint
        profit = revenue - known_cost
        rows.append({
            'trip_id': t.get('id'),
            'truck_id': t.get('truck_id'),
            'truck_registration': tmap.get(str(t.get('truck_id'))),
            'route': f"{t.get('from_location') or '-'} → {t.get('to_location') or '-'}",
            'start_date': t.get('start_date'),
            'status': t.get('status'),
            'distance_km': round(distance, 2),
            'revenue': round(revenue, 2),
            'fuel_cost': round(fuel_cost, 2),
            'trip_expense_cost': round(trip_exp_cost, 2),
            'fastag_toll_cost': round(toll, 2),
            'maintenance_allocated_cost': round(maint, 2),
            'known_total_cost': round(known_cost, 2),
            'estimated_net_profit': round(profit, 2),
            'profit_margin_pct': round((profit / revenue * 100), 2) if revenue else 0.0,
            'revenue_per_km': round(revenue / distance, 2) if distance else 0.0,
            'cost_per_km': round(known_cost / distance, 2) if distance else 0.0,
            'profit_per_km': round(profit / distance, 2) if distance else 0.0,
            'cost_coverage': 'Partial unless all trip-linked costs are recorded in YourFleetO',
        })
    rows.sort(key=lambda x: x['estimated_net_profit'], reverse=True)
    return {
        'generated_at': datetime.utcnow().isoformat() + 'Z',
        'period': {'start': start_date, 'end': end_date},
        'trip_count': len(rows),
        'trips': rows,
        'summary': {
            'revenue': round(sum(x['revenue'] for x in rows), 2),
            'known_cost': round(sum(x['known_total_cost'] for x in rows), 2),
            'estimated_profit': round(sum(x['estimated_net_profit'] for x in rows), 2),
        },
        'notes': [
            'Fuel and trip expenses are attributed exactly when trip_id is present. FASTag tolls and maintenance are allocated only for unique same-day truck matches to avoid fabricated allocations.'
        ],
    }
