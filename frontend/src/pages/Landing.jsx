import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import {
  Truck,
  ShieldCheck,
  Sparkles,
  Receipt,
  ArrowRight,
  Check,
  MapPin,
  Zap,
  HelpCircle,
  CreditCard,
  PhoneCall,
  Mail,
  ChevronDown,
  Menu,
  X
} from "lucide-react";
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion";

const FEATURES = [
  {
    icon: Truck,
    title: "Fleet Ops Command",
    desc: "Trucks, drivers, trips, fuel, maintenance, FASTag — one clean workspace built for Indian roads.",
  },
  {
    icon: ShieldCheck,
    title: "Compliance Vault",
    desc: "Never miss an RC, Insurance, PUC, Permit or Fitness expiry. Alerts on WhatsApp + email.",
  },
  {
    icon: Receipt,
    title: "GST Invoicing",
    desc: "Auto-generate GST-compliant invoices from trips. Track receivables aging (30/60/90).",
  },
  {
    icon: Sparkles,
    title: "AI Insights",
    desc: "Truck profitability leaderboard, fuel theft detection, monthly AI-written business summary.",
  },
];

const PRICING_PLANS = [
  {
    name: "Starter",
    badge: "Owner-Operators",
    price: "₹1,499",
    period: "per month",
    desc: "Essential fleet operations & compliance tracking for small transporters.",
    truckLimit: "Up to 5 Trucks",
    features: [
      "Up to 5 trucks & 10 drivers",
      "Trip management & LR generation",
      "FASTag & Fuel expense tracking",
      "Document expiry alerts via Email",
      "Public LR tracking for clients",
      "Standard email support",
    ],
    popular: false,
    cta: "Start 14-Day Free Trial",
  },
  {
    name: "Fleet Pro",
    badge: "Most Popular",
    price: "₹4,999",
    period: "per month",
    desc: "Complete financial control, automated compliance, and AI fuel protection.",
    truckLimit: "Up to 25 Trucks",
    features: [
      "Up to 25 trucks & unlimited drivers",
      "GST Invoicing with CGST/SGST/IGST",
      "Receivables aging reports (30/60/90 days)",
      "WhatsApp + Email compliance alerts",
      "AI Fuel theft & mileage anomaly detection",
      "Per-truck P&L and cost-per-km analytics",
      "Multi-user roles (Admin, Dispatcher)",
      "Priority WhatsApp support",
    ],
    popular: true,
    cta: "Start 14-Day Free Trial",
  },
  {
    name: "Enterprise",
    badge: "Large Logistics",
    price: "Custom",
    period: "custom billing",
    desc: "Dedicated infrastructure, API integrations, and customized workflows.",
    truckLimit: "25+ Trucks / Multi-Branch",
    features: [
      "Unlimited trucks, drivers & branches",
      "Custom ERP & GPS telematics integration",
      "Automated monthly audit reports",
      "Dedicated account manager & SLA",
      "Driver payroll & advance reconciliation",
      "Custom contract billing modules",
      "24/7 dedicated telephone support",
    ],
    popular: false,
    cta: "Contact Enterprise Sales",
  },
];

const FAQS = [
  {
    q: "How does GST invoicing work for freight and transportation?",
    a: "YourFleetAI auto-generates GST-compliant transport invoices directly from trip data with support for both intrastate (CGST + SGST) and interstate (IGST) movements. It automatically calculates reverse charge (RCM), generates payment terms, and visualizes outstanding collections across 30, 60, and 90+ day aging buckets.",
  },
  {
    q: "How does the Compliance Vault prevent vehicle impounding and fines?",
    a: "The Compliance Vault tracks vital vehicle certificates (RC, National/State Permits, Insurance, Fitness, PUC, and Road Tax) as well as driver licenses. Automated notifications are sent via WhatsApp and email at 30, 15, and 7 days prior to expiry, giving your dispatchers ample time to renew.",
  },
  {
    q: "Can consignors and consignees track shipments publicly using an LR number?",
    a: "Yes. Every trip in YourFleetAI generates a unique, secure Lorry Receipt (LR) tracking URL. Transporters can share this link directly with customers via WhatsApp or SMS, allowing them to track transit status, driver contact, and cargo details without logging into any app.",
  },
  {
    q: "How does the AI detect fuel theft and anomalies?",
    a: "Our AI engine analyzes fuel refill quantities against odometer readings, distance covered, payload weight, and vehicle historical consumption. If a vehicle exhibits sudden mileage drops (e.g. 12%+ drop on a known highway corridor) or unexplained fuel spikes, an immediate anomaly flag is raised.",
  },
  {
    q: "Can I track FASTag balances and toll deductions per truck?",
    a: "Yes. YourFleetAI allows you to log FASTag recharges and toll deductions per vehicle, maintaining a running live balance and warning your team before a truck hits zero balance at a toll plaza.",
  },
  {
    q: "Can I test the platform before committing to a plan?",
    a: "Yes. You can test all features right now using the pre-loaded demo account (demo@yourfleetai.com) on the Sign In page, or create a brand new workspace with our 14-day free trial without requiring a credit card.",
  },
];

