"""Reproductions for preview reuse and confirmation-scope binding.

The reported failures were:

* MI-20261117-000003: the same file was previewed twice; the second preview
  reused the first batch, but the new token carried the new ``mapping_hash``
  while the batch kept the old one, so confirmation was rejected with
  "确认范围与批次不一致（mapping_hash）".
* MI-20261117-000004: a freshly uploaded file produced a valid preview but the
  agent submitted a masked ``***`` value, rejected by the plugin before the
  backend saw it.

These tests use a small stateful fake of the SQL that the service executes, so
the reuse decision, the issued token scope and the stored batch can be compared
without a database.
"""
import hashlib
import unittest
import uuid

from tests.test_mail_roster_xlsx import build_workbook, main_sheet


class FakePrincipal:
    def __init__(self, userid='u1'):
        self.userid = userid

    def all(self, *args):
        return False

    def require(self, *args):
        return None


class ImportDB:
    """Minimal in-memory stand-in for the roster import tables."""

    def __init__(self):
        self.batches = {}
        self.previews = {}
        self.sequence = 0
        self.log = []
        self.existing = []

    def cursor(self, row_factory=None):
        return ImportCursor(self)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class ImportCursor:
    def __init__(self, db):
        self.db = db
        self.sql = ''
        self.rows = []

    @staticmethod
    def _obj(value):
        return getattr(value, 'obj', value)

    def execute(self, sql, params=None):
        text = ' '.join(str(sql).split())
        self.sql = text
        self.db.log.append((text, params))
        self.rows = []
        if 'to_regclass' in text:
            self.rows = [{'name': 'mail_prospect_sources'}]
        elif 'company_key=ANY' in text:
            self.rows = list(self.db.existing)
        elif 'pg_advisory_xact_lock' in text:
            self.rows = []
        elif text.startswith('SELECT batch_code,state'):
            self.rows = [dict(row) for row in self.db.batches.values()
                         if row['state'] in ('preview', 'imported', 'partially_failed')
                         and self._matches(row, params)]
        elif 'nextval' in text:
            self.db.sequence += 1
            self.rows = [{'number': self.db.sequence}]
        elif text.startswith('INSERT INTO mail_import_batches'):
            plan = self._obj(params[12])
            batch = {'batch_code': params[0], 'actor_userid': params[1],
                     'file_id': params[2], 'file_sha256': params[3],
                     'mapping_hash': params[9], 'options_hash': params[10],
                     'plan_hash': params[11], 'row_count': params[8],
                     'state': 'preview', 'result': None, 'plan': plan}
            self.db.batches[batch['batch_code']] = batch
            self.rows = []
        elif text.startswith('UPDATE mail_prospect_previews'):
            self._cancel_previews(params)
        elif text.startswith('INSERT INTO mail_prospect_previews'):
            token_hash, actor, scope_hash, payload, expires = params
            self.db.previews[token_hash] = {
                'token_hash': token_hash, 'actor_userid': actor,
                'operation': 'import_roster', 'scope_hash': scope_hash,
                'payload': self._obj(payload), 'expires_at': expires,
                'state': 'pending', 'result': None}
            self.rows = []
        elif text.startswith('SELECT * FROM mail_prospect_previews'):
            token_hash = params[0]
            row = self.db.previews.get(token_hash)
            self.rows = [row] if row else []
        elif text.startswith('SELECT * FROM mail_import_batches'):
            row = self.db.batches.get(params[0])
            self.rows = [row] if row else []
        return self

    def _matches(self, row, params):
        # New reuse key: actor, sha, mapping, options, plan, row_count, file_id.
        if len(params) != 7:
            return row['file_sha256'] == params[1] and row['plan_hash'] == params[2]
        actor, sha, mapping, options, plan, count, file_id = params
        return (row['actor_userid'] == actor and row['file_sha256'] == sha
                and row['mapping_hash'] == mapping and row['options_hash'] == options
                and row['plan_hash'] == plan and str(row['row_count']) == str(count)
                and row['file_id'] == file_id)

    def _cancel_previews(self, params):
        actor, file_sha256 = params[0], params[1]
        for row in self.db.previews.values():
            if (row['actor_userid'] == actor and row['state'] == 'pending'
                    and (row['payload'] or {}).get('file_sha256') == file_sha256):
                row['state'] = 'cancelled'
                row['payload'] = {**(row['payload'] or {}), 'superseded': True}

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class Connect:
    def __init__(self, db=None):
        self.db = db or ImportDB()

    def __call__(self):
        return self.db

    @property
    def log(self):
        return self.db.log


