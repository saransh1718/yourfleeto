import React, { useEffect, useState } from "react";
import api, { getApiErrorMessage } from "@/lib/api";
import { toast } from "sonner";
import { PageHeader, StatTile, inr } from "@/components/Shared";
import { Table, TableBody, TableCell, TableRow } from "@/components/ui/table";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

const INCOME_CATEGORIES = ["Brokerage / Commission", "Insurance Claim", "Asset / Scrap Sale", "Interest / Refund", "Other"];
const EXPENSE_CATEGORIES = [
  "Office Rent",
  "Permits & Road Tax",
  "Insurance",
  "Utilities & Internet",
  "Legal & Audit",
  "Marketing / Admin",
  "Other",
];

function EntryModal({ type, month, onClose, onSaved }) {
  const isIncome = type === "income";
  const categories = isIncome ? INCOME_CATEGORIES : EXPENSE_CATEGORIES;
  const [amount, setAmount] = useState("");
  const [category, setCategory] = useState(categories[0]);
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10));
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const handleSave = async () => {
    if (!amount || Number(amount) <= 0) {
      setError("Please enter a valid amount.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      const payload = {
        source: isIncome ? category : undefined,
        category,
        amount: Number(amount),
        date,
        month,
        notes,
      };
      const endpoint = isIncome ? "/other_income" : "/other_expense";
      await api.post(endpoint, payload);
      onSaved();
      onClose();
    } catch (e) {
      setError("Failed to save entry. Please try again.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
      <div className="w-full max-w-md rounded-md border border-border bg-card p-6">
        <div className="text-sm font-bold uppercase tracking-widest mb-4 text-primary">
          {isIncome ? "Log Income" : "Log Expense"}
        </div>

        <div className="space-y-3">
          <div>
            <Label className="text-xs">Amount (₹)</Label>
            <Input
              type="number"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              placeholder="0"
              data-testid={`${type}-amount-input`}
            />
          </div>

          <div>
            <Label className="text-xs">Category</Label>
            <select
              className="w-full border border-border bg-background rounded-md h-9 px-3 text-sm"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              data-testid={`${type}-category-select`}
            >
              {categories.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </div>

          <div>
            <Label className="text-xs">Date</Label>
            <Input
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
              data-testid={`${type}-date-input`}
            />
          </div>

          <div>
            <Label className="text-xs">Note (optional)</Label>
            <textarea
              className="w-full border border-border bg-background rounded-md p-2 text-sm min-h-[70px]"
              maxLength={200}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Briefly explain this entry…"
              data-testid={`${type}-notes-input`}
            />
          </div>

          {error && <div className="text-xs text-red-500">{error}</div>}
        </div>

        <div className="flex justify-end gap-2 mt-5">
          <button
            className="text-sm px-4 py-2 rounded-md border border-border"
            onClick={onClose}
            disabled={saving}
          >
            Cancel
          </button>
          <button
            className="text-sm px-4 py-2 rounded-md bg-primary text-primary-foreground disabled:opacity-50"
            onClick={handleSave}
            disabled={saving}
            data-testid={`${type}-save-button`}
          >
            {saving ? "Saving…" : "Save"}
          </button>
        </div>
      </div>
    </div>
  );
}

export default function Accounting() {
  const now = new Date();
  const defaultMonth = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
  const [month, setMonth] = useState(defaultMonth);
  const [data, setData] = useState(null);
  const [loadError, setLoadError] = useState("");
  const [modalType, setModalType] = useState(null); // "income" | "expense" | null

  const fetchData = () => {
    if (!/^\d{4}-\d{2}$/.test(month || "")) return;
    setLoadError("");
    api.get(`/accounting/${month}`)
      .then(r => setData(r.data))
      .catch(e => {
        const msg = getApiErrorMessage(e, "Failed to load accounting data");
        setLoadError(msg);
        toast.error(msg);
      });
  };

  useEffect(() => {
    fetchData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [month]);

  if (loadError && !data) {
    return (
      <div className="border border-destructive/30 bg-destructive/5 rounded-md p-6 text-sm space-y-3">
        <div className="text-destructive font-medium">{loadError}</div>
        <button className="text-xs px-3 py-1.5 rounded-md border border-border" onClick={fetchData}>Retry</button>
      </div>
    );
  }
  if (!data) return <div className="text-sm text-muted-foreground">Loading…</div>;

  const Row = ({ k, v, bold, note }) => (
    <TableRow className={bold ? "font-bold border-t border-border" : ""}>
      <TableCell className="text-sm">
        {k}
        {note && <div className="text-xs text-muted-foreground font-normal mt-0.5">{note}</div>}
      </TableCell>
      <TableCell className="text-right font-mono-tab">{inr(v)}</TableCell>
    </TableRow>
  );

  const incomeEntries = data.income?.other_income_entries || data.other_income_entries || [];
  const expenseEntries = data.expense?.other_expense_entries || data.other_expense_entries || [];

  return (
    <div>
      <PageHeader
        title="Monthly Accounting"
        subtitle="Connected P&L: trip revenue and linked expenses flow here automatically. Avoid duplicate entry."
        testId="accounting-header"
        action={
          <div className="flex flex-wrap items-end gap-2">
            <div>
              <Label htmlFor="month" className="text-xs">Month</Label>
              <Input id="month" type="month" value={month} onChange={(e) => setMonth(e.target.value)} data-testid="accounting-month-input" />
            </div>
            <button
              className="text-sm px-3 py-2 rounded-md bg-primary text-primary-foreground whitespace-nowrap shrink-0"
              onClick={() => setModalType("income")}
              data-testid="log-income-button"
            >
              + Log Income
            </button>
            <button
              className="text-sm px-3 py-2 rounded-md border border-border whitespace-nowrap shrink-0"
              onClick={() => setModalType("expense")}
              data-testid="log-expense-button"
            >
              + Log Expense
            </button>
          </div>
        }
      />
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-6">
        <StatTile testId="stat-income" label="Total Income" value={inr(data.income.total)} />
        <StatTile testId="stat-expense" label="Total Expense" value={inr(data.expense.total)} accent="secondary" />
        <StatTile testId="stat-profit" label="Net Profit" value={inr(data.profit)} sub={data.profit >= 0 ? "In the black" : "In the red"} />
        <StatTile testId="stat-margin" label="Margin" value={`${data.income.total ? ((data.profit / data.income.total) * 100).toFixed(1) : 0}%`} />
      </div>

      <div className="grid lg:grid-cols-2 gap-4">
        <div className="border border-border bg-card rounded-md p-6">
          <div className="text-[11px] font-mono-tab text-primary uppercase tracking-widest mb-3">Income</div>
          <Table>
            <TableBody>
              <Row k="Trip Revenue" v={data.income.trip_revenue} />
              <Row k="Contract Payments" v={data.income.contract_payments} />
              <Row k="Other Income" v={data.income.other_income} />
              {incomeEntries.map((entry) => (
                <Row
                  key={entry.id}
                  k={`↳ ${entry.category || entry.source || "Other"}`}
                  v={entry.amount}
                  note={entry.notes}
                />
              ))}
              <Row k="Total Income" v={data.income.total} bold />
            </TableBody>
          </Table>
        </div>
        <div className="border border-border bg-card rounded-md p-6">
          <div className="text-[11px] font-mono-tab text-primary uppercase tracking-widest mb-3">Expenses</div>
          <Table>
            <TableBody>
              <Row k="Fuel" v={data.expense.fuel} />
              <Row k="Maintenance" v={data.expense.maintenance} />
              <Row k="Toll (FASTag)" v={data.expense.toll} />
              <Row k="Driver Payroll" v={data.expense.driver_salaries} note="Approved/paid settlements; falls back to active driver salaries before payroll is generated" />
              <Row k="Staff Salaries" v={data.expense.staff_salaries} />
              <Row k="Contract Investment" v={data.expense.contract_investment} />
              <Row k="Trip Expenses" v={data.expense.trip_expenses} note="Automatically linked from Trips" />
              <Row k="Other Expenses" v={data.expense.other_expenses} />
              {expenseEntries.map((entry) => (
                <Row
                  key={entry.id}
                  k={`↳ ${entry.category || entry.source || "Other"}`}
                  v={entry.amount}
                  note={entry.notes}
                />
              ))}
              <Row k="Total Expense" v={data.expense.total} bold />
            </TableBody>
          </Table>
        </div>
      </div>

      {modalType && (
        <EntryModal
          type={modalType}
          month={month}
          onClose={() => setModalType(null)}
          onSaved={fetchData}
        />
      )}
    </div>
  );
}
