import React, { useEffect, useState } from "react";
import api from "@/lib/api";
import { PageHeader, inr } from "@/components/Shared";
import { Button } from "@/components/ui/button";
import { Sparkles, TrendingUp, AlertTriangle, Trophy, Mic, Volume2 } from "lucide-react";
import { toast } from "sonner";
import { Bar, BarChart, ResponsiveContainer, XAxis, YAxis, Tooltip, CartesianGrid } from "recharts";
import { Input } from "@/components/ui/input";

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
  const [reportType, setReportType] = useState("");
  const [dataSource, setDataSource] = useState("");

  useEffect(() => {
    api.get("/ai/truck_profitability").then(r => setProfitability(r.data));
    api.get("/ai/fuel_anomalies").then(r => setAnomalies(r.data));
  }, []);

  const generate = async () => {
    setLoading(true);
    try { const { data } = await api.post("/ai/monthly_summary"); setSummary(data.summary); }
    catch { toast.error("AI failed"); }
    setLoading(false);
  };

  const speak = (text) => {
    if (!("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "en-IN";
    utterance.rate = 1;
    utterance.onstart = () => setSpeaking(true);
    utterance.onend = () => setSpeaking(false);
    utterance.onerror = () => setSpeaking(false);
    window.speechSynthesis.speak(utterance);
  };

  const stopSpeaking = () => {
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    setSpeaking(false);
  };

  const askGemini = async (overridePrompt) => {
  const q = overridePrompt !== undefined ? overridePrompt : prompt;
  setLoading(true);
  try {
    const { data } = await api.post("/ai/quick_alert", { prompt: q });
    setAnswer(data.answer);
    setReportType(data.report_type || "");
    speak(data.answer);
    if (data.pdf_base64) {
      setPdfData({ base64: data.pdf_base64, filename: data.pdf_filename });
    } else {
      setPdfData(null);
      setReportType(data.report_type || "");
      setDataSource(data.data_source || (data.grounded ? "verified fleet data" : "AI analysis"));
    }
  }
  catch { toast.error("Gemini failed"); }
  setLoading(false);
};

const downloadPdf = () => {
  if (!pdfData) return;
  const byteChars = atob(pdfData.base64);
  const byteNumbers = new Array(byteChars.length);
  for (let i = 0; i < byteChars.length; i++) byteNumbers[i] = byteChars.charCodeAt(i);
  const byteArray = new Uint8Array(byteNumbers);
  const blob = new Blob([byteArray], { type: "application/pdf" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = pdfData.filename;
  a.click();
  URL.revokeObjectURL(url);
};

  const startListening = () => {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      toast.error("Voice input isn't supported in this browser. Try Chrome.");
      return;
    }
    if (listening) return;

    const recognition = new SpeechRecognition();
    recognition.lang = "en-IN";
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;

    recognition.onresult = (event) => {
      const transcript = event.results[0][0].transcript;
      setPrompt(transcript);
      askGemini(transcript);
    };
    recognition.onerror = () => {
      toast.error("Couldn't hear you, try again.");
    };
    recognition.onend = () => {
      setListening(false);
    };

    setListening(true);
    recognition.start();
  };

  return (
    <div>
      <PageHeader
        title="AI Insights"
        subtitle="Ask anything about your fleet. YourFleetO AI answers from your live company data and can generate PDF reports or document packs."
        testId="insights-header"
        action={<Button onClick={generate} disabled={loading} data-testid="ai-generate-summary-btn"><Sparkles className="w-4 h-4 mr-2" /> {loading ? "Thinking…" : "Monthly Summary"}</Button>}
      />

      {summary && (
        <div className="border border-primary/40 bg-primary/5 rounded-md p-6 mb-6" data-testid="ai-summary-card">
          <div className="flex items-center gap-2 text-primary text-[11px] font-mono-tab uppercase tracking-widest"><Sparkles className="w-3 h-3" /> Claude · CFO Summary</div>
          <p className="mt-3 text-sm leading-relaxed whitespace-pre-wrap">{summary}</p>
        </div>
      )}

      {/* Truck profitability */}
      <div className="border border-border bg-card rounded-md p-6 mb-6">
        <div className="flex items-center gap-2 text-[11px] font-mono-tab text-muted-foreground uppercase tracking-widest">
          <Trophy className="w-3 h-3 text-primary" /> Truck Profitability Leaderboard
        </div>
        <div className="h-64 mt-4">
          <ResponsiveContainer>
            <BarChart data={profitability.slice(0, 10)}>
              <CartesianGrid stroke="hsl(var(--border))" strokeDasharray="3 3" />
              <XAxis dataKey="reg_number" stroke="hsl(var(--muted-foreground))" style={{ fontSize: 11 }} />
              <YAxis stroke="hsl(var(--muted-foreground))" style={{ fontSize: 11 }} />
              <Tooltip contentStyle={{ background: "hsl(var(--card))", border: "1px solid hsl(var(--border))" }} />
              <Bar dataKey="profit" fill="hsl(var(--primary))" />
            </BarChart>
          </ResponsiveContainer>
        </div>
        <div className="mt-4 grid grid-cols-1 md:grid-cols-3 gap-3">
          {profitability.slice(0, 3).map((t, i) => (
            <div key={t.truck_id} className="border border-border rounded-sm p-3" data-testid={`prof-truck-${t.truck_id}`}>
              <div className="text-[10px] font-mono-tab uppercase text-muted-foreground">#{i + 1} · {t.reg_number}</div>
              <div className="text-2xl font-mono-tab font-bold mt-1">{inr(t.profit)}</div>
              <div className="text-xs text-muted-foreground mt-1">₹{t.profit_per_km.toFixed(1)}/km · {Math.round(t.km)} km</div>
            </div>
          ))}
        </div>
      </div>

      {/* Fuel anomalies */}
      <div className="border border-border bg-card rounded-md p-6 mb-6">
        <div className="flex items-center gap-2 text-[11px] font-mono-tab text-muted-foreground uppercase tracking-widest">
          <AlertTriangle className="w-3 h-3 text-destructive" /> Fuel anomalies
        </div>
        {anomalies.length === 0 ? (
          <div className="text-sm text-muted-foreground py-4">No fuel anomalies detected. Add fuel entries with odometer readings for auto-detection.</div>
        ) : (
          <div className="mt-3 space-y-2">
            {anomalies.map(a => (
              <div key={a.id} className="border-l-2 border-destructive bg-destructive/5 p-3 text-sm" data-testid={`anomaly-${a.id}`}>
                <div className="flex justify-between">
                  <span>{a.date} · Mileage {a.mileage} km/L</span>
                  <span className="font-mono-tab text-destructive">{inr(a.total_cost)}</span>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Gemini quick */}
      <div className="border border-border bg-card rounded-md p-6">
        <div className="text-[11px] font-mono-tab text-muted-foreground uppercase tracking-widest flex items-center gap-2">
          <TrendingUp className="w-3 h-3 text-secondary-foreground" /> Ask fleet AI · Gemini 3 Flash
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          {[
            "Which trucks have expired documents?",
            "Which truck is most profitable?",
            "Show my recent maintenance costs",
            "Give me a fleet compliance report PDF",
            "Give me all documents of MH12AB1234",
          ].map((q) => (
            <button
              key={q}
              type="button"
              onClick={() => { setPrompt(q); askGemini(q); }}
              className="text-[11px] px-2.5 py-1.5 border border-border rounded-sm hover:bg-muted transition-colors"
            >
              {q}
            </button>
          ))}
        </div>
        <div className="mt-2 text-[10px] text-muted-foreground">
          For a complete document pack, include the truck registration number (for example, MH12AB1234).
        </div>
        <div className="mt-3 flex gap-2">
          <Input
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Ask anything about your fleet — or ask for a PDF report"
            data-testid="gemini-prompt-input"
          />
          <Button
            type="button"
            variant="outline"
            size="icon"
            onClick={startListening}
            disabled={listening}
            data-testid="voice-input-btn"
            title="Speak your question"
          >
            <Mic className={`w-4 h-4 ${listening ? "text-destructive animate-pulse" : ""}`} />
          </Button>
          <Button onClick={() => askGemini()} disabled={loading} data-testid="gemini-ask-btn">Ask</Button>
        </div>
        {answer && (
  <div className="mt-4" data-testid="gemini-answer">
    <div className="flex items-start gap-2">
      <p className="text-sm text-foreground/90 whitespace-pre-wrap flex-1">{answer}</p>
      <Button
        type="button"
        variant="ghost"
        size="icon"
        onClick={speaking ? stopSpeaking : () => speak(answer)}
        title={speaking ? "Stop reading" : "Read aloud"}
        data-testid="tts-btn"
      >
        <Volume2 className={`w-4 h-4 ${speaking ? "text-primary animate-pulse" : ""}`} />
      </Button>
    </div>
    <div className="mt-2 flex flex-wrap items-center gap-2">
      {reportType && (
        <span className="text-[10px] uppercase tracking-widest text-muted-foreground border border-border px-2 py-1 rounded-sm">
          {reportType.replaceAll("_", " ")}
        </span>
      )}
      {dataSource && (
        <span className="text-[10px] uppercase tracking-widest text-muted-foreground border border-border px-2 py-1 rounded-sm">
          {dataSource === "postgres" ? "✓ Verified from live database" : dataSource}
        </span>
      )}
      {pdfData && (
        <Button onClick={downloadPdf} data-testid="download-pdf-btn">
          📄 Download {pdfData.filename}
        </Button>
      )}
    </div>
  </div>
)}
      </div>
    </div>
  );
}
