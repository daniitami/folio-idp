"""Exercise local intelligence features without model downloads or real documents."""
from unittest.mock import patch

from fastapi import HTTPException

import contracts
import semantic
import server
import storage
from test_duplicates import IsolatedLibrary


class Intelligence(IsolatedLibrary):
    def setUp(self):
        super().setUp()
        self.enterContext(patch("contracts.connect", self.connection))
        self.enterContext(patch("semantic.connect", self.connection))
        self.source = "Either party may cancel the service with 30 days written notice."
        jpg, raw = storage.pack_page("a", 1, b"sample", self.source, [])
        self.db.execute("""INSERT INTO document_pages(doc,num,preview,protected_ocr,content,words)
                           VALUES ('a',1,%s,%s,'','[]')""", (jpg,raw))

    @staticmethod
    def vectors(endpoint, payload, **options):
        assert endpoint == "embed"
        return {"embeddings": [[1,0] if "cancel" in text or "termination" in text else [0,1]
                               for text in payload["input"]]}

    def test_search_cache_and_edits(self):
        with patch("semantic.ollama", side_effect=self.vectors) as model:
            hit, = semantic.search("termination")
            self.assertEqual(hit["page"],1)
            self.assertFalse(hit["exact"])
            self.assertEqual(hit["excerpt"], self.source)
            stored = self.db.execute("SELECT protected_data FROM search_vectors").fetchone()
            self.assertNotIn(self.source.encode(), bytes(stored["protected_data"]))
            model.reset_mock()
            self.assertTrue(semantic.search("F-002")[0]["exact"])
            self.assertEqual(model.call_count,1)  # Only the query needs embedding on a cache hit.
            self.fields[1]["value"] = "REVISED-314"
            self.save("a",1,approved=False)
            self.assertIsNone(self.db.execute("SELECT doc FROM search_vectors").fetchone())
            updated, = semantic.search("REVISED-314")
            self.assertEqual(updated["version"],2)
            self.assertTrue(updated["exact"])
            self.assertNotIn("F-002",updated["excerpt"])

    def test_search_failure_and_retry(self):
        with patch("semantic.ollama", side_effect=OSError), self.assertRaises(HTTPException) as err:
            server.search(semantic.Search(query="termination"))
        self.assertEqual(err.exception.status_code,503)
        with patch("semantic.ollama", side_effect=self.vectors):
            hit, = server.search(semantic.Search(query="termination"))
            self.assertEqual(hit["excerpt"], self.source)
        with patch("semantic.ollama", return_value={"embeddings":[[0,0]]}), self.assertRaises(ValueError):
            semantic.search("no result")

    def test_verified_contract_and_rescan(self):
        term = contracts.Term(topic="Termination", page=1, quote=self.source,
                              summary="Either party can terminate on 30 days notice.")
        false_page = term.model_copy(update={"page":2})
        false_quote = term.model_copy(update={"quote":"90 days written notice."})
        result = contracts.Digest(terms=[false_page, false_quote, term, term])
        job = contracts.reserve(self.db,"a",1)
        self.assertIsNone(contracts.reserve(self.db,"a",1))
        with patch("contracts.structured",return_value=result):
            contracts.generate("a",job)
        state = server.summary_status("a")
        self.assertEqual(state["status"],"Ready")
        self.assertEqual(state["result"]["terms"],[term.model_dump()])
        stored = self.db.execute("SELECT protected_data FROM contract_summaries").fetchone()
        self.assertNotIn(self.source.encode(),bytes(stored["protected_data"]))
        with patch.object(server.pool,"submit"):
            server.retry("a",1)
        contracts.generate("a",job)
        self.assertEqual(server.summary_status("a")["status"],"Idle")

    def test_summary_failure_recovery(self):
        with self.assertRaises(ValueError):
            contracts.reserve(self.db,"a",0)
        job = contracts.reserve(self.db,"a",1)
        with patch("contracts.structured",side_effect=OSError):
            contracts.generate("a",job)
        self.assertEqual(server.summary_status("a")["status"],"Failed")
        retry = contracts.reserve(self.db,"a",1)
        term = contracts.Term(topic="Termination", page=1, quote=self.source,
                              summary="Written notice is required.")
        with patch("contracts.structured",return_value=contracts.Digest(terms=[term])):
            contracts.generate("a",retry)
        self.assertEqual(server.summary_status("a")["result"]["terms"],[term.model_dump()])
        self.db.execute("DELETE FROM documents WHERE id='a'")
        self.assertIsNone(self.db.execute("SELECT doc FROM contract_summaries").fetchone())

    def test_long_contract(self):
        groups = list(contracts.sections([(1,"x"*12000),(2,"Last renewal provision")]))
        self.assertGreater(len(groups),1)
        self.assertEqual(groups[-1][-1]["text"],"Last renewal provision")
        self.assertTrue(all(sum(len(p["text"]) for p in group)<=8500 for group in groups))
