import os,unittest,uuid
import psycopg
from psycopg import sql
from db.migrate import migrate,MigrationError
from services.royal_admin import RoyalStore

@unittest.skipUnless(os.environ.get("JOUST_TEST_DATABASE_URL"),"isolated PostgreSQL required")
class DisposableTests(unittest.TestCase):
    def setUp(self):
        self.dsn=os.environ["JOUST_TEST_DATABASE_URL"]
        self.schema="test_"+uuid.uuid4().hex
        self.addCleanup(self.drop)
    def drop(self):
        with psycopg.connect(self.dsn) as conn:
            conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(self.schema)))
    def test_existing_account_rejected(self):
        migrate(self.dsn,schema=self.schema)
        g=RoyalStore(self.dsn,schema=self.schema)
        g.resolve_discord(101)
        with self.assertRaises(MigrationError):
            migrate(self.dsn,schema=self.schema,disposable_qa=True)
    def test_first_activation_and_restart(self):
        migrate(self.dsn,schema=self.schema)
        migrate(self.dsn,schema=self.schema,disposable_qa=True)
        g=RoyalStore(self.dsn,schema=self.schema)
        admin=g.bootstrap_admin(101)
        migrate(self.dsn,schema=self.schema,disposable_qa=True)
        self.assertEqual(g.bootstrap_admin(101),admin)
        with g.transaction() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM admin_audit WHERE action='disposable_qa_authorized'").fetchone()[0],1)
