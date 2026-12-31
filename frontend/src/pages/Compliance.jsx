import React, { useEffect, useMemo, useState } from "react";
import api from "@/lib/api";
import CrudTable from "@/components/CrudTable";
import { PageHeader } from "@/components/Shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Eye, Trash2, FileText, Upload, Truck as TruckIcon, Plus, X } from "lucide-react";
import { toast } from "sonner";

const DOC_TYPES = [
  ["rc", "Registration Certificate"],
  ["insurance", "Insurance"],
  ["puc", "PUC"],
  ["permit", "Permit"],
  ["fitness", "Fitness"],
  ["road_tax", "Road Tax"],
  ["license", "License"],
  ["other", "Other"],
];

const docLabel = (type) => DOC_TYPES.find(([key]) => key === type)?.[1] || String(type || "Other");

export default function Compliance() {
  const [trucks, setTrucks] = useState([]);
  const [drivers, setDrivers] = useState([]);
  const [compliance, setCompliance] = useState([]);
  const [selectedTruck, setSelectedTruck] = useState(null);
  const [vaultOpen, setVaultOpen] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadForm, setUploadForm] = useState({ doc_type: "rc", number: "", issue_date: "", expiry_date: "", notes: "", file: null });

  const loadVault = async () => {
    try {
      const [truckRes, driverRes, complianceRes] = await Promise.all([
        api.get("/trucks"),
        api.get("/drivers"),
        api.get("/compliance"),
      ]);
      setTrucks(truckRes.data || []);
      setDrivers(driverRes.data || []);
      setCompliance(complianceRes.data || []);
    } catch {
      setTrucks([]);
      setDrivers([]);
      setCompliance([]);
    }
  };

  useEffect(() => {
    loadVault();
    const refresh = () => loadVault();
    window.addEventListener("compliance:refresh", refresh);
    return () => window.removeEventListener("compliance:refresh", refresh);
  }, []);

  const docsByTruck = useMemo(() => {
    const map = new Map();
    compliance.forEach((doc) => {
      if (!doc.truck_id) return;
      if (!map.has(doc.truck_id)) map.set(doc.truck_id, []);
      map.get(doc.truck_id).push(doc);
    });
    return map;
  }, [compliance]);

  const selectedDocs = selectedTruck ? (docsByTruck.get(selectedTruck.id) || []) : [];
  const uploadedCount = (docs) => docs.filter(d => d.file_url).length;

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
    if (!window.confirm(`Delete the uploaded ${docLabel(row.doc_type)} file? The compliance record will remain.`)) return;
    try {
      await api.delete(`/compliance/${row.id}/file`);
      toast.success("Document deleted");
      await loadVault();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Unable to delete document");
    }
  };

  const replaceDocument = async (row, file) => {
    if (!file) return;
    if (file.size > 50 * 1024 * 1024) {
      toast.error("File must be 50 MB or smaller");
      return;
    }
    const allowed = [".pdf", ".jpg", ".jpeg", ".png", ".webp"];
    if (!allowed.some(ext => file.name.toLowerCase().endsWith(ext))) {
      toast.error("Only PDF, JPG, PNG and WEBP files are allowed");
      return;
    }
    try {
      const body = new FormData();
      body.append("file", file, file.name);
      await api.post(`/compliance/${row.id}/upload`, body);
      toast.success(`${docLabel(row.doc_type)} replaced`);
      await loadVault();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Unable to upload document");
    }
  };

  const resetUploadForm = () => {
    setUploadForm({ doc_type: "rc", number: "", issue_date: "", expiry_date: "", notes: "", file: null });
  };

  const submitNewDocument = async (e) => {
    e.preventDefault();
    if (!selectedTruck || uploading) return;
    if (!uploadForm.file) {
      toast.error("Choose a document file first");
      return;
    }
    if (!uploadForm.expiry_date) {
      toast.error("Expiry date is required");
      return;
    }

    setUploading(true);
    try {
      const payload = {
        doc_type: uploadForm.doc_type,
        truck_id: selectedTruck.id,
        number: uploadForm.number || "",
        issue_date: uploadForm.issue_date || "",
        expiry_date: uploadForm.expiry_date,
        notes: uploadForm.notes || "",
      };
      const { data } = await api.post("/compliance", payload);
      const body = new FormData();
      body.append("file", uploadForm.file, uploadForm.file.name);
      await api.post(`/compliance/${data.id}/upload`, body);
      toast.success(`${docLabel(uploadForm.doc_type)} uploaded`);
      setUploadOpen(false);
      resetUploadForm();
      await loadVault();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Unable to upload document");
    } finally {
      setUploading(false);
    }
  };

  const documentActions = (value, row) => {
    if (!value) return <span className="text-xs text-muted-foreground">Not uploaded</span>;
    return (
      <div className="flex items-center gap-1">
        <Button variant="ghost" size="sm" onClick={() => openDocument(row)} className="h-8 px-2" title="View document" data-testid={`compliance-view-${row.id}`}>
          <Eye className="w-4 h-4 mr-1" /> View
        </Button>
        <label className="inline-flex">
          <input className="sr-only" type="file" accept=".pdf,.jpg,.jpeg,.png,.webp" onChange={(e) => { replaceDocument(row, e.target.files?.[0]); e.target.value = ""; }} />
          <span className="inline-flex h-8 items-center rounded-md px-2 text-sm hover:bg-muted cursor-pointer" title="Replace document">
            <Upload className="w-4 h-4 mr-1" /> Replace
          </span>
        </label>
        <Button variant="ghost" size="icon" onClick={() => deleteDocument(row)} className="h-8 w-8" title="Delete uploaded file" data-testid={`compliance-file-delete-${row.id}`}>
          <Trash2 className="w-4 h-4 text-destructive" />
        </Button>
      </div>
    );
  };

  return (
    <div>
      <PageHeader title="Compliance Vault" subtitle="Store & auto-alert on RC, Insurance, PUC, Permit, Fitness, License expiries." testId="compliance-header" />

      {/* Truck document vault */}
      <section className="mb-8" data-testid="truck-document-vault">
        <div className="flex flex-wrap items-end justify-between gap-3 mb-4">
          <div>
            <div className="text-[11px] font-mono-tab uppercase tracking-widest text-muted-foreground">Truck Document Vault</div>
            <h2 className="text-xl font-semibold mt-1">Select a truck to manage its files</h2>
          </div>
          <div className="text-xs text-muted-foreground">{trucks.length} truck{trucks.length === 1 ? "" : "s"}</div>
        </div>

        {trucks.length === 0 ? (
          <div className="border border-dashed border-border rounded-md p-8 text-center text-sm text-muted-foreground">No trucks found.</div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
            {trucks.map((truck) => {
              const docs = docsByTruck.get(truck.id) || [];
              const uploaded = uploadedCount(docs);
              return (
                <button
                  key={truck.id}
                  type="button"
                  onClick={() => { setSelectedTruck(truck); setVaultOpen(true); }}
                  className="text-left border border-border bg-card rounded-md p-5 hover:border-primary/50 hover:bg-muted/30 transition-colors group"
                  data-testid={`truck-vault-card-${truck.id}`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="rounded-md border border-border p-2"><TruckIcon className="w-5 h-5 text-primary" /></div>
                    <Badge variant="outline">{uploaded} uploaded</Badge>
                  </div>
                  <div className="mt-5 font-mono-tab font-bold text-lg tracking-wide">{truck.reg_number}</div>
                  <div className="mt-1 text-xs text-muted-foreground">{docs.length} compliance record{docs.length === 1 ? "" : "s"}</div>
                  <div className="mt-4 flex items-center gap-2 text-xs text-primary opacity-80 group-hover:opacity-100">
                    <FileText className="w-3.5 h-3.5" /> Open document vault
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </section>

      {/* Selected truck vault */}
      <Dialog open={vaultOpen} onOpenChange={setVaultOpen}>
        <DialogContent className="max-w-3xl max-h-[88vh] overflow-y-auto">
          <DialogHeader>
            <div className="flex items-center justify-between gap-4">
              <div>
                <DialogTitle className="font-mono-tab">{selectedTruck?.reg_number || "Truck"} · Document Vault</DialogTitle>
                <DialogDescription>View, replace, delete, or upload documents for this truck.</DialogDescription>
              </div>
              <Button type="button" onClick={() => { resetUploadForm(); setUploadOpen(true); }} data-testid="truck-vault-upload-btn">
                <Plus className="w-4 h-4 mr-2" /> Upload new file
              </Button>
            </div>
          </DialogHeader>

          <div className="space-y-3 mt-2">
            {selectedDocs.length === 0 ? (
              <div className="border border-dashed border-border rounded-md p-8 text-center">
                <FileText className="w-8 h-8 mx-auto text-muted-foreground mb-3" />
                <div className="font-medium">No documents yet</div>
                <div className="text-sm text-muted-foreground mt-1">Upload the first document for {selectedTruck?.reg_number}.</div>
                <Button className="mt-4" onClick={() => { resetUploadForm(); setUploadOpen(true); }}><Upload className="w-4 h-4 mr-2" /> Upload document</Button>
              </div>
            ) : (
              selectedDocs.map((doc) => (
                <div key={doc.id} className="border border-border rounded-md p-4 flex flex-col md:flex-row md:items-center justify-between gap-4" data-testid={`truck-vault-doc-${doc.id}`}>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-mono-tab uppercase tracking-widest text-primary">{docLabel(doc.doc_type)}</span>
                      {urgency(doc.expiry_date)}
                      {!doc.file_url && <Badge variant="outline">File missing</Badge>}
                    </div>
                    <div className="mt-2 font-medium truncate">{doc.number || "No document number"}</div>
                    <div className="mt-1 text-xs text-muted-foreground">Expires {doc.expiry_date || "—"}</div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    {doc.file_url ? <Button variant="outline" size="sm" onClick={() => openDocument(doc)}><Eye className="w-4 h-4 mr-1" /> View</Button> : null}
                    <label className="inline-flex">
                      <input className="sr-only" type="file" accept=".pdf,.jpg,.jpeg,.png,.webp" onChange={(e) => { replaceDocument(doc, e.target.files?.[0]); e.target.value = ""; }} />
                      <span className="inline-flex h-9 items-center rounded-md border border-border px-3 text-sm hover:bg-muted cursor-pointer"><Upload className="w-4 h-4 mr-1" /> {doc.file_url ? "Replace" : "Upload file"}</span>
                    </label>
                    {doc.file_url && <Button variant="outline" size="sm" onClick={() => deleteDocument(doc)}><Trash2 className="w-4 h-4 mr-1 text-destructive" /> Delete</Button>}
                  </div>
                </div>
              ))
            )}
          </div>
        </DialogContent>
      </Dialog>

      {/* New document dialog */}
      <Dialog open={uploadOpen} onOpenChange={setUploadOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>Upload document · {selectedTruck?.reg_number}</DialogTitle>
            <DialogDescription>Create a compliance record and attach the actual file.</DialogDescription>
          </DialogHeader>
          <form onSubmit={submitNewDocument} className="space-y-4">
            <div>
              <Label>Document type *</Label>
              <Select value={uploadForm.doc_type} onValueChange={(v) => setUploadForm(f => ({ ...f, doc_type: v }))}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>{DOC_TYPES.map(([key, label]) => <SelectItem key={key} value={key}>{label}</SelectItem>)}</SelectContent>
              </Select>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div><Label>Document number</Label><Input value={uploadForm.number} onChange={e => setUploadForm(f => ({ ...f, number: e.target.value }))} /></div>
              <div><Label>Expiry date *</Label><Input type="date" required value={uploadForm.expiry_date} onChange={e => setUploadForm(f => ({ ...f, expiry_date: e.target.value }))} /></div>
              <div><Label>Issue date</Label><Input type="date" value={uploadForm.issue_date} onChange={e => setUploadForm(f => ({ ...f, issue_date: e.target.value }))} /></div>
              <div><Label>File *</Label><Input type="file" required accept=".pdf,.jpg,.jpeg,.png,.webp" onChange={e => setUploadForm(f => ({ ...f, file: e.target.files?.[0] || null }))} /></div>
            </div>
            <div><Label>Notes</Label><Input value={uploadForm.notes} onChange={e => setUploadForm(f => ({ ...f, notes: e.target.value }))} /></div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setUploadOpen(false)}>Cancel</Button>
              <Button type="submit" disabled={uploading}>{uploading ? "Uploading…" : "Upload document"}</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Existing compliance table remains available for detailed metadata management. */}
      <CrudTable
        endpoint="compliance"
        title="Document"
        testIdPrefix="compliance"
        initial={{ doc_type: "rc" }}
        fields={[
          { key: "doc_type", label: "Doc Type", type: "select", required: true, options: DOC_TYPES.map(([key]) => key) },
          { key: "truck_id", label: "Truck", type: "select", options: [{ value: "__none__", label: "—" }, ...trucks.map(t => ({ value: t.id, label: t.reg_number }))] },
          { key: "driver_id", label: "Driver", type: "select", options: [{ value: "__none__", label: "—" }, ...drivers.map(d => ({ value: d.id, label: d.name }))] },
          { key: "number", label: "Document Number" },
          { key: "issue_date", label: "Issue Date", type: "date" },
          { key: "expiry_date", label: "Expiry Date", type: "date", required: true },
          { key: "file", label: "Upload Document", type: "file", accept: ".pdf,.jpg,.jpeg,.png,.webp", full: true },
          { key: "notes", label: "Notes", type: "textarea", full: true },
        ]}
        columns={[
          { key: "doc_type", label: "Type", render: (v) => <span className="uppercase text-[10px] font-mono-tab tracking-widest text-primary">{v}</span> },
          { key: "truck_id", label: "Truck / Driver", render: (v, row) => trucks.find(t => t.id === v)?.reg_number || drivers.find(d => d.id === row.driver_id)?.name || "—" },
          { key: "number", label: "Number" },
          { key: "expiry_date", label: "Expires" },
          { key: "status", label: "Status", render: (_, row) => urgency(row.expiry_date) },
          { key: "file_url", label: "Document", render: (value, row) => value ? (
            <div className="flex items-center gap-1">
              <Button variant="ghost" size="sm" onClick={() => openDocument(row)} className="h-8 px-2"><Eye className="w-4 h-4 mr-1" />View</Button>
              <Button variant="ghost" size="icon" onClick={() => deleteDocument(row)} className="h-8 w-8"><Trash2 className="w-4 h-4 text-destructive" /></Button>
            </div>
          ) : <span className="text-xs text-muted-foreground">Not uploaded</span> },
        ]}
      />
    </div>
  );
}
