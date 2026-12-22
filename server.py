"""Local single-user document review server. Run with python server.py."""
import logging
import sys
from io import BytesIO
from typing import Literal
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

import uvicorn
from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

import accounting
from idp import connect, start
from pipeline import (Extraction, Product, Language, TESSDATA, aligned_rows, extract,
                      pages, prepare, recognize)

WEB = Path(__file__).parent / "web"
SUMMARY = "id, name, sample, status, category, created, version, warning"
LIMIT = 20 * 1024 * 1024
pool = ThreadPoolExecutor(max_workers=1)
Angle = Literal["0", "90", "180", "270"]


def validate_language(language):
    if language != "eng" and not all((TESSDATA / (code+".traineddata")).is_file()
                                     for code in language.split("+")):
        raise HTTPException(400, "Spanish OCR data is missing from .local/tessdata.")


def query(statement, params=()):
    with connect() as db:
        db.row_factory = dict_row
        cur = db.execute(statement, params)
        return cur.fetchall() if cur.description else []


def one(statement, params=()):
    rows = query(statement, params)
    if not rows:
        raise HTTPException(404, "Document not found")
    return rows[0]


def process(key):
    try:
        item = one("""UPDATE documents SET status='Reading' WHERE id=%s
                      RETURNING original,language,rotation,cleanup""", (key,))
        texts = []
        for number, image in enumerate(pages(bytes(item["original"])), 1):
            image = prepare(image, item["rotation"], item["cleanup"])
            jpg, text, words = recognize(image, item["language"])
            texts.append("\n".join(aligned_rows(words)))
            query("""INSERT INTO document_pages(doc, num, preview, content, words)
                     VALUES (%s,%s,%s,%s,%s)""", (key, number, jpg, text, Jsonb(words)))
    except Exception:
        logging.exception("OCR failed for %s", key)
        query("""UPDATE documents SET status='Failed', warning=%s WHERE id=%s""",
              ("Unable to read file. Use an unlocked PDF (1–15 pages), PNG or JPEG up to 25 MP.", key))
        return
    content = "\n\n".join(texts).strip()
    result = Extraction(category="Other", fields=[], items=[])
    warning = "No text recognized. Enter fields manually."
    if content:
        query("UPDATE documents SET status='Extracting' WHERE id=%s", (key,))
        try:
            result = extract(content)
            warning = "Qwen used only the first 10,000 characters." if len(content)>10000 else ""
        except Exception as exc:
            logging.warning("Extraction failed for %s (%s)", key, type(exc).__name__)
            warning = "Qwen extraction failed. Check Ollama and retry, or enter fields manually."
    with connect() as db:
        db.row_factory = dict_row
        db.execute("""UPDATE documents SET category=%s, fields=%s, items=%s, warning=%s, status='Review',
                      version=version+1 WHERE id=%s""",
                   (result.category, Jsonb(result.model_dump()["fields"]),
                    Jsonb(result.model_dump()["items"]), warning, key))
        accounting.snapshot(db, key, "extracted")


def enqueue(name, data, sample=False, language="eng", rotation=0, cleanup=False):
    key = str(uuid4())
    query("""INSERT INTO documents(id,name,original,sample,language,rotation,cleanup)
             VALUES (%s,%s,%s,%s,%s,%s,%s)""",
          (key, name, data, sample, language, rotation, cleanup))
    pool.submit(process, key)
    return {"id": key}


@asynccontextmanager
async def lifespan(app):
    start()
    query("""CREATE TABLE IF NOT EXISTS documents (
        id text PRIMARY KEY, name text NOT NULL, original bytea NOT NULL, sample boolean DEFAULT false,
        created timestamptz DEFAULT now(), status text DEFAULT 'Queued', category text DEFAULT '',
        fields jsonb DEFAULT '[]', warning text DEFAULT '', version integer DEFAULT 1)""")
    query("""ALTER TABLE documents
        ADD COLUMN IF NOT EXISTS language text NOT NULL DEFAULT 'eng',
        ADD COLUMN IF NOT EXISTS rotation integer NOT NULL DEFAULT 0,
        ADD COLUMN IF NOT EXISTS cleanup boolean NOT NULL DEFAULT false,
        ADD COLUMN IF NOT EXISTS items jsonb NOT NULL DEFAULT '[]'""")
    query("""CREATE TABLE IF NOT EXISTS document_pages (
        doc text REFERENCES documents ON DELETE CASCADE, num integer, preview bytea NOT NULL,
        content text NOT NULL, words jsonb NOT NULL, PRIMARY KEY(doc,num))""")
    with connect() as db:
        accounting.migrate(db)
    for row in query("SELECT id FROM documents WHERE status IN ('Queued','Reading','Extracting') ORDER BY created"):
        query("DELETE FROM document_pages WHERE doc=%s", (row["id"],))
        pool.submit(process, row["id"])
    if "--sample" in sys.argv and not query("SELECT id FROM documents LIMIT 1"):
        from example import invoice
        enqueue("Meridian_Invoice_1048.pdf", invoice(), True)
    yield
    pool.shutdown()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)


