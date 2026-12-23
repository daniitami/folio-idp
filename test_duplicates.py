"""Exercise the real SQL and approval path in an isolated, rolled-back schema."""
from contextlib import contextmanager
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from psycopg import sql
from psycopg.types.json import Jsonb

import accounting
import duplicates
import integrations
from idp import connect
from protection import seal
import server
import storage


class IsolatedLibrary(unittest.TestCase):
    def setUp(self):
        db = self.db = connect()
        self.addCleanup(db.close)
        self.addCleanup(db.rollback)
        schema = sql.Identifier('checks_' + uuid4().hex)
        db.execute(sql.SQL('CREATE SCHEMA {}').format(schema))
        db.execute(sql.SQL('SET LOCAL search_path TO {}').format(schema))
        for name in ('documents', 'document_pages'):
            db.execute(sql.SQL('CREATE TABLE {0} (LIKE public.{0} INCLUDING DEFAULTS INCLUDING INDEXES)')
                       .format(sql.Identifier(name)))
        storage.migrate(db)
        self.fields = [dict(label='Proveedor', value='Taller Sur'),
                       dict(label='Número de factura', value='F-002'),
                       dict(label='Total a pagar', value='1.180,00'),
                       dict(label='Moneda', value='EUR')]
        self.add('a')
        accounting.migrate(db)
        duplicates.migrate(db)
        integrations.migrate(db)
        self.enterContext(patch('server.connect', self.connection))

    @contextmanager
    def connection(self):
        with self.db.transaction():
            yield self.db

    def add(self, key, data=None, sample=False):
        self.db.execute("""INSERT INTO documents
            (id,name,original,status,category,fields,language,sample,is_pdf)
            VALUES (%s,'fixture',%s,'Review','Factura',%s,'spa',%s,false)""",
            (key,seal(data or key.encode(),'original/'+key),Jsonb(self.fields),sample))

    def save(self, key, version, approved=True, **extra):
        return server.update(key, server.Revision(category='Invoice',fields=self.fields,
                             approved=approved,version=version,**extra))


class Duplicates(IsolatedLibrary):
    def test_migration_and_reupload(self):
        self.add('legacy', b'a')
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
        duplicates.migrate(self.db)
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
        duplicates.migrate(self.db)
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