class Files:
    def __init__(self, content, file_type='xlsx', filename='SA未重复14家.xlsx'):
        self.content = content
        self.file_type = file_type
        self.filename = filename
        self.reads = []

    def read_source(self, actor, file_id):
        self.reads.append((actor, file_id))
        return ({'filename': self.filename, 'file_type': self.file_type,
                 'size': len(self.content)}, self.content)

    def cached_result(self, actor, file_id):
        return None

    def upload(self, *args, **kwargs):
        raise AssertionError('名单导入不得重新上传文件')


def roster_content(extra_source=False, extra_row=False):
    rows = [['C001', 'Acme', 'jane@acme.test', 'Jane', 'A', ''],
            ['C002', 'Beta Bio', 'bob@beta.test', 'Bob', 'B', '']]
    if extra_row:
        rows.append(['C003', 'Gamma', 'gil@gamma.test', 'Gil', 'C', ''])
    sheet = main_sheet(rows)
    if extra_source:
        sheet['rows'][2] = sheet['rows'][2] + ['名单来源']
        for index in range(3, len(sheet['rows'])):
            sheet['rows'][index] = sheet['rows'][index] + ['DCAT名单']
    return build_workbook([sheet])


class ReuseHarness(unittest.TestCase):
    def service(self, content, db=None):
        from app.mail.roster_import import RosterImportService
        connect = Connect(db)
        files = Files(content)
        return RosterImportService(connect=connect, files=files,
                                   principal_loader=FakePrincipal), connect, files

    def preview(self, service, file_id, **fields):
        from app.mail.prospects import ProspectAction
        return service.preview(FakePrincipal(), ProspectAction(
            action='import_preview', file_id=file_id, **fields))

    def scope_of(self, db, result):
        digest = hashlib.sha256(result['confirmation_token'].encode()).hexdigest()
        return db.previews[digest]['payload']


