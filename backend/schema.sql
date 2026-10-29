-- YourFleetAI v2 Postgres schema. Idempotent (safe to run repeatedly).
-- All timestamps/dates stored as ISO strings to preserve exact Mongo behavior.

CREATE TABLE IF NOT EXISTS companies (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    gstin TEXT,
    address TEXT,
    phone TEXT,
    plan TEXT DEFAULT 'trial',
    trial_ends_at TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT DEFAULT 'owner',
    active BOOLEAN DEFAULT TRUE,
    created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_users_company ON users(company_id);

CREATE TABLE IF NOT EXISTS trucks (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    reg_number TEXT NOT NULL,
    make TEXT,
    model TEXT,
    year INTEGER,
    truck_type TEXT,
    capacity_tons DOUBLE PRECISION,
    ownership TEXT DEFAULT 'owned',
    status TEXT DEFAULT 'active',
    current_odometer DOUBLE PRECISION DEFAULT 0,
    notes TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_trucks_company ON trucks(company_id);

CREATE TABLE IF NOT EXISTS drivers (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    phone TEXT,
    license_number TEXT,
    license_expiry TEXT,
    address TEXT,
    salary DOUBLE PRECISION DEFAULT 0,
    status TEXT DEFAULT 'active',
    assigned_truck_id TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_drivers_company ON drivers(company_id);

CREATE TABLE IF NOT EXISTS staff (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    role TEXT NOT NULL,
    phone TEXT,
    salary DOUBLE PRECISION DEFAULT 0,
    joining_date TEXT,
    status TEXT DEFAULT 'active',
    created_at TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_staff_company ON staff(company_id);

CREATE TABLE IF NOT EXISTS trips (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    truck_id TEXT NOT NULL,
    driver_id TEXT,
    from_location TEXT NOT NULL,
    to_location TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT,
    distance_km DOUBLE PRECISION DEFAULT 0,
    freight_amount DOUBLE PRECISION DEFAULT 0,
    advance DOUBLE PRECISION DEFAULT 0,
    balance DOUBLE PRECISION DEFAULT 0,
    status TEXT DEFAULT 'planned',
    scheduled_start_date TEXT,
    actual_start_at TEXT,
    actual_end_at TEXT,
    customer_id TEXT,
    goods TEXT,
    weight_tons DOUBLE PRECISION,
    lr_number TEXT,
    pod_url TEXT,
    notes TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_trips_company ON trips(company_id);
CREATE INDEX IF NOT EXISTS idx_trips_lr ON trips(lr_number);
-- Backward-compatible additions for existing installations.
ALTER TABLE trips ADD COLUMN IF NOT EXISTS scheduled_start_date TEXT;
ALTER TABLE trips ADD COLUMN IF NOT EXISTS actual_start_at TEXT;
ALTER TABLE trips ADD COLUMN IF NOT EXISTS actual_end_at TEXT;

CREATE TABLE IF NOT EXISTS trip_payments (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    trip_id TEXT NOT NULL,
    date TEXT NOT NULL,
    amount DOUBLE PRECISION NOT NULL,
    mode TEXT DEFAULT 'bank',
    notes TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_trip_payments_company_trip ON trip_payments(company_id, trip_id);

CREATE TABLE IF NOT EXISTS trip_expenses (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    trip_id TEXT NOT NULL,
    date TEXT NOT NULL,
    category TEXT DEFAULT 'other',
    amount DOUBLE PRECISION NOT NULL,
    description TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_trip_expenses_company_trip ON trip_expenses(company_id, trip_id);

CREATE TABLE IF NOT EXISTS driver_settlements (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    driver_id TEXT NOT NULL,
    month TEXT NOT NULL,
    base_salary DOUBLE PRECISION DEFAULT 0,
    trip_allowance DOUBLE PRECISION DEFAULT 0,
    bonus DOUBLE PRECISION DEFAULT 0,
    deductions DOUBLE PRECISION DEFAULT 0,
    advance_recovery DOUBLE PRECISION DEFAULT 0,
    net_pay DOUBLE PRECISION DEFAULT 0,
    status TEXT DEFAULT 'draft',
    notes TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_driver_settlement_company_driver_month
    ON driver_settlements(company_id, driver_id, month);
CREATE INDEX IF NOT EXISTS idx_driver_settlements_company_month
    ON driver_settlements(company_id, month);

CREATE TABLE IF NOT EXISTS driver_settlement_payments (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    settlement_id TEXT NOT NULL,
    date TEXT NOT NULL,
    amount DOUBLE PRECISION NOT NULL,
    mode TEXT DEFAULT 'bank',
    notes TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_driver_settlement_payments_company_settlement
    ON driver_settlement_payments(company_id, settlement_id);

CREATE TABLE IF NOT EXISTS payables (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    vendor TEXT NOT NULL,
    category TEXT DEFAULT 'supplier',
    reference TEXT,
    issue_date TEXT NOT NULL,
    due_date TEXT NOT NULL,
    amount DOUBLE PRECISION NOT NULL DEFAULT 0,
    amount_paid DOUBLE PRECISION NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'open',
    notes TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_payables_company_due ON payables(company_id, due_date);

CREATE TABLE IF NOT EXISTS fuel (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    truck_id TEXT NOT NULL,
    driver_id TEXT,
    trip_id TEXT,
    date TEXT NOT NULL,
    liters DOUBLE PRECISION NOT NULL,
    rate_per_liter DOUBLE PRECISION NOT NULL,
    total_cost DOUBLE PRECISION NOT NULL,
    odometer DOUBLE PRECISION,
    location TEXT,
    mileage DOUBLE PRECISION,
    anomaly BOOLEAN DEFAULT FALSE,
    notes TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_fuel_company ON fuel(company_id);
CREATE INDEX IF NOT EXISTS idx_fuel_truck_date ON fuel(truck_id, date DESC);

CREATE TABLE IF NOT EXISTS maintenance (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    truck_id TEXT NOT NULL,
    date TEXT NOT NULL,
    type TEXT DEFAULT 'service',
    description TEXT NOT NULL,
    cost DOUBLE PRECISION NOT NULL,
    odometer DOUBLE PRECISION,
    vendor TEXT,
    next_service_km DOUBLE PRECISION,
    created_at TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_maintenance_company ON maintenance(company_id);

CREATE TABLE IF NOT EXISTS contracts (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    truck_id TEXT NOT NULL,
    customer_id TEXT,
    title TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT,
    monthly_amount DOUBLE PRECISION NOT NULL,
    investment DOUBLE PRECISION DEFAULT 0,
    status TEXT DEFAULT 'active',
    notes TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_contracts_company ON contracts(company_id);

CREATE TABLE IF NOT EXISTS contract_payments (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    contract_id TEXT NOT NULL,
    date TEXT NOT NULL,
    amount DOUBLE PRECISION NOT NULL,
    mode TEXT DEFAULT 'bank',
    notes TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_contract_payments_company ON contract_payments(company_id);

CREATE TABLE IF NOT EXISTS fastag (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    truck_id TEXT NOT NULL,
    date TEXT NOT NULL,
    type TEXT DEFAULT 'recharge',
    amount DOUBLE PRECISION NOT NULL,
    location TEXT,
    notes TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_fastag_company ON fastag(company_id);

CREATE TABLE IF NOT EXISTS compliance (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    truck_id TEXT,
    driver_id TEXT,
    doc_type TEXT NOT NULL,
    number TEXT,
    issue_date TEXT,
    expiry_date TEXT NOT NULL,
    file_url TEXT,
    notes TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_compliance_company ON compliance(company_id);
CREATE INDEX IF NOT EXISTS idx_compliance_expiry ON compliance(expiry_date);

CREATE TABLE IF NOT EXISTS customers (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    contact_person TEXT,
    phone TEXT,
    email TEXT,
    gstin TEXT,
    address TEXT,
    type TEXT DEFAULT 'customer',
    created_at TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_customers_company ON customers(company_id);

CREATE TABLE IF NOT EXISTS invoices (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    invoice_number TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    trip_id TEXT,
    contract_id TEXT,
    issue_date TEXT NOT NULL,
    due_date TEXT NOT NULL,
    items JSONB DEFAULT '[]'::jsonb,
    subtotal DOUBLE PRECISION DEFAULT 0,
    cgst DOUBLE PRECISION DEFAULT 0,
    sgst DOUBLE PRECISION DEFAULT 0,
    igst DOUBLE PRECISION DEFAULT 0,
    total DOUBLE PRECISION DEFAULT 0,
    amount_paid DOUBLE PRECISION DEFAULT 0,
    status TEXT DEFAULT 'draft',
    notes TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_invoices_company ON invoices(company_id);

CREATE TABLE IF NOT EXISTS other_income (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    month TEXT NOT NULL,
    date TEXT NOT NULL,
    source TEXT NOT NULL,
    amount DOUBLE PRECISION NOT NULL,
    notes TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_other_income_company ON other_income(company_id, month);

CREATE TABLE IF NOT EXISTS other_expense (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    month TEXT NOT NULL,
    date TEXT NOT NULL,
    category TEXT NOT NULL,
    amount DOUBLE PRECISION NOT NULL,
    notes TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_other_expense_company ON other_expense(company_id, month);

-- ============================================================
-- PHASE 3 PLATFORM LAYER (backward compatible)
-- ============================================================
CREATE TABLE IF NOT EXISTS branches (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    code TEXT NOT NULL,
    address TEXT,
    phone TEXT,
    active BOOLEAN DEFAULT TRUE,
    created_at TEXT,
    updated_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_branches_company_code ON branches(company_id, code);

CREATE TABLE IF NOT EXISTS audit_logs (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    user_id TEXT,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT,
    details JSONB DEFAULT '{}'::jsonb,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_company_created ON audit_logs(company_id, created_at DESC);

CREATE TABLE IF NOT EXISTS share_links (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    resource_type TEXT NOT NULL,
    resource_id TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    created_by TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_share_links_resource ON share_links(company_id, resource_type, resource_id);

ALTER TABLE users ADD COLUMN IF NOT EXISTS driver_id TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS branch_id TEXT;
ALTER TABLE companies ADD COLUMN IF NOT EXISTS updated_at TEXT;
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS gst_rate DOUBLE PRECISION DEFAULT 5;
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS hsn_sac TEXT;
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS place_of_supply TEXT;
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS reverse_charge BOOLEAN DEFAULT FALSE;
ALTER TABLE trips ADD COLUMN IF NOT EXISTS branch_id TEXT;
ALTER TABLE trucks ADD COLUMN IF NOT EXISTS branch_id TEXT;
ALTER TABLE drivers ADD COLUMN IF NOT EXISTS branch_id TEXT;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS branch_id TEXT;
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS branch_id TEXT;
CREATE INDEX IF NOT EXISTS idx_trips_company_branch ON trips(company_id, branch_id);
CREATE INDEX IF NOT EXISTS idx_trucks_company_branch ON trucks(company_id, branch_id);
CREATE INDEX IF NOT EXISTS idx_invoices_company_branch ON invoices(company_id, branch_id);

CREATE TABLE IF NOT EXISTS communication_logs (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    channel TEXT NOT NULL,
    recipient TEXT NOT NULL,
    subject TEXT,
    status TEXT NOT NULL,
    provider_message_id TEXT,
    error TEXT,
    created_by TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_communication_company_created ON communication_logs(company_id, created_at DESC);
