"""No live network. All database changes roll back with IsolatedLibrary."""
import json
import socket
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from psycopg.types.json import Jsonb

import integration_api as api
import integrations as sync
import webhooks
from test_duplicates import IsolatedLibrary


class IntegrationTests(IsolatedLibrary):
    def setUp(self):
        super().setUp()
        self.enterContext(patch("integrations.connection",self.connection))
        self.fields += [dict(label="Fecha",value="22/12/2026"),dict(label="IVA",value="180,00")]
        self.settings = dict(name="Books",kind="simulator",automatic=True,
            mapping={"vendor":"company","total":"amount","field:IVA":"vat","issue_date":"issued",
                     "tax_total":"tax","items":"lines"})
        self.version = api.Version(revision=1)
        self.doc = api.Selection(document_id="a",version=2,revision=1)

    def create(self,active=True,**changes):
        key = api.create(api.Settings(**(self.settings | changes)))["id"]
        if active:
            api.state(key,api.Toggle(revision=1,enabled=True))
        return key

    def jobs(self):
        return api.overview(0)["jobs"]

    def test_disabled_manual_and_duplicate(self):
        key = self.create(False)
        self.save("a",1)
        self.assertEqual(self.jobs(),[])
        api.state(key,api.Toggle(revision=1,enabled=True))
        self.assertEqual(self.jobs(),[])
        payload = api.preview(key,self.doc)
        self.assertEqual(payload["data"],dict(company="Taller Sur",amount="1180.00",vat="180,00",
                                              issued="2026-12-22",tax="180.00",lines=[]))
        api.send(key,self.doc)
        with self.assertRaises(HTTPException):
            api.send(key,self.doc)
        api.state(key,api.Toggle(revision=1,enabled=False))
        self.assertFalse(sync.deliver_one())
        api.state(key,api.Toggle(revision=1,enabled=True))
        self.assertTrue(sync.deliver_one())
        self.assertEqual(self.jobs()[0]["status"],"Successful")
        self.assertFalse(sync.deliver_one())
        self.assertTrue(api.test_delivery(key,self.version)["success"])

    def test_corrections(self):
        self.create()
        self.save("a",1)
        sync.deliver_one()
        self.save("a",2,False)
        self.assertTrue(api.overview(0)["records"][0]["needs_review"])
        self.save("a",3)
        job,config,payload = sync.claim(self.db)
        self.assertEqual(payload["external_id"],"demo-a")
        self.assertEqual(payload["event"],"document.updated")
        sync.finish(self.db,job,sync.attempt(config,payload,job["id"]))
        self.assertFalse(api.overview(0)["records"][0]["needs_review"])
        self.save("a",4,False)
        self.save("a",5)
        self.save("a",6,False)
        self.assertFalse(sync.deliver_one())
        self.assertIn("Cancelled",[row["status"] for row in self.jobs()])

    def test_rollback_and_scope(self):
        self.create()
        self.create(scope="contract")
        self.create(automatic=False)
        self.add("b")
        self.save("a",1)
        with self.assertRaises(HTTPException):
            self.save("b",1)
        self.assertEqual(len(self.jobs()),1)
        self.assertEqual(self.jobs()[0]["document_id"],"a")

    def test_recovery_and_exhaustion(self):
        url = "https://receiver.example/events"
        key = self.create(kind="webhook",endpoint=url)
        self.save("a",1)
        job,_,payload = sync.claim(self.db)
        sync.recover(self.db)
        with patch("webhooks.deliver",return_value=(503,None)) as send:
            for attempt in range(2,6):
                self.assertTrue(sync.deliver_one())
                send.assert_called_with(url,None,payload,job["id"])
                row = self.jobs()[0]
                self.assertEqual(row["attempts"],attempt)
                self.assertEqual(row["status"],"Failed" if attempt==5 else "Retry scheduled")
                self.assertFalse(sync.deliver_one())
                self.db.execute("UPDATE integration_jobs SET next_attempt=now()")
            api.retry(key,job["id"],self.doc)
            send.return_value = (201,"remote-1")
            self.assertTrue(sync.deliver_one())
            send.assert_called_with(url,None,payload,job["id"])
            self.assertEqual(send.call_count,5)
        self.assertEqual(self.jobs()[0]["status"],"Successful")

    def test_bad_link_does_not_block_queue(self):
        self.create()
        self.assertEqual(self.save("a",1)["queued_deliveries"],1)
        sync.deliver_one()
        self.db.execute("UPDATE external_records SET remote_id=%s",(b"damaged",))
        self.save("a",2,False)
        self.save("a",3)
        self.assertFalse(sync.deliver_one())
        self.assertIn("Requires review",[j["status"] for j in self.jobs()])
        self.add("b")
        self.fields[1]["value"]="different"
        self.save("b",1)
        self.assertTrue(sync.deliver_one())

    def test_changes_require_review(self):
        key = self.create()
        self.save("a",1)
        api.state(key,api.Toggle(revision=1,enabled=False))
        api.edit(key,api.Settings(**self.settings,revision=1))
        self.assertEqual(self.jobs()[0]["status"],"Requires review")
        with self.assertRaises(HTTPException):
            api.preview(key,self.doc)
        api.state(key,api.Toggle(revision=2,enabled=True))
        self.assertFalse(sync.deliver_one())
        api.retry(key,self.jobs()[0]["id"],self.doc.model_copy(update={"revision":2}))
        self.assertTrue(sync.deliver_one())

    def test_secrets(self):
        url = "https://receiver.example/privatepath?token=veryprivate"
        key = self.create(kind="webhook",endpoint=url,token="privatebearer")
        self.save("a",1)
        with patch("webhooks.deliver",return_value=(302,None)) as deliver:
            sync.deliver_one()
            self.assertEqual(deliver.call_args.args[:2],(url,"privatebearer"))
        view = api.overview(0)
        self.assertEqual(view["jobs"][0]["status"],"Requires review")
        self.assertNotIn("private",json.dumps(view,default=str))
        row = api.lookup(self.db,key)
        self.assertNotIn(b"private",row["endpoint"])
        self.assertNotIn(b"private",row["credential"])

    def test_api(self):
        key = self.create(False,kind="api",automatic=False,mapping={"vendor":"name"})
        token = "Bearer "+api.rotate(key,self.version)["token"]
        with self.assertRaises(HTTPException):
            api.approved(token,1,"")
        api.state(key,api.Toggle(revision=1,enabled=True))
        self.assertEqual(api.approved(token,1,"")["documents"],[])
        self.save("a",1)
        for ident,category in [("b","Factura"),("c","Contrato"),("d","Invoice")]:
            self.add(ident,sample=ident=="d")
            self.db.execute("UPDATE documents SET status='Approved',category=%s WHERE id=%s",(category,ident))
        page = api.approved(token,1,"")
        self.assertEqual(page,{"documents":[{"document_id":"a","version":2,"data":{"name":"Taller Sur"}}],
                               "next":"a"})
        self.assertEqual(api.approved(token,10,"a")["documents"],[api.approved_one("b",token)])
        for ident in ("c","d"):
            with self.assertRaises(HTTPException):
                api.approved_one(ident,token)
        self.save("a",2,False)
        with self.assertRaises(HTTPException):
            api.approved_one("a",token)
        new = "Bearer "+api.rotate(key,self.version)["token"]
        with self.assertRaises(HTTPException):
            api.approved(token,10,"")
        api.revoke(key,1)
        with self.assertRaises(HTTPException):
            api.approved(new,10,"")
        self.assertNotIn("folio_",str(api.overview(0)))

    def test_validation(self):
        for fields in ({"vendor":"a","items":"a"},{"vendor":"__proto__"},{"original":"file"}):
            with self.assertRaises(HTTPException):
                self.create(mapping=fields)
        with self.assertRaises(HTTPException):
            self.create(kind="webhook",endpoint="http://receiver.example")

    def test_product_lines(self):
        line = dict(description="Delivery",code="F",quantity="1",unit_price="10",amount="10")
        self.db.execute("UPDATE documents SET items=%s WHERE id='a'",(Jsonb([line]),))
        doc = self.db.execute("SELECT * FROM documents WHERE id='a'").fetchone()
        self.assertEqual(sync.project(doc,{"items":"products"})["data"]["products"],[line])


