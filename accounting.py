"""Relational projection of the reviewed JSON. Callers own the transaction."""
from hashlib import sha256
from pathlib import Path
import unicodedata

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from invoice_values import headers, is_invoice, number, quantity, typed


def identity(value):
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def snapshot(db, key, event, actor="system"):
    doc = db.execute("""SELECT id, version, category, status, fields, items, language,
                        rotation, cleanup, sample FROM documents WHERE id=%s FOR UPDATE""",
                     (key,)).fetchone()
    db.execute("""INSERT INTO document_versions
                  (document_id, version, category, status, fields, items, language, rotation, cleanup)
                  VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
               (key, doc["version"], doc["category"], doc["status"], Jsonb(doc["fields"]),
                Jsonb(doc["items"]), doc["language"], doc["rotation"], doc["cleanup"]))
    db.execute("INSERT INTO audit_logs(document_id,version,event,actor) VALUES (%s,%s,%s,%s)",
               (key, doc["version"], event, actor))
    return doc


def migrate(db):
    db.row_factory = dict_row
    db.execute(Path(__file__).with_name("accounting.sql").read_text(encoding="utf8"))
    # Existing records have no trustworthy original approval time or prior snapshots.
    missing = db.execute("""SELECT d.id FROM documents d WHERE NOT EXISTS
        (SELECT 1 FROM document_versions v WHERE v.document_id=d.id AND v.version=d.version)
        ORDER BY d.id FOR UPDATE""").fetchall()
    for row in missing:
        doc = snapshot(db, row["id"], "imported")
        if doc["status"] == "Approved" and is_invoice(doc["category"]):
            project(db, doc, imported=True)


def product(db, key, vendor_id, item, position):
    code, description = item["code"].strip(), item["description"].strip()
    if code:
        match = "sku:" + identity(code)
    elif description:
        # Long OCR descriptions may exceed PostgreSQL's btree key limit.
        match = "name:" + sha256(identity(description).encode()).hexdigest()
    else:
        match = f"unknown:{key}:{position}"
    return db.execute("""INSERT INTO products
        (vendor_id,source_document,product_key,code,description) VALUES (%s,%s,%s,%s,%s)
        ON CONFLICT (vendor_id,source_document,product_key) DO UPDATE
        SET description=coalesce(excluded.description,products.description)
        RETURNING id""",
        (vendor_id, None if vendor_id else key, match, code or None, description or None)
    ).fetchone()["id"]


def project(db, doc, imported=False):
    key = doc["id"]
    warnings = []
    values, taxes, tax_total = headers(doc, warnings)
    vendor = values["vendor"]
    vendor_id = None
    sample = bool(doc["sample"])
    if vendor:
        vendor_id = db.execute("""INSERT INTO vendors(name,name_key,is_sample) VALUES (%s,%s,%s)
            ON CONFLICT (is_sample,name_key) DO UPDATE SET name=excluded.name RETURNING id""",
            (vendor, identity(vendor), sample)).fetchone()["id"]
    lines = []
    for n, item in enumerate(doc["items"], 1):
        product_id = product(db, key, vendor_id, item, n)
        count, unit = quantity(item["quantity"], n, warnings)
        price = typed(item["unit_price"].strip(), number, f"item {n} unit price", warnings)
        amount = typed(item["amount"].strip(), number, f"item {n} amount", warnings)
        lines.append((key, n, product_id, item["code"] or None, item["description"] or None,
                      count, unit, price, amount))
    db.execute("""INSERT INTO invoices
        (document_id,version,vendor_id,is_sample,invoice_number,issue_date,due_date,bill_to,
         currency,subtotal,tax_total,total,approved_at,warnings)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,CASE WHEN %s THEN NULL ELSE now() END,%s)""",
        (key, doc["version"], vendor_id, sample, values["invoice_number"], values["issue_date"],
         values["due_date"], values["bill_to"], values["currency"], values["subtotal"],
         tax_total, values["total"], imported, warnings))
    with db.cursor() as cur:
        cur.executemany("""INSERT INTO invoice_items
            (document_id,line_number,product_id,code,description,quantity,unit,unit_price,amount)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""", lines)
        cur.executemany("""INSERT INTO taxes
            (document_id,field_number,label,rate_percent,amount,is_summary)
            VALUES (%s,%s,%s,%s,%s,%s)""", [(key, *tax) for tax in taxes])


def unpublish(db, key):
    # Remove only catalog entries belonging to this invoice that have no other users.
    products = db.execute("DELETE FROM invoice_items WHERE document_id=%s RETURNING product_id",
                          (key,)).fetchall()
    old = db.execute("DELETE FROM invoices WHERE document_id=%s RETURNING vendor_id",
                     (key,)).fetchone()
    if products:
        db.execute("""DELETE FROM products p WHERE p.id=ANY(%s)
                      AND NOT EXISTS (SELECT FROM invoice_items WHERE product_id=p.id)""",
                   ([r["product_id"] for r in products],))
    if old and old["vendor_id"]:
        db.execute("""DELETE FROM vendors v WHERE v.id=%s
                      AND NOT EXISTS (SELECT FROM invoices WHERE vendor_id=v.id)
                      AND NOT EXISTS (SELECT FROM products WHERE vendor_id=v.id)""", (old["vendor_id"],))


def save_review(db, key, revision, actor="system"):
    db.row_factory = dict_row
    previous = db.execute("""SELECT status FROM documents WHERE id=%s AND version=%s
                             AND status IN ('Review','Approved') FOR UPDATE""",
                          (key, revision.version)).fetchone()
    if not previous:
        return None
    data = revision.model_dump()
    db.execute("""UPDATE documents SET category=%s, fields=%s, items=coalesce(%s,items),
                  status=%s, version=version+1 WHERE id=%s""",
               (revision.category, Jsonb(data["fields"]),
                Jsonb(data["items"]) if revision.items is not None else None,
                "Approved" if revision.approved else "Review", key))
    was_approved = previous["status"] == "Approved"
    event = "approved" if revision.approved else ("reopened" if was_approved else "saved")
    doc = snapshot(db, key, event, actor)
    if was_approved:
        unpublish(db, key)
    invoice = revision.approved and is_invoice(doc["category"])
    if invoice:
        project(db, doc)
    return {"saved": True, "invoice": invoice, "version": doc["version"]}
