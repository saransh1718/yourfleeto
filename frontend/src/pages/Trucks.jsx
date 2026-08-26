import React, { useEffect, useMemo, useState } from "react";
import CrudTable, { statusBadge } from "@/components/CrudTable";
import { PageHeader } from "@/components/Shared";
import api from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Truck, IndianRupee, Gauge, Wrench, Fuel, ShieldAlert, TrendingUp, RefreshCw, Eye } from "lucide-react";
import { toast } from "sonner";

const money = (value) => new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
}).format(Number(value || 0));

const number = (value) => new Intl.NumberFormat("en-IN", {
  maximumFractionDigits: 1,
}).format(Number(value || 0));

function MetricCard({ icon: Icon, label, value, hint }) {
  return (
    <Card className="bg-card/80">
      <CardContent className="pt-5">
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-[11px] uppercase tracking-widest text-muted-foreground font-mono-tab">{label}</p>
            <p className="mt-2 text-2xl font-bold tracking-tight">{value}</p>
            {hint && <p className="mt-1 text-xs text-muted-foreground">{hint}</p>}
          </div>
          <Icon className="w-5 h-5 text-primary" />
        </div>
      </CardContent>
    </Card>
  );
}

function RiskBadge({ row }) {
  const expired = Number(row?.expired_documents || 0);
  const expiring = Number(row?.expiring_documents || 0);
  const anomalies = Number(row?.fuel_anomalies || 0);
  if (expired > 0) return <Badge variant="destructive">{expired} expired</Badge>;
  if (expiring > 0 || anomalies > 0) return <Badge className="bg-amber-500/15 text-amber-600 border border-amber-500/30 hover:bg-amber-500/15">Attention</Badge>;
  return <Badge className="bg-emerald-500/15 text-emerald-600 border border-emerald-500/30 hover:bg-emerald-500/15">Healthy</Badge>;
}

function TruckDetail({ row, open, onOpenChange }) {
  if (!row) return null;
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-3xl max-h-[85vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-xl">
            <Truck className="w-5 h-5" /> {row.registration || "Truck"} — 360° Intelligence
          </DialogTitle>
        </DialogHeader>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 pt-2">
          <MetricCard icon={IndianRupee} label="Revenue" value={money(row.revenue)} hint={`${row.trip_count || 0} recorded trips`} />
          <MetricCard icon={TrendingUp} label="Estimated Profit" value={money(row.estimated_profit)} hint={`${row.profit_margin_pct || 0}% margin`} />
          <MetricCard icon={Gauge} label="Distance" value={`${number(row.distance_km)} km`} hint={`${money(row.revenue_per_km)}/km revenue`} />
          <MetricCard icon={Fuel} label="Fuel Cost" value={money(row.fuel_cost)} hint={row.average_mileage ? `${row.average_mileage} km/l average` : "Mileage not available"} />
          <MetricCard icon={Wrench} label="Maintenance" value={money(row.maintenance_cost)} hint={`${row.completed_trips || 0} completed trips`} />
          <MetricCard icon={ShieldAlert} label="Compliance" value={`${Number(row.expired_documents || 0)} expired`} hint={`${Number(row.expiring_documents || 0)} expiring within 30 days`} />
        </div>

        <Card className="mt-4">
          <CardHeader className="pb-3"><CardTitle className="text-sm">Performance Breakdown</CardTitle></CardHeader>
          <CardContent className="grid grid-cols-2 gap-y-4 text-sm">
            <div><p className="text-muted-foreground">Operating cost</p><p className="font-semibold">{money(row.total_operating_cost)}</p></div>
            <div><p className="text-muted-foreground">Cost per km</p><p className="font-semibold">{money(row.cost_per_km)}</p></div>
            <div><p className="text-muted-foreground">Profit per km</p><p className="font-semibold">{money(row.profit_per_km)}</p></div>
            <div><p className="text-muted-foreground">Fuel anomalies</p><p className="font-semibold">{Number(row.fuel_anomalies || 0)}</p></div>
          </CardContent>
        </Card>
      </DialogContent>
    </Dialog>
  );
}

