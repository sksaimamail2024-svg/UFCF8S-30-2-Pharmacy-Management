CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
    role TEXT NOT NULL CHECK (role IN (
        'MEDICINE_COUNTER_ASSISTANT',
        'STOCK_MANAGER',
        'FINANCE_MANAGER',
        'LEAD_PHARMACIST',
        'SYSTEM_MANAGER'
    )),
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);

CREATE TABLE medicines (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    dosage TEXT NOT NULL CHECK (length(trim(dosage)) > 0),
    purpose TEXT NOT NULL CHECK (length(trim(purpose)) > 0),
    restricted INTEGER NOT NULL DEFAULT 0 CHECK (restricted IN (0, 1)),
    reorder_level INTEGER NOT NULL CHECK (reorder_level >= 0),
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);

CREATE UNIQUE INDEX ux_medicines_name_dosage_nocase
    ON medicines(name COLLATE NOCASE, dosage COLLATE NOCASE);

CREATE TABLE suppliers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    contact TEXT,
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);

CREATE TABLE stock_batches (
    id INTEGER PRIMARY KEY,
    medicine_id INTEGER NOT NULL REFERENCES medicines(id) ON DELETE RESTRICT,
    lot TEXT NOT NULL CHECK (length(trim(lot)) > 0),
    expiry_date TEXT NOT NULL CHECK (
        date(expiry_date) IS NOT NULL
        AND expiry_date = date(expiry_date)
        AND length(expiry_date) = 10
    ),
    quantity INTEGER NOT NULL CHECK (quantity >= 0),
    UNIQUE (medicine_id, lot)
);

CREATE TABLE supplier_orders (
    id INTEGER PRIMARY KEY,
    supplier_id INTEGER NOT NULL REFERENCES suppliers(id) ON DELETE RESTRICT,
    created_by INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    status TEXT NOT NULL CHECK (status IN (
        'PLACED', 'PROCESSING', 'DISPATCHED', 'RECEIVED', 'CANCELLED'
    )),
    created_at TEXT NOT NULL CHECK (
        strftime('%Y-%m-%dT%H:%M:%S+00:00', created_at) IS NOT NULL
        AND strftime('%Y-%m-%dT%H:%M:%S+00:00', created_at) = created_at
    ),
    updated_at TEXT NOT NULL CHECK (
        strftime('%Y-%m-%dT%H:%M:%S+00:00', updated_at) IS NOT NULL
        AND strftime('%Y-%m-%dT%H:%M:%S+00:00', updated_at) = updated_at
    )
);

CREATE TABLE order_lines (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES supplier_orders(id) ON DELETE RESTRICT,
    medicine_id INTEGER NOT NULL REFERENCES medicines(id) ON DELETE RESTRICT,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_cost_pence INTEGER NOT NULL CHECK (unit_cost_pence >= 0),
    UNIQUE (order_id, medicine_id)
);

CREATE TABLE stock_movements (
    id INTEGER PRIMARY KEY,
    batch_id INTEGER NOT NULL REFERENCES stock_batches(id) ON DELETE RESTRICT,
    actor_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    order_line_id INTEGER REFERENCES order_lines(id) ON DELETE RESTRICT,
    delta INTEGER NOT NULL CHECK (delta != 0),
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    occurred_at TEXT NOT NULL CHECK (
        strftime('%Y-%m-%dT%H:%M:%S+00:00', occurred_at) IS NOT NULL
        AND strftime('%Y-%m-%dT%H:%M:%S+00:00', occurred_at) = occurred_at
    )
);

CREATE TABLE audit_log (
    id INTEGER PRIMARY KEY,
    actor_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    action TEXT NOT NULL CHECK (length(trim(action)) > 0),
    target_type TEXT NOT NULL CHECK (length(trim(target_type)) > 0),
    target_id INTEGER NOT NULL,
    occurred_at TEXT NOT NULL CHECK (
        strftime('%Y-%m-%dT%H:%M:%S+00:00', occurred_at) IS NOT NULL
        AND strftime('%Y-%m-%dT%H:%M:%S+00:00', occurred_at) = occurred_at
    ),
    detail TEXT NOT NULL CHECK (json_valid(detail))
);

CREATE INDEX ix_stock_batches_medicine_expiry
    ON stock_batches(medicine_id, expiry_date);
CREATE INDEX ix_supplier_orders_status_created
    ON supplier_orders(status, created_at);
CREATE INDEX ix_stock_movements_batch_occurred
    ON stock_movements(batch_id, occurred_at);
CREATE INDEX ix_order_lines_medicine
    ON order_lines(medicine_id);
CREATE INDEX ix_audit_log_actor_occurred
    ON audit_log(actor_id, occurred_at);

