from datetime import datetime, timezone

async def build_notifications(company_id, intelligence_builder):
    data = await intelligence_builder(company_id)
    notifications=[]
    for issue in data.get('issues', []):
        sev=(issue.get('severity') or 'warning').lower()
        truck_ref = issue.get('truck_reg') or issue.get('truck') or issue.get('truck_id') or ''
        notifications.append({
            'id': f"{issue.get('category','fleet')}:{issue.get('title','issue')}:{truck_ref}:{issue.get('expiry_date') or issue.get('invoice_id') or issue.get('fuel_entry_id') or ''}",
            'severity': sev,
            'category': issue.get('category','fleet'),
            'title': issue.get('title','Fleet attention required'),
            'details': issue.get('details') or issue.get('description') or '',
            'truck': truck_ref or None,
            'created_at': datetime.now(timezone.utc).isoformat(),
            'read': False,
        })
    rank={'critical':0,'important':1,'warning':2,'info':3}
    notifications.sort(key=lambda x: rank.get(x['severity'],9))
    return {'unread_count': len(notifications), 'notifications': notifications[:50]}
