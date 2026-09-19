import React, { useState } from "react";
import CrudTable, { statusBadge } from "@/components/CrudTable";
import { PageHeader, StatTile } from "@/components/Shared";

export default function Trucks() {
  const [trucksList, setTrucksList] = useState([]);
  const [hasLoaded, setHasLoaded] = useState(false);

  const handleDataChange = (data) => {
    if (Array.isArray(data)) {
      setTrucksList(data);
      setHasLoaded(true);
    }
  };

  const total = trucksList.length;
  const active = trucksList.filter((t) => t.status === "active").length;
  const idle = trucksList.filter((t) => t.status === "idle").length;
  const inMaintenance = trucksList.filter((t) => t.status === "in_maintenance").length;
  const owned = trucksList.filter((t) => t.ownership === "owned").length;
  const leasedOrAttached = total - owned;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Trucks"
        subtitle="Vehicle master data — registration, capacity, ownership, and live status."
        testId="trucks-header"
      />

      {/* Fleet Summary Stats Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatTile
          testId="stat-total-trucks"
          label="Total Fleet"
          value={hasLoaded ? total : "—"}
          sub={hasLoaded ? `${owned} owned · ${leasedOrAttached} leased/attached` : "Loading fleet..."}
        />
        <StatTile
          testId="stat-active-trucks"
          label="Active Trucks"
          value={hasLoaded ? active : "—"}
          sub={hasLoaded ? `${total > 0 ? Math.round((active / total) * 100) : 0}% fleet utilization` : "Loading fleet..."}
        />
        <StatTile
          testId="stat-idle-trucks"
          label="Idle Vehicles"
          value={hasLoaded ? idle : "—"}
          sub="Ready for dispatch"
          accent="secondary"
        />
        <StatTile
          testId="stat-maintenance-trucks"
          label="In Maintenance"
          value={hasLoaded ? inMaintenance : "—"}
          sub="Workshop / Repairs"
          accent="secondary"
        />
      </div>

      <CrudTable
        endpoint="trucks"
        title="Truck"
        testIdPrefix="trucks"
        onDataChange={handleDataChange}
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
          { key: "reg_number", label: "Reg No", render: (v) => <span className="font-mono-tab font-semibold text-primary">{v}</span> },
          { key: "truck_type", label: "Type", render: (v) => v || "—" },
          { key: "make", label: "Make/Model", render: (_, r) => `${r.make || ""} ${r.model || ""}`.trim() || "—" },
          { key: "capacity_tons", label: "Capacity", render: (v) => v ? `${v} T` : "—" },
          { key: "current_odometer", label: "Odometer", render: (v) => v ? `${Number(v).toLocaleString()} km` : "—" },
          { key: "ownership", label: "Ownership", render: (v) => <span className="capitalize text-xs font-mono-tab text-muted-foreground">{v || "—"}</span> },
          { key: "status", label: "Status", render: statusBadge },
        ]}
      />
    </div>
  );
}
