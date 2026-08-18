import React, { useEffect, useState } from "react";
import api from "@/lib/api";
import CrudTable from "@/components/CrudTable";
import { PageHeader } from "@/components/Shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Eye, Trash2, FileText } from "lucide-react";
import { toast } from "sonner";

export default function Compliance() {
  const [trucks, setTrucks] = useState([]);
  const [drivers, setDrivers] = useState([]);

  useEffect(() => {
    api.get("/trucks").then(r => setTrucks(r.data)).catch(() => setTrucks([]));
    api.get("/drivers").then(r => setDrivers(r.data)).catch(() => setDrivers([]));
  }, []);

  const urgency = (expiry) => {
    if (!expiry) return null;
    const days = Math.floor((new Date(expiry) - new Date()) / (1000 * 60 * 60 * 24));
    if (days < 0) return <Badge variant="outline" className="border-destructive/40 text-destructive">Expired</Badge>;
    if (days <= 7) return <Badge variant="outline" className="border-destructive/40 text-destructive">{days}d</Badge>;
    if (days <= 30) return <Badge variant="outline" className="border-yellow-500/40 text-yellow-600">{days}d</Badge>;
    return <Badge variant="outline" className="border-green-500/40 text-green-600">{days}d</Badge>;
  };

  const openDocument = async (row) => {
    try {
      const response = await api.get(`/compliance/${row.id}/file`, { responseType: "blob" });
      const blob = new Blob([response.data], { type: response.headers["content-type"] || "application/pdf" });
      const url = window.URL.createObjectURL(blob);
      const tab = window.open(url, "_blank", "noopener,noreferrer");

      if (!tab) {
        const link = document.createElement("a");
        link.href = url;
        link.download = `${row.doc_type || "compliance"}-${row.number || row.id}`;
        document.body.appendChild(link);
        link.click();
        link.remove();
      }

      window.setTimeout(() => window.URL.revokeObjectURL(url), 60_000);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Unable to open document");
    }
  };

  const deleteDocument = async (row) => {
    if (!window.confirm("Delete the uploaded file? The compliance record will remain.")) return;

    try {
      await api.delete(`/compliance/${row.id}/file`);
      toast.success("Document deleted");
      window.dispatchEvent(new CustomEvent("compliance:refresh"));
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Unable to delete document");
    }
  };

  const documentActions = (value, row) => {
    if (!value) {
      return <span className="text-xs text-muted-foreground">Not uploaded</span>;
    }

    return (
      <div className="flex items-center gap-1">
        <Button
          variant="ghost"
          size="sm"
          onClick={() => openDocument(row)}
          className="h-8 px-2"
          title="View document"
          data-testid={`compliance-view-${row.id}`}
        >
          <Eye className="w-4 h-4 mr-1" />
          View
        </Button>
        <Button
          variant="ghost"
          size="icon"
          onClick={() => deleteDocument(row)}
          className="h-8 w-8"
          title="Delete uploaded file"
          data-testid={`compliance-file-delete-${row.id}`}
        >
          <Trash2 className="w-4 h-4 text-destructive" />
        </Button>
      </div>
    );
  };

  return (
    <div>
      <PageHeader
        title="Compliance Vault"
        subtitle="Store & auto-alert on RC, Insurance, PUC, Permit, Fitness, License expiries."
        testId="compliance-header"
      />

      <CrudTable
        endpoint="compliance"
        title="Document"
        testIdPrefix="compliance"
        initial={{ doc_type: "rc" }}
        fields={[
          { key: "doc_type", label: "Doc Type", type: "select", required: true, options: ["rc", "insurance", "puc", "permit", "fitness", "road_tax", "license", "other"] },
          { key: "truck_id", label: "Truck", type: "select", options: [{ value: "__none__", label: "—" }, ...trucks.map(t => ({ value: t.id, label: t.reg_number }))] },
          { key: "driver_id", label: "Driver", type: "select", options: [{ value: "__none__", label: "—" }, ...drivers.map(d => ({ value: d.id, label: d.name }))] },
          { key: "number", label: "Document Number" },
          { key: "issue_date", label: "Issue Date", type: "date" },
          { key: "expiry_date", label: "Expiry Date", type: "date", required: true },
          {
            key: "file",
            label: "Upload Document",
            type: "file",
            accept: ".pdf,.jpg,.jpeg,.png,.webp",
            full: true,
          },
          { key: "notes", label: "Notes", type: "textarea", full: true },
        ]}
        columns={[
          { key: "doc_type", label: "Type", render: (v) => <span className="uppercase text-[10px] font-mono-tab tracking-widest text-primary">{v}</span> },
          { key: "truck_id", label: "Truck", render: (v) => trucks.find(t => t.id === v)?.reg_number || (drivers.find(d => d.id === v)?.name) || "—" },
          { key: "number", label: "Number" },
          { key: "expiry_date", label: "Expires" },
          { key: "expiry_date", label: "Status", render: urgency },
          { key: "file_url", label: "Document", render: documentActions },
        ]}
      />
    </div>
  );
}