export default function Trucks() {
  const [analytics, setAnalytics] = useState(null);
  const [loadingAnalytics, setLoadingAnalytics] = useState(true);
  const [selected, setSelected] = useState(null);
  const [dialogOpen, setDialogOpen] = useState(false);

  const loadAnalytics = async () => {
    setLoadingAnalytics(true);
    try {
      const { data } = await api.get("/ai/fleet-analytics");
      setAnalytics(data);
    } catch (e) {
      console.error(e);
      toast.error("Truck intelligence could not be loaded. Basic truck management is still available.");
    } finally {
      setLoadingAnalytics(false);
    }
  };

  useEffect(() => { loadAnalytics(); }, []);

  const intelligenceById = useMemo(() => {
    const map = new Map();
    (analytics?.trucks || []).forEach((item) => map.set(String(item.truck_id), item));
    return map;
  }, [analytics]);

  const financials = analytics?.fleet_financials || {};
  const leaders = analytics?.leaders || {};
  const bestRevenue = leaders.highest_revenue_trucks?.[0];
  const bestProfit = leaders.highest_profit_trucks?.[0];

  const openDetail = (truck) => {
    const detail = intelligenceById.get(String(truck.id));
    if (!detail) {
      toast.message("Intelligence is still loading for this truck.");
      return;
    }
    setSelected(detail);
    setDialogOpen(true);
  };

  return (
    <div>
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <PageHeader title="Trucks" subtitle="Manage your vehicles and see real operational intelligence for every truck." testId="trucks-header" />
        <Button variant="outline" onClick={loadAnalytics} disabled={loadingAnalytics} className="self-start">
          <RefreshCw className={`w-4 h-4 mr-2 ${loadingAnalytics ? "animate-spin" : ""}`} />
          Refresh intelligence
        </Button>
      </div>

      <section className="mb-6">
        <div className="flex items-center justify-between mb-3">
          <div>
            <p className="text-[11px] uppercase tracking-widest text-primary font-mono-tab">Fleet Intelligence</p>
            <h2 className="text-lg font-semibold mt-1">What your trucks are actually contributing</h2>
          </div>
          {analytics && <Badge variant="outline">Live from recorded data</Badge>}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
          <MetricCard icon={Truck} label="Tracked Trucks" value={analytics?.data_coverage?.trucks ?? "—"} hint="Vehicles in your fleet" />
          <MetricCard icon={IndianRupee} label="Fleet Revenue" value={analytics ? money(financials.trip_revenue) : "—"} hint="From recorded trips" />
          <MetricCard icon={TrendingUp} label="Operating Profit" value={analytics ? money(financials.estimated_operating_profit) : "—"} hint="Recorded income minus costs" />
          <MetricCard icon={Gauge} label="Profit per km" value={analytics ? money(financials.profit_per_km) : "—"} hint={`${analytics ? number(financials.distance_km) : "—"} km recorded`} />
        </div>
      </section>

      {analytics && (bestRevenue || bestProfit) && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mb-6">
          {bestRevenue && (
            <Card>
              <CardContent className="py-4 flex items-center justify-between gap-4">
                <div>
                  <p className="text-xs text-muted-foreground">Highest revenue truck</p>
                  <p className="font-semibold mt-1">{bestRevenue.registration || "—"}</p>
                </div>
                <p className="text-lg font-bold">{money(bestRevenue.revenue)}</p>
              </CardContent>
            </Card>
          )}
          {bestProfit && (
            <Card>
              <CardContent className="py-4 flex items-center justify-between gap-4">
                <div>
                  <p className="text-xs text-muted-foreground">Highest profit truck</p>
                  <p className="font-semibold mt-1">{bestProfit.registration || "—"}</p>
                </div>
                <p className="text-lg font-bold">{money(bestProfit.estimated_profit)}</p>
              </CardContent>
            </Card>
          )}
        </div>
      )}

      <CrudTable
        endpoint="trucks"
        title="Truck"
        testIdPrefix="trucks"
        initial={{ status: "active", ownership: "owned" }}
        fields={[
          { key: "reg_number", label: "Registration Number", required: true },
          { key: "truck_type", label: "Type (e.g. 10-wheeler)" },
          { key: "make", label: "Make" },
          { key: "model", label: "Model" },
          { key: "year", label: "Year", type: "number" },
          { key: "capacity_tons", label: "Capacity (tons)", type: "number", step: "0.1" },
          { key: "current_odometer", label: "Odometer (km)", type: "number" },
          { key: "ownership", label: "Ownership", type: "select", options: ["owned", "leased", "attached"] },
          { key: "status", label: "Status", type: "select", options: ["active", "idle", "in_maintenance", "retired"] },
          { key: "notes", label: "Notes", type: "textarea", full: true },
        ]}
        columns={[
          { key: "reg_number", label: "Reg No", render: (v) => <span className="font-mono-tab font-semibold">{v}</span> },
          { key: "truck_type", label: "Type" },
          { key: "make", label: "Make/Model", render: (_, r) => `${r.make || ""} ${r.model || ""}`.trim() || "—" },
          { key: "capacity_tons", label: "Capacity", render: (v) => v ? `${v} T` : "—" },
          { key: "current_odometer", label: "Odometer", render: (v) => v ? `${Number(v).toLocaleString("en-IN")} km` : "—" },
          { key: "status", label: "Status", render: statusBadge },
          { key: "intelligence", label: "Intelligence", render: (_, r) => {
            const item = intelligenceById.get(String(r.id));
            if (loadingAnalytics) return <span className="text-xs text-muted-foreground">Loading…</span>;
            if (!item) return <span className="text-xs text-muted-foreground">No data</span>;
            return <div className="space-y-1"><RiskBadge row={item} /><p className="text-xs text-muted-foreground">Profit: {money(item.estimated_profit)}</p></div>;
          }},
          { key: "view", label: "360°", render: (_, r) => (
            <Button size="sm" variant="outline" onClick={() => openDetail(r)} disabled={!intelligenceById.get(String(r.id))}>
              <Eye className="w-3.5 h-3.5 mr-1.5" /> View
            </Button>
          )},
        ]}
      />

      <TruckDetail row={selected} open={dialogOpen} onOpenChange={setDialogOpen} />
    </div>
  );
}
