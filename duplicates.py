"""Duplicate checks for original files and the current saved invoice fields."""
from hashlib import sha256
import unicodedata

from psycopg.rows import dict_row

from invoice_values import headers, is_invoice
from protection import unseal


def fingerprint(data):
    return sha256(data).hexdigest()


def existing(db, digest, sample):
    # Lock before the SELECT so simultaneous uploads see the first commit.
    # Legacy copies can share a fingerprint. Prefer the approved document.
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (digest,))
    return db.execute("""SELECT id,name FROM documents WHERE file_sha256=%s AND sample=%s
                         ORDER BY (status='Approved') DESC, created, id LIMIT 1""",
                      (digest, sample)).fetchone()


def normalize(value):
    text = unicodedata.normalize("NFKC", value or "").casefold()
    return "".join(c for c in text if c.isalnum()) or None


def refresh(db, key):
    doc = db.execute("SELECT category,fields,language FROM documents WHERE id=%s", (key,)).fetchone()
    fields = headers(doc, [])[0] if is_invoice(doc["category"]) else {}
    db.execute("""UPDATE documents SET match_vendor=%s, match_number=%s, match_total=%s,
                  match_currency=%s, match_date=%s WHERE id=%s""",
               (normalize(fields.get("vendor")), normalize(fields.get("invoice_number")),
                fields.get("total"), normalize(fields.get("currency")), fields.get("issue_date"), key))


def migrate(db):
    db.row_factory = dict_row
    db.execute("""ALTER TABLE documents
        ADD COLUMN IF NOT EXISTS file_sha256 text,
        ADD COLUMN IF NOT EXISTS match_vendor text,
        ADD COLUMN IF NOT EXISTS match_number text,
        ADD COLUMN IF NOT EXISTS match_total numeric,
        ADD COLUMN IF NOT EXISTS match_currency text,
        ADD COLUMN IF NOT EXISTS match_date date""")
    # Backfill one protected original at a time. Preserve all historical copies.
    for row in db.execute("SELECT id FROM documents WHERE file_sha256 IS NULL").fetchall():
        key = row["id"]
        original = db.execute("SELECT original FROM documents WHERE id=%s", (key,)).fetchone()
        digest = fingerprint(unseal(original["original"], "original/"+key))
        db.execute("UPDATE documents SET file_sha256=%s WHERE id=%s", (digest, key))
        refresh(db, key)
    db.execute("CREATE INDEX IF NOT EXISTS documents_digest ON documents(file_sha256)")
    db.execute("CREATE INDEX IF NOT EXISTS documents_vendor ON documents USING hash(match_vendor)")
    # Numbered invoices from one vendor can legitimately share a total.
    db.execute("""CREATE OR REPLACE VIEW document_matches AS
        SELECT a.id AS source_id, b.id, b.name, b.status, b.version,
               CASE WHEN a.file_sha256=b.file_sha256 THEN 'Identical file'
                    WHEN a.match_number=b.match_number THEN
                        CASE WHEN a.match_total=b.match_total AND
                            (a.match_currency IS NULL OR b.match_currency IS NULL OR a.match_currency=b.match_currency)
                            THEN 'Same vendor, invoice number and total'
                            ELSE 'Same vendor and invoice number' END
                    ELSE 'Same vendor and total, missing invoice number' END AS reason
        FROM documents a JOIN documents b ON a.id<>b.id AND a.sample=b.sample
        AND (a.file_sha256=b.file_sha256 OR (
            a.match_vendor=b.match_vendor AND (
                a.match_number=b.match_number OR (
                    (a.match_number IS NULL OR b.match_number IS NULL)
                    AND a.match_total=b.match_total
                    AND (a.match_currency IS NULL OR b.match_currency IS NULL OR a.match_currency=b.match_currency)
                    AND (a.match_date IS NULL OR b.match_date IS NULL OR a.match_date=b.match_date)
                )
            )
        ))""")


def matches(db, key, approved_only=False):
    return db.execute("""SELECT id,name,status,version,reason FROM document_matches
                         WHERE source_id=%s AND (NOT %s OR status='Approved')
                         ORDER BY (status='Approved') DESC,id""", (key, approved_only)).fetchall()
