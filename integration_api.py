"""Local management routes and a separate, scoped read-only REST interface."""
from hashlib import sha256
import re
import secrets
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

import integrations as sync
from protection import seal
import webhooks

router = APIRouter()


def local(x_folio: str = Header("")):
    if x_folio != "1":
        raise HTTPException(403, "Use the local workspace.")


manage = APIRouter(prefix="/api/integrations", dependencies=[Depends(local)])


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Settings(Input):
    name: str = Field(min_length=1,max_length=80)
    kind: Literal["simulator","webhook","api"]
    scope: Literal["invoice","receipt","contract","all"] = "invoice"
    automatic: bool = False
    endpoint: str = Field(default="",max_length=2048)
    token: str = Field(default="",max_length=2048)
    clear_token: bool = False
    mapping: dict[str,str] = Field(min_length=1,max_length=40)
    revision: int = 0


class Version(Input):
    revision: int


class Toggle(Version):
    enabled: bool


class Selection(Version):
    document_id: str
    version: int


def lookup(db,key,revision=None,lock="UPDATE"):
    row = db.execute(f"SELECT * FROM integrations WHERE id=%s FOR {lock}",(key,)).fetchone()
    if not row:
        raise HTTPException(404,"Connection not found.")
    if revision is not None and row["revision"]!=revision:
        raise HTTPException(409,"Settings changed. Refresh before continuing.")
    return row


def idle(db,key):
    if db.execute("SELECT 1 FROM integration_jobs WHERE integration_id=%s AND status='Processing'",
                  (key,)).fetchone():
        raise HTTPException(409,"Wait for the active delivery to finish.")


def validate(data):
    if not data.name.strip() or (data.kind=="api" and data.automatic):
        raise HTTPException(422,"Provide a name and valid delivery mode.")
    if data.kind!="webhook" and (data.endpoint or data.token or data.clear_token):
        raise HTTPException(422,"Only webhooks accept destinations and credentials.")
    if data.token and (data.clear_token or not re.fullmatch(r"[!-~]+",data.token)):
        raise HTTPException(422,"Provide one bearer token without spaces.")
    if len(set(data.mapping.values()))!=len(data.mapping):
        raise HTTPException(422,"Destination names must be unique.")
    for source,target in data.mapping.items():
        if source not in sync.SOURCES and not (source.startswith("field:") and
                source[6:].strip() and len(source)<=126 and source.isprintable()):
            raise HTTPException(422,"Choose a source or enter a reviewed field label.")
        if (not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}",target)
                or target in ("__proto__","constructor","prototype")):
            raise HTTPException(422,"Use a safe destination name with letters, numbers and underscores.")


@manage.post("")
def create(data: Settings):
    return configure(data,None)


@manage.put("/{key}")
def edit(key: str,data: Settings):
    return configure(data,key)


