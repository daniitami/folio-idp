"""Approved-data projection and transactional delivery queue for Folio."""
from datetime import date
from decimal import Decimal
from http.client import HTTPException
import logging
from pathlib import Path
import ssl
from uuid import uuid4

from psycopg.rows import dict_row

from idp import connect
from invoice_values import headers, is_invoice, label
from protection import seal, unseal
import webhooks


SOURCES = {
    "vendor":"Vendor", "invoice_number":"Invoice number", "issue_date":"Issue date",
    "due_date":"Due date", "bill_to":"Bill to", "currency":"Currency",
    "subtotal":"Subtotal", "tax_total":"Tax total", "total":"Total",
    "items":"All product lines", "category":"Document type", "name":"Filename",
    "fields":"All reviewed fields",
}
DOCUMENT = "id,name,category,fields,items,language,version,status,sample"
RETRY_DELAYS = (30,120,600,3600)


def migrate(db):
    db.execute(Path(__file__).with_name("integrations.sql").read_text(encoding="utf8"))


def connection():
    db = connect()
    db.row_factory = dict_row
    return db


def log(db, integration_id, message, job=None):
    db.execute("INSERT INTO integration_logs(integration_id,message,job_id) VALUES (%s,%s,%s)",
               (integration_id,message,job))


def matches(scope, category):
    words = set(label(category).split())
    return (scope == "all" or (scope == "invoice" and is_invoice(category))
            or (scope == "contract" and bool(words & {"contract","contrato","agreement","acuerdo"}))
            or (scope == "receipt" and bool(words & {"receipt","recibo"})))


def mapping(db, key):
    return {r["source"]:r["target"] for r in db.execute(
        "SELECT source,target FROM integration_mappings WHERE integration_id=%s ORDER BY source",(key,))}


def project(doc, fields):
    values, _, tax = headers(doc, [])
    values["tax_total"] = tax
    for key in ("category","name","items","fields"):
        values[key] = doc[key]
    data = {}
    for source, target in fields.items():
        if source.startswith("field:"):
            custom = source[6:].strip().casefold()
            value = next((f["value"] for f in doc["fields"]
                          if f["label"].strip().casefold() == custom), None)
        else:
            value = values[source]
        # Decimal strings preserve cents and avoid floating point conversion.
        data[target] = str(value) if isinstance(value,(Decimal,date)) else value
    return {"document_id":doc["id"], "version":doc["version"], "data":data}


def enqueue(db, integration, doc):
    if (not integration["enabled"] or integration["kind"]=="api" or doc["sample"]
            or doc["status"]!="Approved" or not matches(integration["scope"],doc["category"])):
        return None
    job = uuid4().hex
    inserted = db.execute("""INSERT INTO integration_jobs(id,integration_id,document_id,version,revision)
        VALUES (%s,%s,%s,%s,%s) ON CONFLICT(integration_id,document_id,version) DO NOTHING""",
        (job,integration["id"],doc["id"],doc["version"],integration["revision"])).rowcount
    if inserted:
        log(db,integration["id"],"Queued",job)
        return job


def changed(db, key):
    """Called in the SAME transaction as the review and accounting writes."""
    doc = db.execute("SELECT id,status,version,category,sample FROM documents WHERE id=%s",(key,)).fetchone()
    db.execute("""UPDATE integration_jobs SET status='Cancelled',updated=now(),message='Document changed'
        WHERE document_id=%s AND status IN ('Pending','Retry scheduled','Failed','Requires review')""",(key,))
    db.execute("UPDATE external_records SET needs_review=true WHERE document_id=%s",(key,))
    queued = 0
    if doc["status"]=="Approved" and not doc["sample"]:
        for config in db.execute("""SELECT * FROM integrations WHERE enabled AND automatic
                                    AND kind<>'api' ORDER BY id FOR SHARE""").fetchall():
            if enqueue(db,config,doc):
                queued += 1
    return queued


def transport(config, payload, event_id):
    if config["kind"] == "simulator":
        return 200, "demo-"+payload["document_id"]
    key = config["id"]
    url = unseal(config["endpoint"],"endpoint/"+key).decode()
    token = unseal(config["credential"],"webhook/"+key).decode() if config["credential"] else None
    return webhooks.deliver(url,token,payload,event_id)


