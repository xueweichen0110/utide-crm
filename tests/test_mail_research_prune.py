import tempfile
import unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path

from scripts.prune_mail_research import cache_paths,prune


class Cursor:
    def __init__(self,rows):self.rows=rows
    def __enter__(self):return self
    def __exit__(self,*_):return False
    def execute(self,_query,_params=None):return self
    def fetchall(self):return self.rows


class Connection:
    def __init__(self,rows):self.rows=rows;self.deleted=0;self.commits=0;self.rollbacks=0
    def execute(self,query,params=None):
        if 'current_database' in query:return Result(('utide_test',))
        if 'to_regclass' in query:return Result((True,))
        if query.startswith('DELETE FROM mail_research_jobs'):
            self.deleted+=1;return Result(None,rowcount=1)
        raise AssertionError(query)
    def cursor(self,row_factory=None):
        self.rows[0]['completed_at']=datetime.now(timezone.utc)-timedelta(days=61)
        return Cursor(self.rows)
    def commit(self):self.commits+=1
    def rollback(self):self.rollbacks+=1


class Result:
    def __init__(self,row,rowcount=0):self.row=row;self.rowcount=rowcount
    def fetchone(self):return self.row


class ResearchPruneTests(unittest.TestCase):
    def setUp(self):
        self.row={'id':'job-id','batch_id':'batch-id','actor_userid':'actor','item_id':7,
            'company_name':'Overseas Pharma'}

    def test_preview_only_counts_old_completed_cache_and_does_not_mutate(self):
        with tempfile.TemporaryDirectory() as directory:
            cache=cache_paths(directory,'actor','batch-id',7,'Overseas Pharma')[0]
            cache.parent.mkdir(parents=True);cache.write_text('{}')
            conn=Connection([self.row.copy()])
            report=prune(conn,'utide_test',directory)
            self.assertEqual(report['eligible_jobs'],1)
            self.assertEqual(report['cache_files_pruned'],1)
            self.assertTrue(cache.exists());self.assertEqual(conn.deleted,0)

    def test_apply_deletes_only_terminal_result_and_cache_under_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            cache=cache_paths(directory,'actor','batch-id',7,'Overseas Pharma')[0]
            cache.parent.mkdir(parents=True);cache.write_text('{}')
            conn=Connection([self.row.copy()])
            report=prune(conn,'utide_test',directory,apply=True)
            self.assertEqual(report['jobs_pruned'],1)
            self.assertFalse(cache.exists());self.assertEqual(conn.deleted,1)
            self.assertFalse(Path(str(cache)+'.lock').exists())

    def test_active_cache_lock_keeps_job_and_file(self):
        with tempfile.TemporaryDirectory() as directory:
            cache=cache_paths(directory,'actor','batch-id',7,'Overseas Pharma')[0]
            cache.parent.mkdir(parents=True);cache.write_text('{}')
            lock=Path(str(cache)+'.lock');lock.write_text('active')
            conn=Connection([self.row.copy()])
            report=prune(conn,'utide_test',directory,apply=True)
            self.assertEqual(report['jobs_skipped_locked'],1)
            self.assertEqual(conn.deleted,0);self.assertTrue(cache.exists())

    def test_refuses_wrong_explicit_database_before_mutation(self):
        conn=Connection([])
        with self.assertRaises(ValueError):prune(conn,'utide_crm',tempfile.gettempdir(),apply=True)
        self.assertEqual(conn.deleted,0)


if __name__=='__main__':unittest.main()