@app.middleware("http")
async def local_only(request: Request, call_next):
    host = request.headers.get("host")
    if host not in ("localhost:8765", "127.0.0.1:8765"):
        return Response(status_code=403)
    if request.method not in ("GET", "HEAD") and request.headers.get("x-folio") != "1":
        return Response(status_code=403)
    if request.method == "POST" and not 0 <= int(request.headers.get("content-length", "-1")) <= LIMIT+8192:
        return Response("File too large", status_code=413)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'"
    return response


@app.get("/")
def home():
    return FileResponse(WEB / "index.html")


@app.get("/api/docs")
def inbox():
    return query(f"SELECT {SUMMARY} FROM documents ORDER BY created DESC")


def read_file(file):
    data = file.file.read(LIMIT+1)
    if len(data) > LIMIT:
        raise HTTPException(413, "Maximum file size is 20 MB.")
    if not data.startswith((b"%PDF-", b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
        raise HTTPException(400, "Choose a PDF, PNG or JPEG.")
    return data


@app.post("/api/preview")
def scan_preview(file: UploadFile | None = None, key: str | None = None,
                 rotation: Angle = "0", cleanup: bool = False):
    if file:
        data = read_file(file)
    elif key:
        data = bytes(one("SELECT original FROM documents WHERE id=%s", (key,))["original"])
    else:
        raise HTTPException(400, "Choose an image.")
    if data.startswith(b"%PDF-"):
        raise HTTPException(400, "Preview requires a PNG or JPEG.")
    try:
        image = prepare(next(pages(data)), int(rotation), cleanup)
        image.thumbnail((1400, 1400))
        output = BytesIO()
        image.save(output, "JPEG", quality=92)
        return Response(output.getvalue(), media_type="image/jpeg")
    except Exception as exc:
        raise HTTPException(400, "Cannot preview this image. Use a PNG or JPEG up to 25 MP.") from exc


@app.post("/api/docs")
def upload(file: UploadFile, language: Language = "eng", rotation: Angle = "0", cleanup: bool = False):
    data = read_file(file)
    validate_language(language)
    return enqueue((file.filename or "Document")[:240], data, language=language,
                   rotation=int(rotation), cleanup=cleanup)


@app.get("/api/docs/{key}")
def detail(key: str):
    row = one(f"""SELECT {SUMMARY}, fields, items, language, rotation, cleanup,
                  substring(original from 1 for 5) = %s AS pdf,
                  (SELECT json_build_object(
                      'number', i.invoice_number, 'total', i.total::text, 'currency', i.currency,
                      'items', (SELECT count(*) FROM invoice_items WHERE document_id=d.id),
                      'taxes', (SELECT count(*) FROM taxes WHERE document_id=d.id),
                      'warnings', i.warnings, 'version', i.version)
                   FROM invoices i WHERE i.document_id=d.id) AS invoice
                  FROM documents d WHERE id=%s""", (b"%PDF-", key))
    row["pages"] = query("SELECT num,content,words FROM document_pages WHERE doc=%s ORDER BY num", (key,))
    return row


@app.get("/api/docs/{key}/pages/{num}")
def preview(key: str, num: int):
    row = one("SELECT preview FROM document_pages WHERE doc=%s AND num=%s", (key,num))
    return Response(bytes(row["preview"]), media_type="image/jpeg")


class Revision(Extraction):
    items: list[Product] | None = None
    version: int
    approved: bool


@app.put("/api/docs/{key}")
def update(key: str, revision: Revision):
    with connect() as db:
        saved = accounting.save_review(db, key, revision)
        if not saved:
            raise HTTPException(409, "Document changed. Reload to see the latest version.")
        return saved


@app.post("/api/docs/{key}/retry")
def retry(key: str, version: int, language: Language | None = None,
          rotation: Angle | None = None, cleanup: bool | None = None):
    if language:
        validate_language(language)
    with connect() as db:
        db.row_factory = dict_row
        if not db.execute("""UPDATE documents SET status='Queued',warning='',fields='[]',items='[]',category='',
                         language=coalesce(%s,language),rotation=coalesce(%s,rotation),
                         cleanup=coalesce(%s,cleanup),
                         version=version+1 WHERE id=%s AND version=%s AND status IN ('Review','Failed')
                         RETURNING id""", (language, int(rotation) if rotation else None, cleanup, key, version)).fetchone():
            raise HTTPException(409, "Reload before retrying.")
        db.execute("DELETE FROM document_pages WHERE doc=%s", (key,))
        accounting.snapshot(db, key, "rescan_requested")
    pool.submit(process, key)
    return {"queued": True}


@app.delete("/api/docs/{key}")
def remove(key: str, version: int):
    with connect() as db:
        db.row_factory = dict_row
        if not db.execute("""SELECT id FROM documents WHERE id=%s AND version=%s
                         AND status IN ('Review','Approved','Failed') FOR UPDATE""", (key,version)).fetchone():
            raise HTTPException(409, "Document is busy or changed. Refresh and try again.")
        accounting.unpublish(db, key)
        db.execute("DELETE FROM documents WHERE id=%s", (key,))
    return {"deleted": True}


app.mount("/static", StaticFiles(directory=WEB))

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8765)
