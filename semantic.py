"""Local, passage-level retrieval for Folio's single-user document library."""
from array import array
from base64 import b64encode, b64decode
import json
import math
import threading

from psycopg.rows import dict_row
from pydantic import Field

from idp import connect
from pipeline import StrictRecord, ollama
from protection import seal, unseal
from storage import chunks, page_text

MODEL = "qwen3-embedding:0.6b"
INDEX = MODEL + "/passages-v1"
MIN_SIMILARITY = 0.35
lock = threading.Lock()


class Search(StrictRecord):
    query: str = Field(min_length=1, max_length=500)


def embed(texts):
    response = ollama("embed", {"model": MODEL, "input": texts, "truncate": False},
                      limit=2_000_000)
    vectors = response["embeddings"]
    if len(vectors) != len(texts):
        raise ValueError("Missing embeddings")
    for vector in vectors:
        norm = math.hypot(*vector)
        if not math.isfinite(norm) or norm == 0:
            raise ValueError("Invalid embedding")
        yield array("f", (v/norm for v in vector))


def passages(doc, pages):
    # Keep saved corrections searchable even when the source OCR misread a value.
    fields = [doc["name"], doc["category"]]
    fields.extend(f["label"]+" "+f["value"] for f in doc["fields"])
    fields.extend(" ".join(filter(None, (item[k] for k in
                  ("description","code","quantity","unit_price","amount")))) for item in doc["items"])
    for page, raw in [(None, " | ".join(fields)), *pages]:
        for text in chunks(" ".join(raw.split()), 1100, 150):
            yield page, text


def build(parts):
    for start in range(0, len(parts), 8):
        batch = parts[start:start+8]
        for (page,text), vector in zip(batch, embed([s for _,s in batch]), strict=True):
            yield page, text, b64encode(vector.tobytes()).decode("ascii")


def indexed(key, version):
    scope = f"search/{key}/{version}/{INDEX}"
    with connect() as db:
        db.row_factory = dict_row
        cache = db.execute("""SELECT protected_data FROM search_vectors
                              WHERE doc=%s AND version=%s AND model=%s""",
                           (key,version,INDEX)).fetchone()
        if cache:
            return json.loads(unseal(cache["protected_data"], scope))
        doc = db.execute("""SELECT name,category,fields,items FROM documents
                            WHERE id=%s AND version=%s""",(key,version)).fetchone()
        if not doc:
            return []
        parts = list(passages(doc, page_text(db, key)))
    records = list(build(parts))
    protected = seal(json.dumps(records,ensure_ascii=False).encode(), scope)
    with connect() as db:
        # A save, rescan or deletion during inference invalidates the snapshot.
        if not db.execute("SELECT id FROM documents WHERE id=%s AND version=%s FOR SHARE",
                          (key,version)).fetchone():
            return []
        db.execute("""INSERT INTO search_vectors(doc,version,model,protected_data) VALUES (%s,%s,%s,%s)
                      ON CONFLICT(doc) DO UPDATE SET version=excluded.version,model=excluded.model,
                      protected_data=excluded.protected_data""", (key,version,INDEX,protected))
    return records


def best_hit(records, query, vector):
    best = None
    for page, text, encoded in records:
        other = array("f")
        other.frombytes(b64decode(encoded, validate=True))
        score = math.sumprod(vector, other)
        if not math.isfinite(score):
            raise ValueError("Invalid similarity")
        at = text.lower().find(query.lower())
        # Prefer a literal match for references, SKUs and names.
        rank = (at >= 0, score)
        if best is None or rank > best[0]:
            start = max(0, at-65)
            excerpt = ("…" if start else "") + text[start:start+215]
            if start+215 < len(text):
                excerpt += "…"
            best = rank, {"page":page, "excerpt":excerpt, "exact":at >= 0,
                          "similarity": round(score, 4)}
    return best


def search(query):
    with connect() as db:
        db.row_factory = dict_row
        rows = db.execute("""SELECT id,version FROM documents
                             WHERE status IN ('Review','Approved') ORDER BY created DESC""").fetchall()
    if not rows:
        return []
    instruction = "Instruct: Retrieve document passages relevant to the user's search.\nQuery: "
    vector, = embed([instruction+query])
    results = []
    for row in rows:
        key, version = row["id"], row["version"]
        hit = best_hit(indexed(key, version), query, vector)
        if hit and (hit[1]["exact"] or hit[1]["similarity"] >= MIN_SIMILARITY):
            rank, evidence = hit
            results.append((rank, {"id":key, "version":version, **evidence}))
    results.sort(key=lambda pair:pair[0], reverse=True)
    return [item for _,item in results]
