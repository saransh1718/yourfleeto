import React, { useEffect, useState } from "react";
import api from "@/lib/api";
import { PageHeader } from "@/components/Shared";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { toast } from "sonner";

export default function DriverPortal() {
  const [d,setD]=useState(null);
  const load=()=>api.get('/driver/me').then(r=>setD(r.data)).catch(e=>toast.error(e?.response?.data?.detail||'Could not load driver portal'));
  useEffect(()=>{load()},[]);
  const status=async(id,s)=>{try{await api.post(`/driver/trip/${id}/status`,{status:s});toast.success('Trip updated');load()}catch(e){toast.error(e?.response?.data?.detail||'Update failed')}};
  return <div className="space-y-6"><PageHeader title="Driver Portal" subtitle="Your assigned trips and simple trip-status updates."/>{!d?.linked?<div className="border border-border bg-card rounded-md p-8 text-center text-sm text-muted-foreground">Your login is not linked to a driver record yet. Ask your manager to link it from Platform Center.</div>:<><div className="border border-border bg-card rounded-md p-5"><div className="font-display font-bold text-xl">{d.driver.name}</div><div className="text-sm text-muted-foreground">{d.driver.phone || 'No phone'} · {d.driver.license_number || 'No license number'}</div></div><div className="space-y-3">{d.trips.map(t=><div key={t.id} className="border border-border bg-card rounded-md p-4 flex flex-col md:flex-row md:items-center justify-between gap-3"><div><div className="font-medium">{t.lr_number || t.id.slice(0,8)}</div><div className="text-sm">{t.from_location} → {t.to_location}</div><div className="text-xs text-muted-foreground">{t.start_date} · {t.goods || 'Cargo not specified'}</div></div><div className="flex items-center gap-2"><Badge variant="outline">{t.status}</Badge>{t.status==='planned'&&<Button size="sm" onClick={()=>status(t.id,'in_transit')}>Start</Button>}{t.status==='in_transit'&&<Button size="sm" onClick={()=>status(t.id,'delivered')}>Delivered</Button>}</div></div>)}</div></>}</div>;
}
