"""Use an isolated schema inside a rolled-back transaction. No OCR or Ollama needed."""
from datetime import date
from decimal import Decimal
import unittest
from uuid import uuid4

from psycopg import errors, sql
from psycopg.types.json import Jsonb

import accounting
from idp import connect
from invoice_values import number, parse_date, quantity
from server import Revision


class Values(unittest.TestCase):
    def test_numbers(self):
        for raw in ("$1,234.50", "1.234,50 EUR", "RD$ 1 234,50", "Bs. 1234,50"):
            self.assertEqual(number(raw), Decimal("1234.50"))
        self.assertEqual(number("(USD 1,200.00)"), -1200)
        self.assertEqual(number("0,00"), 0)
        for raw in ("1,234", "12.3.4", "unknown", "2 x 19", "NaN", "10%"):
            self.assertIsNone(number(raw))

    def test_dates(self):
        self.assertEqual(parse_date("Dec 01, 2026", "eng"), date(2026,12,1))
        self.assertEqual(parse_date("1 de diciembre de 2026", "spa"), date(2026,12,1))
        self.assertEqual(parse_date("2026-12-01", "spa+eng"), date(2026,12,1))
        self.assertIsNone(parse_date("12/01/2026", "spa+eng"))
        self.assertIsNone(parse_date("2026-02-30", "eng"))

    def test_quantity_units(self):
        warnings = []
        self.assertEqual(quantity("150L", 1, warnings), (150, "L"))
        self.assertEqual(quantity("1,5 kg", 2, warnings), (Decimal("1.5"), "kg"))
        self.assertEqual(quantity("12 uds.", 3, warnings), (12, "uds."))
        self.assertEqual(warnings, [])
        self.assertEqual(quantity("1 or 2", 4, warnings), (None, None))
        self.assertEqual(len(warnings), 1)


class Accounting(unittest.TestCase):
    def setUp(self):
        db = self.db = connect()
        self.addCleanup(db.close)
        self.addCleanup(db.rollback)
        schema = sql.Identifier("folio_test_" + uuid4().hex)
        db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        db.execute(sql.SQL("SET LOCAL search_path TO {}").format(schema))
        db.execute("CREATE TABLE documents (LIKE public.documents INCLUDING DEFAULTS INCLUDING INDEXES)")
        self.fields = [
            {"label": "Proveedor", "value": "Casa Central"},
            {"label": "Número de factura", "value": "F-002"},
            {"label": "Fecha de emisión", "value": "01/12/2026"},
            {"label": "Moneda", "value": "EUR"},
            {"label": "Subtotal", "value": "1.000,00"},
            {"label": "IVA (18%)", "value": "180,00"},
            {"label": "Total a pagar", "value": "1.180,00"},
        ]
        self.item = dict(code="A5", description="Lápiz", quantity="2", unit_price="250,00", amount="500,00")
        self.add("a")
        accounting.migrate(db)

    def add(self, key, status="Review", sample=False):
        self.db.execute("""INSERT INTO documents
            (id,name,original,status,category,fields,items,language,sample,is_pdf)
            VALUES (%s,'fixture',%s,%s,'Factura',%s,%s,'spa',%s,false)""",
            (key,b"synthetic",status,Jsonb(self.fields),Jsonb([self.item,self.item]),sample))

    def save(self, version, **changes):
        data = dict(category="Factura electrónica", approved=True, fields=self.fields, version=version)
        data.update(changes)
        return accounting.save_review(self.db, "a", Revision(**data))

    def count(self, table):
        return self.db.execute(sql.SQL("SELECT count(*) AS n FROM {}").format(
            sql.Identifier(table))).fetchone()["n"]

    def test_approve_reopen_correct(self):
        self.assertEqual(self.count("invoices"), 0)
        self.assertTrue(self.save(1)["invoice"])
        invoice = self.db.execute("SELECT * FROM invoices").fetchone()
        self.assertEqual(invoice["invoice_number"], "F-002")
        self.assertEqual(invoice["total"], 1180)
        self.assertEqual(invoice["issue_date"], date(2026,12,1))
        self.assertEqual(invoice["tax_total"], 180)
        self.assertEqual(invoice["warnings"], [])
        self.assertEqual(self.db.execute("SELECT rate_percent FROM taxes").fetchone()["rate_percent"], 18)
        self.assertEqual(self.count("products"), 1)
        self.assertEqual(self.count("invoice_items"), 2)
        self.assertIsNone(self.save(1))
        self.save(2, approved=False)
        for table in ("invoices","invoice_items","taxes"):
            self.assertEqual(self.count(table),0)
        self.fields[-1]["value"] = "590,00"
        self.save(3, items=[self.item])
        self.assertEqual(self.count("invoice_items"),1)
        self.assertEqual(self.db.execute("SELECT total FROM invoices").fetchone()["total"],590)
        original = self.db.execute("SELECT fields FROM document_versions WHERE version=2").fetchone()
        self.assertEqual(original["fields"][-1]["value"], "1.180,00")
        events = self.db.execute("SELECT event FROM audit_logs ORDER BY version").fetchall()
        self.assertEqual([r["event"] for r in events], ["imported","approved","reopened","approved"])

    def test_import_catalog_and_delete(self):
        self.add("b", "Approved")
        self.add("c", "Approved", True)
        accounting.migrate(self.db)
        accounting.migrate(self.db)
        self.save(1)
        self.assertEqual(self.count("invoices"),3)
        self.assertEqual(self.count("products"),2)
        self.assertEqual(self.count("vendors"),2)
        for key in ["a","b","c"]:
            accounting.unpublish(self.db,key)
            self.db.execute("DELETE FROM documents WHERE id=%s", (key,))
        for table in ("invoices","products","vendors","invoice_items","taxes","audit_logs","document_versions"):
            self.assertEqual(self.count(table),0)

    def test_no_vendor_or_parseable_total(self):
        self.save(1, fields=[dict(label="Total",value="unreadable")])
        invoice = self.db.execute("SELECT * FROM invoices").fetchone()
        self.assertIsNone(invoice["total"])
        self.assertIsNone(invoice["vendor_id"])
        self.assertTrue(invoice["warnings"])
        self.save(2, category="Receipt")
        self.assertEqual(self.count("invoices"),0)
        self.assertEqual(self.count("products"),0)

    def test_failure_rolls_back_everything(self):
        self.db.execute("ALTER TABLE invoice_items ADD CONSTRAINT reject_test CHECK (line_number < 2)")
        with self.assertRaises(errors.CheckViolation), self.db.transaction():
            self.save(1)
        self.assertEqual(self.db.execute("SELECT status FROM documents").fetchone()["status"],"Review")
        self.assertEqual(self.count("document_versions"),1)
        for table in ("invoices","invoice_items","vendors","products","taxes"):
            self.assertEqual(self.count(table),0)


if __name__ == "__main__":
    unittest.main()