class PreviewReuseTests(ReuseHarness):
    def test_equivalent_hints_after_parse_change_do_not_reuse_old_batch(self):
        """MI-000003: structure changed, rows did not, plan_hash matched."""
        content = roster_content()
        service, connect, _ = self.service(content)
        file_id = str(uuid.uuid4())
        first = self.preview(service, file_id)
        db = connect.db
        mapping = db.batches[first['batch_code']]['plan']['structure'][0]['mapping']
        columns = {item['column']: item['field'] for item in mapping}
        hints = {'主表': {'role': 'main', 'header_row': 3,
                          'data_start_row': 4, 'data_end_row': 5,
                          'columns': columns}}
        second = self.preview(service, file_id, mapping_hints=hints)
        self.assertEqual(first['state'], 'roster_preview')
        self.assertEqual(second['state'], 'roster_preview')
        self.assertNotEqual(first['batch_code'], second['batch_code'])
        scope = self.scope_of(db, second)
        batch = db.batches[scope['batch_code']]
        self.assertEqual(scope['mapping_hash'], batch['mapping_hash'])
        self.assertEqual(scope['file_id'], batch['file_id'])

    def test_plan_hash_covers_mapping_and_options(self):
        from app.mail.roster_import import plan_hashes
        base = plan_hashes('f.xlsx', 'sha', [{'name': 'S', 'mapping': []}],
                           {'source_name': 'A', 'same_name_policy': '',
                            'existing_policy': '', 'mapping_hints': {}},
                           [{'company_name': 'Acme'}], [], {'objects_new': 1})
        hinted = plan_hashes('f.xlsx', 'sha',
                             [{'name': 'S', 'mapping': [], 'data_start_row': 2}],
                             {'source_name': 'A', 'same_name_policy': '',
                              'existing_policy': '',
                              'mapping_hints': {'S': {'data_start_row': 2}}},
                             [{'company_name': 'Acme'}], [], {'objects_new': 1})
        other_source = plan_hashes('f.xlsx', 'sha', [{'name': 'S', 'mapping': []}],
                                   {'source_name': 'B', 'same_name_policy': '',
                                    'existing_policy': '', 'mapping_hints': {}},
                                   [{'company_name': 'Acme'}], [], {'objects_new': 1})
        self.assertNotEqual(base[2], hinted[2])
        self.assertNotEqual(base[2], other_source[2])

    def test_same_content_new_file_id_never_reuses_old_batch(self):
        content = roster_content()
        service, connect, _ = self.service(content)
        first = self.preview(service, str(uuid.uuid4()))
        second = self.preview(service, str(uuid.uuid4()))
        self.assertNotEqual(first['batch_code'], second['batch_code'])
        scope = self.scope_of(connect.db, second)
        batch = connect.db.batches[scope['batch_code']]
        self.assertEqual(scope['file_id'], batch['file_id'])
        self.assertEqual(scope['file_id'], second['file_id'])

    def test_identical_repeat_preview_reuses_batch_and_supersedes_old_token(self):
        content = roster_content()
        service, connect, _ = self.service(content)
        file_id = str(uuid.uuid4())
        first = self.preview(service, file_id)
        second = self.preview(service, file_id)
        self.assertEqual(first['batch_code'], second['batch_code'])
        first_digest = hashlib.sha256(first['confirmation_token'].encode()).hexdigest()
        self.assertEqual(connect.db.previews[first_digest]['state'], 'cancelled')
        scope = self.scope_of(connect.db, second)
        batch = connect.db.batches[second['batch_code']]
        for key in ('mapping_hash', 'options_hash', 'plan_hash', 'row_count', 'file_id'):
            self.assertEqual(str(scope[key]), str(batch[key]))

    def test_same_filename_different_content_creates_a_new_batch(self):
        from app.mail.roster_import import RosterImportService
        connect = Connect()
        file_id = str(uuid.uuid4())
        service_a = RosterImportService(connect=connect, files=Files(roster_content()),
                                        principal_loader=FakePrincipal)
        first = self.preview(service_a, file_id)
        # Same name and same file_id, but the workbook now carries a source column.
        service_b = RosterImportService(connect=connect,
                                        files=Files(roster_content(extra_source=True)),
                                        principal_loader=FakePrincipal)
        second = self.preview(service_b, file_id)
        self.assertNotEqual(first['batch_code'], second['batch_code'])
        self.assertNotEqual(connect.db.batches[first['batch_code']]['file_sha256'],
                            connect.db.batches[second['batch_code']]['file_sha256'])
        scope = self.scope_of(connect.db, second)
        self.assertEqual(scope['mapping_hash'],
                         connect.db.batches[second['batch_code']]['mapping_hash'])

    def test_same_content_different_filename_creates_a_new_batch(self):
        content = roster_content()
        from app.mail.roster_import import RosterImportService
        connect = Connect()
        first_service = RosterImportService(connect=connect, files=Files(content, filename='A.xlsx'),
                                            principal_loader=FakePrincipal)
        second_service = RosterImportService(connect=connect, files=Files(content, filename='B.xlsx'),
                                             principal_loader=FakePrincipal)
        file_id = str(uuid.uuid4())
        first = self.preview(first_service, file_id)
        second = self.preview(second_service, file_id)
        self.assertNotEqual(first['batch_code'], second['batch_code'])
        self.assertEqual(connect.db.batches[first['batch_code']]['file_sha256'],
                         connect.db.batches[second['batch_code']]['file_sha256'])

    def test_newer_preview_of_the_same_content_supersedes_older_token(self):
        content = roster_content()
        service, connect, _ = self.service(content)
        file_id = str(uuid.uuid4())
        first = self.preview(service, file_id)
        second = self.preview(service, file_id, source_name='DCAT名单')
        first_digest = hashlib.sha256(first['confirmation_token'].encode()).hexdigest()
        self.assertEqual(connect.db.previews[first_digest]['state'], 'cancelled')
        self.assertTrue(connect.db.previews[first_digest]['payload'].get('superseded'))
        from app.mail.roster_import import RosterImportService
        with self.assertRaisesRegex(ValueError, '取代'):
            RosterImportService(connect=connect, files=Files(content),
                                principal_loader=FakePrincipal).confirm(
                FakePrincipal(), first['confirmation_token'])
        self.assertEqual(second['state'], 'roster_preview')

    def test_changed_source_name_does_not_reuse(self):
        content = roster_content()
        service, connect, _ = self.service(content)
        file_id = str(uuid.uuid4())
        first = self.preview(service, file_id)
        second = self.preview(service, file_id, source_name='DCAT名单')
        self.assertNotEqual(first['batch_code'], second['batch_code'])
        self.assertEqual(second['preview']['summary']['rows_total'],
                         first['preview']['summary']['rows_total'])

    def test_changed_row_count_does_not_reuse(self):
        content = roster_content(extra_row=True)
        service, connect, _ = self.service(content)
        file_id = str(uuid.uuid4())
        first = self.preview(service, file_id)
        # Restrict the data range so the plan covers fewer rows than before.
        second = self.preview(service, file_id,
                              mapping_hints={'主表': {'role': 'main', 'header_row': 3,
                                                      'data_start_row': 4, 'data_end_row': 4,
                                                      'columns': {
                                                          'A': 'company_code', 'B': 'company_name',
                                                          'C': 'contact_email', 'D': 'contact_name'}}})
        self.assertNotEqual(first['batch_code'], second['batch_code'])
        self.assertEqual(second['preview']['summary']['objects_new'], 1)

    def test_imported_batch_returns_original_result_without_new_token(self):
        content = roster_content()
        service, connect, _ = self.service(content)
        file_id = str(uuid.uuid4())
        first = self.preview(service, file_id)
        batch = connect.db.batches[first['batch_code']]
        batch['state'] = 'imported'
        batch['result'] = {'batch_code': first['batch_code'], 'counts': {'created': 2}}
        again = self.preview(service, file_id)
        self.assertEqual(again['state'], 'already_imported')
        self.assertNotIn('confirmation_token', again)
        self.assertEqual(again['batch_code'], first['batch_code'])
        self.assertEqual(again['result']['counts']['created'], 2)
        self.assertEqual(again['batch_state'], 'imported')

    def test_cancelled_batch_is_never_reused_or_revived(self):
        content = roster_content()
        service, connect, _ = self.service(content)
        file_id = str(uuid.uuid4())
        first = self.preview(service, file_id)
        connect.db.batches[first['batch_code']]['state'] = 'cancelled'
        again = self.preview(service, file_id)
        self.assertNotEqual(again['batch_code'], first['batch_code'])
        self.assertEqual(connect.db.batches[first['batch_code']]['state'], 'cancelled')
        self.assertEqual(again['state'], 'roster_preview')


