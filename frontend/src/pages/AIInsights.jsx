import React, { useEffect, useMemo, useState } from "react";
import api from "@/lib/api";
import { PageHeader, inr } from "@/components/Shared";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Sparkles, TrendingUp, AlertTriangle, Trophy, Mic, Volume2, Square, CalendarDays, FileText, BarChart3, Route, RefreshCw, BrainCircuit } from "lucide-react";
import { toast } from "sonner";
import { Bar, BarChart, ResponsiveContainer, XAxis, YAxis, Tooltip, CartesianGrid } from "recharts";

const todayISO = () => new Date().toISOString().slice(0, 10);
const firstOfMonth = () => { const d = new Date(); d.setDate(1); return d.toISOString().slice(0, 10); };
const money = (v) => inr(Number(v || 0));

function downloadPdf(base64, filename) {
  if (!base64) return;
  const chars = atob(base64); const arr = new Uint8Array(chars.length);
  for (let i = 0; i < chars.length; i++) arr[i] = chars.charCodeAt(i);
  const url = URL.createObjectURL(new Blob([arr], { type: "application/pdf" }));
  const a = document.createElement("a"); a.href = url; a.download = filename || "yourfleeto_report.pdf"; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function AIInsights() {
  const [profitability, setProfitability] = useState([]);
  const [anomalies, setAnomalies] = useState([]);
  const [summary, setSummary] = useState("");
  const [loading, setLoading] = useState(false);
  const [prompt, setPrompt] = useState("What's the biggest risk in my fleet right now?");
  const [answer, setAnswer] = useState("");
  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [pdfData, setPdfData] = useState(null);
  const [dataSource, setDataSource] = useState("");
  const [startDate, setStartDate] = useState(firstOfMonth());
  const [endDate, setEndDate] = useState(todayISO());
  const [comparison, setComparison] = useState(null);
  const [tripAnalysis, setTripAnalysis] = useState(null);
  const [analytics, setAnalytics] = useState(null);

  const loadCore = async () => {
    try {
      const [p, a, f] = await Promise.all([
        api.get("/ai/truck_profitability"),
        api.get("/ai/fuel_anomalies"),
        api.get("/ai/fleet-analytics"),
      ]);
      setProfitability(Array.isArray(p.data) ? p.data : []);
      setAnomalies(Array.isArray(a.data) ? a.data : []);
      setAnalytics(f.data);
    } catch { toast.error("Some AI intelligence could not be loaded."); }
  };

  useEffect(() => { loadCore(); }, []);

  const generate = async () => {
    setLoading(true);
    try { const { data } = await api.post("/ai/monthly_summary"); setSummary(data.summary); }
    catch { toast.error("AI summary failed"); }
    finally { setLoading(false); }
  };

  const speak = (text) => {
    if (!("speechSynthesis" in window)) return toast.error("Speech is not supported in this browser.");
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text); utterance.lang = "en-IN"; utterance.rate = 1;
    utterance.onstart = () => setSpeaking(true); utterance.onend = () => setSpeaking(false); utterance.onerror = () => setSpeaking(false);
    window.speechSynthesis.speak(utterance);
  };
  const stopSpeaking = () => { if ("speechSynthesis" in window) window.speechSynthesis.cancel(); setSpeaking(false); };

  const askAI = async (overridePrompt) => {
    const q = overridePrompt ?? prompt;
    if (!q?.trim()) return;
    setLoading(true); setPdfData(null);
    try {
      const { data } = await api.post("/ai/quick_alert", { prompt: q });
      setAnswer(data.answer || "No answer returned.");
      setDataSource(data.data_source || (data.grounded ? "Verified fleet data" : "AI analysis"));
      if (data.pdf_base64) setPdfData({ base64: data.pdf_base64, filename: data.pdf_filename });
      speak(data.answer || "");
    } catch { toast.error("Fleet AI failed to answer."); }
    finally { setLoading(false); }
  };

  const startListening = () => {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) return toast.error("Voice input isn't supported here. Try Chrome.");
    if (listening) return;
    const recognition = new SpeechRecognition(); recognition.lang = "en-IN"; recognition.interimResults = false; recognition.maxAlternatives = 1;
    recognition.onresult = (event) => { const text = event.results[0][0].transcript; setPrompt(text); askAI(text); };
    recognition.onerror = () => toast.error("Couldn't hear you. Try again.");
    recognition.onend = () => setListening(false);
    setListening(true); recognition.start();
  };

  const validRange = useMemo(() => startDate && endDate && startDate <= endDate, [startDate, endDate]);
  const customReport = async () => {
    if (!validRange) return toast.error("Choose a valid date range.");
    setLoading(true);
    try {
      const { data } = await api.post("/ai/account-report", { report_type: "account", start_date: startDate, end_date: endDate });
      setAnswer(data.answer || "Report generated."); setPdfData({ base64: data.pdf_base64, filename: data.pdf_filename }); setDataSource("Verified company data for selected dates");
      toast.success("Custom report is ready.");
    } catch { toast.error("Could not generate the custom report."); }
    finally { setLoading(false); }
  };
  const comparePeriod = async () => {
    if (!validRange) return toast.error("Choose a valid date range.");
    setLoading(true);
    try { const { data } = await api.get("/ai/comparative-analytics", { params: { start_date: startDate, end_date: endDate } }); setComparison(data); }
    catch { toast.error("Could not compare periods."); }
    finally { setLoading(false); }
  };
  const analyseTrips = async () => {
    if (!validRange) return toast.error("Choose a valid date range.");
    setLoading(true);
    try { const { data } = await api.get("/ai/trip-profitability", { params: { start_date: startDate, end_date: endDate } }); setTripAnalysis(data); }
    catch { toast.error("Could not analyse trips."); }
    finally { setLoading(false); }
  };

  const leaders = analytics?.leaders || {};

  return (
    <div>
      <PageHeader title="AI Insights" subtitle="YourFleetO AI combines natural-language questions with deterministic analytics from your own company data." action={<Button onClick={generate} disabled={loading}><Sparkles className="w-4 h-4 mr-2" /> {loading ? "Thinking…" : "AI Summary"}</Button>} />

      <div className="grid md:grid-cols-2 xl:grid-cols-4 gap-4 mb-6">
        {[
          { icon: FileText, title: "Custom PDF Report", text: "Generate an account report for any date range.", action: customReport, label: "Generate" },
          { icon: BarChart3, title: "Compare Periods", text: "Compare selected performance with the previous period.", action: comparePeriod, label: "Compare" },
          { icon: Route, title: "Trip Profitability", text: "Find profitable and weak trips for the selected dates.", action: analyseTrips, label: "Analyse" },
          { icon: RefreshCw, title: "Refresh Intelligence", text: "Reload fleet analytics and anomaly detection.", action: loadCore, label: "Refresh" },
        ].map(({ icon: Icon, title, text, action, label }) => <Card key={title}><CardContent className="pt-5"><Icon className="w-5 h-5 text-primary" /><p className="font-semibold mt-3">{title}</p><p className="text-xs text-muted-foreground mt-1 min-h-10">{text}</p><Button variant="outline" size="sm" className="mt-3 w-full" onClick={action} disabled={loading}>{label}</Button></CardContent></Card>)}
      </div>

      <Card className="mb-6 border-primary/30"><CardContent className="pt-5"><div className="flex items-center gap-2"><CalendarDays className="w-4 h-4 text-primary" /><p className="font-semibold">Analysis period</p></div><div className="grid md:grid-cols-2 gap-3 mt-4"><Input type="date" value={startDate} onChange={e => setStartDate(e.target.value)} /><Input type="date" value={endDate} onChange={e => setEndDate(e.target.value)} /></div><p className="text-xs text-muted-foreground mt-3">Use these dates for custom reports, period comparisons and trip profitability.</p></CardContent></Card>

      {summary && <Card className="mb-6 border-primary/40 bg-primary/5"><CardContent className="pt-5"><div className="flex items-center gap-2 text-primary text-[11px] font-mono-tab uppercase tracking-widest"><Sparkles className="w-3 h-3" /> AI Fleet Summary</div><p className="mt-3 text-sm leading-relaxed whitespace-pre-wrap">{summary}</p></CardContent></Card>}

      {analytics && <Card className="mb-6"><CardHeader><CardTitle className="flex items-center gap-2 text-base"><BrainCircuit className="w-4 h-4 text-primary" /> Fleet intelligence snapshot</CardTitle></CardHeader><CardContent className="grid md:grid-cols-2 xl:grid-cols-4 gap-3">
        {[["Revenue", analytics.fleet_financials?.trip_revenue], ["Operating Profit", analytics.fleet_financials?.estimated_operating_profit], ["Receivables", analytics.fleet_financials?.receivables], ["Profit/km", analytics.fleet_financials?.profit_per_km]].map(([label, value]) => <div key={label} className="border border-border rounded-md p-3"><p className="text-xs text-muted-foreground">{label}</p><p className="font-semibold mt-1">{money(value)}{label === "Profit/km" ? "/km" : ""}</p></div>)}
        <div className="md:col-span-2 xl:col-span-4 text-xs text-muted-foreground">Top profit truck: <span className="text-foreground font-medium">{leaders.highest_profit_trucks?.[0]?.registration || "—"}</span> · Highest outstanding customer: <span className="text-foreground font-medium">{leaders.highest_outstanding_customers?.[0]?.customer || "—"}</span></div>
      </CardContent></Card>}

      {comparison && <Card className="mb-6"><CardHeader><CardTitle className="text-base">Period comparison</CardTitle></CardHeader><CardContent className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">{[["Revenue", comparison.current_period?.revenue, comparison.previous_period?.revenue], ["Profit", comparison.current_period?.estimated_profit, comparison.previous_period?.estimated_profit], ["Fuel", comparison.current_period?.fuel_cost, comparison.previous_period?.fuel_cost], ["Trips", comparison.current_period?.trips, comparison.previous_period?.trips, true]].map(([l, n, p, plain]) => <div key={l} className="border border-border rounded-md p-3"><p className="text-xs text-muted-foreground">{l}</p><p className="font-semibold">{plain ? n : money(n)}</p><p className="text-xs text-muted-foreground">Previous: {plain ? p : money(p)}</p></div>)}</CardContent></Card>}

      {tripAnalysis && <Card className="mb-6"><CardHeader><CardTitle className="text-base">Trip profitability — selected period</CardTitle></CardHeader><CardContent><div className="grid sm:grid-cols-3 gap-3 mb-4">{[["Revenue", tripAnalysis.summary?.revenue], ["Known Cost", tripAnalysis.summary?.known_cost], ["Estimated Profit", tripAnalysis.summary?.estimated_profit]].map(([l,v]) => <div key={l} className="border border-border rounded-md p-3"><p className="text-xs text-muted-foreground">{l}</p><p className="font-semibold">{money(v)}</p></div>)}</div>{tripAnalysis.trips?.slice(0,5).map(t => <div key={t.trip_id} className="flex justify-between gap-3 border-t border-border py-3 text-sm"><div><p className="font-medium">{t.route}</p><p className="text-xs text-muted-foreground">{t.truck_registration}</p></div><p className={t.estimated_net_profit < 0 ? "text-destructive font-semibold" : "text-emerald-600 font-semibold"}>{money(t.estimated_net_profit)}</p></div>)}</CardContent></Card>}

      <Card className="mb-6"><CardHeader><CardTitle className="flex items-center gap-2 text-base"><Trophy className="w-4 h-4 text-primary" /> Truck profitability leaderboard</CardTitle></CardHeader><CardContent>{profitability.length === 0 ? <p className="text-sm text-muted-foreground py-8 text-center">No truck profitability data yet.</p> : <div className="h-64 w-full min-w-0"><ResponsiveContainer width="100%" height={256}><BarChart data={profitability.slice(0, 10)} margin={{ top: 8, right: 12, left: 0, bottom: 8 }}><CartesianGrid stroke="hsl(var(--border))" strokeDasharray="3 3" /><XAxis dataKey="reg_number" stroke="hsl(var(--muted-foreground))" style={{ fontSize: 11 }} /><YAxis stroke="hsl(var(--muted-foreground))" style={{ fontSize: 11 }} tickFormatter={(v) => `₹${Math.round(Number(v || 0) / 1000)}k`} /><Tooltip formatter={(v) => money(v)} contentStyle={{ background: "hsl(var(--card))", border: "1px solid hsl(var(--border))" }} /><Bar dataKey="profit" fill="hsl(var(--primary))" radius={[4, 4, 0, 0]} /></BarChart></ResponsiveContainer></div>}</CardContent></Card>

      <Card className="mb-6"><CardHeader><CardTitle className="flex items-center gap-2 text-base"><AlertTriangle className="w-4 h-4 text-destructive" /> Fuel anomalies</CardTitle></CardHeader><CardContent>{anomalies.length === 0 ? <p className="text-sm text-muted-foreground">No fuel anomalies detected from recorded entries.</p> : <div className="space-y-2">{anomalies.map(a => <div key={a.id} className="border-l-2 border-destructive bg-destructive/5 p-3 text-sm flex justify-between"><span>{a.date} · Mileage {a.mileage} km/L</span><span>{money(a.total_cost)}</span></div>)}</div>}</CardContent></Card>

      <Card><CardHeader><CardTitle className="flex items-center gap-2 text-base"><TrendingUp className="w-4 h-4 text-primary" /> Ask YourFleetO AI</CardTitle></CardHeader><CardContent><div className="flex flex-wrap gap-2">{["Which trucks have expired documents?", "Which truck is most profitable?", "What is hurting my profit?", "Compare this month with last month", "Give me a fleet compliance report PDF", "Which customer owes me the most?"].map(q => <button key={q} onClick={() => { setPrompt(q); askAI(q); }} className="text-[11px] px-2.5 py-1.5 border border-border rounded-sm hover:bg-muted">{q}</button>)}</div><div className="mt-4 flex gap-2"><Input value={prompt} onChange={e => setPrompt(e.target.value)} placeholder="Ask anything about your fleet…" /><Button variant="outline" size="icon" onClick={startListening} disabled={listening} title="Speak your question"><Mic className={`w-4 h-4 ${listening ? "text-destructive animate-pulse" : ""}`} /></Button><Button onClick={() => askAI()} disabled={loading}>Ask</Button></div>
      {answer && <div className="mt-5 border border-border rounded-md p-4"><div className="flex justify-between gap-3"><div className="flex-1"><div className="flex items-center gap-2"><Badge variant="outline">AI ANSWER</Badge>{dataSource && <span className="text-xs text-muted-foreground">{dataSource}</span>}</div><p className="text-sm leading-relaxed whitespace-pre-wrap mt-3">{answer}</p></div><Button variant="ghost" size="icon" onClick={speaking ? stopSpeaking : () => speak(answer)}>{speaking ? <Square className="w-4 h-4" /> : <Volume2 className="w-4 h-4" />}</Button></div>{pdfData && <Button className="mt-4" variant="outline" onClick={() => downloadPdf(pdfData.base64, pdfData.filename)}><FileText className="w-4 h-4 mr-2" /> Download PDF report</Button>}</div>}
      </CardContent></Card>
    </div>
  );
}
