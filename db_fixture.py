"""PostgreSQL test isolation. Never commit the schema or copy production rows."""
import unittest
from uuid import uuid4

from psycopg import sql

import accounting
from idp import connect


class DatabaseCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        db = cls.db = connect()
        cls.addClassCleanup(db.close)
        cls.addClassCleanup(db.rollback)
        schema = sql.Identifier("checks_" + uuid4().hex)
        db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        db.execute(sql.SQL("SET LOCAL search_path TO {}").format(schema))
        db.execute("CREATE TABLE documents (LIKE public.documents INCLUDING DEFAULTS INCLUDING INDEXES)")
        accounting.migrate(db)

    def setUp(self):
        # The outer transaction owns the schema. Even successful tests roll back
        # to their own savepoint, including DDL and nested application writes.
        self.enterContext(self.db.transaction(force_rollback=True))
