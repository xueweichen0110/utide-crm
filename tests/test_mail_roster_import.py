import unittest
import uuid

from tests.test_mail_roster_xlsx import build_workbook, main_sheet


class FakePrincipal:
    def __init__(self, userid='u1', crm_read=False):
        self.userid = userid
        self.crm_read = crm_read

    def all(self, *args):
        return self.crm_read

    def require(self, *args):
        return None


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn
        self.sql = ''
        self.rows = []

    def execute(self, sql, params=None):
        self.sql = ' '.join(str(sql).split())
        self.conn.log.append((self.sql, params))
        if 'company_key=ANY' in self.sql:
            self.rows = list(self.conn.existing)
        elif 'to_regclass' in self.sql:
            self.rows = [{'name': 'mail_prospect_sources'}]
        elif 'nextval' in self.sql:
            self.rows = [{'number': self.conn.nextval}]
        elif 'SELECT batch_code,state FROM mail_import_batches' in self.sql:
            self.rows = list(self.conn.batches)
        else:
            self.rows = []
        return self

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeConnection:
    def __init__(self):
        self.log = []
        self.existing = []
        self.batches = []
        self.nextval = 1

    def cursor(self, row_factory=None):
        return FakeCursor(self)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeConnect:
    def __init__(self):
        self.connection = FakeConnection()

    def __call__(self):
        return self.connection

    @property
    def log(self):
        return self.connection.log


class FakeFiles:
    def __init__(self, content, cached=None, kind='xlsx', filename='名单.xlsx'):
        self.content = content
        self.cached = cached
        self.kind = kind
        self.filename = filename
        self.reads = []

    def read_source(self, actor, file_id):
        self.reads.append((actor, file_id))
        return ({'filename': self.filename, 'file_type': self.kind,
                 'size': len(self.content)}, self.content)

    def cached_result(self, actor, file_id):
        return self.cached

    def upload(self, *args, **kwargs):
        raise AssertionError('名单导入不得重新上传文件')


def content_with_rows():
    return build_workbook([main_sheet([
        ['C001', 'Acme', 'jane@acme.test', 'Jane', 'A', '原值'],
        ['C002', 'Beta Bio', '', 'Bob', 'B', '']])])


