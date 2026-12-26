"""Integration test with a running local server and Ollama. Uses synthetic data only."""
import gzip
import json
import re
import time
import unittest
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError

import example
from pipeline import LocalOnly
from idp import connect

HOME = "http://127.0.0.1:8765/"
URL = HOME + "api/docs"
opener = build_opener(ProxyHandler({}), LocalOnly())


def request(url, method="GET", body=None, headers=None):
    headers = dict(headers or {})
    headers.setdefault("Host", "127.0.0.1:8765")
    try:
        return opener.open(Request(url, body, headers, method=method),
                           timeout=360 if url==HOME+"api/search" else 30)
    except HTTPError as error:
        error.close()
        raise


def call(path="", method="GET", body=None):
    headers = {"X-Folio": "1"}
    if isinstance(body, bytes):
        headers["Content-Type"] = "multipart/form-data; boundary=folio-test"
        body = (b'--folio-test\r\nContent-Disposition: form-data; name="file"; filename="test.pdf"\r\n'
                b'Content-Type: application/pdf\r\n\r\n' + body + b'\r\n--folio-test--\r\n')
    elif body is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(body).encode()
    with request(URL+path, method, body, headers=headers) as res:
        return json.load(res)


class StaticAssets(unittest.TestCase):
    def test_inbox_payload(self):
        with request(HOME) as page:
            html = page.read()
        assets = re.findall(r'(?:href|src)="(/static/[^"]+)"',html.decode())
        self.assertIn("/static/app.js",assets)
        size = len(html)
        for asset in assets:
            with self.subTest(asset=asset):
                url = HOME + asset.lstrip("/")
                with request(url,headers={"Accept-Encoding":"gzip"}) as response:
                    self.assertEqual(response.headers["Content-Encoding"],"gzip")
                    compressed = response.read()
                with request(url,headers={"Accept-Encoding":"identity"}) as plain:
                    self.assertEqual(gzip.decompress(compressed),plain.read())
                size += len(compressed)
        # Half the original 68 KB shell, excluding variable document data.
        self.assertLessEqual(size,34_000)


class Workflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with connect() as db:
            if db.execute("SELECT 1 FROM integrations WHERE enabled AND kind='webhook' AND automatic").fetchone():
                raise unittest.SkipTest("Pause automatic webhooks before testing synthetic approvals.")

    def test_integration_access(self):
        for path,code in (("api/integrations",403),("api/v1/documents",401)):
            with self.assertRaises(HTTPError) as err:
                request(HOME+path)
            self.assertEqual(err.exception.code,code)
        with request(HOME+"api/integrations",headers={"X-Folio":"1"}) as res:
            self.assertIn("connections",json.load(res))

    def test_contract_and_search(self):
        image = Image.new("RGB", (1650, 850), "white")
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype("segoeui.ttf", 34)
        for i, line in enumerate([
            "CONTRATO DE SERVICIOS DE JARDINERÍA",
            "Jardines Azul se obliga a mantener el jardín de Casa Verde.",
            "Casa Verde pagará 850 euros al mes por el servicio.",
            "El contrato comienza el 1 de mayo de 2026 y vence el 30 de abril de 2027.",
            "Cualquiera de las partes puede cancelar el contrato con 30 días de aviso escrito.",
            "El contrato no se renueva automáticamente.",
        ]):
            draw.text((80, 60+95*i), line, "black", font)
        out = BytesIO()
        image.save(out, "PDF", resolution=200)
        uploaded = call("?language=spa","POST",out.getvalue()+b"\n% "+uuid4().hex.encode())
        self.assertFalse(uploaded["duplicate"])
        path = "/" + uploaded["id"]
        try:
            for _ in range(180):
                doc = call(path)
                if doc["status"] in ("Review","Failed"):
                    break
                time.sleep(2)
            self.assertEqual(doc["status"],"Review")
            with request(HOME+"api/search","POST",b'{"query":"gardening service agreement"}',
                         headers={"X-Folio":"1","Content-Type":"application/json"}) as res:
                hits = json.load(res)
            self.assertTrue(any(hit["id"]==doc["id"] and not hit["exact"] for hit in hits))
            call(path+"/summary?version="+str(doc["version"]),"POST",{})
            for _ in range(180):
                state = call(path+"/summary")
                if state["status"] != "Running":
                    break
                time.sleep(2)
            self.assertEqual(state["status"],"Ready")
            self.assertTrue(state["result"]["terms"])
            for term in state["result"]["terms"]:
                self.assertEqual(term["page"],1)
                self.assertIn(" ".join(term["quote"].split())," ".join(doc["pages"][0]["content"].split()))
            current = call(path)
            self.assertEqual(current["contract_summary"],state)
            self.assertEqual(current["version"],doc["version"])
        finally:
            doc = call(path)
            if doc["status"] in ("Review","Approved","Failed"):
                call(path+"?version="+str(doc["version"]), "DELETE")

    def test_direct_access(self):
        with request(HOME) as page:
            html = page.read()
            self.assertNotIn(b'Get sign-in code', html)
            self.assertIn(b'<button id="upload"', html)
        with request(URL) as res:
            self.assertIsInstance(json.load(res), list)
        for endpoint, method in [("login", "POST"), ("login/desktop", "POST"),
                                 ("login/confirm", "POST"), ("logout", "POST"), ("session", "GET")]:
            with self.subTest(endpoint=endpoint), self.assertRaises(HTTPError) as err:
                request(HOME+"api/"+endpoint, method, b"{}" if method=="POST" else None,
                        headers={"X-Folio":"1"})
            self.assertEqual(err.exception.code, 404)

    def test_local_request_checks(self):
        for headers in [{"Origin":"https://example.invalid"}, {"Sec-Fetch-Site":"cross-site"},
                        {"Host":"example.invalid"}]:
            with self.subTest(headers=headers), self.assertRaises(HTTPError) as err:
                request(URL, headers=headers)
            self.assertEqual(err.exception.code, 403)
        with self.assertRaises(HTTPError) as err:
            request(URL, "POST", b"")
        self.assertEqual(err.exception.code, 403)

    def test_spanish(self):
        image = Image.new("RGB", (1600, 840), "#dadada")
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype("segoeui.ttf", 37)
        draw.text((80, 45), "FACTURA 2026-235     Ferretería Central", "#333333", font)
        rows = [
            ("Código", "Descripción", "Cantidad", "Precio unitario", "Importe"),
            ("A123", "Lápiz azul", "2", "3,50", "7,00"),
            ("B456", "Café molido", "3", "5,00", "15,00"),
            ("", "", "", "Total", "22,00")]
        for i, row in enumerate(rows):
            for x, cell in zip((80,330,760,1010,1370), row):
                draw.text((x, 220+i*120), cell, "#333333", font)
        out = BytesIO()
        image.rotate(90, expand=True).save(out, "PNG")
        scan = "?language=spa&rotation=90&cleanup=true"
        uploaded = call(scan, "POST", out.getvalue())
        self.assertFalse(uploaded["duplicate"], "An identical fixture already exists. Leaving it untouched.")
        path = "/" + uploaded["id"]
        try:
            for _ in range(180):
                doc = call(path)
                if doc["status"] in ("Review","Failed"):
                    break
                time.sleep(2)
            self.assertEqual(doc["status"], "Review")
            self.assertEqual(doc["language"], "spa")
            self.assertTrue(doc["cleanup"])
            self.assertFalse(doc["pdf"])
            with request(URL+path+"/pages/1") as res:
                page = Image.open(BytesIO(res.read()))
                self.assertEqual(page.size, (1600,840))
                self.assertEqual(page.mode, "L")
            self.assertIn("Café molido", doc["pages"][0]["content"])
            self.assertIsNotNone(doc["ocr_confidence"])
            self.assertTrue(all(len(w)==6 for w in doc["pages"][0]["words"]))
            self.assertEqual([i["description"] for i in doc["items"]], ["Lápiz azul","Café molido"])
            self.assertEqual([i["amount"] for i in doc["items"]], ["7,00","15,00"])
        finally:
            doc = call(path)
            if doc["status"] in ("Review","Approved","Failed"):
                call(path+"?version="+str(doc["version"]), "DELETE")

    def test_invalid_upload(self):
        with self.assertRaises(HTTPError) as error:
            call("", "POST", b"invalid")
        self.assertEqual(error.exception.code, 400)

    def test_invoice(self):
        data = example.invoice() + b"\n% " + uuid4().hex.encode()
        with ThreadPoolExecutor(max_workers=2) as pool:
            uploads = list(pool.map(lambda _: call("", "POST", data), range(2)))
        self.assertEqual(sorted(r["duplicate"] for r in uploads), [False, True])
        self.assertEqual(uploads[0]["id"], uploads[1]["id"])
        path = "/" + uploads[0]["id"]
        try:
            for _ in range(180):
                doc = call(path)
                if doc["status"] in ("Review", "Failed"):
                    break
                time.sleep(2)
            self.assertEqual(doc["status"], "Review")
            self.assertIn(example.INVOICE_NUMBER, doc["pages"][0]["content"])
            self.assertTrue(0 <= doc["ocr_confidence"] <= 100)
            self.assertTrue(doc["fields"], doc["warning"])
            self.assertEqual(doc["category"].lower(), "invoice")
            self.assertEqual([i["quantity"] for i in doc["items"]], [line[1] for line in example.LINES])
            doc["items"][0]["description"] = "Edited item"
            with request(URL + path + "/pages/1") as result:
                self.assertEqual(result.read(3), b"\xff\xd8\xff")
            data = dict(category="Invoice", fields=[dict(label="Vendor",value="Corrected "+uuid4().hex),
                        dict(label="Invoice number", value="INV-TEST"), dict(label="Total due",value=example.TOTAL),
                        dict(label="Tax",value=example.TAX)],
                        items=doc["items"], version=doc["version"], approved=False)
            for flag, expected in [(False, "Review"), (True, "Approved"), (False, "Review")]:
                data["approved"] = flag
                call(path, "PUT", data)
                doc = call(path)
                self.assertEqual(doc["status"], expected)
                self.assertEqual(doc["fields"], data["fields"])
                self.assertEqual(doc["items"], data["items"])
                if flag:
                    with connect() as db:
                        stored = db.execute("""SELECT d.original,p.preview,p.content,p.words,a.actor
                                FROM documents d JOIN document_pages p ON d.id=p.doc
                                JOIN audit_logs a ON d.id=a.document_id AND d.version=a.version
                                WHERE d.id=%s""",(doc["id"],)).fetchone()
                        self.assertFalse(stored[0].startswith(b"%PDF-"))
                        self.assertFalse(stored[1].startswith(b"\xff\xd8"))
                        self.assertEqual(stored[2:4],("",[]))
                        self.assertEqual(stored[4], "local")
                    self.assertEqual(doc["invoice"]["version"], doc["version"])
                    self.assertEqual(doc["invoice"]["items"], len(example.LINES))
                    self.assertEqual(doc["invoice"]["taxes"], 1)
                    self.assertEqual(doc["invoice"]["total"], example.TOTAL.removeprefix("$").replace(",", ""))
                    self.assertFalse(doc["invoice"]["warnings"])
                else:
                    self.assertIsNone(doc["invoice"])
                with self.assertRaises(HTTPError) as error:
                    call(path, "PUT", data)
                self.assertEqual(error.exception.code, 409)
                data["version"] = doc["version"]
        finally:
            doc = call(path)
            if doc["status"] in ("Review","Approved","Failed"):
                call(path+"?version="+str(doc["version"]), "DELETE")


if __name__ == "__main__":
    unittest.main()
