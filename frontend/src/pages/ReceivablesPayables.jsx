import React, { useEffect, useState } from "react";
import api from "@/lib/api";
import { PageHeader, StatTile, inr } from "@/components/Shared";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { toast } from "sonner";

export default function ReceivablesPayables(){
 const [data,setData]=useState(null); const [pay,setPay]=useState({vendor:"",category:"supplier",reference:"",due_date:"",amount:"",notes:""});
 const load=async()=>{try{setData((await api.get('/phase2/receivables-payables')).data)}catch(e){toast.error(e?.response?.data?.detail||'Could not load receivables/payables')}};
 useEffect(()=>{load()},[]);
 const add=async()=>{try{await api.post('/phase2/payables',{...pay,amount:Number(pay.amount)});toast.success('Payable added');setPay({vendor:"",category:"supplier",reference:"",due_date:"",amount:"",notes:""});load()}catch(e){toast.error(e?.response?.data?.detail||'Could not add payable')}};
 const payOne=async(p)=>{const v=window.prompt(`Payment amount (outstanding ${inr(p.outstanding)})`,String(p.outstanding));if(!v)return;try{await api.post(`/phase2/payables/${p.id}/payment`,{amount:Number(v)});toast.success('Payment recorded');load()}catch(e){toast.error(e?.response?.data?.detail||'Could not record payment')}};
 return <div className="space-y-6"><PageHeader title="Receivables & Payables" subtitle="Track customer money due and supplier obligations in one place." />
 <div className="grid grid-cols-1 md:grid-cols-4 gap-3"><StatTile label="Receivables" value={inr(data?.receivables?.total)} /><StatTile label="Payables" value={inr(data?.payables?.total)} accent="secondary" /><StatTile label="Net Position" value={inr((data?.receivables?.total||0)-(data?.payables?.total||0))}/><StatTile label="Overdue Invoices" value={String((data?.receivables?.items||[]).filter(x=>x.days_overdue>0).length)}/></div>
 <div className="grid lg:grid-cols-2 gap-6">
  <section className="border border-border bg-card rounded-md p-5"><div className="text-xs uppercase tracking-widest font-mono-tab text-muted-foreground">Customer Receivables</div><div className="mt-4 space-y-2">{(data?.receivables?.items||[]).slice(0,20).map(i=><div key={i.id} className="border border-border rounded p-3 flex justify-between gap-3"><div><div className="font-medium">{i.invoice_number}</div><div className="text-xs text-muted-foreground">{i.customer_name} · Due {i.due_date}</div></div><div className="text-right"><div className="font-mono-tab">{inr(i.outstanding)}</div>{i.days_overdue>0&&<div className="text-xs text-destructive">{i.days_overdue}d overdue</div>}</div></div>)}{!data?.receivables?.items?.length&&<div className="text-sm text-muted-foreground">No outstanding invoices.</div>}</div></section>
  <section className="border border-border bg-card rounded-md p-5"><div className="text-xs uppercase tracking-widest font-mono-tab text-muted-foreground">Supplier / Other Payables</div><div className="mt-4 space-y-2">{(data?.payables?.items||[]).slice(0,20).map(p=><div key={p.id} className="border border-border rounded p-3 flex justify-between gap-3"><div><div className="font-medium">{p.vendor}</div><div className="text-xs text-muted-foreground">{p.category} · Due {p.due_date}</div></div><div className="text-right"><div className="font-mono-tab">{inr(p.outstanding)}</div><Button size="sm" variant="outline" onClick={()=>payOne(p)}>Pay</Button></div></div>)}{!data?.payables?.items?.length&&<div className="text-sm text-muted-foreground">No outstanding payables.</div>}</div></section>
 </div>
 <section className="border border-border bg-card rounded-md p-5"><div className="text-xs uppercase tracking-widest font-mono-tab text-muted-foreground">Add Payable</div><div className="grid md:grid-cols-3 lg:grid-cols-6 gap-3 mt-4">{[['vendor','Vendor'],['category','Category'],['reference','Reference'],['due_date','Due date'],['amount','Amount'],['notes','Notes']].map(([k,l])=><div key={k}><Label className="text-xs">{l}</Label><Input type={k==='due_date'?'date':k==='amount'?'number':'text'} value={pay[k]} onChange={e=>setPay({...pay,[k]:e.target.value})}/></div>)}</div><Button className="mt-4" onClick={add}>Add Payable</Button></section>
 </div>
}
