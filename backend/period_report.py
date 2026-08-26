"""Flexible, deterministic date-range snapshot used by AI and PDF reports."""
from __future__ import annotations
from datetime import date
import asyncio
import db as pgdb

def _d(v):
    try:return date.fromisoformat(str(v)[:10]) if v else None
    except:return None

def _n(v):
    try:return float(v or 0)
    except:return 0.0

async def build_period_snapshot(company_id,start_date,end_date):
    start=_d(start_date); end=_d(end_date)
    if not start or not end or end<start: raise ValueError('Invalid date range')
    names=['trips','fuel','maintenance','fastag','invoices','other_income','other_expense']
    rows=await asyncio.gather(*[pgdb.find_all(n,{'company_id':company_id},limit=5000) for n in names])
    data=dict(zip(names,rows))
    date_fields={'trips':'start_date','fuel':'date','maintenance':'date','fastag':'date','invoices':'issue_date','other_income':'date','other_expense':'date'}
    filtered={}
    for n,items in data.items():
        field=date_fields[n]
        filtered[n]=[x for x in items if (lambda d:d is not None and start<=d<=end)(_d(x.get(field)))]
    trips=[x for x in filtered['trips'] if x.get('status')!='cancelled']
    return {'period':{'start':start.isoformat(),'end':end.isoformat()},'summary':{
        'trip_count':len(trips),'trip_revenue':round(sum(_n(x.get('freight_amount')) for x in trips),2),'distance_km':round(sum(_n(x.get('distance_km')) for x in trips),2),
        'fuel_cost':round(sum(_n(x.get('total_cost')) for x in filtered['fuel']),2),'maintenance_cost':round(sum(_n(x.get('cost')) for x in filtered['maintenance']),2),
        'toll_spend':round(sum(_n(x.get('amount')) for x in filtered['fastag'] if x.get('type')=='toll'),2),
        'invoice_total':round(sum(_n(x.get('total')) for x in filtered['invoices']),2),'invoice_paid':round(sum(_n(x.get('amount_paid')) for x in filtered['invoices']),2),
        'other_income':round(sum(_n(x.get('amount')) for x in filtered['other_income']),2),'other_expenses':round(sum(_n(x.get('amount')) for x in filtered['other_expense']),2),
    },'records':filtered,'notes':['Records are filtered using the primary operational date of each module.']}