export default function Landing() {
  const nav = useNavigate();
  const [menuOpen, setMenuOpen] = useState(false);
  return (
    <div className="min-h-screen bg-background text-foreground scroll-smooth">
      {/* Nav */}
      <header className="border-b border-border sticky top-0 bg-background/90 backdrop-blur z-40">
        <div className="max-w-7xl mx-auto px-6 lg:px-10 h-16 flex items-center justify-between">
          <div className="flex items-center gap-2 cursor-pointer" onClick={() => nav("/")}>
            <div className="w-8 h-8 rounded-md bg-primary grid place-items-center shadow-sm">
              <Truck className="w-4 h-4 text-primary-foreground" />
            </div>
            <div className="font-display font-bold text-lg tracking-tight">YourFleetAI</div>
            <span className="text-[10px] font-mono-tab text-primary uppercase tracking-widest border border-primary/30 px-1.5 py-0.5 rounded-sm ml-1">
              v2
            </span>
          </div>

          <nav className="hidden md:flex items-center gap-7 text-sm text-muted-foreground">
            <a href="#features" className="hover:text-foreground transition-colors">
              Features
            </a>
            <a href="#pricing" className="hover:text-foreground transition-colors">
              Pricing
            </a>
            <a href="#track" className="hover:text-foreground transition-colors">
              Track Shipment
            </a>
            <a href="#faq" className="hover:text-foreground transition-colors">
              FAQ
            </a>
          </nav>

          <div className="flex items-center gap-2">
            <Button variant="ghost" onClick={() => nav("/login")} data-testid="landing-login-btn">
              Sign in
            </Button>
            <Button onClick={() => nav("/signup")} data-testid="landing-signup-btn">
              Sign up
            </Button>
            <button
              type="button"
              className="md:hidden p-2 rounded-md border border-border text-muted-foreground hover:text-foreground"
              aria-label="Toggle navigation menu"
              onClick={() => setMenuOpen((v) => !v)}
              data-testid="landing-mobile-menu-btn"
            >
              {menuOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
            </button>
          </div>
        </div>
        {menuOpen && (
          <nav className="md:hidden border-t border-border bg-background px-6 py-4 flex flex-col gap-3 text-sm text-muted-foreground">
            <a href="#features" onClick={() => setMenuOpen(false)} className="hover:text-foreground">Features</a>
            <a href="#pricing" onClick={() => setMenuOpen(false)} className="hover:text-foreground">Pricing</a>
            <a href="#track" onClick={() => setMenuOpen(false)} className="hover:text-foreground">Track Shipment</a>
            <a href="#faq" onClick={() => setMenuOpen(false)} className="hover:text-foreground">FAQ</a>
          </nav>
        )}
      </header>

      {/* Hero */}
      <section className="relative overflow-hidden border-b border-border">
        <div className="absolute inset-0 grid-bg opacity-40" />
        <div className="absolute inset-0 stripe-lines opacity-30" />
        <div className="relative max-w-7xl mx-auto px-6 lg:px-10 py-20 lg:py-28 grid lg:grid-cols-12 gap-10 items-center">
          <div className="lg:col-span-7">
            <div className="inline-flex items-center gap-2 border border-primary/30 bg-primary/5 px-3 py-1 rounded-sm text-xs font-mono-tab text-primary uppercase tracking-widest mb-6">
              <Zap className="w-3 h-3" /> Built for Indian trucking · GST · WhatsApp
            </div>
            <h1 className="font-display text-5xl sm:text-6xl lg:text-7xl font-black tracking-tighter leading-[0.95]">
              Run your fleet like a <span className="text-primary">CFO</span>,<br />
              not a <span className="text-muted-foreground">clerk</span>.
            </h1>
            <p className="mt-6 text-lg text-muted-foreground max-w-2xl">
              Multi-tenant transport management for Indian fleets. Trips, fuel, maintenance,
              compliance, GST invoicing and AI insights — all in one workspace that pays for itself.
            </p>
            <div className="mt-8 flex flex-col sm:flex-row gap-3">
              <Button size="lg" onClick={() => nav("/signup")} data-testid="hero-signup-btn" className="text-base">
                Create your workspace <ArrowRight className="w-4 h-4 ml-2" />
              </Button>
              <Button size="lg" variant="outline" onClick={() => nav("/login")} data-testid="hero-demo-btn" className="text-base">
                Try demo (demo@yourfleetai.com)
              </Button>
            </div>
            <div className="mt-6 flex flex-wrap gap-x-6 gap-y-2 text-xs text-muted-foreground font-mono-tab uppercase tracking-widest">
              <div className="flex items-center gap-1.5">
                <Check className="w-3 h-3 text-primary" /> GST invoicing day 1
              </div>
              <div className="flex items-center gap-1.5">
                <Check className="w-3 h-3 text-primary" /> Multi-user workspaces
              </div>
              <div className="flex items-center gap-1.5">
                <Check className="w-3 h-3 text-primary" /> AI insights built-in
              </div>
            </div>
          </div>
          <div className="lg:col-span-5">
            <div className="relative border border-border bg-card rounded-md p-6 shadow-2xl">
              <div className="absolute -top-3 -right-3 bg-primary text-primary-foreground text-[10px] font-mono-tab uppercase tracking-widest px-2 py-1 rounded-sm">
                LIVE
              </div>
              <div className="text-[10px] font-mono-tab text-muted-foreground uppercase tracking-widest">Fleet snapshot</div>
              <div className="mt-3 grid grid-cols-2 gap-3">
                {[
                  { k: "Trucks active", v: "18/22" },
                  { k: "Trips this month", v: "142" },
                  { k: "Revenue MTD", v: "₹28.6L" },
                  { k: "Expiring docs", v: "3", danger: true },
                ].map((x) => (
                  <div key={x.k} className="border border-border rounded-sm p-3">
                    <div className="text-[10px] font-mono-tab text-muted-foreground uppercase tracking-widest">{x.k}</div>
                    <div className={`text-2xl font-mono-tab font-bold mt-1 ${x.danger ? "text-destructive" : ""}`}>{x.v}</div>
                  </div>
                ))}
              </div>
              <div className="mt-4 border-t border-border pt-4">
                <div className="text-[10px] font-mono-tab text-primary uppercase tracking-widest">AI weekly summary</div>
                <p className="text-sm mt-1 text-foreground/80">
                  "Truck MH12AB1234 topped profitability at ₹18/km. Flag: Fuel efficiency dropped 12% on MH14CD5678 — likely leak."
                </p>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Features */}
      <section id="features" className="border-b border-border">
        <div className="max-w-7xl mx-auto px-6 lg:px-10 py-20">
          <div className="text-[11px] font-mono-tab text-primary uppercase tracking-widest">/ features</div>
          <h2 className="font-display text-4xl lg:text-5xl font-bold tracking-tight mt-2 max-w-3xl">
            Everything a fleet owner opens 20 tabs for — one workspace.
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 mt-10">
            {FEATURES.map((f) => (
              <div
                key={f.title}
                className="border border-border bg-card p-6 rounded-md hover:-translate-y-1 hover:border-primary transition-all shadow-sm"
              >
                <f.icon className="w-6 h-6 text-primary mb-4" />
                <div className="font-display font-semibold text-lg">{f.title}</div>
                <p className="text-sm text-muted-foreground mt-2">{f.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Pricing Section */}
      <section id="pricing" className="border-b border-border bg-muted/10">
        <div className="max-w-7xl mx-auto px-6 lg:px-10 py-20 lg:py-28">
          <div className="text-center max-w-2xl mx-auto">
            <div className="text-[11px] font-mono-tab text-primary uppercase tracking-widest">/ pricing</div>
            <h2 className="font-display text-4xl lg:text-5xl font-bold tracking-tight mt-2">
              Transparent plans tailored for Indian transport
            </h2>
            <p className="text-muted-foreground mt-3 text-base">
              No hidden setup fees. Upgrade or downgrade anytime. All plans include a 14-day free trial.
            </p>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-8 mt-14">
            {PRICING_PLANS.map((p) => (
              <div
                key={p.name}
                className={`relative rounded-xl border p-8 bg-card flex flex-col justify-between transition-all ${
                  p.popular
                    ? "border-primary shadow-xl shadow-primary/5 ring-1 ring-primary"
                    : "border-border hover:border-border/80"
                }`}
              >
                {p.popular && (
                  <div className="absolute -top-3.5 left-1/2 -translate-x-1/2 bg-primary text-primary-foreground text-[10px] font-mono-tab uppercase tracking-widest px-3 py-1 rounded-full font-bold shadow">
                    {p.badge}
                  </div>
                )}

                <div>
                  <div className="flex items-center justify-between">
                    <h3 className="font-display font-bold text-2xl">{p.name}</h3>
                    {!p.popular && (
                      <span className="text-[10px] font-mono-tab uppercase text-muted-foreground border border-border px-2 py-0.5 rounded">
                        {p.badge}
                      </span>
                    )}
                  </div>

                  <p className="text-xs text-muted-foreground mt-2">{p.desc}</p>

                  <div className="mt-6 pb-6 border-b border-border">
                    <div className="flex items-baseline gap-1">
                      <span className="text-4xl font-mono-tab font-black text-foreground">{p.price}</span>
                      <span className="text-xs text-muted-foreground">{p.period}</span>
                    </div>
                    <div className="text-xs font-mono-tab text-primary font-medium mt-1">{p.truckLimit}</div>
                  </div>

                  <div className="mt-6 space-y-3">
                    <div className="text-[11px] font-mono-tab uppercase text-muted-foreground tracking-wider">
                      Included capabilities:
                    </div>
                    {p.features.map((feat) => (
                      <div key={feat} className="flex items-start gap-2.5 text-xs text-foreground/90">
                        <Check className="w-4 h-4 text-primary shrink-0 mt-0.5" />
                        <span>{feat}</span>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="mt-8 pt-4">
                  {p.name === "Enterprise" ? (
                    <Button size="lg" variant="outline" className="w-full text-sm font-semibold" asChild>
                      <a href="mailto:sales@yourfleetai.com">{p.cta}</a>
                    </Button>
                  ) : (
                    <Button
                      size="lg"
                      variant={p.popular ? "default" : "outline"}
                      className="w-full text-sm font-semibold"
                      onClick={() => nav("/signup")}
                    >
                      {p.cta}
                    </Button>
                  )}
                </div>
              </div>
            ))}
          </div>

          <div className="mt-12 text-center text-xs text-muted-foreground font-mono-tab">
            Need a custom deployment with on-premise FASTag / GPS hardware gateway?{" "}
            <a href="mailto:sales@yourfleetai.com" className="text-primary hover:underline">
              Speak with our solutions engineers →
            </a>
          </div>
        </div>
      </section>

      {/* Track shipment */}
      <section id="track" className="border-b border-border">
        <div className="max-w-3xl mx-auto px-6 py-20 text-center">
          <div className="w-12 h-12 rounded-full bg-primary/10 text-primary grid place-items-center mx-auto">
            <MapPin className="w-6 h-6" />
          </div>
          <h2 className="font-display text-3xl font-bold mt-4">Track a shipment</h2>
          <p className="text-muted-foreground mt-2 text-sm">
            Enter an LR (Lorry Receipt) number to check live route status, driver allocation, and cargo details.
          </p>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const lr = e.target.lr.value.trim();
              if (lr) nav(`/track/${lr}`);
            }}
            className="mt-6 flex flex-col sm:flex-row gap-2 max-w-md mx-auto"
          >
            <input
              name="lr"
              placeholder="e.g. LR-2026-00001"
              className="flex-1 h-11 px-4 rounded-md bg-card border border-border focus:border-primary outline-none font-mono-tab text-sm"
              data-testid="landing-lr-input"
            />
            <Button size="lg" type="submit" data-testid="landing-track-btn">
              Track Consignment
            </Button>
          </form>
          <p className="text-xs text-muted-foreground mt-3 font-mono-tab">
            Demo numbers to try: <code className="text-primary">LR-2026-00001</code> ·{" "}
            <code className="text-primary">LR-2026-00002</code>
          </p>
        </div>
      </section>

      {/* FAQ Section */}
      <section id="faq" className="border-b border-border bg-muted/5">
        <div className="max-w-4xl mx-auto px-6 lg:px-10 py-20 lg:py-28">
          <div className="text-center max-w-2xl mx-auto">
            <div className="text-[11px] font-mono-tab text-primary uppercase tracking-widest">/ faq</div>
            <h2 className="font-display text-4xl lg:text-5xl font-bold tracking-tight mt-2">
              Frequently Asked Questions
            </h2>
            <p className="text-muted-foreground mt-3 text-base">
              Clear answers to the most common questions about Indian logistics operations on YourFleetAI.
            </p>
          </div>

          <div className="mt-12">
            <Accordion type="single" collapsible className="w-full space-y-4">
              {FAQS.map((faq, idx) => (
                <AccordionItem
                  key={idx}
                  value={`item-${idx}`}
                  className="border border-border bg-card rounded-lg px-5 py-1"
                >
                  <AccordionTrigger className="text-left font-display font-semibold text-base hover:no-underline py-4">
                    {faq.q}
                  </AccordionTrigger>
                  <AccordionContent className="text-sm text-muted-foreground leading-relaxed pt-1 pb-4">
                    {faq.a}
                  </AccordionContent>
                </AccordionItem>
              ))}
            </Accordion>
          </div>

          <div className="mt-12 p-6 rounded-xl border border-border bg-card flex flex-col sm:flex-row items-center justify-between gap-4">
            <div>
              <h4 className="font-display font-bold text-lg">Still have questions?</h4>
              <p className="text-xs text-muted-foreground mt-0.5">
                Our support team understands fleet operations and GST transport regulations.
              </p>
            </div>
            <div className="flex gap-2">
              <Button variant="outline" size="sm" asChild>
                <a href="mailto:support@yourfleetai.com" className="flex items-center gap-1.5">
                  <Mail className="w-3.5 h-3.5" /> Email Support
                </a>
              </Button>
              <Button size="sm" onClick={() => nav("/login")}>
                Try Live Demo
              </Button>
            </div>
          </div>
        </div>
      </section>

      {/* Expanded Comprehensive Footer */}
      <footer className="border-t border-border bg-card">
        <div className="max-w-7xl mx-auto px-6 lg:px-10 py-14">
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-8">
            <div className="lg:col-span-2 space-y-3">
              <div className="flex items-center gap-2">
                <div className="w-7 h-7 rounded-md bg-primary grid place-items-center">
                  <Truck className="w-4 h-4 text-primary-foreground" />
                </div>
                <span className="font-display font-bold text-lg">YourFleetAI</span>
                <span className="text-[10px] font-mono-tab text-primary uppercase border border-primary/30 px-1 py-0.2 rounded">
                  v2
                </span>
              </div>
              <p className="text-xs text-muted-foreground max-w-sm leading-relaxed">
                The operating system for Indian transport companies. Unifying trips, fuel, GST invoicing, FASTag, and
                compliance management in one high-performance dashboard.
              </p>
              <div className="text-xs text-muted-foreground font-mono-tab">
                Headquartered in Kolkata, West Bengal · Serving fleets nationwide
              </div>
            </div>

            <div>
              <div className="font-mono-tab text-xs uppercase tracking-wider text-foreground font-semibold mb-3">
                Product
              </div>
              <ul className="space-y-2 text-xs text-muted-foreground">
                <li>
                  <a href="#features" className="hover:text-foreground transition-colors">
                    Features
                  </a>
                </li>
                <li>
                  <a href="#pricing" className="hover:text-foreground transition-colors">
                    Pricing Plans
                  </a>
                </li>
                <li>
                  <a href="#track" className="hover:text-foreground transition-colors">
                    Public LR Tracking
                  </a>
                </li>
                <li>
                  <Link to="/login" className="hover:text-foreground transition-colors">
                    Interactive Demo
                  </Link>
                </li>
              </ul>
            </div>

            <div>
              <div className="font-mono-tab text-xs uppercase tracking-wider text-foreground font-semibold mb-3">
                Capabilities
              </div>
              <ul className="space-y-2 text-xs text-muted-foreground">
                <li>Fleet Ops Command</li>
                <li>Compliance Vault</li>
                <li>GST E-Invoicing</li>
                <li>AI Fuel Theft Detection</li>
                <li>Aging Analysis (30/60/90)</li>
              </ul>
            </div>

            <div>
              <div className="font-mono-tab text-xs uppercase tracking-wider text-foreground font-semibold mb-3">
                Legal & Support
              </div>
              <ul className="space-y-2 text-xs text-muted-foreground">
                <li>
                  <a href="#faq" className="hover:text-foreground transition-colors">
                    FAQ
                  </a>
                </li>
                <li>
                  <a href="mailto:support@yourfleetai.com" className="hover:text-foreground transition-colors">
                    support@yourfleetai.com
                  </a>
                </li>
                <li>
                  <span className="text-neutral-500 cursor-not-allowed">Terms of Service</span>
                </li>
                <li>
                  <span className="text-neutral-500 cursor-not-allowed">Privacy Policy</span>
                </li>
              </ul>
            </div>
          </div>

          <div className="mt-12 pt-6 border-t border-border flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-muted-foreground font-mono-tab">
            <div>© 2026 YourFleetAI · Made in India for Indian fleets</div>
            <div className="flex gap-4">
              <span>GST Ready</span>
              <span>FASTag Integrated</span>
              <span>100% Data Isolation</span>
            </div>
          </div>
        </div>
      </footer>
    </div>
  );
}
