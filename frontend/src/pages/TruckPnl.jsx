import React, { useEffect, useMemo, useState } from "react";
import api from "@/lib/api";
import { PageHeader, StatTile, inr } from "@/components/Shared";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { toast } from "sonner";

function Money({ value }) { return <span className="font-mono-tab">{inr(value)}</span>; }
function pct(v) { return `${Number(v || 0).toFixed(1)}%`; }

export default function TruckPnl() {
  const now = new Date();
  const defaultMonth = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
  const [month, setMonth] = useState(defaultMonth);
  const [data, setData] = useState(null);
  const [selectedId, setSelectedId] = useState("");
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      const { data: result } = await api.get(`/ai/truck-pnl?month=${month}`);
      setData(result);
      if (selectedId && !result.rows.some(r => r.truck.id === selectedId)) setSelectedId("");
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Could not load truck P&L");
    } finally { setLoading(false); }
  };
  useEffect(() => { load(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [month]);

  const selected = useMemo(() => data?.rows?.find(r => r.truck.id === selectedId) || null, [data, selectedId]);
  const totals = data?.totals || {};
  const profitable = (data?.rows || []).filter(r => r.operating_profit > 0).length;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Truck P&L"
        subtitle="Truck-level profit and loss using actual trip revenue and linked operating costs."
        testId="truck-pnl-header"
        action={
          <div className="flex items-end gap-3">
            <div><Label className="text-xs">Month</Label><Input type="month" value={month} onChange={e => setMonth(e.target.value)} data-testid="truck-pnl-month" /></div>
            <div><Label className="text-xs">Truck</Label><select className="h-9 rounded-md border border-border bg-background px-3 text-sm min-w-[170px]" value={selectedId} onChange={e => setSelectedId(e.target.value)}><option value="">All trucks</option>{(data?.rows || []).map(r => <option key={r.truck.id} value={r.truck.id}>{r.truck.reg_number}</option>)}</select></div>
          </div>
        }
      />

      {!data ? (
        <div className="text-sm text-muted-foreground">{loading ? "Loading truck P&L…" : "No P&L data available. Please try again."}</div>
      ) : (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
            <StatTile testId="pnl-revenue" label="Revenue" value={inr(totals.total_revenue)} />
            <StatTile testId="pnl-cost" label="Operating Cost" value={inr(totals.operating_expense)} accent="secondary" />
            <StatTile testId="pnl-profit" label="Operating Profit" value={inr(totals.operating_profit)} sub={`${pct(totals.margin_pct)} margin`} />
            <StatTile testId="pnl-distance" label="Distance" value={`${Number(totals.distance_km || 0).toLocaleString()} km`} />
            <StatTile testId="pnl-profitable" label="Profitable Trucks" value={`${profitable}/${(data.rows || []).length}`} />
          </div>

          {selected && (
            <div className="border border-border rounded-md bg-card p-6 space-y-5">
              <div className="flex items-center justify-between gap-3">
                <div><div className="text-[11px] uppercase tracking-widest font-mono-tab text-primary">Selected Truck</div><h2 className="text-2xl font-display font-bold mt-1">{selected.truck.reg_number}</h2><div className="text-xs text-muted-foreground">{selected.truck.make || ""} {selected.truck.model || ""}{selected.driver ? ` · Driver: ${selected.driver.name}` : ""}</div></div>
                <Badge variant="outline" className={selected.operating_profit >= 0 ? "text-green-600 border-green-600/30" : "text-red-500 border-red-500/30"}>{selected.operating_profit >= 0 ? "Profitable" : "Loss"}</Badge>
              </div>
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
                <StatTile label="Revenue" value={inr(selected.total_revenue)} />
                <StatTile label="Operating Cost" value={inr(selected.operating_expense)} accent="secondary" />
                <StatTile label="Profit" value={inr(selected.operating_profit)} sub={`${pct(selected.margin_pct)} margin`} />
                <StatTile label="Cost / KM" value={inr(selected.cost_per_km)} sub={`${inr(selected.profit_per_km)} profit/km`} />
              </div>
              <Table><TableBody>
                <TableRow><TableCell>Trip revenue</TableCell><TableCell className="text-right"><Money value={selected.revenue} /></TableCell></TableRow>
                <TableRow><TableCell>Contract payments</TableCell><TableCell className="text-right"><Money value={selected.contract_revenue} /></TableCell></TableRow>
                <TableRow><TableCell>Fuel</TableCell><TableCell className="text-right"><Money value={selected.fuel} /></TableCell></TableRow>
                <TableRow><TableCell>Maintenance</TableCell><TableCell className="text-right"><Money value={selected.maintenance} /></TableCell></TableRow>
                <TableRow><TableCell>FASTag tolls</TableCell><TableCell className="text-right"><Money value={selected.toll} /></TableCell></TableRow>
                <TableRow><TableCell>Trip expenses</TableCell><TableCell className="text-right"><Money value={selected.trip_expenses} /></TableCell></TableRow>
                <TableRow><TableCell>Assigned driver salary</TableCell><TableCell className="text-right"><Money value={selected.driver_salary} /></TableCell></TableRow>
                <TableRow className="font-bold border-t"><TableCell>Operating profit</TableCell><TableCell className="text-right"><Money value={selected.operating_profit} /></TableCell></TableRow>
                <TableRow><TableCell>Contract investment <span className="text-xs text-muted-foreground">(separate)</span></TableCell><TableCell className="text-right"><Money value={selected.contract_investment} /></TableCell></TableRow>
                <TableRow className="font-bold"><TableCell>Net after investment</TableCell><TableCell className="text-right"><Money value={selected.net_after_investment} /></TableCell></TableRow>
              </TableBody></Table>
            </div>
          )}

          <div className="border border-border rounded-md overflow-auto bg-card">
            <div className="px-5 py-4 border-b border-border"><div className="text-[11px] font-mono-tab text-primary uppercase tracking-widest">Fleet P&L · {month}</div></div>
            <Table>
              <TableHeader><TableRow className="bg-muted/50">{["Truck", "Trips", "Revenue", "Fuel", "Maintenance", "Tolls", "Trip Exp.", "Driver", "Operating Cost", "Profit", "Margin"].map(h => <TableHead key={h} className="text-[10px] uppercase tracking-widest font-mono-tab whitespace-nowrap">{h}</TableHead>)}</TableRow></TableHeader>
              <TableBody>{data.rows.map(r => <TableRow key={r.truck.id} className="cursor-pointer" onClick={() => setSelectedId(r.truck.id)}>
                <TableCell className="font-mono-tab text-primary font-semibold">{r.truck.reg_number}</TableCell>
                <TableCell>{r.trip_count}</TableCell><TableCell><Money value={r.total_revenue} /></TableCell><TableCell><Money value={r.fuel} /></TableCell><TableCell><Money value={r.maintenance} /></TableCell><TableCell><Money value={r.toll} /></TableCell><TableCell><Money value={r.trip_expenses} /></TableCell><TableCell><Money value={r.driver_salary} /></TableCell><TableCell><Money value={r.operating_expense} /></TableCell><TableCell className={r.operating_profit < 0 ? "text-red-500" : "text-green-600"}><Money value={r.operating_profit} /></TableCell><TableCell>{pct(r.margin_pct)}</TableCell>
              </TableRow>)}
              {data.rows.length === 0 && <TableRow><TableCell colSpan={11} className="text-center text-sm text-muted-foreground py-10">No truck data for this month.</TableCell></TableRow>}
              </TableBody>
            </Table>
          </div>

          <div className="text-xs text-muted-foreground border border-dashed border-border rounded-md p-4">
            <div className="font-medium text-foreground mb-1">How this P&L works</div>
            <ul className="list-disc pl-5 space-y-1">{data.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
          </div>
        </>
      )}
    </div>
  );
}
