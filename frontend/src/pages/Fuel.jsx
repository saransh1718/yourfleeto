import React, { useEffect, useState } from "react";
import api from "@/lib/api";
import CrudTable from "@/components/CrudTable";
import { PageHeader, StatTile, inr } from "@/components/Shared";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { AlertTriangle, Fuel as FuelIcon, Gauge, Link2, TrendingUp } from "lucide-react";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis, CartesianGrid } from "recharts";
import { toast } from "sonner";

export default function FuelPage() {
  const [trucks, setTrucks] = useState([]);
  const [drivers, setDrivers] = useState([]);
  const [trips, setTrips] = useState([]);
  const [intel, setIntel] = useState(null);

  const loadIntel = async () => {
    try {
      const f = await api.get("/ai/fuel-intelligence");
      setIntel(f.data || null);
    } catch (e) {
      const detail = e?.response?.data?.detail;
      toast.error(detail ? `Fuel intelligence could not be loaded: ${detail}` : "Fuel intelligence could not be loaded.");
    }
  };

  useEffect(() => {
    Promise.all([api.get("/trucks"), api.get("/drivers"), api.get("/trips")])
      .then(([t, d, tr]) => {
        setTrucks(Array.isArray(t.data) ? t.data : []);
        setDrivers(Array.isArray(d.data) ? d.data : []);
        setTrips(Array.isArray(tr.data) ? tr.data : []);
      })
      .catch(() => {});
    loadIntel();
  }, []);

  const summary = intel?.summary || {};
  const truckRows = intel?.trucks || [];
  const anomalyCount = Number(summary.anomalies || 0);

  return (
    <div className="space-y-6">
      <PageHeader title="Fuel Log" subtitle="Refills, mileage efficiency, trip linkage and fuel anomalies — all calculated from your actual records." testId="fuel-header" />

      <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
        <StatTile label="Fuel Cost" value={inr(summary.total_cost)} sub={`${Number(summary.fuel_entries || 0)} entries`} />
        <StatTile label="Fuel Volume" value={`${Number(summary.total_liters || 0).toLocaleString("en-IN", { maximumFractionDigits: 0 })} L`} sub={`Avg ₹${Number(summary.average_rate || 0).toFixed(2)}/L`} accent="secondary" />
        <StatTile label="Trip Linked" value={summary.trip_linked_entries || 0} sub={`${Number(summary.trip_linked_liters || 0).toFixed(1)} L linked`} />
        <StatTile label="Fuel / Trip km" value={`₹${Number(summary.fuel_cost_per_trip_km || 0).toFixed(2)}`} sub="Fleet-level indicator" accent="secondary" />
        <StatTile label="Anomalies" value={anomalyCount} sub={anomalyCount ? "Needs review" : "No range flags"} />
      </div>

      <div className="grid lg:grid-cols-3 gap-4">
        <Card className="lg:col-span-2">
          <CardHeader><CardTitle className="font-display flex items-center gap-2"><TrendingUp className="w-4 h-4" /> Monthly Fuel Cost</CardTitle></CardHeader>
          <CardContent className="h-64">
            {intel?.monthly?.length ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={intel.monthly} margin={{ top: 5, right: 10, left: 0, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="month" fontSize={11} />
                  <YAxis fontSize={11} tickFormatter={(v) => `₹${Math.round(v / 1000)}k`} />
                  <Tooltip formatter={(v) => inr(v)} />
                  <Bar dataKey="cost" name="Fuel cost" />
                </BarChart>
              </ResponsiveContainer>
            ) : <div className="h-full flex items-center justify-center text-sm text-muted-foreground">No fuel history yet.</div>}
          </CardContent>
        </Card>

        <Card>
          <CardHeader><CardTitle className="font-display flex items-center gap-2"><Gauge className="w-4 h-4" /> Fleet Distance</CardTitle></CardHeader>
          <CardContent>
            <div className="text-3xl font-mono-tab font-bold">{Number(summary.fleet_trip_distance_km || 0).toLocaleString("en-IN")} km</div>
            <p className="text-xs text-muted-foreground mt-2">Recorded non-cancelled trip distance. Fuel cost/km is not used to invent truck-level allocations.</p>
            <div className="mt-5 text-sm flex items-center justify-between border-t pt-4">
              <span className="text-muted-foreground">Trip-linked fuel</span>
              <span className="font-mono-tab">{Number(summary.trip_linked_liters || 0).toFixed(1)} L</span>
            </div>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader><CardTitle className="font-display flex items-center gap-2"><FuelIcon className="w-4 h-4" /> Truck Fuel Efficiency</CardTitle></CardHeader>
        <CardContent className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr className="text-left border-b text-muted-foreground"><th className="py-3 pr-4">Truck</th><th>Entries</th><th>Liters</th><th>Fuel Cost</th><th>Avg km/L</th><th>₹/L</th><th>Flags</th></tr></thead>
            <tbody>{truckRows.map(r => <tr key={r.truck_id} className="border-b last:border-0">
              <td className="py-3 pr-4 font-mono-tab font-semibold">{r.registration}</td>
              <td>{r.fuel_entries}</td><td>{Number(r.liters || 0).toFixed(1)}</td><td>{inr(r.fuel_cost)}</td>
              <td>{r.average_mileage ? `${r.average_mileage} km/L` : <span className="text-muted-foreground">Insufficient</span>}</td>
              <td>₹{Number(r.cost_per_liter || 0).toFixed(2)}</td>
              <td>{r.anomalies ? <Badge variant="outline" className="border-destructive/40 text-destructive"><AlertTriangle className="w-3 h-3 mr-1" />{r.anomalies}</Badge> : <span className="text-muted-foreground">—</span>}</td>
            </tr>)}</tbody>
          </table>
          {!truckRows.length && <div className="py-8 text-center text-sm text-muted-foreground">Add fuel entries to see truck-level intelligence.</div>}
        </CardContent>
      </Card>

      {anomalyCount > 0 && <Card className="border-destructive/30">
        <CardHeader><CardTitle className="font-display flex items-center gap-2 text-destructive"><AlertTriangle className="w-4 h-4" /> Fuel Anomalies</CardTitle></CardHeader>
        <CardContent className="space-y-2">
          {(intel?.anomalies || []).slice(0, 8).map(a => <div key={a.fuel_id} className="flex flex-wrap items-center justify-between gap-2 border-b last:border-0 py-2 text-sm">
            <span><b>{a.registration}</b> · {a.date}</span><span className="font-mono-tab">{a.mileage} km/L</span><span className="text-xs text-muted-foreground">{a.reason}</span>
          </div>)}
        </CardContent>
      </Card>}

      <Card>
        <CardHeader><CardTitle className="font-display flex items-center gap-2"><Link2 className="w-4 h-4" /> Fuel Entry</CardTitle></CardHeader>
        <CardContent>
          <CrudTable
            endpoint="fuel"
            title="Fuel Entry"
            testIdPrefix="fuel"
            onDataChange={() => loadIntel()}
            fields={[
              { key: "truck_id", label: "Truck", type: "select", required: true, options: trucks.map(t => ({ value: t.id, label: t.reg_number })) },
              { key: "driver_id", label: "Driver", type: "select", options: [{ value: "__none__", label: "—" }, ...drivers.map(d => ({ value: d.id, label: d.name }))] },
              { key: "trip_id", label: "Trip (optional)", type: "select", options: [{ value: "__none__", label: "— None —" }, ...trips.map(tr => ({ value: tr.id, label: `${tr.lr_number || tr.id.slice(0, 8)} · ${tr.from_location} → ${tr.to_location}` }))] },
              { key: "date", label: "Date", type: "date", required: true },
              { key: "liters", label: "Liters", type: "number", step: "0.01", required: true },
              { key: "rate_per_liter", label: "₹ / Liter", type: "number", step: "0.01", required: true },
              { key: "odometer", label: "Odometer (km)", type: "number" },
              { key: "location", label: "Location" },
              { key: "notes", label: "Notes", type: "textarea", full: true },
            ]}
            columns={[
              { key: "date", label: "Date" },
              { key: "truck_id", label: "Truck", render: (v) => trucks.find(t => t.id === v)?.reg_number || "—" },
              { key: "trip_id", label: "Trip", render: (v) => v ? <span className="font-mono-tab text-xs">{trips.find(tr => tr.id === v)?.lr_number || `${String(v).slice(0, 8)}…`}</span> : "—" },
              { key: "liters", label: "Liters", render: (v) => <span className="font-mono-tab">{v}</span> },
              { key: "rate_per_liter", label: "Rate", render: (v) => `₹${v}` },
              { key: "total_cost", label: "Cost", render: inr },
              { key: "mileage", label: "km/L", render: (v, r) => v ? <span className="font-mono-tab flex items-center gap-1">{v} {r.anomaly && <AlertTriangle className="w-3 h-3 text-destructive" />}</span> : "—" },
              { key: "anomaly", label: "Flag", render: (v) => v ? <Badge variant="outline" className="border-destructive/40 text-destructive">Anomaly</Badge> : null },
            ]}
          />
        </CardContent>
      </Card>
    </div>
  );
}
