import React, { useEffect, useState } from "react";
import api from "@/lib/api";
import { PageHeader } from "@/components/Shared";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { toast } from "sonner";
import { Download, Plus, ShieldCheck, Building2, FileSpreadsheet, Activity } from "lucide-react";

const money = (n) => `₹${Number(n || 0).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;

export default function PlatformCenter() {
  const [overview, setOverview] = useState(null);
  const [branches, setBranches] = useState([]);
  const [audit, setAudit] = useState([]);
  const [health, setHealth] = useState(null);
  const [gst, setGst] = useState(null);
  const [dates, setDates] = useState(() => {
    const d = new Date(); const start = new Date(d.getFullYear(), d.getMonth(), 1);
    return { start: start.toISOString().slice(0,10), end: d.toISOString().slice(0,10) };
  });
  const [branch, setBranch] = useState({ name: "", code: "", address: "", phone: "" });
  const [team,setTeam]=useState([]); const [drivers,setDrivers]=useState([]); const [linkForm,setLinkForm]=useState({user_id:"",driver_id:""});
  const [email,setEmail]=useState({recipient:"",subject:"",message:""});
  const [share,setShare]=useState({resource_type:"trip",resource_id:"",expires_days:30}); const [shareUrl,setShareUrl]=useState("");
  const [trips,setTrips]=useState([]); const [invoices,setInvoices]=useState([]); const [customers,setCustomers]=useState([]);

  const load = async () => {
    try {
      const [o, b, h, t, d, tr, inv, cust] = await Promise.all([
        api.get("/platform/overview"), api.get("/platform/branches"), api.get("/platform/health"),
        api.get("/team"), api.get("/drivers"), api.get("/trips"), api.get("/invoices"), api.get("/customers"),
      ]);
      setOverview(o.data); setBranches(b.data); setHealth(h.data); setTeam(t.data); setDrivers(d.data);
      setTrips(Array.isArray(tr.data) ? tr.data : []);
      setInvoices(Array.isArray(inv.data) ? inv.data : []);
      setCustomers(Array.isArray(cust.data) ? cust.data : []);
      if (o.data?.role === "owner" || o.data?.role === "manager") setAudit((await api.get("/platform/audit?limit=80")).data);
    } catch (e) { toast.error(e?.response?.data?.detail || "Could not load platform center"); }
  };
  useEffect(() => { load(); }, []);

  const addBranch = async () => {
    try { await api.post("/platform/branches", branch); toast.success("Branch added"); setBranch({ name:"", code:"", address:"", phone:"" }); load(); }
    catch (e) { toast.error(e?.response?.data?.detail || "Could not add branch"); }
  };
  const gstReport = async () => {
    try { setGst((await api.get("/platform/gst/summary", { params: dates })).data); }
    catch (e) { toast.error(e?.response?.data?.detail || "Could not build GST report"); }
  };


  const sendEmail=async()=>{try{await api.post('/platform/communications/email',email);toast.success('Email sent');setEmail({recipient:"",subject:"",message:""})}catch(e){toast.error(e?.response?.data?.detail||'Email could not be sent')}};
  const linkDriver = async()=>{
    if(!linkForm.user_id || !linkForm.driver_id){
      toast.error("Select both a driver login and a driver record");
      return;
    }
    try{
      await api.post("/platform/driver-link",{user_id:linkForm.user_id,driver_id:linkForm.driver_id});
      toast.success("Driver login linked");
      load();
    }catch(e){
      toast.error(e?.response?.data?.detail || "Could not link driver");
    }
  };
  const createShare=async()=>{try{const r=await api.post('/platform/share-links',share);const base=window.location.origin;setShareUrl(`${base}/share/${r.data.token}`);toast.success("Secure share link created")}catch(e){toast.error(e?.response?.data?.detail||"Could not create share link")}};
  const exportCsv = async (resource) => {
    try {
      const r = await api.get(`/platform/export/${resource}`, { responseType: "blob" });
      const url = URL.createObjectURL(r.data); const a = document.createElement("a"); a.href=url; a.download=`yourfleeto_${resource}.csv`; a.click(); URL.revokeObjectURL(url);
    } catch (e) { toast.error("Export failed"); }
  };

  return <div className="space-y-6">
    <PageHeader title="Platform Center" subtitle="Phase 3 controls for security, GST working reports, branches, exports and operational governance." />
    <div className="grid md:grid-cols-2 xl:grid-cols-4 gap-4">
      {[['Users', overview?.users], ['Active branches', overview?.active_branches], ['Open invoices', overview?.open_invoices], ['Audit events', overview?.audit_events]].map(([k,v]) => <div key={k} className="border border-border bg-card rounded-md p-5"><div className="text-xs text-muted-foreground">{k}</div><div className="text-2xl font-display font-bold mt-2">{v ?? '—'}</div></div>)}
    </div>

    <div className="grid lg:grid-cols-2 gap-6">
      <section className="border border-border bg-card rounded-md p-5 space-y-4">
        <div className="flex items-center justify-between"><div><div className="text-[11px] text-primary uppercase tracking-widest font-mono-tab">GST working report</div><div className="text-xs text-muted-foreground mt-1">Invoice-based summary; verify before filing.</div></div><ShieldCheck className="w-5 h-5 text-primary" /></div>
        <div className="grid grid-cols-2 gap-3"><div><Label className="text-xs">Start</Label><Input type="date" value={dates.start} onChange={e=>setDates({...dates,start:e.target.value})}/></div><div><Label className="text-xs">End</Label><Input type="date" value={dates.end} onChange={e=>setDates({...dates,end:e.target.value})}/></div></div>
        <Button onClick={gstReport}>Build GST summary</Button>
        {gst && <div className="grid grid-cols-2 gap-2 text-sm pt-2">{[["Taxable",money(gst.taxable_value)],["CGST",money(gst.cgst)],["SGST",money(gst.sgst)],["IGST",money(gst.igst)],["Invoice value",money(gst.invoice_value)],["Invoices",gst.invoice_count]].map(([k,v])=><div key={k} className="border border-border rounded p-3"><div className="text-[10px] text-muted-foreground uppercase">{k}</div><div className="font-semibold mt-1">{v}</div></div>)}</div>}
      </section>

      <section className="border border-border bg-card rounded-md p-5 space-y-4">
        <div className="flex items-center gap-2"><FileSpreadsheet className="w-5 h-5 text-primary"/><div><div className="text-[11px] text-primary uppercase tracking-widest font-mono-tab">Data exports</div><div className="text-xs text-muted-foreground mt-1">Download operational data for your own books.</div></div></div>
        <div className="flex flex-wrap gap-2">{['trips','invoices','fuel','customers'].map(r=><Button key={r} variant="outline" size="sm" onClick={()=>exportCsv(r)}><Download className="w-3 h-3 mr-1"/>{r}</Button>)}</div>
        <div className="text-xs text-muted-foreground">Exports are company-scoped and logged in the audit trail.</div>
      </section>
    </div>

    <section className="border border-border bg-card rounded-md p-5 space-y-4">
      <div className="flex items-center gap-2"><Building2 className="w-5 h-5 text-primary"/><div><div className="text-[11px] text-primary uppercase tracking-widest font-mono-tab">Branches</div><div className="text-xs text-muted-foreground">Branch registry for multi-location operations.</div></div></div>
      <div className="grid md:grid-cols-4 gap-2"><Input placeholder="Branch name" value={branch.name} onChange={e=>setBranch({...branch,name:e.target.value})}/><Input placeholder="Code" value={branch.code} onChange={e=>setBranch({...branch,code:e.target.value})}/><Input placeholder="Phone" value={branch.phone} onChange={e=>setBranch({...branch,phone:e.target.value})}/><Button onClick={addBranch}><Plus className="w-3 h-3 mr-1"/>Add</Button></div>
      <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-3">{branches.map(b=><div key={b.id} className="border border-border rounded p-3"><div className="flex justify-between"><span className="font-medium">{b.name}</span><Badge variant="outline">{b.code}</Badge></div><div className="text-xs text-muted-foreground mt-1">{b.phone || 'No phone'} · {b.active ? 'Active' : 'Inactive'}</div></div>)}</div>
    </section>

    <div className="grid lg:grid-cols-2 gap-6">
      <section className="border border-border bg-card rounded-md p-5 space-y-3">
        <div className="text-[11px] text-primary uppercase tracking-widest font-mono-tab">Driver login linking</div>
        <div className="grid grid-cols-2 gap-2">
          <select className="h-10 rounded-md border border-border bg-background px-3 text-sm" value={linkForm.user_id} onChange={e=>setLinkForm({...linkForm,user_id:e.target.value})}><option value="">Select driver login</option>{team.filter(x=>x.role==='driver').map(x=><option key={x.id} value={x.id}>{x.name} · {x.email}{x.driver_id ? " · linked" : ""}</option>)}</select>
          <select className="h-10 rounded-md border border-border bg-background px-3 text-sm" value={linkForm.driver_id} onChange={e=>setLinkForm({...linkForm,driver_id:e.target.value})}><option value="">Select driver record</option>{drivers.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</select>
        </div><Button size="sm" onClick={linkDriver}>Link driver login</Button>
      </section>
      <section className="border border-border bg-card rounded-md p-5 space-y-3">
        <div className="text-[11px] text-primary uppercase tracking-widest font-mono-tab">Secure customer sharing</div>
        <div className="grid grid-cols-3 gap-2">
          <select className="h-10 rounded-md border border-border bg-background px-3 text-sm" value={share.resource_type} onChange={e=>setShare({...share,resource_type:e.target.value,resource_id:""})}><option value="trip">Trip</option><option value="invoice">Invoice</option><option value="customer">Customer</option></select>
          <select className="h-10 rounded-md border border-border bg-background px-3 text-sm" value={share.resource_id} onChange={e=>setShare({...share,resource_id:e.target.value})}>
            <option value="">Select {share.resource_type}</option>
            {share.resource_type === "trip" && trips.map(x => <option key={x.id} value={x.id}>{x.lr_number || x.id.slice(0,8)} · {x.from_location} → {x.to_location}</option>)}
            {share.resource_type === "invoice" && invoices.map(x => <option key={x.id} value={x.id}>{x.invoice_number}</option>)}
            {share.resource_type === "customer" && customers.map(x => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
          <Button onClick={createShare} disabled={!share.resource_id}>Create link</Button>
        </div>
        {shareUrl&&<div className="text-xs break-all border border-border rounded p-2 bg-muted/20">{shareUrl}</div>}
      </section>
    </div>

    <section className="border border-border bg-card rounded-md p-5 space-y-3">
      <div className="text-[11px] text-primary uppercase tracking-widest font-mono-tab">Email communications</div>
      <div className="grid md:grid-cols-2 gap-2"><Input placeholder="Recipient email" value={email.recipient} onChange={e=>setEmail({...email,recipient:e.target.value})}/><Input placeholder="Subject" value={email.subject} onChange={e=>setEmail({...email,subject:e.target.value})}/></div>
      <textarea className="min-h-24 w-full rounded-md border border-border bg-background px-3 py-2 text-sm" placeholder="Message" value={email.message} onChange={e=>setEmail({...email,message:e.target.value})}/>
      <Button onClick={sendEmail}>Send email</Button><div className="text-xs text-muted-foreground">Uses your configured SMTP account. WhatsApp/SMS remain provider-dependent.</div>
    </section>

    <section className="border border-border bg-card rounded-md p-5">
      <div className="flex items-center gap-2 mb-4"><Activity className="w-5 h-5 text-primary"/><div><div className="text-[11px] text-primary uppercase tracking-widest font-mono-tab">Production health</div></div></div>
      <div className="grid md:grid-cols-5 gap-2">{Object.entries(health?.checks || {}).map(([k,v])=><div key={k} className="border border-border rounded p-3"><div className="text-[10px] text-muted-foreground break-words">{k}</div><Badge className="mt-2" variant={v ? 'outline':'destructive'}>{v ? 'Configured':'Missing'}</Badge></div>)}</div>
    </section>

    {audit.length > 0 && <section className="border border-border bg-card rounded-md p-5"><div className="text-[11px] text-primary uppercase tracking-widest font-mono-tab mb-3">Audit trail</div><div className="max-h-80 overflow-auto space-y-2">{audit.map(a=><div key={a.id} className="border-b border-border py-2 text-xs flex flex-col sm:flex-row sm:justify-between gap-2 sm:gap-6"><span className="min-w-0 break-all"><b>{a.action}</b> · {a.entity_type}{a.entity_id ? ` · ${a.entity_id}` : ''}</span><span className="text-muted-foreground shrink-0 whitespace-nowrap font-mono-tab">{new Date(a.created_at).toLocaleString()}</span></div>)}</div></section>}
  </div>;
}
