"""Integration test with a running local server and Ollama. Uses synthetic data only."""
import json
import time
import unittest
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from example import invoice

URL = "http://127.0.0.1:8765/api/docs"


def call(path="", method="GET", body=None):
    headers = {"X-Folio": "1"}
    if isinstance(body, bytes):
        headers["Content-Type"] = "multipart/form-data; boundary=folio-test"
        body = (b'--folio-test\r\nContent-Disposition: form-data; name="file"; filename="test.pdf"\r\n'
                b'Content-Type: application/pdf\r\n\r\n' + body + b'\r\n--folio-test--\r\n')
    elif body:
        headers["Content-Type"] = "application/json"
        body = json.dumps(body).encode()
    with urlopen(Request(URL+path, body, headers, method=method), timeout=15) as res:
        return json.load(res)


class Workflow(unittest.TestCase):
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
        path = "/" + call(scan, "POST", out.getvalue())["id"]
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
            with urlopen(URL+path+"/pages/1") as res:
                page = Image.open(BytesIO(res.read()))
                self.assertEqual(page.size, (1600,840))
                self.assertEqual(page.mode, "L")
            self.assertIn("Café molido", doc["pages"][0]["content"])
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
        path = "/" + call("", "POST", invoice())["id"]
        try:
            for _ in range(180):
                doc = call(path)
                if doc["status"] in ("Review", "Failed"):
                    break
                time.sleep(2)
            self.assertEqual(doc["status"], "Review")
            self.assertIn("INV-2026-1048", doc["pages"][0]["content"])
            self.assertTrue(doc["fields"], doc["warning"])
            self.assertEqual(doc["category"].lower(), "invoice")
            self.assertEqual([i["quantity"] for i in doc["items"]], ["1","32","4"])
            doc["items"][0]["description"] = "Edited item"
            with urlopen(URL + path + "/pages/1") as result:
                self.assertEqual(result.read(3), b"\xff\xd8\xff")
            data = dict(category="Invoice", fields=[dict(label="Vendor",value="Corrected"),
                        dict(label="Invoice number", value="INV-TEST"), dict(label="Total due",value="$7,350.00"),
                        dict(label="Tax",value="$350.00")],
                        items=doc["items"], version=doc["version"], approved=False)
            for flag, expected in [(False, "Review"), (True, "Approved"), (False, "Review")]:
                data["approved"] = flag
                call(path, "PUT", data)
                doc = call(path)
                self.assertEqual(doc["status"], expected)
                self.assertEqual(doc["fields"], data["fields"])
                self.assertEqual(doc["items"], data["items"])
                if flag:
                    self.assertEqual(doc["invoice"]["version"], doc["version"])
                    self.assertEqual(doc["invoice"]["items"], 3)
                    self.assertEqual(doc["invoice"]["taxes"], 1)
                    self.assertEqual(doc["invoice"]["total"], "7350.00")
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