class TransportTests(unittest.TestCase):
    def test_destination(self):
        for url in ("http://host.example","https://user@host.example","https://localhost",
                    "https://127.0.0.1","https://[::1]","https://test.local","https://test.example:9000",
                    "https://host.example/a\r\nb","https://host.example/#frag"):
            with self.assertRaises(ValueError):
                webhooks.destination(url)
        public = (socket.AF_INET,socket.SOCK_STREAM,6,"",("8.8.8.8",443))
        for ip in ("10.0.0.1","169.254.169.254","127.0.0.1","::1","fc00::1","::ffff:127.0.0.1"):
            with patch("socket.getaddrinfo",return_value=[public,(*public[:4],(ip,443))]):
                with self.assertRaises(webhooks.UnsafeDestination):
                    webhooks.resolve("test.example")

    def test_request(self):
        with patch("webhooks.PublicConnection") as factory:
            client = factory.return_value
            response = client.getresponse.return_value
            response.status = 201
            response.getheader.return_value = "R-203"
            payload = {"version":2,"data":{"vendor":"Oficina Sur"}}
            result = webhooks.deliver("https://crm.example/post?a=1","secret",payload,"event")
            self.assertEqual(result,(201,"R-203"))
            method,path,body,headers = client.request.call_args.args
            self.assertEqual((method,path),("POST","/post?a=1"))
            self.assertEqual(json.loads(body),payload)
            self.assertEqual(headers["Content-Type"],"application/json")
            self.assertEqual(headers["Idempotency-Key"],"event")
            self.assertEqual(headers["Authorization"],"Bearer secret")
            client.close.assert_called_once()
