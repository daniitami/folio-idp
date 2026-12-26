"""Exercise the real SQL and approval path in an isolated, rolled-back schema."""
from contextlib import contextmanager
from unittest.mock import patch

from fastapi import HTTPException
from psycopg.types.json import Jsonb

import accounting
import duplicates
import integrations
from db_fixture import DatabaseCase
from protection import seal
import server
import storage


class IsolatedLibrary(DatabaseCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        db = cls.db
        db.execute("CREATE TABLE document_pages (LIKE public.document_pages INCLUDING DEFAULTS INCLUDING INDEXES)")
        storage.migrate(db)
        duplicates.migrate(db)
        integrations.migrate(db)

    def setUp(self):
        super().setUp()
        self.fields = [dict(label='Proveedor', value='Taller Sur'),
                       dict(label='Número de factura', value='F-002'),
                       dict(label='Total a pagar', value='1.180,00'),
                       dict(label='Moneda', value='EUR')]
        self.add('a')
        accounting.snapshot(self.db, 'a', 'imported')
        self.enterContext(patch('server.connect', self.connection))

    @contextmanager
    def connection(self):
        with self.db.transaction():
            yield self.db

    def add(self, key, data=None, sample=False, legacy=False):
        original = key.encode() if data is None else data
        self.db.execute("""INSERT INTO documents
            (id,name,original,status,category,fields,language,sample,is_pdf,file_sha256)
            VALUES (%s,'fixture',%s,'Review','Factura',%s,'spa',%s,false,%s)""",
            (key,seal(original,'original/'+key),Jsonb(self.fields),sample,
             None if legacy else duplicates.fingerprint(original)))
        if not legacy:
            duplicates.refresh(self.db, key)

    def save(self, key, version, approved=True, **extra):
        return server.update(key, server.Revision(category='Invoice',fields=self.fields,
                             approved=approved,version=version,**extra))


class Duplicates(IsolatedLibrary):
    def test_migration_and_reupload(self):
        self.add('legacy', b'a', legacy=True)
        duplicates.migrate(self.db)
        duplicates.migrate(self.db)
        self.assertEqual(duplicates.matches(self.db, 'a')[0]['reason'], 'Identical file')
        with patch.object(server.pool, 'submit') as submit:
            result = server.enqueue('renamed.png', b'a')
            self.assertTrue(result['duplicate'])
            submit.assert_not_called()
            data = server.enqueue('renamed.png', b'different')
            self.assertFalse(data['duplicate'])
            self.assertEqual(server.enqueue('other.png', b'different')['id'],data['id'])
            submit.assert_called_once()

    def test_approval_guard(self):
        self.add('b')
        self.add('demo',sample=True)
        self.assertEqual([r['id'] for r in duplicates.matches(self.db,'a')],['b'])
        self.save('a',1)
        self.fields = [dict(label='Vendor',value='TALLER  SUR'),
                       dict(label='Invoice number',value='f002'),
                       dict(label='Total',value='1,180.00')]
        for confirmation in (None, {'a':1}):
            with self.assertRaises(HTTPException) as conflict:
                self.save('b',1,confirmed_duplicates=confirmation)
            self.assertEqual(conflict.exception.status_code,409)
            self.assertIn('and total', conflict.exception.detail['duplicates'][0]['reason'])
            self.assertEqual(self.db.execute("SELECT version FROM documents WHERE id='b'").fetchone()['version'],1)
            self.assertEqual(self.db.execute("SELECT count(*) FROM invoices").fetchone()['count'],1)
        self.save('b',1,confirmed_duplicates={'a':2})
        self.assertEqual(self.db.execute('SELECT event FROM security_events').fetchone()['event'],'duplicate_override')
        self.save('b',2,approved=False)
        self.fields[1]['value']='F-003'
        self.save('b',3)
        self.assertFalse(duplicates.matches(self.db,'a'))

    def test_unrelated_invoices_and_fallback(self):
        self.add('b')
        self.fields.pop(1)
        self.save('b',1,False)
        self.assertIn('missing invoice number',duplicates.matches(self.db,'a')[0]['reason'])
        self.fields[-1]['value']='USD'
        self.save('b',2,False)
        self.assertFalse(duplicates.matches(self.db,'a'))
        self.fields[-1]['value']='EUR'
        self.fields[0]['value']='Different vendor'
        self.save('b',3,False)
        self.assertFalse(duplicates.matches(self.db,'a'))
        self.fields[0]['value']='Taller Sur'
        self.fields[1]['value']='12,50'
        self.save('b',4,False)
        self.assertFalse(duplicates.matches(self.db,'a'))

    def test_old_and_new_scores(self):
        for n,words in enumerate(([['legacy',0,0,1,1]],[['a',0,0,1,1,92],['b',0,0,1,1,70]]),1):
            jpg,raw=storage.pack_page('a',n,b'jpeg','example',words)
            self.db.execute("""INSERT INTO document_pages(doc,num,preview,protected_ocr,content,words)
                            VALUES ('a',%s,%s,%s,'','[]')""",(n,jpg,raw))
            row=server.detail('a')
            self.assertEqual(row['ocr_confidence'],None if n==1 else 81)
            self.assertEqual(row['pages'][-1]['words'],words)
