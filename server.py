"""Local single-user document review server. Run with python server.py."""
import asyncio
import json
import logging
import sys
from contextlib import asynccontextmanager, suppress
from typing import Literal
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import uvicorn
from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

import accounting
import access
import backups
import contracts
import duplicates
import integrations
import integration_api
import semantic
import protection
import storage
import worker
from idp import connect, start
from pipeline import Extraction, Product, Language, TESSDATA, aligned_rows, extract

WEB = Path(__file__).parent / "web"
SUMMARY = "id, name, sample, status, category, created, version, warning"
LIMIT = 20 * 1024 * 1024
pool = ThreadPoolExecutor(max_workers=1)
summary_pool = ThreadPoolExecutor(max_workers=1)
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
                      RETURNING original,language,rotation,cleanup,submitted_by,name""", (key,))
        data = protection.unseal(item["original"], "original/"+key)
        protection.scan(data, item["name"])
        results = worker.run(data, "ocr", item["rotation"], item["cleanup"], item["language"])
        texts = []
        with connect() as db:
            for number, (jpg, text, words) in enumerate(results, 1):
                texts.append("\n".join(aligned_rows(words)))
                preview, ocr = storage.pack_page(key, number, jpg, text, words)
                db.execute("""INSERT INTO document_pages(doc,num,preview,content,words,protected_ocr)
                              VALUES (%s,%s,%s,'','[]',%s)""", (key, number, preview, ocr))
    except Exception:
        logging.exception("OCR failed for %s", key)
        query("""UPDATE documents SET status='Failed', warning=%s WHERE id=%s""",
              ("Scan failed. Check Windows antimalware, file format and size.", key))
        return
    content = "\n\n".join(texts).strip()
    result = Extraction(category="Other", fields=[], items=[])
    warning = "No text recognized. Enter fields manually."
    if content:
        query("UPDATE documents SET status='Extracting' WHERE id=%s", (key,))
        try:
            result = extract(content)
            warning = "Qwen used only the first 10,000 characters." if len(content)>10000 else ""
            source = "".join(content.casefold().split())
            values = [p.value for p in result.fields]
            values.extend(v for line in result.items for v in line.model_dump().values())
            if any("".join(value.casefold().split()) not in source for value in values):
                warning = (warning+" Some AI values could not be matched to the OCR. Verify them before approval.").strip()
        except Exception as exc:
            logging.warning("Extraction failed for %s (%s)", key, type(exc).__name__)
            warning = "Qwen extraction failed. Check Ollama and retry, or enter fields manually."
    with connect() as db:
        db.row_factory = dict_row
        db.execute("""UPDATE documents SET category=%s, fields=%s, items=%s, warning=%s, status='Review',
                      version=version+1 WHERE id=%s""",
                   (result.category, Jsonb(result.model_dump()["fields"]),
                    Jsonb(result.model_dump()["items"]), warning, key))
        accounting.snapshot(db, key, "extracted", item["submitted_by"])
        duplicates.refresh(db, key)


def enqueue(name, data, sample=False, language="eng", rotation=0, cleanup=False, actor="system"):
    digest = duplicates.fingerprint(data)
    with connect() as db:
        db.row_factory = dict_row
        previous = duplicates.existing(db, digest, sample)
        if previous:
            return {**previous, "duplicate": True}
        key = str(uuid4())
        db.execute("""INSERT INTO documents(id,name,original,sample,language,rotation,cleanup,is_pdf,submitted_by,file_sha256)
                      VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                   (key, name, protection.seal(data, "original/"+key), sample, language, rotation,
                    cleanup, data.startswith(b"%PDF-"), actor, digest))
        storage.event(db, actor, "uploaded", key)
    pool.submit(process, key)
    return {"id": key, "duplicate": False}


async def scheduled_backup():
    while True:
        await asyncio.sleep(3600)
        try:
            await asyncio.to_thread(backups.daily)
        except Exception:
            logging.exception("Encrypted backup failed")


async def scheduled_deliveries():
    while True:
        try:
            worked = await asyncio.to_thread(integrations.deliver_one)
        except Exception as error:
            logging.warning("Delivery worker paused (%s)", type(error).__name__)
            worked = False
        await asyncio.sleep(0.1 if worked else 4)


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
        storage.migrate(db)
        accounting.migrate(db)
        duplicates.migrate(db)
        integrations.migrate(db)
        integrations.recover(db)
    await asyncio.to_thread(backups.daily)
    task = asyncio.create_task(scheduled_backup())
    deliveries = asyncio.create_task(scheduled_deliveries())
    for row in query("SELECT id FROM documents WHERE status IN ('Queued','Reading','Extracting') ORDER BY created"):
        query("DELETE FROM document_pages WHERE doc=%s", (row["id"],))
        pool.submit(process, row["id"])
    if "--sample" in sys.argv and not query("SELECT id FROM documents LIMIT 1"):
        import example
        enqueue(example.FILENAME, example.invoice(), True)
    try:
        yield
    finally:
        task.cancel()
        deliveries.cancel()
        with suppress(asyncio.CancelledError):
            await deliveries
        with suppress(asyncio.CancelledError):
            await task
        pool.shutdown()
        summary_pool.shutdown(cancel_futures=True)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(integration_api.router)