class ConfirmationScopeTests(ReuseHarness):
    def test_stale_token_scope_is_rejected_by_backend(self):
        from app.mail.roster_import import RosterImportService
        content = roster_content()
        service, connect, _ = self.service(content)
        file_id = str(uuid.uuid4())
        first = self.preview(service, file_id)
        db = connect.db
        digest = hashlib.sha256(first['confirmation_token'].encode()).hexdigest()
        # Simulate the old behaviour: batch keeps the previous mapping hash.
        db.batches[first['batch_code']]['mapping_hash'] = 'stale'
        with self.assertRaisesRegex(ValueError, 'mapping_hash'):
            RosterImportService(connect=connect, files=Files(content),
                                  principal_loader=FakePrincipal).confirm(
                FakePrincipal(), first['confirmation_token'])

    def test_other_actor_cannot_confirm(self):
        from app.mail.roster_import import RosterImportService
        content = roster_content()
        service, connect, _ = self.service(content)
        token = self.preview(service, str(uuid.uuid4()))['confirmation_token']
        with self.assertRaisesRegex(ValueError, '未找到本人'):
            RosterImportService(connect=connect, files=Files(content),
                                  principal_loader=FakePrincipal).confirm(
                FakePrincipal('u2'), token)

    def test_placeholder_token_never_reaches_binding(self):
        from app.mail.roster_import import RosterImportService
        content = roster_content()
        service, connect, _ = self.service(content)
        for value in ('***', 'ri.' + '*'.join('' for _ in range(32)), '', 'ri.zz'):
            with self.assertRaisesRegex(ValueError, '确认令牌格式无效'):
                RosterImportService(connect=connect, files=Files(content),
                                  principal_loader=FakePrincipal).confirm(
                    FakePrincipal(), value)


if __name__ == '__main__':
    unittest.main()