def attempt(config, payload, event_id):
    """Return only controlled log messages. Never store response bodies or exception text."""
    try:
        code, remote = transport(config,payload,event_id)
    except (webhooks.UnsafeDestination,ssl.SSLCertVerificationError,ValueError):
        return "Requires review","Check destination and TLS certificate",None
    except (OSError,HTTPException):
        return "Retry scheduled","Connection failed or timed out",None
    if 200 <= code < 300:
        return "Successful", "Simulated locally" if config["kind"]=="simulator" else f"HTTP {code}", remote
    transient = code in (408,425,429) or 500 <= code < 600
    return "Retry scheduled" if transient else "Requires review", f"HTTP {code}", None


def claim(db):
    job = db.execute("""SELECT j.* FROM integration_jobs j JOIN integrations i ON i.id=j.integration_id
        JOIN documents d ON d.id=j.document_id
        WHERE i.enabled AND j.status IN ('Pending','Retry scheduled') AND j.next_attempt<=now()
        ORDER BY j.next_attempt,j.created FOR UPDATE OF j SKIP LOCKED
        FOR SHARE OF i,d SKIP LOCKED LIMIT 1""").fetchone()
    if not job:
        return None
    key, doc_id = job["integration_id"],job["document_id"]
    config = db.execute("SELECT * FROM integrations WHERE id=%s",(key,)).fetchone()
    doc = db.execute(f"SELECT {DOCUMENT} FROM documents WHERE id=%s",(doc_id,)).fetchone()
    if (not doc or doc["status"]!="Approved" or doc["sample"] or doc["version"]!=job["version"]
            or config["revision"]!=job["revision"] or not matches(config["scope"],doc["category"])):
        db.execute("""UPDATE integration_jobs SET status='Cancelled',updated=now(),
                      message='Document or configuration changed' WHERE id=%s""",(job["id"],))
        return None
    old = db.execute("SELECT remote_id FROM external_records WHERE integration_id=%s AND document_id=%s",
                     (key,doc_id)).fetchone()
    try:
        payload = project(doc,mapping(db,key))
        payload.update(event="document.updated" if old else "document.approved",event_id=job["id"])
        if old and old["remote_id"]:
            payload["external_id"] = unseal(old["remote_id"],f"remote/{key}/{doc_id}").decode()
    except (KeyError,ValueError,TypeError,AttributeError,OSError,ArithmeticError):
        # Quarantine an unreadable record without blocking unrelated deliveries.
        finish(db,job,("Requires review","Check mapped data and protected record link",None))
        return None
    db.execute("""UPDATE integration_jobs SET status='Processing',attempts=attempts+1,updated=now(),
                  message='Sending' WHERE id=%s""",(job["id"],))
    return job,config,payload


def finish(db, job, outcome):
    status, message, remote = outcome
    delay = 0
    key, doc_id = job["integration_id"],job["document_id"]
    doc = db.execute("SELECT status,version FROM documents WHERE id=%s FOR SHARE",(doc_id,)).fetchone()
    if not doc:
        return
    stale = doc["version"]!=job["version"] or doc["status"]!="Approved"
    if status == "Successful":
        protected = seal(remote.encode(),f"remote/{key}/{doc_id}") if remote else None
        db.execute("""INSERT INTO external_records(integration_id,document_id,version,remote_id,needs_review)
            VALUES (%s,%s,%s,%s,%s) ON CONFLICT(integration_id,document_id) DO UPDATE
            SET version=excluded.version,remote_id=coalesce(excluded.remote_id,external_records.remote_id),
            delivered_at=now(),needs_review=excluded.needs_review""",
            (key,doc_id,job["version"],protected,stale))
    elif stale:
        status,message = "Cancelled","Document changed during delivery"
    elif status == "Retry scheduled":
        if job["attempts"] >= len(RETRY_DELAYS):
            status = "Failed"
        else:
            delay = RETRY_DELAYS[job["attempts"]]
    db.execute("""UPDATE integration_jobs SET status=%s,message=%s,updated=now(),
                  next_attempt=now()+%s*interval '1 second' WHERE id=%s""",
               (status,message,delay,job["id"]))
    log(db,key,status+" · "+message,job["id"])


def recover(db):
    db.execute("""UPDATE integration_jobs SET status='Retry scheduled',updated=now(),next_attempt=now(),
                  message='Interrupted delivery' WHERE status='Processing'""")


def deliver_one():
    with connection() as db:
        claimed = claim(db)
    if not claimed:
        return False
    job,config,payload = claimed
    try:
        result = attempt(config,payload,job["id"])
        with connection() as db:
            finish(db,job,result)
    except Exception as error:
        logging.warning("Delivery requires review (%s)", type(error).__name__)
        with connection() as db:
            finish(db,job,("Requires review","Delivery outcome unknown",None))
    return True