LOCAL_ACTOR = "local"


@app.exception_handler(RequestValidationError)
async def bad_input(request, exc):
    # Do not echo submitted document data in validation errors.
    return JSONResponse({"detail":"Invalid request. Check your fields and file settings."},422)


@app.middleware("http")
async def local_only(request: Request, call_next):
    host = request.headers.get("host")
    path = request.url.path
    if host not in ("localhost:8765", "127.0.0.1:8765"):
        return Response(status_code=403)
    if request.headers.get("origin") not in (None, "http://"+host):
        return Response(status_code=403)
    if path != "/" and request.headers.get("sec-fetch-site") not in (None,"none","same-origin"):
        return Response(status_code=403)
    if request.method not in ("GET", "HEAD") and request.headers.get("x-folio") != "1":
        return Response(status_code=403)
    if request.method in ("POST","PUT","PATCH"):
        maximum = LIMIT+8192 if path in ("/api/docs","/api/preview") else 4*1024*1024
        size = request.headers.get("content-length","")
        if ("transfer-encoding" in request.headers or not size.isdecimal()
                or len(size)>10 or int(size)>maximum):
            return Response(status_code=413)
    if path.startswith("/api/"):
        reading = request.method in ("GET","HEAD")
        if not access.allowed("read" if reading else "write", 360 if reading else 90):
            return JSONResponse({"detail":"Request limit reached. Wait a minute and retry."},429)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    return response


@app.get("/")
def home():
    return FileResponse(WEB / "index.html")


@app.get("/api/docs")
def inbox():
    return query(f"""SELECT {SUMMARY}, EXISTS(SELECT 1 FROM document_matches m
                     WHERE m.source_id=d.id) AS possible_duplicate
                     FROM documents d ORDER BY created DESC""")


@app.post("/api/search")
def search(body: semantic.Search):
    if not semantic.lock.acquire(blocking=False):
        raise HTTPException(429, "Another search is indexing documents. Try again shortly.")
    try:
        return semantic.search(body.query)
    except Exception as exc:
        logging.warning("Search failed (%s)", type(exc).__name__)
        raise HTTPException(503, f"Semantic search unavailable. Check Ollama and {semantic.MODEL}. "
                                 "You can still search filenames and types.") from exc
    finally:
        semantic.lock.release()


@app.post("/api/docs/{key}/summary", status_code=202)
def summarize(key: str, version: int):
    with connect() as db:
        db.row_factory = dict_row
        try:
            job = contracts.reserve(db, key, version)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
    if job:
        summary_pool.submit(contracts.generate, key, job)
    return {"status":"Running"}


@app.get("/api/docs/{key}/summary")
def summary_status(key: str):
    with connect() as db:
        db.row_factory = dict_row
        if not db.execute("SELECT id FROM documents WHERE id=%s", (key,)).fetchone():
            raise HTTPException(404, "Document not found")
        return contracts.read(db, key)


