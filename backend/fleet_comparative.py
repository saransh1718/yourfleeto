"""Point 3: deterministic comparative analytics for YourFleetO."""
from __future__ import annotations
from datetime import date, datetime, timedelta
from typing import Any, Dict
from fleet_analytics import _load, _num, _day, _safe_div


def _month_bounds(ref: date, offset: int = 0):
    month = ref.month + offset
    year = ref.year
    while month < 1: month += 12; year -= 1
    while month > 12: month -= 12; year += 1
    start = date(year, month, 1)
    end = date(year + (month == 12), 1 if month == 12 else month + 1, 1)
    return start, end


def _in(d, start, end):
    return d is not None and start <= d < end


def _period_metrics(data, start: date, end: date):
    trips=[x for x in data['trips'] if _in(_day(x.get('start_date')),start,end) and x.get('status')!='cancelled']
    fuel=[x for x in data['fuel'] if _in(_day(x.get('date')),start,end)]
    maint=[x for x in data['maintenance'] if _in(_day(x.get('date')),start,end)]
    expenses=[x for x in data['expenses'] if _in(_day(x.get('date')),start,end)]
    income=[x for x in data['income'] if _in(_day(x.get('date')),start,end)]
    revenue=sum(_num(x.get('freight_amount')) for x in trips)
    distance=sum(_num(x.get('distance_km')) for x in trips)
    fuel_cost=sum(_num(x.get('total_cost')) for x in fuel)
    maintenance_cost=sum(_num(x.get('cost')) for x in maint)
    other_expenses=sum(_num(x.get('amount')) for x in expenses)
    other_income=sum(_num(x.get('amount')) for x in income)
    cost=fuel_cost+maintenance_cost+other_expenses
    profit=revenue+other_income-cost
    return {'start':start.isoformat(),'end_exclusive':end.isoformat(),'trips':len(trips),'revenue':round(revenue,2),'distance_km':round(distance,2),'fuel_cost':round(fuel_cost,2),'maintenance_cost':round(maintenance_cost,2),'other_expenses':round(other_expenses,2),'other_income':round(other_income,2),'estimated_profit':round(profit,2),'revenue_per_km':round(_safe_div(revenue,distance),2),'cost_per_km':round(_safe_div(cost,distance),2),'profit_per_km':round(_safe_div(profit,distance),2)}


def _change(current, previous):
    out={}
    for k,v in current.items():
        if isinstance(v,(int,float)) and isinstance(previous.get(k),(int,float)):
            prev=previous[k]; delta=v-prev
            out[k]={'current':v,'previous':prev,'change':round(delta,2),'change_pct':round((delta/abs(prev))*100,2) if prev else None}
    return out

async def build_comparative_analytics(company_id: str, start_date: str|None=None, end_date: str|None=None)->Dict[str,Any]:
    data=await _load(company_id)
    today=datetime.utcnow().date()
    if start_date and end_date:
        start=_day(start_date); end_inclusive=_day(end_date)
        if not start or not end_inclusive or end_inclusive<start: raise ValueError('Invalid date range')
        end=end_inclusive+timedelta(days=1); span=(end-start).days
        previous_end=start; previous_start=start-timedelta(days=span)
        label=f'{start.isoformat()} to {end_inclusive.isoformat()}'
    else:
        start,end=_month_bounds(today,0); previous_start,previous_end=_month_bounds(today,-1); label=start.strftime('%B %Y')
    current=_period_metrics(data,start,end); previous=_period_metrics(data,previous_start,previous_end)
    return {'generated_at':datetime.utcnow().isoformat()+'Z','period':label,'current_period':current,'previous_period':previous,'comparison':_change(current,previous),'insights':[
        'All changes are calculated from company-scoped records stored in YourFleetO.',
        'A positive profit change means the estimated operating result improved versus the comparison period.'
    ]}
