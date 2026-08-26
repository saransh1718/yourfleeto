"""Monthly account report automation and flexible date-range reporting."""
from __future__ import annotations
import os, io, smtplib, logging
from datetime import datetime, timezone, date
from email.message import EmailMessage
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fleet_comparative import build_comparative_analytics
from fleet_analytics import build_fleet_analytics
from fleet_intelligence import build_fleet_intelligence
from fleet_ai import build_fleet_report_pdf
import db as pgdb

log=logging.getLogger('yourfleetai.reports')
scheduler=AsyncIOScheduler(timezone='Asia/Kolkata')

async def build_account_report(company_id:str,start_date:str|None=None,end_date:str|None=None):
    comparative=await build_comparative_analytics(company_id,start_date,end_date)
    analytics=await build_fleet_analytics(company_id)
    intelligence=await build_fleet_intelligence(company_id)
    cur=comparative['current_period']; prev=comparative['previous_period']
    lines=[f"# Monthly Account Report",f"**Period:** {comparative['period']}","","## Financial Summary",f"- Trip revenue: ₹{cur['revenue']:,.2f}",f"- Other income: ₹{cur['other_income']:,.2f}",f"- Fuel cost: ₹{cur['fuel_cost']:,.2f}",f"- Maintenance cost: ₹{cur['maintenance_cost']:,.2f}",f"- Other expenses: ₹{cur['other_expenses']:,.2f}",f"- Estimated operating profit: ₹{cur['estimated_profit']:,.2f}","","## Comparison",f"Previous period estimated profit: ₹{prev['estimated_profit']:,.2f}",f"Current revenue/km: ₹{cur['revenue_per_km']:,.2f}",f"Current cost/km: ₹{cur['cost_per_km']:,.2f}","","## Receivables",f"Outstanding receivables: ₹{analytics['fleet_financials']['receivables']:,.2f}","","## Attention Required",f"Fleet health score: {intelligence['health_score']}/100",f"Critical issues: {intelligence['summary']['critical']}",f"Important issues: {intelligence['summary']['important']}"]
    answer='\n'.join(lines)
    context={'report':{'comparative':comparative,'fleet_analytics':analytics,'fleet_intelligence':intelligence}}
    pdf=build_fleet_report_pdf('YourFleetO Account Report',answer,context,'account')
    return {'answer':answer,'comparative':comparative,'fleet_analytics':analytics,'fleet_intelligence':intelligence,'pdf_bytes':pdf}

def _smtp_ready(): return all(os.getenv(k) for k in ('SMTP_HOST','SMTP_USER','SMTP_PASSWORD','REPORT_FROM'))
def _send(to,subject,body,pdf,filename):
    msg=EmailMessage(); msg['Subject']=subject; msg['From']=os.environ['REPORT_FROM']; msg['To']=to; msg.set_content(body)
    msg.add_attachment(pdf,maintype='application',subtype='pdf',filename=filename)
    with smtplib.SMTP_SSL(os.environ['SMTP_HOST'],int(os.getenv('SMTP_PORT','465'))) as s:
        s.login(os.environ['SMTP_USER'],os.environ['SMTP_PASSWORD']); s.send_message(msg)

async def send_monthly_reports():
    if not _smtp_ready():
        log.warning('Monthly report automation skipped: SMTP environment variables are not configured')
        return
    companies=await pgdb.find_all('companies',{},limit=10000)
    for company in companies:
        cid=company['id']; owners=await pgdb.find_all('users',{'company_id':cid,'role':'owner'},limit=20)
        today=datetime.now().date(); first=today.replace(day=1); last=first - __import__('datetime').timedelta(days=1)
        report=await build_account_report(cid, last.replace(day=1).isoformat(), last.isoformat())
        for owner in owners:
            email=owner.get('email')
            if email:
                try:_send(email,f"YourFleetO Monthly Account Report — {report['comparative']['period']}",report['answer'],report['pdf_bytes'],'yourfleeto_monthly_account_report.pdf')
                except Exception: log.exception('Could not send monthly report to %s',email)

def start_scheduler():
    if scheduler.running:return
    # 1st of every month at 09:00 India time. The report uses the previous completed month.
    scheduler.add_job(send_monthly_reports,'cron',day=1,hour=9,minute=0,id='monthly-account-report',replace_existing=True)
    scheduler.start(); log.info('Monthly account report automation scheduled')

def stop_scheduler():
    if scheduler.running: scheduler.shutdown(wait=False)
