import React, { useMemo, useState } from "react";
import api from "@/lib/api";
import { PageHeader, inr } from "@/components/Shared";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { FileText, CalendarDays, Download, RefreshCw, BarChart3, Route, Sparkles, IndianRupee } from "lucide-react";
import { toast } from "sonner";

function downloadBase64(base64, filename) {
  const bytes = atob(base64);
  const arr = new Uint8Array(bytes.length);
  for (let i = 0; i < bytes.length; i++) arr[i] = bytes.charCodeAt(i);
  const url = URL.createObjectURL(new Blob([arr], { type: "application/pdf" }));
  const a = document.createElement("a"); a.href = url; a.download = filename || "yourfleeto_report.pdf"; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const money = (v) => inr(Number(v || 0));
const todayISO = () => new Date().toISOString().slice(0, 10);
const firstOfMonth = () => { const d = new Date(); d.setDate(1); return d.toISOString().slice(0, 10); };

export default function Reports() {
  const [startDate, setStartDate] = useState(firstOfMonth());
  const [endDate, setEndDate] = useState(todayISO());
  const [loading, setLoading] = useState("");
  const [comparison, setComparison] = useState(null);
  const [profitability, setProfitability] = useState(null);
  const [lastReport, setLastReport] = useState(null);

  const validRange = useMemo(() => startDate && endDate && startDate <= endDate, [startDate, endDate]);

  const customAccountReport = async () => {
    if (!validRange) return toast.error("Choose a valid start and end date.");
    setLoading("account");
    try {
      const { data } = await api.post("/ai/account-report", { report_type: "account", start_date: startDate, end_date: endDate });
      setLastReport({ label: `${startDate} → ${endDate}`, answer: data.answer, filename: data.pdf_filename, base64: data.pdf_base64 });
      toast.success("Account report generated.");
    } catch { toast.error("Could not generate the account report."); }
    finally { setLoading(""); }
  };

  const monthlyReport = async () => {
    setLoading("monthly");
    try {
      const { data } = await api.post("/ai/monthly-account-report");
      setLastReport({ label: "Previous completed month", answer: data.answer, filename: data.pdf_filename, base64: data.pdf_base64 });
      toast.success("Monthly account report generated.");
    } catch { toast.error("Could not generate the monthly report."); }
    finally { setLoading(""); }
  };

  const loadComparison = async () => {
    if (!validRange) return toast.error("Choose a valid date range.");
    setLoading("comparison");
    try {
      const { data } = await api.get("/ai/comparative-analytics", { params: { start_date: startDate, end_date: endDate } });
      setComparison(data); toast.success("Period comparison updated.");
    } catch { toast.error("Could not compare the selected period."); }
    finally { setLoading(""); }
  };

  const loadProfitability = async () => {
    if (!validRange) return toast.error("Choose a valid date range.");
    setLoading("profitability");
    try {
      const { data } = await api.get("/ai/trip-profitability", { params: { start_date: startDate, end_date: endDate } });
      setProfitability(data); toast.success("Trip profitability updated.");
    } catch { toast.error("Could not analyse trip profitability."); }
    finally { setLoading(""); }
  };

  const current = comparison?.current_period;
  const previous = comparison?.previous_period;

  return (
    <div>
      <PageHeader title="Reports & Analytics" subtitle="Generate verified reports from your recorded fleet data for any date range." />

      <Card className="mb-6 border-primary/30">
        <CardHeader className="pb-3"><CardTitle className="flex items-center gap-2 text-base"><CalendarDays className="w-4 h-4 text-primary" /> Custom analysis period</CardTitle></CardHeader>
        <CardContent>
          <div className="grid md:grid-cols-3 gap-3">
            <div><p className="text-xs text-muted-foreground mb-1">Start date</p><Input type="date" value={startDate} onChange={e => setStartDate(e.target.value)} /></div>
            <div><p className="text-xs text-muted-foreground mb-1">End date</p><Input type="date" value={endDate} onChange={e => setEndDate(e.target.value)} /></div>
            <div className="flex items-end"><Button variant="outline" className="w-full" onClick={() => { setStartDate(firstOfMonth()); setEndDate(todayISO()); }}>Reset to this month</Button></div>
          </div>
          <p className="mt-3 text-xs text-muted-foreground">Every analysis below uses the same selected date range, so owners can review a week, month, quarter, or any custom period.</p>
        </CardContent>
      </Card>

      <div className="grid md:grid-cols-2 xl:grid-cols-4 gap-4 mb-6">
        <Card><CardContent className="pt-5"><FileText className="w-5 h-5 text-primary" /><p className="mt-3 font-semibold">Custom Account Report</p><p className="text-xs text-muted-foreground mt-1">PDF with financial data for the selected period.</p><Button className="w-full mt-4" onClick={customAccountReport} disabled={loading === "account"}>{loading === "account" ? "Generating…" : "Generate PDF"}</Button></CardContent></Card>
        <Card><CardContent className="pt-5"><CalendarDays className="w-5 h-5 text-primary" /><p className="mt-3 font-semibold">Monthly Account Report</p><p className="text-xs text-muted-foreground mt-1">Creates a report for the previous completed month.</p><Button className="w-full mt-4" variant="outline" onClick={monthlyReport} disabled={loading === "monthly"}>{loading === "monthly" ? "Generating…" : "Generate Monthly"}</Button></CardContent></Card>
        <Card><CardContent className="pt-5"><BarChart3 className="w-5 h-5 text-primary" /><p className="mt-3 font-semibold">Compare Periods</p><p className="text-xs text-muted-foreground mt-1">Compare the selected period against the preceding period.</p><Button className="w-full mt-4" variant="outline" onClick={loadComparison} disabled={loading === "comparison"}>{loading === "comparison" ? "Comparing…" : "Compare"}</Button></CardContent></Card>
        <Card><CardContent className="pt-5"><Route className="w-5 h-5 text-primary" /><p className="mt-3 font-semibold">Trip Profitability</p><p className="text-xs text-muted-foreground mt-1">Find the best and weakest recorded trips.</p><Button className="w-full mt-4" variant="outline" onClick={loadProfitability} disabled={loading === "profitability"}>{loading === "profitability" ? "Analysing…" : "Analyse Trips"}</Button></CardContent></Card>
      </div>

      {lastReport && <Card className="mb-6 border-primary/30"><CardContent className="pt-5"><div className="flex flex-col md:flex-row md:items-start justify-between gap-4"><div><Badge variant="outline">REPORT READY</Badge><h2 className="font-semibold mt-2">{lastReport.label}</h2><p className="text-sm text-muted-foreground mt-2 whitespace-pre-wrap">{lastReport.answer}</p></div><Button onClick={() => downloadBase64(lastReport.base64, lastReport.filename)}><Download className="w-4 h-4 mr-2" /> Download PDF</Button></div></CardContent></Card>}

      {comparison && <Card className="mb-6"><CardHeader><CardTitle className="flex items-center gap-2 text-base"><BarChart3 className="w-4 h-4 text-primary" /> {comparison.period} vs previous period</CardTitle></CardHeader><CardContent>
        <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {[
            ["Revenue", current?.revenue, previous?.revenue], ["Estimated Profit", current?.estimated_profit, previous?.estimated_profit], ["Fuel Cost", current?.fuel_cost, previous?.fuel_cost], ["Trips", current?.trips, previous?.trips, true]
          ].map(([label, now, before, plain]) => <div key={label} className="border border-border rounded-md p-4"><p className="text-xs text-muted-foreground">{label}</p><p className="font-semibold text-lg mt-1">{plain ? Number(now || 0) : money(now)}</p><p className="text-xs text-muted-foreground mt-1">Previous: {plain ? Number(before || 0) : money(before)}</p></div>)}
        </div>
        <div className="mt-4 text-xs text-muted-foreground">{comparison.insights?.join(" ")}</div>
      </CardContent></Card>}

      {profitability && <Card><CardHeader><CardTitle className="flex items-center gap-2 text-base"><Sparkles className="w-4 h-4 text-primary" /> Trip profitability intelligence</CardTitle></CardHeader><CardContent>
        <div className="grid sm:grid-cols-3 gap-3 mb-4">
          <div className="border border-border rounded-md p-3"><p className="text-xs text-muted-foreground">Recorded Revenue</p><p className="font-semibold">{money(profitability.summary?.revenue)}</p></div>
          <div className="border border-border rounded-md p-3"><p className="text-xs text-muted-foreground">Known Costs</p><p className="font-semibold">{money(profitability.summary?.known_cost)}</p></div>
          <div className="border border-border rounded-md p-3"><p className="text-xs text-muted-foreground">Estimated Profit</p><p className="font-semibold">{money(profitability.summary?.estimated_profit)}</p></div>
        </div>
        {profitability.trips?.length ? <div className="space-y-2">{profitability.trips.slice(0, 8).map(t => <div key={t.trip_id} className="border border-border rounded-md p-3 flex flex-col md:flex-row md:items-center justify-between gap-2"><div><p className="font-medium text-sm">{t.route}</p><p className="text-xs text-muted-foreground">{t.truck_registration || "Unknown truck"} · {t.start_date}</p></div><div className="text-sm md:text-right"><p>Revenue: {money(t.revenue)}</p><p className={t.estimated_net_profit < 0 ? "text-destructive font-semibold" : "text-emerald-600 font-semibold"}>Est. profit: {money(t.estimated_net_profit)}</p></div></div>)}</div> : <p className="text-sm text-muted-foreground">No trips found in the selected period.</p>}
        <p className="mt-4 text-xs text-muted-foreground">{profitability.notes?.[0]}</p>
      </CardContent></Card>}
    </div>
  );
}
