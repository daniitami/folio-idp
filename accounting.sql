-- One current invoice per approved document. A version is a snapshot of
-- reviewed data, not a second copy of the uploaded file or rendered pages.
CREATE TABLE IF NOT EXISTS document_versions (
    document_id text REFERENCES documents(id) ON DELETE CASCADE,
    version integer,
    status text NOT NULL,
    category text NOT NULL,
    fields jsonb NOT NULL,
    items jsonb NOT NULL,
    language text NOT NULL,
    rotation integer NOT NULL,
    cleanup boolean NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (document_id, version)
);

CREATE TABLE IF NOT EXISTS audit_logs (
    document_id text,
    version integer,
    event text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (document_id, version),
    FOREIGN KEY (document_id, version)
        REFERENCES document_versions ON DELETE CASCADE
);
ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS actor text NOT NULL DEFAULT 'legacy';

CREATE TABLE IF NOT EXISTS vendors (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL,
    name_key text NOT NULL,
    is_sample boolean NOT NULL,
    UNIQUE (is_sample, name_key)
);

CREATE TABLE IF NOT EXISTS products (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vendor_id bigint REFERENCES vendors,
    -- A missing vendor confines the product to this one document.
    source_document text REFERENCES documents(id) ON DELETE CASCADE,
    product_key text NOT NULL,
    code text,
    description text,
    CHECK ((vendor_id IS NULL) <> (source_document IS NULL)),
    UNIQUE NULLS NOT DISTINCT (vendor_id, source_document, product_key)
);

CREATE TABLE IF NOT EXISTS invoices (
    document_id text PRIMARY KEY,
    version integer NOT NULL,
    vendor_id bigint REFERENCES vendors,
    is_sample boolean NOT NULL,
    invoice_number text,
    issue_date date,
    due_date date,
    bill_to text,
    currency text,
    subtotal numeric,
    tax_total numeric,
    total numeric,
    approved_at timestamptz,
    warnings text[] NOT NULL,
    FOREIGN KEY (document_id, version)
        REFERENCES document_versions ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS invoices_vendor_number ON invoices(vendor_id, invoice_number);

CREATE TABLE IF NOT EXISTS invoice_items (
    document_id text REFERENCES invoices ON DELETE CASCADE,
    line_number integer CHECK (line_number > 0),
    product_id bigint NOT NULL REFERENCES products,
    code text,
    description text,
    quantity numeric,
    unit text,
    unit_price numeric,
    amount numeric,
    PRIMARY KEY (document_id, line_number)
);
CREATE INDEX IF NOT EXISTS invoice_items_product ON invoice_items(product_id);

CREATE TABLE IF NOT EXISTS taxes (
    document_id text REFERENCES invoices ON DELETE CASCADE,
    field_number integer,
    label text NOT NULL,
    rate_percent numeric,
    amount numeric,
    is_summary boolean NOT NULL,
    PRIMARY KEY (document_id, field_number)
);
