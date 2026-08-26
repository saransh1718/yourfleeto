from datetime import datetime, timezone

async def build_notifications(company_id, intelligence_builder):
    data = await intelligence_builder(company_id)
    notifications=[]
    for issue in data.get('issues', []):
        sev=(issue.get('severity') or 'warning').lower()
        notifications.append({
            'id': f"{issue.get('category','fleet')}:{issue.get('title','issue')}:{issue.get('truck','')}",
            'severity': sev,
            'category': issue.get('category','fleet'),
            'title': issue.get('title','Fleet attention required'),
            'details': issue.get('details') or issue.get('description') or '',
            'truck': issue.get('truck'),
            'created_at': datetime.now(timezone.utc).isoformat(),
            'read': False,
        })
    rank={'critical':0,'important':1,'warning':2,'info':3}
    notifications.sort(key=lambda x: rank.get(x['severity'],9))
    return {'unread_count': len(notifications), 'notifications': notifications[:50]}