def configure(data,key):
    validate(data)
    existing = key is not None
    key = key or uuid4().hex
    with sync.connection() as db:
        credential = seal(data.token.encode(),"webhook/"+key) if data.token else None
        if existing:
            old = lookup(db,key,data.revision)
            if old["enabled"] or data.endpoint or data.kind!=old["kind"]:
                raise HTTPException(409,"Pause before editing. Use a new connection for a different destination.")
            idle(db,key)
            if not credential and not data.clear_token:
                credential = old["credential"]
            db.execute("""UPDATE integrations SET name=%s,scope=%s,automatic=%s,credential=%s,
                revision=revision+1 WHERE id=%s""",
                (data.name.strip(),data.scope,data.automatic,credential,key))
            db.execute("""UPDATE integration_jobs SET status='Requires review',updated=now(),
                message='Settings changed. Review before retrying.' WHERE integration_id=%s
                AND status IN ('Pending','Retry scheduled','Failed','Requires review')""",(key,))
            db.execute("DELETE FROM integration_mappings WHERE integration_id=%s",(key,))
        else:
            host = endpoint = None
            if data.kind=="webhook":
                try:
                    host,_ = webhooks.destination(data.endpoint)
                except ValueError:
                    raise HTTPException(422,"Enter a public HTTPS URL on port 443 without embedded credentials.") from None
                endpoint = seal(data.endpoint.encode(),"endpoint/"+key)
            db.execute("""INSERT INTO integrations(id,name,kind,scope,automatic,host,endpoint,credential)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                (key,data.name.strip(),data.kind,data.scope,data.automatic,host,endpoint,credential))
        with db.cursor() as cursor:
            cursor.executemany("INSERT INTO integration_mappings VALUES (%s,%s,%s)",
                               [(key,k,v) for k,v in data.mapping.items()])
        sync.log(db,key,"Settings updated" if existing else "Created disabled")
    return {"id":key,"revision":data.revision+1 if existing else 1}


@manage.post("/{key}/state")
def state(key: str,data: Toggle):
    with sync.connection() as db:
        config = lookup(db,key,data.revision)
        if data.enabled and config["kind"]=="api" and not config["key_digest"]:
            raise HTTPException(409,"Generate an API key first.")
        db.execute("UPDATE integrations SET enabled=%s WHERE id=%s",(data.enabled,key))
        sync.log(db,key,"Enabled" if data.enabled else "Paused")
    return {"enabled":data.enabled}


@manage.delete("/{key}")
def delete(key: str,revision: int):
    with sync.connection() as db:
        if lookup(db,key,revision)["enabled"]:
            raise HTTPException(409,"Pause before deleting.")
        idle(db,key)
        db.execute("DELETE FROM integrations WHERE id=%s",(key,))
    return {"deleted":True}


@manage.post("/{key}/key")
def rotate(key: str,data: Version):
    with sync.connection() as db:
        if lookup(db,key,data.revision)["kind"]!="api":
            raise HTTPException(409,"Choose an API connection.")
        token = "folio_"+secrets.token_urlsafe(32)
        db.execute("UPDATE integrations SET key_digest=%s WHERE id=%s",(sha256(token.encode()).digest(),key))
        sync.log(db,key,"API key generated")
    return {"token":token}


@manage.delete("/{key}/key")
def revoke(key: str,revision: int):
    with sync.connection() as db:
        if lookup(db,key,revision)["kind"]!="api":
            raise HTTPException(409,"Choose an API connection.")
        db.execute("UPDATE integrations SET key_digest=NULL,enabled=false WHERE id=%s",(key,))
        sync.log(db,key,"API key revoked and access paused")
    return {"revoked":True}


@manage.get("")
def overview(offset: int = Query(0,ge=0,le=10000000)):
    with sync.connection() as db:
        configs = db.execute("""SELECT id,name,kind,scope,automatic,enabled,revision,host,
            credential IS NOT NULL AS has_token,key_digest IS NOT NULL AS has_key
            FROM integrations ORDER BY created""").fetchall()
        by_id = {c["id"]:c for c in configs}
        for c in configs:
            c["mapping"] = {}
        for m in db.execute("SELECT * FROM integration_mappings ORDER BY source"):
            if m["integration_id"] in by_id:
                by_id[m["integration_id"]]["mapping"][m["source"]] = m["target"]
        jobs = db.execute("""SELECT j.*,d.name FROM integration_jobs j JOIN documents d ON d.id=j.document_id
            ORDER BY j.updated DESC,j.id LIMIT 26 OFFSET %s""",(offset,)).fetchall()
        logs = db.execute("""SELECT integration_id,occurred_at,message FROM integration_logs
            ORDER BY id DESC LIMIT 20""").fetchall()
        records = db.execute("""SELECT r.integration_id,r.document_id,r.version,r.delivered_at,r.needs_review,
            r.remote_id IS NOT NULL AS linked,d.name FROM external_records r JOIN documents d ON d.id=r.document_id
            ORDER BY r.needs_review DESC,r.delivered_at DESC LIMIT 100""").fetchall()
        counts = {r["status"]:r["n"] for r in db.execute(
            "SELECT status,count(*) AS n FROM integration_jobs GROUP BY status")}
    return dict(connections=configs,sources=sync.SOURCES,jobs=jobs[:25],more=len(jobs)>25,
                logs=logs,records=records,counts=counts)


@manage.get("/{key}/choices")
def choices(key: str, revision: int):
    with sync.connection() as db:
        config = lookup(db,key,revision,"SHARE")
        rows = db.execute("""SELECT id,name,category,version FROM documents
            WHERE status='Approved' AND NOT sample ORDER BY created DESC""")
        return [r for r in rows if sync.matches(config["scope"],r["category"])]


def selected(db,key,data):
    doc = db.execute(f"""SELECT {sync.DOCUMENT} FROM documents WHERE id=%s
            AND status='Approved' AND NOT sample AND version=%s FOR SHARE""",
            (data.document_id,data.version)).fetchone()
    config = lookup(db,key,data.revision,"SHARE")
    if not doc or not sync.matches(config["scope"],doc["category"]):
        raise HTTPException(409,"Choose a current approved document within this scope.")
    return config,doc


@manage.post("/{key}/preview")
def preview(key: str,data: Selection):
    with sync.connection() as db:
        _,doc = selected(db,key,data)
        return sync.project(doc,sync.mapping(db,key))


@manage.post("/{key}/sync")
def send(key: str,data: Selection):
    with sync.connection() as db:
        config,doc = selected(db,key,data)
        job = sync.enqueue(db,config,doc)
        if not job:
            raise HTTPException(409,"Enable delivery and choose a version that has not already been queued.")
        return {"id":job}


@manage.post("/{key}/jobs/{job}/retry")
def retry(key: str,job: str,data: Selection):
    with sync.connection() as db:
        config,doc = selected(db,key,data)
        if not config["enabled"] or not db.execute("""UPDATE integration_jobs SET status='Pending',
            message='Retry requested',attempts=0,next_attempt=now(),updated=now(),revision=%s
            WHERE id=%s AND integration_id=%s AND document_id=%s AND version=%s
            AND status IN ('Requires review','Failed','Retry scheduled')""",
            (data.revision,job,key,doc["id"],doc["version"])).rowcount:
            raise HTTPException(409,"Enable this connection and check the current delivery status.")
        sync.log(db,key,"Retry requested",job)
    return {"id":job}


@manage.post("/{key}/test")
def test_delivery(key: str,data: Version):
    with sync.connection() as db:
        config = lookup(db,key,data.revision,"SHARE")
        if not config["enabled"] or config["kind"]=="api":
            raise HTTPException(409,"Enable a delivery connection first.")
        fields = sync.mapping(db,key)
    event = uuid4().hex
    example = dict(id="example",version=1,name="example.pdf",category="Invoice",language="eng",
                   fields=[dict(label="Vendor",value="Example"),dict(label="Total",value="25.00")],items=[])
    payload = sync.project(example,fields)
    payload.update(event="folio.test",event_id=event)
    status,message,_ = sync.attempt(config,payload,event)
    with sync.connection() as db:
        if db.execute("SELECT id FROM integrations WHERE id=%s FOR SHARE",(key,)).fetchone():
            sync.log(db,key,"Test · "+message)
    return {"success":status=="Successful","message":message}


router.include_router(manage)


def authenticate(db,authorization):
    if re.fullmatch(r"Bearer folio_[\w-]{43}",authorization,re.ASCII):
        digest = sha256(authorization[7:].encode()).digest()
        config = db.execute("""SELECT id,scope FROM integrations WHERE kind='api' AND enabled
                            AND key_digest=%s FOR SHARE""",(digest,)).fetchone()
        if config:
            return config
    raise HTTPException(401,"Invalid or inactive API key.",headers={"WWW-Authenticate":"Bearer"})


@router.get("/api/v1/documents")
def approved(authorization: str = Header(""),limit: int = Query(25,ge=1,le=100),
             after: str = Query("",max_length=128)):
    with sync.connection() as db:
        config = authenticate(db,authorization)
        fields = sync.mapping(db,config["id"])
        # Filter only lightweight metadata before fetching the requested page of reviewed fields.
        ids = []
        with db.cursor(name="approved_scope") as cursor:
            cursor.execute("""SELECT id,category FROM documents WHERE id>%s AND status='Approved'
                              AND NOT sample ORDER BY id""",(after,))
            for row in cursor:
                if sync.matches(config["scope"],row["category"]):
                    ids.append(row["id"])
                    if len(ids)>limit:
                        break
        rows = db.execute(f"""SELECT {sync.DOCUMENT} FROM documents WHERE id=ANY(%s)
            AND status='Approved' AND NOT sample ORDER BY id""",(ids[:limit],))
        return {"documents":[sync.project(d,fields) for d in rows if sync.matches(config["scope"],d["category"])],
                "next":ids[limit-1] if len(ids)>limit else None}


@router.get("/api/v1/documents/{document_id}")
def approved_one(document_id: str,authorization: str = Header("")):
    with sync.connection() as db:
        config = authenticate(db,authorization)
        doc = db.execute(f"""SELECT {sync.DOCUMENT} FROM documents WHERE id=%s
            AND status='Approved' AND NOT sample""",(document_id,)).fetchone()
        if not doc or not sync.matches(config["scope"],doc["category"]):
            raise HTTPException(404,"Approved document not found.")
        return sync.project(doc,sync.mapping(db,config["id"]))
