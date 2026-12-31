import React, { useEffect, useState } from "react";
import { useParams, Link, useNavigate } from "react-router-dom";
import api, { getApiErrorMessage } from "@/lib/api";
import { Truck, MapPin, ArrowRight, Package, AlertCircle, Search, Calendar, User, CheckCircle2, Clock } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { statusBadge } from "@/components/CrudTable";

export default function PublicTracking() {
  const { lr } = useParams();
  const navigate = useNavigate();
  const [d, setD] = useState(null);
  const [err, setErr] = useState(null);
  const [isServerError, setIsServerError] = useState(false);
  const [loading, setLoading] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");

  const fetchTracking = (lrNumber) => {
    if (!lrNumber) {
      setLoading(false);
      setErr(null);
      setIsServerError(false);
      setD(null);
      return;
    }
    setLoading(true);
    setErr(null);
    setIsServerError(false);
    api
      .get(`/public/track/${encodeURIComponent(lrNumber.trim())}`)
      .then((r) => {
        setD(r.data);
        setErr(null);
        setIsServerError(false);
      })
      .catch((error) => {
        setD(null);
        if (error?.response?.status === 404) {
          setIsServerError(false);
          setErr("Shipment not found");
        } else {
          setIsServerError(true);
          setErr(getApiErrorMessage(error, "Unable to check tracking right now."));
        }
      })
      .finally(() => {
        setLoading(false);
      });
  };

  useEffect(() => {
    fetchTracking(lr);
  }, [lr]);

  const handleSearch = (e) => {
    e.preventDefault();
    const clean = searchQuery.trim();
    if (clean) {
      navigate(`/track/${encodeURIComponent(clean)}`);
    }
  };

  // Determine shipment stage for visual progress
  const getStageIndex = (status) => {
    if (!status) return 0;
    const s = status.toLowerCase();
    if (s === "delivered" || s === "paid") return 2;
    if (s === "in_transit") return 1;
    return 0; // planned / created
  };

  const currentStage = d ? getStageIndex(d.status) : 0;

  return (
    <div className="min-h-screen bg-background text-foreground flex flex-col items-center justify-start p-4 sm:p-6 lg:p-10">
      <div className="w-full max-w-2xl space-y-6">
        {/* Header with Brand & Quick Search */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border pb-6">
          <Link to="/" className="inline-flex items-center gap-2">
            <div className="w-9 h-9 rounded-md bg-primary grid place-items-center shadow-sm">
              <Truck className="w-5 h-5 text-primary-foreground" />
            </div>
            <div>
              <div className="font-display font-bold text-lg leading-tight">YourFleetAI</div>
              <div className="text-[10px] font-mono-tab text-primary uppercase tracking-widest">Public Tracking</div>
            </div>
          </Link>

          <form onSubmit={handleSearch} className="flex items-center gap-2">
            <div className="relative flex-1 sm:w-56">
              <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Track another LR..."
                className="pl-8 h-9 text-xs font-mono-tab bg-card border-border"
              />
            </div>
            <Button type="submit" size="sm" className="h-9 text-xs">
              Track
            </Button>
          </form>
        </div>

        {/* Loading State */}
        {loading && (
          <div className="border border-border bg-card rounded-xl p-10 text-center space-y-4 animate-pulse">
            <div className="w-12 h-12 bg-muted rounded-full mx-auto" />
            <div className="h-5 bg-muted rounded w-48 mx-auto" />
            <div className="h-4 bg-muted rounded w-64 mx-auto" />
          </div>
        )}

        {/* Error State */}
        {!loading && err && (
          <div
            className="border border-destructive/30 bg-destructive/5 rounded-xl p-8 text-center space-y-5"
            data-testid="track-error"
          >
            <div className="w-12 h-12 rounded-full bg-destructive/10 text-destructive grid place-items-center mx-auto">
              <AlertCircle className="w-6 h-6" />
            </div>
            <div>
              <h2 className="font-display font-bold text-xl text-foreground">
                {isServerError ? "Tracking Temporarily Unavailable" : "Shipment Not Found"}
              </h2>
              <p className="text-sm text-muted-foreground mt-1.5 max-w-md mx-auto">
                {isServerError ? (
                  err
                ) : (
                  <>
                    No active consignment matched LR Number{" "}
                    <span className="font-mono-tab text-foreground font-semibold">"{lr}"</span>.
                  </>
                )}
              </p>
            </div>

            {isServerError ? (
              <div>
                <Button onClick={() => fetchTracking(lr)}>Retry</Button>
              </div>
            ) : (
              <div className="bg-card border border-border rounded-lg p-4 text-xs text-muted-foreground text-left max-w-md mx-auto space-y-1">
                <p className="font-semibold text-foreground">Troubleshooting tips:</p>
                <ul className="list-disc list-inside space-y-0.5">
                  <li>Check for typos or extra spaces in the LR number.</li>
                  <li>Verify the standard format: <span className="font-mono-tab text-primary">LR-YYYY-XXXXX</span>.</li>
                  <li>Confirm with your transport carrier that the trip has been dispatched.</li>
                </ul>
              </div>
            )}

            <form onSubmit={handleSearch} className="flex gap-2 max-w-md mx-auto">
              <Input
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Enter valid LR (e.g. LR-2026-00001)"
                className="font-mono-tab text-xs bg-background"
              />
              <Button type="submit">Track Again</Button>
            </form>

            <div>
              <Button variant="ghost" size="sm" asChild>
                <Link to="/">Return to Home</Link>
              </Button>
            </div>
          </div>
        )}

        {/* No LR parameter entered */}
        {!loading && !lr && !err && (
          <div className="border border-border bg-card rounded-xl p-10 text-center space-y-4">
            <div className="w-12 h-12 rounded-full bg-primary/10 text-primary grid place-items-center mx-auto">
              <Package className="w-6 h-6" />
            </div>
            <h2 className="font-display font-bold text-xl">Enter Consignment Number</h2>
            <p className="text-sm text-muted-foreground max-w-md mx-auto">
              Track real-time shipment status, transport routes, and carrier updates across Indian logistics routes.
            </p>
            <form onSubmit={handleSearch} className="flex gap-2 max-w-sm mx-auto mt-4">
              <Input
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="e.g. LR-2026-00001"
                className="font-mono-tab text-xs"
              />
              <Button type="submit">Track</Button>
            </form>
          </div>
        )}

        {/* Found Consignment Details */}
        {!loading && d && (
          <div className="border border-border bg-card rounded-xl overflow-hidden shadow-lg" data-testid="track-card">
            {/* Top Bar */}
            <div className="p-6 border-b border-border bg-muted/20 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div>
                <div className="text-[11px] font-mono-tab text-primary uppercase tracking-widest">Lorry Receipt (LR)</div>
                <div className="font-display font-bold text-3xl mt-1 tracking-tight text-foreground">{d.lr_number}</div>
                <div className="text-xs text-muted-foreground mt-1">Carrier: <span className="text-foreground font-medium">{d.carrier}</span></div>
              </div>
              <div className="flex flex-col items-start sm:items-end gap-1.5">
                <div className="text-[10px] font-mono-tab text-muted-foreground uppercase tracking-widest">Current Status</div>
                {statusBadge(d.status)}
              </div>
            </div>

            {/* Journey Visual Indicator */}
            <div className="px-6 py-4 border-b border-border bg-background/50">
              <div className="grid grid-cols-3 gap-2 relative">
                {[
                  { label: "Booked", desc: "Trip Scheduled" },
                  { label: "In Transit", desc: "On Route" },
                  { label: "Delivered", desc: "Completed" }
                ].map((step, idx) => {
                  const isDone = idx <= currentStage;
                  const isCurrent = idx === currentStage;
                  return (
                    <div key={step.label} className="text-center relative">
                      <div className={`w-7 h-7 rounded-full mx-auto flex items-center justify-center text-xs font-bold border transition-colors ${
                        isDone ? "bg-primary text-primary-foreground border-primary" : "bg-muted text-muted-foreground border-border"
                      }`}>
                        {idx + 1}
                      </div>
                      <div className={`text-xs font-medium mt-2 ${isCurrent ? "text-primary font-semibold" : "text-foreground"}`}>
                        {step.label}
                      </div>
                      <div className="text-[10px] text-muted-foreground">{step.desc}</div>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Route & Cargo Details */}
            <div className="p-6 space-y-6">
              {/* Route */}
              <div className="p-4 rounded-lg border border-border bg-muted/10 flex items-center gap-4">
                <div className="flex-1">
                  <div className="text-[10px] font-mono-tab text-muted-foreground uppercase tracking-widest">Origin</div>
                  <div className="font-display font-semibold text-lg mt-1 flex items-center gap-1.5 text-foreground">
                    <MapPin className="w-4 h-4 text-primary shrink-0" />
                    <span>{d.from}</span>
                  </div>
                </div>
                <div className="px-2">
                  <ArrowRight className="w-5 h-5 text-primary" />
                </div>
                <div className="flex-1">
                  <div className="text-[10px] font-mono-tab text-muted-foreground uppercase tracking-widest">Destination</div>
                  <div className="font-display font-semibold text-lg mt-1 flex items-center gap-1.5 text-foreground">
                    <MapPin className="w-4 h-4 text-primary shrink-0" />
                    <span>{d.to}</span>
                  </div>
                </div>
              </div>

              {/* Specs Grid */}
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-4 pt-2">
                <div className="border border-border/60 rounded-md p-3 bg-card">
                  <div className="text-[10px] font-mono-tab uppercase text-muted-foreground">Start Date</div>
                  <div className="font-mono-tab text-sm font-medium mt-1">{d.start_date || "—"}</div>
                </div>
                <div className="border border-border/60 rounded-md p-3 bg-card">
                  <div className="text-[10px] font-mono-tab uppercase text-muted-foreground">Expected / End</div>
                  <div className="font-mono-tab text-sm font-medium mt-1">{d.end_date || "—"}</div>
                </div>
                <div className="border border-border/60 rounded-md p-3 bg-card">
                  <div className="text-[10px] font-mono-tab uppercase text-muted-foreground">Truck Reg</div>
                  <div className="font-mono-tab text-sm font-bold text-primary mt-1">{d.truck_reg || "—"}</div>
                </div>
                <div className="border border-border/60 rounded-md p-3 bg-card">
                  <div className="text-[10px] font-mono-tab uppercase text-muted-foreground">Assigned Driver</div>
                  <div className="text-sm font-medium mt-1">{d.driver?.name || "—"}</div>
                </div>
                <div className="border border-border/60 rounded-md p-3 bg-card">
                  <div className="text-[10px] font-mono-tab uppercase text-muted-foreground">Goods Description</div>
                  <div className="text-sm font-medium mt-1 truncate">{d.goods || "General Freight"}</div>
                </div>
                <div className="border border-border/60 rounded-md p-3 bg-card">
                  <div className="text-[10px] font-mono-tab uppercase text-muted-foreground">Weight</div>
                  <div className="font-mono-tab text-sm font-medium mt-1">{d.weight_tons ? `${d.weight_tons} T` : "—"}</div>
                </div>
              </div>
            </div>

            {/* Footer info */}
            <div className="px-6 py-3 border-t border-border bg-muted/20 flex items-center justify-between text-xs text-muted-foreground font-mono-tab">
              <span>Verified Transport Consignment</span>
              <Link to="/" className="text-primary hover:underline">Powered by YourFleetAI</Link>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