class RosterImportPreviewTests(unittest.TestCase):
    def service(self, content=None, cached=None, kind='xlsx'):
        from app.mail.roster_import import RosterImportService
        connect = FakeConnect()
        files = FakeFiles(content if content is not None else content_with_rows(),
                          cached=cached, kind=kind)
        return RosterImportService(connect=connect, files=files), connect, files

    def preview(self, service, **fields):
        from app.mail.prospects import ProspectAction
        return service.preview(FakePrincipal(), ProspectAction(
            action='import_preview', file_id=str(uuid.uuid4()), **fields))

    def test_preview_binds_file_id_and_reuses_cached_parse_without_upload(self):
        cached = {'engine': 'docling', 'warnings': [],
                  'blocks': [{'location': {'role': 'header'}},
                             {'location': {'role': 'row'}}]}
        service, connect, files = self.service(cached=cached)
        result = self.preview(service)
        self.assertTrue(result['confirmation_token'].startswith('ri.'))
        self.assertTrue(result['batch_code'].startswith('MI-'))
        self.assertTrue(result['document_parse']['reused'])
        self.assertEqual(result['document_parse']['block_count'], 2)
        self.assertFalse(result['preview']['crm_writes'])
        self.assertFalse(result['preview']['email_sends'])
        self.assertEqual(files.reads[0][0], 'u1')
        sql = ' '.join(statement for statement, _ in connect.log)
        self.assertIn('INSERT INTO mail_import_batches', sql)
        self.assertIn('import_roster', sql)
        self.assertNotIn('customer_email_interactions', sql)
        self.assertNotIn('INSERT INTO customers', sql)
        self.assertNotIn('mail_send_actions', sql)

    def test_preview_without_cached_parse_does_not_trigger_external_parser(self):
        service, _, _ = self.service(cached=None)
        result = self.preview(service)
        self.assertFalse(result['document_parse']['reused'])
        self.assertIn('未触发外部解析', result['document_parse']['reason'])

    def test_preview_rejects_non_xlsx_and_never_reuploads(self):
        service, connect, _ = self.service(kind='pdf')
        with self.assertRaisesRegex(ValueError, '只支持 XLSX'):
            self.preview(service)
        self.assertEqual(connect.log, [])

    def test_mapping_needed_returns_no_token_and_writes_nothing(self):
        content = build_workbook([
            main_sheet([['C1', 'Acme', '', '', 'A', '']]),
            {'name': '神秘表', 'rows': [['潜在对象', '区域', '备注'], ['甲', '华东', 'x'],
                                       ['乙', '华南', 'y'], ['丙', '华北', 'z'],
                                       ['丁', '西南', 'w']]}])
        service, connect, _ = self.service(content=content)
        result = self.preview(service)
        self.assertEqual(result['state'], 'mapping_needed')
        self.assertNotIn('confirmation_token', result)
        self.assertEqual(connect.log, [])

    def test_existing_name_is_candidate_until_policy_is_explicit(self):
        service, connect, _ = self.service()
        connect.connection.existing = [{
            'id': 1, 'prospect_code': 'MP-20260101-000001', 'company_name': 'Acme',
            'created_by': 'u1', 'owner_userid': None, 'source_id': '',
            'source_count': 2, 'source_names': 'FDA、APC'}]
        result = self.preview(service)
        self.assertEqual(result['state'], 'existing_candidates')
        self.assertNotIn('confirmation_token', result)
        self.assertEqual(result['candidates'][0]['existing_prospect_code'], 'MP-20260101-000001')
        self.assertEqual(result['candidates'][0]['existing_source_count'], 2)
        reused = self.preview(service, existing_policy='reuse')
        self.assertEqual(reused['state'], 'roster_preview')
        self.assertTrue(reused['confirmation_token'].startswith('ri.'))

    def test_hidden_existing_blocks_preview_instead_of_creating_a_duplicate(self):
        service, connect, _ = self.service()
        connect.connection.existing = [{
            'id': 1, 'prospect_code': 'MP-20260101-000001', 'company_name': 'Acme',
            'created_by': 'other', 'owner_userid': None, 'source_id': '',
            'source_count': 1, 'source_names': 'FDA'}]
        result = self.preview(service)
        self.assertEqual(result['state'], 'existing_hidden')
        self.assertNotIn('confirmation_token', result)
        self.assertNotIn('existing_prospect_code', result['rows'][0])
        self.assertNotIn('existing_sources', result['rows'][0])
        held = self.preview(service, existing_policy='hold')
        self.assertEqual(held['state'], 'roster_preview')

    def test_same_name_conflict_requires_policy_before_token(self):
        content = build_workbook([main_sheet([
            ['C1', 'Acme', '', '', 'A', ''], ['C2', 'acme', '', '', 'B', '']])])
        service, connect, _ = self.service(content=content)
        result = self.preview(service)
        self.assertEqual(result['state'], 'same_name_conflict')
        self.assertNotIn('confirmation_token', result)
        merged = self.preview(service, same_name_policy='merge')
        self.assertEqual(merged['state'], 'roster_preview')

    def test_preview_reports_owner_stays_empty_and_no_crm_claims(self):
        service, _, _ = self.service()
        result = self.preview(service)
        summary = result['preview']['summary']
        self.assertEqual(summary['objects_new'], 2)
        self.assertIn('不写CRM', result['preview']['note'])
        self.assertIn('负责人未分配', result['preview']['note'] + result['message'])


