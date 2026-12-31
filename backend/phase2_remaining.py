from fastapi import APIRouter, Depends, HTTPException
from datetime import datetime, timezone, timedelta
import secrets
import db as pgdb
from auth import get_current_user, require_roles
from truck_pnl import build_truck_pnl

router = APIRouter(prefix="/phase2", tags=["phase2"])

CREATE_PAYABLES = '''
CREATE TABLE IF NOT EXISTS payables (
 id TEXT PRIMARY KEY,
 company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
 vendor TEXT NOT NULL,
 category TEXT DEFAULT 'supplier',
 reference TEXT,
 issue_date TEXT NOT NULL,
 due_date TEXT NOT NULL,
 amount DOUBLE PRECISION NOT NULL DEFAULT 0,
 amount_paid DOUBLE PRECISION NOT NULL DEFAULT 0,
 status TEXT NOT NULL DEFAULT 'open',
 notes TEXT,
 created_at TEXT,
 updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_payables_company_due ON payables(company_id, due_date);
'''

async def ensure_payables():
    await pgdb.pool().execute(CREATE_PAYABLES)


def money(v):
    return round(float(v or 0), 2)

@router.get('/receivables-payables')
async def receivables_payables(u: dict = Depends(get_current_user)):
    cid = u['company_id']; today = datetime.now(timezone.utc).date()
    await ensure_payables()
    invoices = await pgdb.find_all('invoices', {'company_id': cid}, order_by='due_date ASC', limit=1000)
    payables = await pgdb.find_all('payables', {'company_id': cid}, order_by='due_date ASC', limit=1000)
    customers = {c['id']: c for c in await pgdb.find_all('customers', {'company_id': cid}, limit=1000)}
    rec = []; rb = {'current':0,'1_30':0,'31_60':0,'61_90':0,'90_plus':0}
    for i in invoices:
        outstanding = money(float(i.get('total') or 0)-float(i.get('amount_paid') or 0))
        if outstanding <= 0: continue
        try: due = datetime.fromisoformat(i.get('due_date')).date()
        except Exception: due = today
        days = (today-due).days
        bucket = 'current' if days <= 0 else '1_30' if days <= 30 else '31_60' if days <= 60 else '61_90' if days <= 90 else '90_plus'
        rb[bucket] += outstanding
        rec.append({**i, 'outstanding': outstanding, 'days_overdue': max(days,0), 'customer_name': (customers.get(i.get('customer_id')) or {}).get('name','Unknown')})
    pb = {'current':0,'1_30':0,'31_60':0,'61_90':0,'90_plus':0}; out=[]
    for p in payables:
        outstanding = money(float(p.get('amount') or 0)-float(p.get('amount_paid') or 0))
        if outstanding <= 0: continue
        try: due = datetime.fromisoformat(p.get('due_date')).date()
        except Exception: due = today
        days=(today-due).days; bucket='current' if days<=0 else '1_30' if days<=30 else '31_60' if days<=60 else '61_90' if days<=90 else '90_plus'
        pb[bucket]+=outstanding; out.append({**p,'outstanding':outstanding,'days_overdue':max(days,0)})
    return {'receivables': {'total': money(sum(x['outstanding'] for x in rec)), 'aging': rb, 'items': rec}, 'payables': {'total': money(sum(x['outstanding'] for x in out)), 'aging': pb, 'items': out}}

@router.post('/payables')
async def payable_create(payload: dict, u: dict = Depends(get_current_user)):
    require_roles(u, 'manager', 'accountant')
    await ensure_payables(); cid=u['company_id']; amount=money(payload.get('amount'))
    if not payload.get('vendor') or amount <= 0 or not payload.get('due_date'):
        raise HTTPException(400,'Vendor, amount and due date are required')
    now=datetime.now(timezone.utc).isoformat()
    row={'id':secrets.token_hex(16),'company_id':cid,'vendor':payload['vendor'].strip(),'category':payload.get('category') or 'supplier','reference':payload.get('reference'),'issue_date':payload.get('issue_date') or now[:10],'due_date':payload['due_date'],'amount':amount,'amount_paid':0,'status':'open','notes':payload.get('notes'),'created_at':now,'updated_at':now}
    return await pgdb.insert('payables', row)

@router.post('/payables/{pid}/payment')
async def payable_payment(pid: str, payload: dict, u: dict = Depends(get_current_user)):
    require_roles(u, 'manager', 'accountant')
    await ensure_payables(); p=await pgdb.find_one('payables', {'id':pid,'company_id':u['company_id']})
    if not p: raise HTTPException(404,'Payable not found')
    amt=money(payload.get('amount')); outstanding=money(float(p['amount'])-float(p.get('amount_paid') or 0))
    if amt<=0 or amt>outstanding: raise HTTPException(400,f'Payment must be between ₹0 and ₹{outstanding:.2f}')
    paid=money(float(p.get('amount_paid') or 0)+amt); status='paid' if paid>=float(p['amount']) else 'partial'
    return await pgdb.update('payables', {'id':pid,'company_id':u['company_id']},{'amount_paid':paid,'status':status,'updated_at':datetime.now(timezone.utc).isoformat()})

@router.delete('/payables/{pid}')
async def payable_delete(pid: str, u: dict = Depends(get_current_user)):
    require_roles(u, 'manager', 'accountant')
    await ensure_payables(); await pgdb.delete('payables', {'id':pid,'company_id':u['company_id']}); return {'ok':True}

