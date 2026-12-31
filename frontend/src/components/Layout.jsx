import React, { useState, useEffect } from "react";
import { NavLink, Outlet, Navigate } from "react-router-dom";
import { useAuth } from "@/context/AuthContext";
import {
  LayoutDashboard, Truck, Users, Route, Fuel, Wrench, FileSignature,
  UserCog, CreditCard, Calculator, ShieldCheck, Receipt, Building2,
  Sparkles, Settings, LogOut, Menu, X, Sun, Moon, Shield, Smartphone,
  Gauge, Wallet, ArrowLeftRight, FileBarChart2, ShieldAlert
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import NotificationCenter from "@/components/NotificationCenter";

const NAV_GROUPS = [
  {
    title: "Operations",
    items: [
      { to: "/app", label: "Dashboard", icon: LayoutDashboard, end: true },
      { to: "/app/cockpit", label: "Owner Cockpit", icon: Gauge },
      { to: "/app/trucks", label: "Trucks", icon: Truck },
      { to: "/app/drivers", label: "Drivers", icon: Users },
      { to: "/app/trips", label: "Trips", icon: Route },
      { to: "/app/fuel", label: "Fuel", icon: Fuel },
      { to: "/app/maintenance", label: "Maintenance", icon: Wrench },
      { to: "/app/fastag", label: "FASTag", icon: CreditCard },
    ],
  },
  {
    title: "Finance & Accounts",
    items: [
      { to: "/app/invoices", label: "Invoices", icon: Receipt },
      { to: "/app/receivables-payables", label: "Receivables & Payables", icon: ArrowLeftRight },
      { to: "/app/accounting", label: "Accounting", icon: Calculator },
      { to: "/app/truck-pnl", label: "Truck P&L", icon: Calculator },
      { to: "/app/driver-settlements", label: "Driver Settlements", icon: Wallet },
      { to: "/app/contracts", label: "Contracts", icon: FileSignature },
      { to: "/app/customers", label: "Customers", icon: Building2 },
    ],
  },
  {
    title: "Compliance & Intelligence",
    items: [
      { to: "/app/compliance", label: "Compliance", icon: ShieldCheck },
      { to: "/app/compliance-automation", label: "Compliance Alerts", icon: ShieldAlert },
      { to: "/app/insights", label: "AI Insights", icon: Sparkles },
      { to: "/app/reports", label: "Reports", icon: FileBarChart2 },
    ],
  },
  {
    title: "Management",
    items: [
      { to: "/app/staff", label: "Staff", icon: UserCog },
      { to: "/app/settings", label: "Settings", icon: Settings },
      { to: "/app/platform", label: "Platform Center", icon: Shield },
      { to: "/app/driver-portal", label: "Driver Portal", icon: Smartphone },
    ],
  },
];

export default function Layout() {
  const { user, company, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const [dark, setDark] = useState(() => localStorage.getItem("yfa_theme") !== "light");

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.setItem("yfa_theme", dark ? "dark" : "light");
  }, [dark]);

  if (!user) return <Navigate to="/login" replace />;

  const isDriver = user.role === "driver";
  const visibleGroups = isDriver
    ? [{ title: "Driver", items: [{ to: "/app/driver-portal", label: "Driver Portal", icon: Smartphone }] }]
    : NAV_GROUPS.map((g) => ({
        ...g,
        items: g.items.filter((item) => item.to !== "/app/driver-portal"),
      })).filter((g) => g.items.length > 0);

  return (
    <div className="min-h-screen bg-background text-foreground flex">
      {/* Sidebar */}
      <aside className={`fixed lg:sticky top-0 left-0 h-screen w-64 bg-card border-r border-border z-40 flex flex-col transition-transform ${open ? "translate-x-0" : "-translate-x-full lg:translate-x-0"}`} data-testid="sidebar">
        <div className="h-16 px-6 flex items-center justify-between border-b border-border shrink-0">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-md bg-primary grid place-items-center">
              <Truck className="w-4 h-4 text-primary-foreground" />
            </div>
            <div>
              <div className="font-display font-bold tracking-tight leading-none">YourFleetAI</div>
              <div className="text-[10px] text-muted-foreground font-mono-tab">v2 · India</div>
            </div>
          </div>
          <button className="lg:hidden" onClick={() => setOpen(false)} data-testid="sidebar-close"><X className="w-5 h-5" /></button>
        </div>
        <nav className="flex-1 p-3 space-y-4 overflow-y-auto">
          {visibleGroups.map((group) => (
            <div key={group.title} className="space-y-1">
              <div className="px-3 text-[10px] font-mono-tab uppercase tracking-widest text-muted-foreground/70 font-semibold">
                {group.title}
              </div>
              {group.items.map((n) => (
                <NavLink
                  key={n.to}
                  to={n.to}
                  end={n.end}
                  data-testid={`nav-${n.label.toLowerCase().replace(/\s+/g, "-")}`}
                  onClick={() => setOpen(false)}
                  className={({ isActive }) =>
                    `flex items-center gap-3 px-3 py-2 rounded-md text-sm transition-colors ${
                      isActive
                        ? "bg-primary/10 text-primary border-l-2 border-primary font-medium"
                        : "text-muted-foreground hover:bg-muted hover:text-foreground"
                    }`
                  }
                >
                  <n.icon className="w-4 h-4 shrink-0" />
                  <span className="flex-1 truncate">{n.label}</span>
                  {n.badge && <Badge variant="outline" className="text-[9px] px-1.5 py-0 uppercase tracking-wider">{n.badge}</Badge>}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="shrink-0 p-3 border-t border-border bg-card">
          <div className="flex items-center gap-2 px-2 py-2">
            <div className="w-8 h-8 rounded-full bg-primary/20 text-primary grid place-items-center font-semibold text-sm">
              {user.name?.[0]?.toUpperCase()}
            </div>
            <div className="flex-1 min-w-0">
              <div className="text-xs font-medium truncate">{user.name}</div>
              <div className="text-[10px] text-muted-foreground truncate">{company?.name}</div>
            </div>
            <button onClick={logout} className="text-muted-foreground hover:text-destructive" data-testid="logout-btn"><LogOut className="w-4 h-4" /></button>
          </div>
        </div>
      </aside>

      {/* Main */}
      <div className="flex-1 min-w-0">
        <header className="h-16 border-b border-border bg-card/50 backdrop-blur sticky top-0 z-30 flex items-center px-4 lg:px-8 gap-4">
          <button className="lg:hidden" onClick={() => setOpen(true)} data-testid="sidebar-open"><Menu className="w-5 h-5" /></button>
          <div className="flex-1">
            <div className="text-xs text-muted-foreground font-mono-tab uppercase tracking-widest">Workspace</div>
            <div className="text-sm font-medium">{company?.name}</div>
          </div>
          <Button variant="ghost" size="icon" onClick={() => setDark(!dark)} data-testid="theme-toggle">
            {dark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
          </Button>
          <NotificationCenter />
        </header>
        <main className="p-4 lg:p-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
