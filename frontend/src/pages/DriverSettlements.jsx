import React, { useEffect, useMemo, useState } from "react";
import api from "@/lib/api";
import { PageHeader, inr } from "@/components/Shared";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from "@/components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { Wallet, RefreshCw, Pencil, CreditCard, Trash2 } from "lucide-react";
import { toast } from "sonner";

const money = (v) => inr(Number(v || 0));
const today = () => new Date().toISOString().slice(0, 10);
const currentMonth = () => new Date().toISOString().slice(0, 7);

const statusMeta = {
  draft: "bg-muted text-muted-foreground border-border",
  approved: "bg-blue-500/15 text-blue-500 border-blue-500/30",
  paid: "bg-green-500/15 text-green-500 border-green-500/30",
};

export default function DriverSettlements() {
  const [month, setMonth] = useState(currentMonth());
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [edit, setEdit] = useState(null);
  const [payment, setPayment] = useState(null);
  const [saving, setSaving] = useState(false);

  const load = async () => {
    setLoading(true);
    try { setRows((await api.get(`/driver-settlements?month=${month}`)).data); }
    catch (e) { toast.error(e?.response?.data?.detail || "Could not load driver settlements"); }
    finally { setLoading(false); }
  };
  useEffect(() => { load(); }, [month]);

  const generate = async () => {
    try {
      const r = await api.post(`/driver-settlements/generate?month=${month}`);
      toast.success(r.data.created ? `${r.data.created} settlement(s) generated` : "No new settlements needed");
      await load();
    } catch (e) { toast.error(e?.response?.data?.detail || "Could not generate settlements"); }
  };

  const totals = useMemo(() => rows.reduce((a, r) => ({
    net: a.net + Number(r.net_pay || 0),
    paid: a.paid + Number(r.paid_amount || 0),
    outstanding: a.outstanding + Number(r.outstanding || 0),
    allowance: a.allowance + Number(r.trip_allowance || 0),
  }), { net: 0, paid: 0, outstanding: 0, allowance: 0 }), [rows]);

  const saveEdit = async () => {
    if (!edit) return;
    setSaving(true);
    try {
      await api.put(`/driver-settlements/${edit.id}`, {
        base_salary: Number(edit.base_salary || 0),
        trip_allowance: Number(edit.trip_allowance || 0),
        bonus: Number(edit.bonus || 0),
        deductions: Number(edit.deductions || 0),
        advance_recovery: Number(edit.advance_recovery || 0),
        status: edit.status,
        notes: edit.notes || "",
      });
      toast.success("Settlement updated"); setEdit(null); await load();
    } catch (e) { toast.error(e?.response?.data?.detail || "Could not update settlement"); }
    finally { setSaving(false); }
  };

  const addPayment = async () => {
    if (!payment?.amount || Number(payment.amount) <= 0) return toast.error("Enter a valid payment amount");
    setSaving(true);
    try {
      await api.post(`/driver-settlements/${payment.id}/payments`, {
        amount: Number(payment.amount), date: payment.date || today(), mode: payment.mode, notes: payment.notes || "",
      });
      toast.success("Driver payment recorded"); setPayment(null); await load();
    } catch (e) { toast.error(e?.response?.data?.detail || "Could not record payment"); }
    finally { setSaving(false); }
  };

  const deletePayment = async (settlementId, paymentId) => {
    if (!window.confirm("Delete this driver payment?")) return;
    try {
      await api.delete(`/driver-settlements/${settlementId}/payments/${paymentId}`);
      toast.success("Payment reversed");
      const detail = (await api.get(`/driver-settlements/${settlementId}`)).data;
      setPayment(prev => prev && prev.id === settlementId ? { ...prev, outstanding: detail.outstanding, payments: detail.payments || [] } : prev);
      await load();
    } catch (e) { toast.error(e?.response?.data?.detail || "Could not reverse payment"); }
  };

  const openPayment = async (row) => {
    try {
      const detail = (await api.get(`/driver-settlements/${row.id}`)).data;
      setPayment({ id: row.id, driver_name: row.driver_name, outstanding: detail.outstanding, amount: detail.outstanding || "", date: today(), mode: "bank", notes: "", payments: detail.payments || [] });
    } catch (e) { toast.error("Could not load settlement"); }
  };

  return <div>
    <PageHeader title="Driver Settlements" subtitle="Monthly driver payroll with trip-linked allowances, approvals and payment tracking." testId="driver-settlements-header"
      action={<div className="flex items-end gap-2"><div><Label className="text-xs">Month</Label><Input type="month" value={month} onChange={e => setMonth(e.target.value)} /></div><Button variant="outline" onClick={load}><RefreshCw className="w-4 h-4 mr-2" /> Refresh</Button><Button onClick={generate}><Wallet className="w-4 h-4 mr-2" /> Generate Settlements</Button></div>} />

    <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-5">
      {[['Net Payroll', totals.net], ['Trip Allowances', totals.allowance], ['Paid', totals.paid], ['Outstanding', totals.outstanding]].map(([label, value]) => <div key={label} className="border border-border rounded-md bg-card p-4"><div className="text-[10px] uppercase tracking-widest text-muted-foreground">{label}</div><div className="mt-2 text-xl font-semibold font-mono-tab">{money(value)}</div></div>)}
    </div>

    <div className="rounded-md border border-border bg-muted/20 p-3 mb-4 text-xs text-muted-foreground">Generate once per month. Trip allowances are pulled automatically from Trip Expenses where the category is <b>Driver allowance</b>. Salary/bonus is accounted as payroll expense; the allowance remains in Trip Expenses so it is not double-counted.</div>

    {loading ? <div className="text-sm text-muted-foreground">Loading…</div> : rows.length === 0 ? <div className="border border-border rounded-md p-8 text-center text-sm text-muted-foreground">No settlements for {month}. Generate them to create the monthly payroll.</div> :
      <div className="border border-border rounded-md overflow-auto bg-card"><Table><TableHeader><TableRow><TableHead>Driver</TableHead><TableHead>Base</TableHead><TableHead>Trip Allowance</TableHead><TableHead>Bonus</TableHead><TableHead>Deductions</TableHead><TableHead>Net Pay</TableHead><TableHead>Paid</TableHead><TableHead>Outstanding</TableHead><TableHead>Status</TableHead><TableHead>Actions</TableHead></TableRow></TableHeader><TableBody>
        {rows.map(r => <TableRow key={r.id}>
          <TableCell className="font-medium">{r.driver_name}</TableCell><TableCell>{money(r.base_salary)}</TableCell><TableCell>{money(r.trip_allowance)}</TableCell><TableCell>{money(r.bonus)}</TableCell><TableCell>{money(Number(r.deductions || 0) + Number(r.advance_recovery || 0))}</TableCell><TableCell className="font-semibold">{money(r.net_pay)}</TableCell><TableCell>{money(r.paid_amount)}</TableCell><TableCell className="text-primary">{money(r.outstanding)}</TableCell><TableCell><Badge variant="outline" className={`capitalize ${statusMeta[r.status] || statusMeta.draft}`}>{r.status}</Badge></TableCell>
          <TableCell className="whitespace-nowrap"><Button variant="ghost" size="icon" title="Edit" disabled={r.status === 'paid'} onClick={() => setEdit({...r})}><Pencil className="w-4 h-4" /></Button><Button variant="ghost" size="icon" title="Pay" disabled={Number(r.outstanding || 0) <= 0} onClick={() => openPayment(r)}><CreditCard className="w-4 h-4" /></Button></TableCell>
        </TableRow>)}
      </TableBody></Table></div>}

    <Dialog open={!!edit} onOpenChange={v => !v && setEdit(null)}><DialogContent className="max-w-md"><DialogHeader><DialogTitle>Edit {edit?.driver_name} settlement</DialogTitle><DialogDescription>{month} · Net pay is recalculated automatically.</DialogDescription></DialogHeader><div className="grid grid-cols-2 gap-3">
      {[["base_salary","Base salary"],["trip_allowance","Trip allowance"],["bonus","Bonus"],["deductions","Deductions"],["advance_recovery","Advance recovery"]].map(([key,label]) => <div key={key}><Label className="text-xs">{label}</Label><Input type="number" step="0.01" value={edit?.[key] ?? 0} onChange={e => setEdit({...edit,[key]:e.target.value})} /></div>)}
      <div><Label className="text-xs">Status</Label><select className="w-full h-9 rounded-md border border-border bg-background px-3 text-sm" value={edit?.status || 'draft'} onChange={e => setEdit({...edit,status:e.target.value})}><option value="draft">Draft</option><option value="approved">Approved</option></select></div>
      <div className="col-span-2"><Label className="text-xs">Notes</Label><textarea className="w-full min-h-[70px] rounded-md border border-border bg-background p-2 text-sm" value={edit?.notes || ""} onChange={e => setEdit({...edit,notes:e.target.value})} /></div>
    </div><DialogFooter><Button variant="outline" onClick={() => setEdit(null)}>Cancel</Button><Button onClick={saveEdit} disabled={saving}>{saving ? 'Saving…' : 'Save Settlement'}</Button></DialogFooter></DialogContent></Dialog>

    <Dialog open={!!payment} onOpenChange={v => !v && setPayment(null)}><DialogContent className="max-w-md"><DialogHeader><DialogTitle>Pay {payment?.driver_name}</DialogTitle><DialogDescription>Outstanding: {money(payment?.outstanding)}</DialogDescription></DialogHeader><div className="space-y-3"><div><Label className="text-xs">Amount (₹)</Label><Input type="number" value={payment?.amount ?? ""} onChange={e => setPayment({...payment,amount:e.target.value})} /></div><div><Label className="text-xs">Date</Label><Input type="date" value={payment?.date || today()} onChange={e => setPayment({...payment,date:e.target.value})} /></div><div><Label className="text-xs">Mode</Label><select className="w-full h-9 rounded-md border border-border bg-background px-3 text-sm" value={payment?.mode || 'bank'} onChange={e => setPayment({...payment,mode:e.target.value})}><option>bank</option><option>upi</option><option>cash</option><option>cheque</option></select></div><div><Label className="text-xs">Notes</Label><Input value={payment?.notes || ''} onChange={e => setPayment({...payment,notes:e.target.value})} /></div>{payment?.payments?.length > 0 && <div className="border-t border-border pt-3 space-y-2"><div className="text-[10px] uppercase tracking-widest text-muted-foreground">Recorded payments</div>{payment.payments.map(p => <div key={p.id} className="flex items-center justify-between text-xs border border-border rounded px-2 py-1.5"><span>{p.date} · {p.mode} · {money(p.amount)}</span><Button type="button" variant="ghost" size="icon" className="h-6 w-6" title="Reverse payment" onClick={() => deletePayment(payment.id, p.id)}><Trash2 className="w-3 h-3 text-destructive" /></Button></div>)}</div>}</div><DialogFooter><Button variant="outline" onClick={() => setPayment(null)}>Cancel</Button><Button onClick={addPayment} disabled={saving}>Record Payment</Button></DialogFooter></DialogContent></Dialog>
  </div>;
}
