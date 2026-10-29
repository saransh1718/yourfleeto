import React, { useEffect, useMemo, useState } from "react";
import api from "@/lib/api";
import { PageHeader, inr } from "@/components/Shared";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from "@/components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { Plus, Search, Play, CheckCircle2, Eye, Pencil, Trash2, CreditCard, Receipt } from "lucide-react";
import { toast } from "sonner";

const statusMeta = {
  planned: { label: "Planned", cls: "bg-muted text-muted-foreground border-border" },
  in_transit: { label: "Running", cls: "bg-blue-500/15 text-blue-500 border-blue-500/30" },
  delivered: { label: "Completed", cls: "bg-green-500/15 text-green-500 border-green-500/30" },
  cancelled: { label: "Cancelled", cls: "bg-red-500/15 text-red-500 border-red-500/30" },
};

const expenseLabels = {
  fuel: "Fuel",
  driver_allowance: "Driver allowance",
  loading_unloading: "Loading / unloading",
  parking: "Parking",
  food: "Food",
  other: "Other",
};

const emptyForm = {
  truck_id: "", driver_id: "", customer_id: "", from_location: "", to_location: "",
  scheduled_start_date: "", distance_km: "", freight_amount: "", advance: 0,
  goods: "", weight_tons: "", status: "planned", notes: "",
};

function StatusBadge({ status }) {
  const meta = statusMeta[status] || statusMeta.planned;
  return <Badge variant="outline" className={`uppercase text-[10px] tracking-wider ${meta.cls}`}>{meta.label}</Badge>;
}

function Money({ value }) {
  return <span className="font-mono-tab">{inr(Number(value || 0))}</span>;
}

function Field({ label, children, required }) {
  return <div><Label className="text-xs">{label}{required && " *"}</Label>{children}</div>;
}

