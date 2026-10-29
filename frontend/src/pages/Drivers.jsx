import React, { useEffect, useState } from "react";
import api from "@/lib/api";
import CrudTable, { statusBadge } from "@/components/CrudTable";
import { PageHeader, inr } from "@/components/Shared";

export default function Drivers() {
  const [trucks, setTrucks] = useState([]);
  useEffect(() => {
    api.get("/trucks").then((r) => setTrucks(Array.isArray(r.data) ? r.data : [])).catch(() => {});
  }, []);

  return (
    <div>
      <PageHeader title="Drivers" subtitle="Driver master — licenses, assignments, salaries." testId="drivers-header" />
      <CrudTable
        endpoint="drivers"
        title="Driver"
        testIdPrefix="drivers"
        initial={{ status: "active" }}
        fields={[
          { key: "name", label: "Full Name", required: true },
          { key: "phone", label: "Phone" },
          { key: "license_number", label: "License #" },
          { key: "license_expiry", label: "License Expiry", type: "date" },
          { key: "salary", label: "Monthly Salary (₹)", type: "number" },
          { key: "assigned_truck_id", label: "Assigned Truck", type: "select", options: [{ value: "__none__", label: "Unassigned" }, ...trucks.map((t) => ({ value: t.id, label: t.reg_number }))] },
          { key: "status", label: "Status", type: "select", options: ["active", "inactive"] },
          { key: "address", label: "Address", type: "textarea", full: true },
        ]}
        columns={[
          { key: "name", label: "Name", render: (v) => <span className="font-medium">{v}</span> },
          { key: "phone", label: "Phone" },
          { key: "license_number", label: "License" },
          { key: "license_expiry", label: "License Expiry" },
          { key: "assigned_truck_id", label: "Truck", render: (v) => trucks.find((t) => t.id === v)?.reg_number || "—" },
          { key: "salary", label: "Salary", render: inr },
          { key: "status", label: "Status", render: statusBadge },
        ]}
      />
    </div>
  );
}