def read_file(file):
    data = file.file.read(LIMIT+1)
    if len(data) > LIMIT:
        raise HTTPException(413, "Maximum file size is 20 MB.")
    if not data.startswith((b"%PDF-", b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
        raise HTTPException(400, "Choose a PDF, PNG or JPEG.")
    try:
        protection.scan(data, (file.filename or "document")[:240])
    except (OSError, ValueError) as exc:
        raise HTTPException(400, "Windows could not clear this file for scanning.") from exc
    return data


@app.post("/api/preview")
def scan_preview(file: UploadFile | None = None, key: str | None = None,
                 rotation: Angle = "0", cleanup: bool = False):
    if file:
        data = read_file(file)
    elif key:
        data = protection.unseal(one("SELECT original FROM documents WHERE id=%s", (key,))["original"],
                                 "original/"+key)
        protection.scan(data, "preview")
    else:
        raise HTTPException(400, "Choose an image.")
    if data.startswith(b"%PDF-"):
        raise HTTPException(400, "Preview requires a PNG or JPEG.")
    try:
        return Response(worker.run(data, "preview", int(rotation), cleanup), media_type="image/jpeg")
    except Exception as exc:
        raise HTTPException(400, "Cannot preview this image. Use a PNG or JPEG up to 25 MP.") from exc


@app.post("/api/docs")
def upload(file: UploadFile, language: Language = "eng", rotation: Angle = "0", cleanup: bool = False):
    data = read_file(file)
    validate_language(language)
    return enqueue((file.filename or "Document")[:240], data, language=language,
                   rotation=int(rotation), cleanup=cleanup, actor=LOCAL_ACTOR)


@app.get("/api/docs/{key}")
def detail(key: str):
    row = one(f"""SELECT {SUMMARY}, fields, items, language, rotation, cleanup,
                  is_pdf AS pdf,
                  (SELECT json_build_object(
                      'number', i.invoice_number, 'total', i.total::text, 'currency', i.currency,
                      'items', (SELECT count(*) FROM invoice_items WHERE document_id=d.id),
                      'taxes', (SELECT count(*) FROM taxes WHERE document_id=d.id),
                      'warnings', i.warnings, 'version', i.version)
                   FROM invoices i WHERE i.document_id=d.id) AS invoice
                  FROM documents d WHERE id=%s""", (key,))
    row["pages"] = query("SELECT num,protected_ocr FROM document_pages WHERE doc=%s ORDER BY num", (key,))
    with connect() as db:
        db.row_factory = dict_row
        row["duplicates"] = duplicates.matches(db, key)
        row["contract_summary"] = contracts.read(db, key)
    total = count = 0
    for page in row["pages"]:
        raw = protection.unseal(page.pop("protected_ocr"), f"ocr/{key}/{page['num']}")
        page["content"], page["words"] = json.loads(raw)
        for word in page["words"]:
            if len(word) > 5 and word[5] is not None:
                total += word[5]
                count += 1
    row["ocr_confidence"] = round(total/count, 1) if count else None
    return row


@app.get("/api/docs/{key}/pages/{num}")
def preview(key: str, num: int):
    row = one("SELECT preview FROM document_pages WHERE doc=%s AND num=%s", (key,num))
    return Response(protection.unseal(row["preview"], f"preview/{key}/{num}"), media_type="image/jpeg")


class Revision(Extraction):
    items: list[Product] | None = None
    version: int
    approved: bool
    confirmed_duplicates: dict[str, int] | None = None


@app.put("/api/docs/{key}")
def update(key: str, revision: Revision):
    with connect() as db:
        if revision.approved:
            # Serialise approvals so two concurrent reviews cannot both miss the other.
            db.execute("SELECT pg_advisory_xact_lock(8765, 1)")
        saved = accounting.save_review(db, key, revision, LOCAL_ACTOR)
        if not saved:
            raise HTTPException(409, "Document changed. Reload to see the latest version.")
        duplicates.refresh(db, key)
        db.execute("DELETE FROM search_vectors WHERE doc=%s", (key,))
        if revision.approved:
            conflicts = duplicates.matches(db, key, approved_only=True)
            if conflicts:
                expected = {m["id"]: m["version"] for m in conflicts}
                if revision.confirmed_duplicates != expected:
                    # Raising inside the transaction rolls back the projection and audit entry.
                    raise HTTPException(409, {"message": "Possible duplicate of an approved document.",
                                              "duplicates": conflicts})
                storage.event(db, LOCAL_ACTOR, "duplicate_override", key)
        saved["queued_deliveries"] = integrations.changed(db, key)
        return saved


@app.post("/api/docs/{key}/retry")
def retry(key: str, version: int, language: Language | None = None,
          rotation: Angle | None = None, cleanup: bool | None = None):
    if language:
        validate_language(language)
    with connect() as db:
        db.row_factory = dict_row
        if not db.execute("""UPDATE documents SET status='Queued',warning='',fields='[]',items='[]',category='',
                         submitted_by=%s,language=coalesce(%s,language),rotation=coalesce(%s,rotation),
                         cleanup=coalesce(%s,cleanup),
                         version=version+1 WHERE id=%s AND version=%s AND status IN ('Review','Failed')
                         RETURNING id""", (LOCAL_ACTOR, language, int(rotation) if rotation else None, cleanup, key, version)).fetchone():
            raise HTTPException(409, "Reload before retrying.")
        db.execute("DELETE FROM document_pages WHERE doc=%s", (key,))
        db.execute("DELETE FROM search_vectors WHERE doc=%s", (key,))
        db.execute("DELETE FROM contract_summaries WHERE doc=%s", (key,))
        accounting.snapshot(db, key, "rescan_requested", LOCAL_ACTOR)
        duplicates.refresh(db, key)
    pool.submit(process, key)
    return {"queued": True}


@app.delete("/api/docs/{key}")
def remove(key: str, version: int):
    with connect() as db:
        db.row_factory = dict_row
        if not db.execute("""SELECT id FROM documents WHERE id=%s AND version=%s
                         AND status IN ('Review','Approved','Failed') FOR UPDATE""", (key,version)).fetchone():
            raise HTTPException(409, "Document is busy or changed. Refresh and try again.")
        if db.execute("SELECT 1 FROM integration_jobs WHERE document_id=%s AND status='Processing'",
                      (key,)).fetchone():
            raise HTTPException(409, "Delivery in progress. Wait before deleting this document.")
        accounting.unpublish(db, key)
        storage.event(db, LOCAL_ACTOR, "deleted", key)
        db.execute("DELETE FROM documents WHERE id=%s", (key,))
    return {"deleted": True}


# Compress only public assets. Document data and credentials stay outside this mount.
app.mount("/static", GZipMiddleware(StaticFiles(directory=WEB), compresslevel=5))

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8765, proxy_headers=False,
                server_header=False, access_log=False, limit_concurrency=32)
