import React, { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import api from "@/lib/api";
import { Truck, AlertCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";

export default function PublicShare() {
  const { token } = useParams();
  const [d, setD] = useState(null);
  const [e, setE] = useState(null);
  useEffect(() => {
    api
      .get(`/public/share/${token}`)
      .then((r) => setD(r.data))
      .catch((x) => setE(x?.response?.data?.detail || "Link unavailable"));
  }, [token]);
  return (
    <div className="min-h-screen bg-background p-6 grid place-items-center">
      <div className="w-full max-w-2xl border border-border bg-card rounded-xl p-6 space-y-5">
        {e ? (
          <div className="text-center space-y-3">
            <AlertCircle className="mx-auto text-destructive" />
            <div className="font-display font-bold text-xl">Link unavailable</div>
            <div className="text-sm text-muted-foreground">{e}</div>
            <Link className="text-primary text-sm" to="/">Go to YourFleetAI</Link>
          </div>
        ) : !d ? (
          <div className="text-center text-sm text-muted-foreground">Loading…</div>
        ) : (
          <>
            <div className="flex items-center gap-2">
              <div className="w-9 h-9 rounded bg-primary grid place-items-center">
                <Truck className="w-5 h-5 text-primary-foreground" />
              </div>
              <div>
                <div className="font-display font-bold">{d.company?.name || "YourFleetAI"}</div>
                <div className="text-[10px] text-muted-foreground uppercase tracking-widest">Secure shared view</div>
              </div>
            </div>
            {d.type === "trip" && (
              <>
                <Badge variant="outline">Trip · {d.trip?.status}</Badge>
                <div className="text-2xl font-display font-bold">
                  {d.trip?.from_location} → {d.trip?.to_location}
                </div>
                <div className="grid grid-cols-2 gap-3 text-sm">
                  <div>LR: <b>{d.trip?.lr_number || "—"}</b></div>
                  <div>Truck: <b>{d.truck?.reg_number || "—"}</b></div>
                  <div>Start: <b>{d.trip?.start_date || "—"}</b></div>
                  <div>End: <b>{d.trip?.end_date || "—"}</b></div>
                </div>
              </>
            )}
            {d.type === "invoice" && (
              <>
                <Badge variant="outline">Invoice · {d.invoice?.status}</Badge>
                <div className="text-2xl font-display font-bold">{d.invoice?.invoice_number}</div>
                <div className="grid grid-cols-2 gap-3 text-sm">
                  <div>Customer: <b>{d.customer?.name || "—"}</b></div>
                  <div>Total: <b>₹{Number(d.invoice?.total || 0).toLocaleString("en-IN")}</b></div>
                  <div>Paid: <b>₹{Number(d.invoice?.amount_paid || 0).toLocaleString("en-IN")}</b></div>
                  <div>Due: <b>{d.invoice?.due_date || "—"}</b></div>
                </div>
              </>
            )}
            {d.type === "customer" && (
              <>
                <Badge variant="outline">Customer Directory Record</Badge>
                <div className="text-2xl font-display font-bold">{d.customer?.name}</div>
                <div className="grid grid-cols-2 gap-3 text-sm">
                  <div>Contact: <b>{d.customer?.contact_person || "—"}</b></div>
                  <div>Phone: <b>{d.customer?.phone || "—"}</b></div>
                  <div>Email: <b>{d.customer?.email || "—"}</b></div>
                  <div>GSTIN: <b>{d.customer?.gstin || "—"}</b></div>
                </div>
              </>
            )}
          </>
        )}
      </div>
    </div>
  );
}
