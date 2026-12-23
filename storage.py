"""Protect file and OCR payloads. Reviewed fields remain queryable in PostgreSQL."""
import json

from protection import seal, unseal


def pack_page(key, num, preview, text, words):
    raw = json.dumps([text, words], ensure_ascii=False).encode()
    return (seal(preview, f"preview/{key}/{num}"), seal(raw, f"ocr/{key}/{num}"))


def page_text(db, key):
    """Read OCR in page order without exposing word coordinates to the models."""
    pages = db.execute("SELECT num,protected_ocr FROM document_pages WHERE doc=%s ORDER BY num", (key,))
    return [(p["num"], json.loads(unseal(p["protected_ocr"], f"ocr/{key}/{p['num']}"))[0])
            for p in pages]


def chunks(text, size, overlap):
    """Split at whitespace when possible, keeping context at the boundary."""
    start = 0
    while start < len(text):
        end = start+size
        if end >= len(text):
            yield text[start:]
            return
        cut = max(text.rfind(c, start+size//2, end) for c in (" ", "\n"))
        end = end if cut < 0 else cut
        yield text[start:end]
        start = end-overlap


def migrate(db):
    db.execute("""ALTER TABLE documents
        ADD COLUMN IF NOT EXISTS is_pdf boolean,
        ADD COLUMN IF NOT EXISTS submitted_by text NOT NULL DEFAULT 'legacy'""")
    db.execute("ALTER TABLE document_pages ADD COLUMN IF NOT EXISTS protected_ocr bytea")
    db.execute("""CREATE TABLE IF NOT EXISTS search_vectors (
        doc text PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
        version integer NOT NULL, model text NOT NULL, protected_data bytea NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS contract_summaries (
        doc text PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
        job text NOT NULL, status text NOT NULL, completed integer NOT NULL DEFAULT 0,
        sections integer NOT NULL DEFAULT 0, protected_data bytea)""")
    db.execute("UPDATE contract_summaries SET status='Failed' WHERE status='Running'")
    db.execute("""CREATE TABLE IF NOT EXISTS security_events (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        occurred_at timestamptz NOT NULL DEFAULT now(), actor text NOT NULL,
        event text NOT NULL, document_id text)""")
    for key, in db.execute("SELECT id FROM documents WHERE is_pdf IS NULL FOR UPDATE").fetchall():
        data = bytes(db.execute("SELECT original FROM documents WHERE id=%s", (key,)).fetchone()[0])
        encrypted = seal(data, "original/"+key)
        if unseal(encrypted, "original/"+key) != data:
            raise ValueError("Document encryption verification failed")
        db.execute("UPDATE documents SET original=%s,is_pdf=%s WHERE id=%s",
                   (encrypted, data.startswith(b"%PDF-"), key))
    for key, num in db.execute("SELECT doc,num FROM document_pages WHERE protected_ocr IS NULL FOR UPDATE").fetchall():
        page = db.execute("SELECT preview,content,words FROM document_pages WHERE doc=%s AND num=%s",
                          (key, num)).fetchone()
        preview, ocr = pack_page(key, num, *page)
        if (unseal(preview, f"preview/{key}/{num}") != bytes(page[0])
                or json.loads(unseal(ocr, f"ocr/{key}/{num}")) != list(page[1:])):
            raise ValueError("Page encryption verification failed")
        db.execute("""UPDATE document_pages SET preview=%s,protected_ocr=%s,content='',words='[]'
                      WHERE doc=%s AND num=%s""", (preview, ocr, key, num))
    db.execute("ALTER TABLE documents ALTER COLUMN is_pdf SET NOT NULL")
    db.execute("ALTER TABLE document_pages ALTER COLUMN protected_ocr SET NOT NULL")


def event(db, actor, action, doc=None):
    db.execute("INSERT INTO security_events(actor,event,document_id) VALUES (%s,%s,%s)",
               (actor, action, doc))