@router.get('/compliance-automation')
async def compliance_automation(u: dict = Depends(get_current_user)):
    cid=u['company_id']; today=datetime.now(timezone.utc).date(); horizon=today+timedelta(days=30)
    docs=await pgdb.find_all('compliance', {'company_id':cid}, order_by='expiry_date ASC', limit=1000)
    trucks={t['id']:t for t in await pgdb.find_all('trucks', {'company_id':cid}, limit=1000)}
    buckets={'expired':[],'7_days':[],'30_days':[],'healthy':[]}
    for d in docs:
        try: exp=datetime.fromisoformat(d.get('expiry_date')).date()
        except Exception: continue
        item={**d,'truck_reg':(trucks.get(d.get('truck_id')) or {}).get('reg_number','Unknown'),'days_to_expiry':(exp-today).days}
        if exp<today: buckets['expired'].append(item)
        elif exp<=today+timedelta(days=7): buckets['7_days'].append(item)
        elif exp<=horizon: buckets['30_days'].append(item)
        else: buckets['healthy'].append(item)
    return {'today':today.isoformat(),'summary':{k:len(v) for k,v in buckets.items()},'items':buckets}

@router.get('/management-cockpit')
async def management_cockpit(u: dict = Depends(get_current_user)):
    cid=u['company_id']; now=datetime.now(timezone.utc); month=f'{now.year:04d}-{now.month:02d}'; like=f'{month}%'
    pnl=await build_truck_pnl(pgdb, cid, month)
    invoices=await pgdb.find_all('invoices', {'company_id':cid}, limit=1000)
    receivable=money(sum(float(i.get('total') or 0)-float(i.get('amount_paid') or 0) for i in invoices if i.get('status')!='paid'))
    await ensure_payables(); payables=await pgdb.find_all('payables', {'company_id':cid}, limit=1000)
    payable=money(sum(float(p.get('amount') or 0)-float(p.get('amount_paid') or 0) for p in payables if p.get('status')!='paid'))
    fuel_anoms=await pgdb.raw_fetch("SELECT * FROM fuel WHERE company_id=$1 AND date LIKE $2 AND (anomaly=true OR mileage < 3 OR mileage > 12) ORDER BY date DESC LIMIT 20",cid,like)
    docs=await pgdb.find_all('compliance', {'company_id':cid}, limit=1000); today=now.date(); expired=0; soon=0
    for d in docs:
        try: days=(datetime.fromisoformat(d['expiry_date']).date()-today).days
        except Exception: continue
        expired += days<0; soon += 0<=days<=30
    active=await pgdb.count('trucks',{'company_id':cid,'status':'active'}); total=await pgdb.count('trucks',{'company_id':cid})
    return {'month':month,'fleet':{'total':total,'active':active},'pnl':pnl['totals'],'cash_control':{'receivables':receivable,'payables':payable,'net_position':money(receivable-payable)},'compliance':{'expired':expired,'expiring_30_days':soon},'fuel':{'anomalies':len(fuel_anoms)}}

@router.get('/ai/proactive')
async def ai_proactive(u: dict = Depends(get_current_user)):
    cid=u['company_id']; now=datetime.now(timezone.utc); today=now.date(); alerts=[]
    invoices=await pgdb.find_all('invoices',{'company_id':cid},limit=1000)
    for i in invoices:
        outstanding=money(float(i.get('total') or 0)-float(i.get('amount_paid') or 0))
        if outstanding<=0: continue
        try: days=(today-datetime.fromisoformat(i['due_date']).date()).days
        except Exception: continue
        if days>0: alerts.append({'type':'receivable','priority':'high' if days>30 else 'medium','title':f"Invoice {i.get('invoice_number')} is overdue",'detail':f"₹{outstanding:,.0f} outstanding for {days} day(s)."})
    docs=await pgdb.find_all('compliance',{'company_id':cid},limit=1000); trucks={t['id']:t for t in await pgdb.find_all('trucks',{'company_id':cid},limit=1000)}
    for d in docs:
        try: days=(datetime.fromisoformat(d['expiry_date']).date()-today).days
        except Exception: continue
        if days<0 or days<=14:
            alerts.append({'type':'compliance','priority':'critical' if days<0 else 'high','title':f"{d.get('doc_type','Document').upper()} {'expired' if days<0 else 'expires soon'}",'detail':f"{(trucks.get(d.get('truck_id')) or {}).get('reg_number','Truck')} · {abs(days) if days<0 else days} day(s)."})
    month=f'{now.year:04d}-{now.month:02d}'; fuel=await pgdb.raw_fetch("SELECT * FROM fuel WHERE company_id=$1 AND date LIKE $2 AND (anomaly=true OR mileage < 3 OR mileage > 12) ORDER BY date DESC LIMIT 20",cid,f'{month}%')
    for f in fuel: alerts.append({'type':'fuel','priority':'high','title':'Fuel anomaly detected','detail':f"{f.get('date')} · {f.get('mileage','-')} km/L · ₹{float(f.get('total_cost') or 0):,.0f}."})
    pnl=await build_truck_pnl(pgdb, cid, month)
    for r in pnl.get('rows',[]):
        if float(r.get('operating_profit') or 0)<0:
            alerts.append({'type':'profitability','priority':'medium','title':f"{r['truck'].get('reg_number')} is loss-making this month",'detail':f"Operating result ₹{float(r.get('operating_profit') or 0):,.0f}."})
    order={'critical':0,'high':1,'medium':2,'low':3}; alerts.sort(key=lambda x:order.get(x['priority'],9))
    return {'generated_at':now.isoformat(),'count':len(alerts),'alerts':alerts[:50]}
