from pathlib import Path
import tempfile
import unittest
from app.research_runner import ROOT,cache_paths
from scripts.prune_company_research import prune

class Result:
    def __init__(self,value=None,rowcount=0):self.value=value;self.rowcount=rowcount
    def fetchone(self):return self.value
class Cursor:
    def __init__(self,rows):self.rows=rows
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def execute(self,sql,params):
        assert "'completed','partial','failed'" in sql and 'completed_at<' in sql
        return self
    def fetchall(self):return self.rows
class Conn:
    def __init__(self,rows,locked=False):self.rows=rows;self.deleted=0;self.locked=locked
    def cursor(self,**kwargs):return Cursor(self.rows)
    def execute(self,sql,params=None):
        if 'current_database' in sql:return Result(('utide_test',))
        if 'pg_try_advisory' in sql:return Result((not self.locked,))
        if sql.startswith('DELETE'):self.deleted+=1;return Result(rowcount=1)
        raise AssertionError(sql)
    def commit(self):pass
    def rollback(self):pass

class CompanyPruneTests(unittest.TestCase):
    def test_preview_apply_and_active_lock(self):
        staging=ROOT/'.private/company-prune-tests';staging.mkdir(parents=True,exist_ok=True)
        row={'id':'task','actor_userid':'sales-a','items':[{'id':1,'company_name':'Example'}]}
        with tempfile.TemporaryDirectory(dir=staging) as folder:
            cache=cache_paths(folder,'sales-a','task',1,'Example')[0]
            cache.parent.mkdir(parents=True);cache.write_text('{}')
            conn=Conn([row]);report=prune(conn,'utide_test',folder)
            self.assertEqual(report['eligible_jobs'],1);self.assertTrue(cache.exists());self.assertEqual(conn.deleted,0)
            skipped=prune(Conn([row],True),'utide_test',folder,True)
            self.assertEqual(skipped['skipped'],1);self.assertTrue(cache.exists())
            applied=prune(conn,'utide_test',folder,True)
            self.assertEqual(applied['jobs_pruned'],1);self.assertFalse(cache.exists())