class RosterImportBindingTests(unittest.TestCase):
    def test_binding_mismatches_name_every_changed_field(self):
        from app.mail.roster_import import binding_mismatches
        scope = {'file_sha256': 'a', 'mapping_hash': 'b', 'options_hash': 'c',
                 'plan_hash': 'd', 'row_count': 2, 'file_id': 'f'}
        self.assertEqual(binding_mismatches(scope, dict(scope)), [])
        changed = dict(scope, mapping_hash='x', row_count=3)
        self.assertEqual(binding_mismatches(scope, changed),
                         ['mapping_hash', 'row_count'])

    def test_plan_hashes_change_with_mapping_and_options(self):
        from app.mail.roster_import import plan_hashes
        base = plan_hashes('f.xlsx', 'sha', [{'name': 'S', 'mapping': []}],
                           {'source_name': 'A', 'same_name_policy': '',
                            'existing_policy': '', 'mapping_hints': {}},
                           [{'company_name': 'Acme'}], [], {'objects_new': 1})
        changed_mapping = plan_hashes('f.xlsx', 'sha', [{'name': 'S', 'mapping': [{'x': 1}]}],
                                      {'source_name': 'A', 'same_name_policy': '',
                                       'existing_policy': '', 'mapping_hints': {}},
                                      [{'company_name': 'Acme'}], [], {'objects_new': 1})
        changed_options = plan_hashes('f.xlsx', 'sha', [{'name': 'S', 'mapping': []}],
                                      {'source_name': 'B', 'same_name_policy': '',
                                       'existing_policy': '', 'mapping_hints': {}},
                                      [{'company_name': 'Acme'}], [], {'objects_new': 1})
        self.assertNotEqual(base[0], changed_mapping[0])
        self.assertEqual(base[1], changed_mapping[1])
        self.assertNotEqual(base[1], changed_options[1])
        # The plan hash must cover mapping and options too: reusing a batch whose
        # stored mapping differs is exactly the MI-20261117-000003 failure.
        self.assertNotEqual(base[2], changed_mapping[2])
        self.assertNotEqual(base[2], changed_options[2])

    def test_score_snapshot_merge_never_silently_overwrites(self):
        from app.mail.roster_import import merge_score_snapshot
        merged, conflicts = merge_score_snapshot(
            {'rating': 'A', 'status': '跟进中'}, {'rating': 'B', 'path': '新路径'})
        self.assertEqual(merged['rating'], 'A')
        self.assertEqual(merged['path'], '新路径')
        self.assertEqual(conflicts['rating'],
                         {'existing': 'A', 'incoming': 'B'})

    def test_row_error_never_leaks_database_details(self):
        from app.mail.roster_import import RosterImportService
        error = type('UniqueViolation', (Exception,), {})('duplicate key ...')
        message = RosterImportService._row_error(error)
        self.assertIn('唯一约束', message)
        self.assertNotIn('duplicate key', message)
        generic = RosterImportService._row_error(RuntimeError('select * from pg_catalog ...'))
        self.assertIn('批次编号', generic)
        self.assertNotIn('pg_catalog', generic)


class RosterProjectionTests(unittest.TestCase):
    def test_imported_object_uses_existing_23_column_projection_without_fake_mail_fields(self):
        from app.mail.prospects import prospect_workbench_cells
        from app.mail.roster_xlsx import analyze
        from app.mappings.mail_workbench import (MAIL_WORKBENCH_FIELDS,
                                                encode_mail_workbench)
        analysis = analyze(content_with_rows(), '名单.xlsx', {})
        row = analysis['rows'][0]
        prospect = {'prospect_code': 'MP-20260101-000001',
                    'company_name': row['company_name'],
                    'processing_status': '待触达', 'owner_userid': None}
        cells = prospect_workbench_cells(prospect, row['contacts'], {})
        encoded = encode_mail_workbench(cells, {}, {})
        identifiers = {field_id for field_id, _ in MAIL_WORKBENCH_FIELDS.values()}
        self.assertTrue(set(encoded) <= identifiers)
        self.assertEqual(encoded['fmH4ne'], 'MP-20260101-000001')
        self.assertEqual(encoded['frgvnG'], 'Acme')
        self.assertEqual(encoded['fCZyJZ'], 'Jane')
        self.assertEqual(encoded['f9nlo0'], 'jane@acme.test')
        self.assertEqual(encoded['fs6udm'], '待触达')
        # No invented Message-ID, sender, time, reply, direction or delivery status.
        for name in ('message_id', 'sender', 'occurred_at', 'reply_at', 'reply_sender',
                     'direction', 'delivery_status', 'subject', 'body'):
            self.assertNotIn(MAIL_WORKBENCH_FIELDS[name][0], encoded)
        self.assertEqual(len(encoded), 5)


if __name__ == '__main__':
    unittest.main()
