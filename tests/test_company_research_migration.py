import unittest
from scripts.migrate_company_research import migrate

class Result:
    def __init__(self,value):self.value=value
    def fetchone(self):return self.value
class Conn:
    def __init__(self,database='utide_test',existing=False):self.database=database;self.existing=existing;self.sql=[]
    def execute(self,sql,params=None):
        self.sql.append(sql)
        if 'current_database' in sql:return Result((self.database,))
        if 'to_regclass' in sql:
            return Result(('exists' if 'agent_users' in sql or (self.existing and 'company_research_jobs' in sql) else None,))
        return Result(None)
class CompanyMigrationTests(unittest.TestCase):
    def test_preview_is_read_only_and_does_not_require_mail_tables(self):
        conn=Conn();self.assertEqual(migrate(conn,'utide_test')['state'],'preview')
        self.assertFalse(any('CREATE ' in sql or 'INSERT ' in sql for sql in conn.sql))
        self.assertFalse(any('mail_batches' in sql for sql in conn.sql))
    def test_apply_creates_research_schema_and_records_version(self):
        conn=Conn();self.assertEqual(migrate(conn,'utide_test',True)['state'],'applied')
        self.assertTrue(any('CREATE TABLE company_research_jobs' in sql for sql in conn.sql))
    def test_mismatched_database_and_unregistered_table_are_rejected(self):
        with self.assertRaises(ValueError):migrate(Conn(),'utide_crm',True)
        with self.assertRaises(ValueError):migrate(Conn(existing=True),'utide_test',True)