export default function Trips() {
  const [trips, setTrips] = useState([]);
  const [trucks, setTrucks] = useState([]);
  const [drivers, setDrivers] = useState([]);
  const [customers, setCustomers] = useState([]);
  const [q, setQ] = useState("");
  const [loading, setLoading] = useState(true);
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState(emptyForm);
  const [saving, setSaving] = useState(false);
  const [selected, setSelected] = useState(null);
  const [summary, setSummary] = useState(null);
  const [summaryLoading, setSummaryLoading] = useState(false);
  const [paymentOpen, setPaymentOpen] = useState(false);
  const [expenseOpen, setExpenseOpen] = useState(false);
  const [payment, setPayment] = useState({ amount: "", date: new Date().toISOString().slice(0, 10), mode: "bank", notes: "" });
  const [expense, setExpense] = useState({ amount: "", date: new Date().toISOString().slice(0, 10), category: "other", description: "", liters: "", rate_per_liter: "", odometer: "", location: "" });

  const load = async () => {
    setLoading(true);
    try {
      const [tripsRes, trucksRes, driversRes, customersRes] = await Promise.all([
        api.get("/trips"), api.get("/trucks"), api.get("/drivers"), api.get("/customers"),
      ]);
      setTrips(tripsRes.data || []);
      setTrucks(trucksRes.data || []);
      setDrivers(driversRes.data || []);
      setCustomers(customersRes.data || []);
    } catch (e) {
      toast.error("Failed to load trip data");
    } finally { setLoading(false); }
  };

  useEffect(() => { load(); }, []);

  const filtered = useMemo(() => {
    if (!q) return trips;
    const s = q.toLowerCase();
    return trips.filter(r => JSON.stringify(r).toLowerCase().includes(s));
  }, [trips, q]);

  const openAdd = () => { setEditing(null); setForm(emptyForm); setFormOpen(true); };
  const openEdit = (row) => {
    setEditing(row);
    setForm({
      ...emptyForm, ...row,
      scheduled_start_date: row.scheduled_start_date || "",
      distance_km: row.distance_km ?? "",
      freight_amount: row.freight_amount ?? "",
      advance: row.advance ?? 0,
      weight_tons: row.weight_tons ?? "",
    });
    setFormOpen(true);
  };

  const saveTrip = async () => {
    if (!form.truck_id || !form.from_location || !form.to_location || form.freight_amount === "") {
      toast.error("Truck, From, To and Freight are required.");
      return;
    }
    setSaving(true);
    try {
      const payload = { ...form };
      ["distance_km", "freight_amount", "advance", "weight_tons"].forEach(k => {
        if (payload[k] !== "" && payload[k] != null) payload[k] = Number(payload[k]);
        else if (["distance_km", "advance"].includes(k)) payload[k] = 0;
        else delete payload[k];
      });
      // Never let the form manually set actual lifecycle timestamps/dates.
      delete payload.start_date; delete payload.end_date;
      if (editing) await api.put(`/trips/${editing.id}`, payload);
      else await api.post("/trips", payload);
      toast.success(editing ? "Trip updated" : "Trip created");
      setFormOpen(false); setEditing(null); await load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Could not save trip");
    } finally { setSaving(false); }
  };

  const lifecycle = async (row, action) => {
    try {
      await api.post(`/trips/${row.id}/${action}`);
      toast.success(action === "start" ? "Trip started — actual start date saved" : "Trip completed — actual end date saved");
      await load();
      if (selected?.id === row.id) await openSummary({ ...row, status: action === "start" ? "in_transit" : "delivered" });
    } catch (e) {
      toast.error(e?.response?.data?.detail || `Could not ${action} trip`);
    }
  };

  const deleteTrip = async (row) => {
    if (!window.confirm(`Delete trip ${row.lr_number || ""}? This also removes its linked payments and trip expenses.`)) return;
    try {
      await api.delete(`/trips/${row.id}`);
      toast.success("Trip deleted");
      if (selected?.id === row.id) { setSelected(null); setSummary(null); }
      await load();
    } catch (e) { toast.error(e?.response?.data?.detail || "Delete failed"); }
  };

  const openSummary = async (row) => {
    setSelected(row); setSummaryLoading(true);
    try { const { data } = await api.get(`/trips/${row.id}/summary`); setSummary(data); }
    catch (e) { toast.error(e?.response?.data?.detail || "Could not load trip details"); }
    finally { setSummaryLoading(false); }
  };

  const addPayment = async () => {
    if (!payment.amount || Number(payment.amount) <= 0) return toast.error("Enter a valid payment amount");
    try {
      await api.post(`/trips/${selected.id}/payments`, { ...payment, amount: Number(payment.amount) });
      toast.success("Payment recorded and balance updated");
      setPaymentOpen(false); setPayment({ amount: "", date: new Date().toISOString().slice(0, 10), mode: "bank", notes: "" });
      await openSummary(selected); await load();
    } catch (e) { toast.error(e?.response?.data?.detail || "Could not record payment"); }
  };

  const addExpense = async () => {
    if (expense.category === "fuel") {
      if (!expense.liters || Number(expense.liters) <= 0 || !expense.rate_per_liter || Number(expense.rate_per_liter) <= 0) {
        return toast.error("Enter valid fuel liters and rate");
      }
    } else if (!expense.amount || Number(expense.amount) <= 0) {
      return toast.error("Enter a valid expense amount");
    }
    try {
      const payload = { ...expense };
      if (expense.category === "fuel") {
        payload.liters = Number(expense.liters);
        payload.rate_per_liter = Number(expense.rate_per_liter);
        payload.amount = payload.liters * payload.rate_per_liter;
        if (payload.odometer !== "") payload.odometer = Number(payload.odometer);
        else delete payload.odometer;
      } else {
        payload.amount = Number(expense.amount);
        delete payload.liters; delete payload.rate_per_liter; delete payload.odometer; delete payload.location;
      }
      await api.post(`/trips/${selected.id}/expenses`, payload);
      toast.success(expense.category === "fuel" ? "Fuel recorded — Fuel & Accounts updated automatically" : "Trip expense recorded — Accounts will include it automatically");
      setExpenseOpen(false); setExpense({ amount: "", date: new Date().toISOString().slice(0, 10), category: "other", description: "", liters: "", rate_per_liter: "", odometer: "", location: "" });
      await openSummary(selected);
    } catch (e) { toast.error(e?.response?.data?.detail || "Could not record expense"); }
  };

  const removeLinked = async (type, id) => {
    if (!window.confirm("Delete this linked record?")) return;
    try {
      await api.delete(`/trips/${selected.id}/${type}/${id}`);
      toast.success("Deleted"); await openSummary(selected); await load();
    } catch (e) { toast.error(e?.response?.data?.detail || "Delete failed"); }
  };

  return (
    <div>
      <PageHeader title="Trips" subtitle="Manage trip lifecycle, customer payments and linked operating expenses." testId="trips-header"
        action={<Button onClick={openAdd} data-testid="trips-add-btn"><Plus className="w-4 h-4 mr-2" /> Add Trip</Button>}
      />

      <div className="flex flex-col sm:flex-row gap-3 mb-4">
        <div className="flex-1 relative">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-muted-foreground" />
          <Input value={q} onChange={e => setQ(e.target.value)} placeholder="Search trips, LR, route, truck..." className="pl-9" data-testid="trips-search" />
        </div>
      </div>

      {loading ? <div className="text-sm text-muted-foreground">Loading…</div> :
        filtered.length === 0 ? <div className="border border-border rounded-md p-8 text-center text-sm text-muted-foreground">No trips found.</div> :
        <div className="border border-border rounded-md overflow-auto bg-card">
          <Table>
            <TableHeader><TableRow className="bg-muted/50">
              {["LR #", "Route", "Status", "Start", "End", "Truck", "Freight", "Balance", "Actions"].map(h =>
                <TableHead key={h} className="text-[11px] uppercase tracking-widest font-mono-tab whitespace-nowrap">{h}</TableHead>)}
            </TableRow></TableHeader>
            <TableBody>{filtered.map(r => (
              <TableRow key={r.id} data-testid={`trips-row-${r.id}`}>
                <TableCell className="font-mono-tab text-primary text-xs">{r.lr_number || "—"}</TableCell>
                <TableCell className="whitespace-nowrap">{r.from_location} → {r.to_location}</TableCell>
                <TableCell><StatusBadge status={r.status} /></TableCell>
                <TableCell className="whitespace-nowrap">{r.start_date || (r.scheduled_start_date ? `Scheduled ${r.scheduled_start_date}` : "—")}</TableCell>
                <TableCell className="whitespace-nowrap">{r.end_date || "—"}</TableCell>
                <TableCell>{trucks.find(t => t.id === r.truck_id)?.reg_number || "—"}</TableCell>
                <TableCell><Money value={r.freight_amount} /></TableCell>
                <TableCell><span className="text-primary"><Money value={r.balance} /></span></TableCell>
                <TableCell className="whitespace-nowrap">
                  {r.status === "planned" && <Button size="sm" onClick={() => lifecycle(r, "start")}><Play className="w-3 h-3 mr-1" /> Start Trip</Button>}
                  {r.status === "in_transit" && <Button size="sm" onClick={() => lifecycle(r, "complete")}><CheckCircle2 className="w-3 h-3 mr-1" /> Complete</Button>}
                  <Button variant="ghost" size="icon" onClick={() => openSummary(r)} title="Trip details"><Eye className="w-4 h-4" /></Button>
                  <Button variant="ghost" size="icon" onClick={() => openEdit(r)} title="Edit"><Pencil className="w-4 h-4" /></Button>
                  <Button variant="ghost" size="icon" onClick={() => deleteTrip(r)} title="Delete"><Trash2 className="w-4 h-4 text-destructive" /></Button>
                </TableCell>
              </TableRow>
            ))}</TableBody>
          </Table>
        </div>}

      <Dialog open={formOpen} onOpenChange={setFormOpen}>
        <DialogContent className="max-w-3xl max-h-[88vh] overflow-y-auto">
          <DialogHeader><DialogTitle>{editing ? "Edit Trip" : "Add Trip"}</DialogTitle>
            <DialogDescription>Actual dates are captured automatically when you start and complete the trip.</DialogDescription></DialogHeader>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Field label="Truck" required><select className="w-full h-9 rounded-md border border-border bg-background px-3 text-sm" value={form.truck_id} onChange={e => setForm({...form, truck_id:e.target.value})}>
              <option value="">Select truck</option>{trucks.map(t => <option key={t.id} value={t.id}>{t.reg_number}</option>)}</select></Field>
            <Field label="Driver"><select className="w-full h-9 rounded-md border border-border bg-background px-3 text-sm" value={form.driver_id || ""} onChange={e => setForm({...form, driver_id:e.target.value})}>
              <option value="">—</option>{drivers.map(d => <option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
            <Field label="Customer"><select className="w-full h-9 rounded-md border border-border bg-background px-3 text-sm" value={form.customer_id || ""} onChange={e => setForm({...form, customer_id:e.target.value})}>
              <option value="">—</option>{customers.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
            <Field label="Scheduled Start Date (optional)"><Input type="date" value={form.scheduled_start_date || ""} onChange={e => setForm({...form, scheduled_start_date:e.target.value})} /></Field>
            <Field label="From" required><Input value={form.from_location} onChange={e => setForm({...form, from_location:e.target.value})} /></Field>
            <Field label="To" required><Input value={form.to_location} onChange={e => setForm({...form, to_location:e.target.value})} /></Field>
            <Field label="Distance (km)"><Input type="number" value={form.distance_km} onChange={e => setForm({...form, distance_km:e.target.value})} /></Field>
            <Field label="Freight Amount (₹)" required><Input type="number" value={form.freight_amount} onChange={e => setForm({...form, freight_amount:e.target.value})} /></Field>
            <Field label="Advance Received (₹)"><Input type="number" value={form.advance} onChange={e => setForm({...form, advance:e.target.value})} /></Field>
            <Field label="Goods"><Input value={form.goods || ""} onChange={e => setForm({...form, goods:e.target.value})} /></Field>
            <Field label="Weight (T)"><Input type="number" step="0.1" value={form.weight_tons} onChange={e => setForm({...form, weight_tons:e.target.value})} /></Field>
            <Field label="Status"><select className="w-full h-9 rounded-md border border-border bg-background px-3 text-sm" value={form.status} onChange={e => setForm({...form, status:e.target.value})}>
              <option value="planned">Planned</option><option value="cancelled">Cancelled</option>
            </select></Field>
            <div className="sm:col-span-2"><Field label="Notes"><Textarea value={form.notes || ""} onChange={e => setForm({...form, notes:e.target.value})} /></Field></div>
            <div className="sm:col-span-2 rounded-md border border-border bg-muted/20 p-4 text-xs text-muted-foreground">
              <strong>Lifecycle:</strong> Create as <b>Planned</b>. Press <b>Start Trip</b> to save the actual start date/time. Press <b>Complete</b> to save the actual end date/time.
            </div>
          </div>
          <DialogFooter><Button variant="outline" onClick={() => setFormOpen(false)}>Cancel</Button><Button onClick={saveTrip} disabled={saving}>{saving ? "Saving…" : editing ? "Update Trip" : "Create Trip"}</Button></DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={!!selected} onOpenChange={(v) => { if (!v) { setSelected(null); setSummary(null); } }}>
        <DialogContent className="max-w-5xl max-h-[90vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>{selected?.lr_number || "Trip"} · Trip Details</DialogTitle>
            <DialogDescription>{selected ? `${selected.from_location} → ${selected.to_location}` : ""}</DialogDescription>
          </DialogHeader>
          {summaryLoading || !summary ? <div className="py-8 text-sm text-muted-foreground">Loading trip details…</div> : (
            <div className="space-y-5">
              <div className="flex flex-wrap items-center gap-3"><StatusBadge status={summary.trip.status} />
                {summary.trip.status === "planned" && <Button size="sm" onClick={() => lifecycle(summary.trip, "start")}><Play className="w-3 h-3 mr-1" /> Start Trip</Button>}
                {summary.trip.status === "in_transit" && <Button size="sm" onClick={() => lifecycle(summary.trip, "complete")}><CheckCircle2 className="w-3 h-3 mr-1" /> Complete Trip</Button>}
                <div className="text-xs text-muted-foreground">
                  {summary.trip.actual_start_at ? `Started ${new Date(summary.trip.actual_start_at).toLocaleString()}` : "Not started"}
                  {summary.trip.actual_end_at ? ` · Completed ${new Date(summary.trip.actual_end_at).toLocaleString()}` : ""}
                </div>
              </div>

              <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
                <Metric label="Freight" value={summary.financial.freight} />
                <Metric label="Received" value={summary.financial.total_received} />
                <Metric label="Balance Due" value={summary.financial.balance_due} />
                <Metric label="Trip Expenses" value={summary.financial.total_expenses} />
                <Metric label="Est. Profit" value={summary.financial.estimated_profit} />
              </div>

              <div className="grid lg:grid-cols-2 gap-4">
                <section className="border border-border rounded-md p-4">
                  <div className="flex justify-between items-center mb-3"><h3 className="text-sm font-semibold">Customer Payments</h3>
                    <Button size="sm" onClick={() => setPaymentOpen(true)} disabled={summary.financial.balance_due <= 0}><CreditCard className="w-3 h-3 mr-1" /> Add Payment</Button></div>
                  <div className="text-xs text-muted-foreground mb-3">Advance: <Money value={summary.financial.advance} /> · Additional: <Money value={summary.financial.additional_payments} /></div>
                  {summary.payments.length === 0 ? <div className="text-xs text-muted-foreground">No additional payments recorded.</div> :
                    <div className="space-y-2">{summary.payments.map(p => <div key={p.id} className="flex justify-between text-sm border-t border-border pt-2">
                      <span>{p.date} · {p.mode}</span><span><Money value={p.amount} /> <Button variant="ghost" size="icon" onClick={() => removeLinked("payments", p.id)}><Trash2 className="w-3 h-3 text-destructive" /></Button></span>
                    </div>)}</div>}
                </section>

                <section className="border border-border rounded-md p-4">
                  <div className="flex justify-between items-center mb-3"><h3 className="text-sm font-semibold">Trip Expenses</h3>
                    <Button size="sm" onClick={() => setExpenseOpen(true)}><Receipt className="w-3 h-3 mr-1" /> Add Expense</Button></div>
                  {summary.expenses.length === 0 && summary.fuel.length === 0 ? <div className="text-xs text-muted-foreground">No trip-level expenses recorded.</div> :
                    <div className="space-y-2">
                      {summary.expenses.map(e => <div key={`expense-${e.id}`} className="flex justify-between text-sm border-t border-border pt-2">
                        <span>{expenseLabels[e.category] || e.category}<small className="block text-xs text-muted-foreground">{e.date}{e.description ? ` · ${e.description}` : ""}</small></span>
                        <span><Money value={e.amount} /> <Button variant="ghost" size="icon" onClick={() => removeLinked("expenses", e.id)}><Trash2 className="w-3 h-3 text-destructive" /></Button></span>
                      </div>)}
                      {summary.fuel.map(f => <div key={`fuel-${f.id}`} className="flex justify-between text-sm border-t border-border pt-2">
                        <span>Fuel <small className="block text-xs text-muted-foreground">{f.date} · {f.liters} L × ₹{f.rate_per_liter}{f.location ? ` · ${f.location}` : ""}</small></span>
                        <span><Money value={f.total_cost} /> <Button variant="ghost" size="icon" onClick={() => removeLinked("fuel", f.id)}><Trash2 className="w-3 h-3 text-destructive" /></Button></span>
                      </div>)}
                    </div>}
                </section>
              </div>

              <section className="border border-border rounded-md p-4">
                <h3 className="text-sm font-semibold mb-3">Expense Sources Already Connected</h3>
                <div className="grid sm:grid-cols-3 gap-3 text-xs">
                  <div className="rounded border border-border p-3">Fuel<br/><b><Money value={summary.financial.fuel_cost} /></b><div className="text-muted-foreground">{summary.fuel.length} linked entries</div></div>
                  <div className="rounded border border-border p-3">Maintenance<br/><b><Money value={summary.financial.maintenance_cost} /></b><div className="text-muted-foreground">{summary.maintenance.length} entries during trip</div></div>
                  <div className="rounded border border-border p-3">Toll (FASTag)<br/><b><Money value={summary.financial.toll_cost} /></b><div className="text-muted-foreground">{summary.tolls.length} linked by truck/date</div></div>
                </div>
                <p className="mt-3 text-xs text-muted-foreground">Fuel, maintenance, tolls and trip expenses flow into Accounts automatically. Do not enter the same expense again manually.</p>
              </section>
            </div>
          )}
        </DialogContent>
      </Dialog>

      <Dialog open={paymentOpen} onOpenChange={setPaymentOpen}><DialogContent className="max-w-md">
        <DialogHeader><DialogTitle>Add Customer Payment</DialogTitle><DialogDescription>Record money received against this trip. Balance updates automatically.</DialogDescription></DialogHeader>
        <div className="space-y-3">
          <Field label="Amount (₹)" required><Input type="number" value={payment.amount} onChange={e => setPayment({...payment, amount:e.target.value})} /></Field>
          <Field label="Date"><Input type="date" value={payment.date} onChange={e => setPayment({...payment, date:e.target.value})} /></Field>
          <Field label="Mode"><select className="w-full h-9 rounded-md border border-border bg-background px-3 text-sm" value={payment.mode} onChange={e => setPayment({...payment, mode:e.target.value})}><option>bank</option><option>upi</option><option>cash</option><option>cheque</option></select></Field>
          <Field label="Notes"><Input value={payment.notes} onChange={e => setPayment({...payment, notes:e.target.value})} /></Field>
        </div>
        <DialogFooter><Button variant="outline" onClick={() => setPaymentOpen(false)}>Cancel</Button><Button onClick={addPayment}>Save Payment</Button></DialogFooter>
      </DialogContent></Dialog>

      <Dialog open={expenseOpen} onOpenChange={setExpenseOpen}><DialogContent className="max-w-md">
        <DialogHeader><DialogTitle>Add Trip Expense</DialogTitle><DialogDescription>Fuel is saved directly to the Fuel Log and automatically flows into Accounting and trip profitability.</DialogDescription></DialogHeader>
        <div className="space-y-3">
          <Field label="Category"><select className="w-full h-9 rounded-md border border-border bg-background px-3 text-sm" value={expense.category} onChange={e => setExpense({...expense, category:e.target.value, amount: ""})}>
            {Object.entries(expenseLabels).map(([k,v]) => <option key={k} value={k}>{v}</option>)}
          </select></Field>
          {expense.category === "fuel" ? <>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Liters" required><Input type="number" step="0.01" value={expense.liters} onChange={e => setExpense({...expense, liters:e.target.value})} /></Field>
              <Field label="₹ / Liter" required><Input type="number" step="0.01" value={expense.rate_per_liter} onChange={e => setExpense({...expense, rate_per_liter:e.target.value})} /></Field>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Odometer (km)"><Input type="number" value={expense.odometer} onChange={e => setExpense({...expense, odometer:e.target.value})} /></Field>
              <Field label="Location"><Input value={expense.location} onChange={e => setExpense({...expense, location:e.target.value})} /></Field>
            </div>
            <div className="rounded-md border border-border bg-muted/30 p-3 text-sm">Fuel cost: <b><Money value={Number(expense.liters || 0) * Number(expense.rate_per_liter || 0)} /></b><div className="text-xs text-muted-foreground mt-1">Truck and driver are taken automatically from this trip. Mileage/anomaly is calculated when possible.</div></div>
          </> : <Field label="Amount (₹)" required><Input type="number" value={expense.amount} onChange={e => setExpense({...expense, amount:e.target.value})} /></Field>}
          <Field label="Date"><Input type="date" value={expense.date} onChange={e => setExpense({...expense, date:e.target.value})} /></Field>
          <Field label="Description"><Input value={expense.description} onChange={e => setExpense({...expense, description:e.target.value})} /></Field>
        </div>
        <DialogFooter><Button variant="outline" onClick={() => setExpenseOpen(false)}>Cancel</Button><Button onClick={addExpense}>Save Expense</Button></DialogFooter>
      </DialogContent></Dialog>
    </div>
  );
}

function Metric({ label, value }) {
  return <div className="border border-border bg-card rounded-md p-3"><div className="text-[10px] uppercase tracking-widest text-muted-foreground">{label}</div><div className="mt-1 text-lg font-semibold"><Money value={value} /></div></div>;
}
