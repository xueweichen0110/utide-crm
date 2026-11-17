"""待触达后台维护（本地管理员CLI）：不发送邮件，不创建CRM对象，不供模型自动调用。"""
import argparse
import json
from pathlib import Path


def _score(value):
    data = json.loads(value)
    if not isinstance(data, dict):
        raise ValueError('--json 必须是评分快照对象，例如 {"score":80,"version":"v1"}')
    return data


def _advice(value):
    """Read the scoring module's real JSON from a file path or inline text."""
    source = Path(value)
    text = source.read_text(encoding='utf-8') if source.is_file() else value
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError('--json 必须是评分模块输出的对象（含 next_step 或五段建议）')
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--actor', required=True, help='执行人企微userid；负责人/评分维护需crm写权限')
    sub = p.add_subparsers(dest='command', required=True)
    listing = sub.add_parser('list', help='列出本人或负责的待触达记录')
    listing.add_argument('--q', default='')
    listing.add_argument('--status', default='')
    listing.add_argument('--limit', type=int, default=20)
    assign = sub.add_parser('assign-owner', help='管理员指定负责销售并写明依据')
    assign.add_argument('--prospect', required=True)
    assign.add_argument('--owner', required=True)
    assign.add_argument('--reason', required=True)
    score = sub.add_parser('attach-score', help='管理员附加旧评分快照，不改变业务状态')
    score.add_argument('--prospect', required=True)
    score.add_argument('--json', required=True)
    score.add_argument('--reason', required=True)
    advice = sub.add_parser('attach-advice', help='导入评分模块真实五段建议（文件路径或内联JSON）')
    advice.add_argument('--prospect', required=True)
    advice.add_argument('--json', required=True)
    advice.add_argument('--reason', required=True)
    show = sub.add_parser('show-advice', help='查询最近一次开发建议与具体评分结果标识')
    show.add_argument('--prospect', required=True)
    report = sub.add_parser('source-report', help='按来源和日期口径查询公司级触达/回复表现')
    report.add_argument('--sources', default='', help='来源名称或ID，逗号分隔；留空为全部')
    report.add_argument('--date-type', dest='date_type', default='first_touch',
                        choices=('first_touch', 'reply', 'imported'))
    report.add_argument('--start', dest='start_date', default='', help='YYYY-MM-DD（北京时间，含）')
    report.add_argument('--end', dest='end_date', default='', help='YYYY-MM-DD（北京时间，不含）')
    report.add_argument('--observation-days', dest='observation_days', type=int, default=14)
    report.add_argument('--metrics', default='', help='可选，逗号分隔；后端始终计算全部指标')
    retry = sub.add_parser('retry-projection', help='重排指定待触达记录的邮件跟进表投影')
    retry.add_argument('--prospect', required=True, action='append')
    sync = sub.add_parser('sync-projection', help='执行一次待触达投影同步（需环境开关）')
    sync.add_argument('--limit', type=int, default=50)
    roster = sub.add_parser('import-preview', help='预览通用XLSX名单导入（复用本人文件或本地只读文件）')
    source = roster.add_mutually_exclusive_group(required=True)
    source.add_argument('--file', help='本地xlsx路径（管理员本机只读，不上传）')
    source.add_argument('--file-id', dest='file_id', help='本人已上传文件ID；复用权限与解析缓存')
    roster.add_argument('--source-name', dest='source_name', default='')
    roster.add_argument('--same-name-policy', dest='same_name_policy', default='',
                        choices=('', 'merge', 'hold'))
    roster.add_argument('--existing-policy', dest='existing_policy', default='',
                        choices=('', 'reuse', 'hold'))
    roster.add_argument('--mapping-hints', dest='mapping_hints', default='',
                        help='工作表→{role,header_row,columns} 的JSON；仅在mapping_needed时使用')
    roster.add_argument('--json-out', dest='json_out', default='',
                        help='可选，把完整预览写入文件；屏幕只打印摘要与令牌')
    confirm = sub.add_parser('import-confirm', help='确认名单导入（单独提交 ri. 令牌）')
    confirm.add_argument('--token', required=True)
    cancel = sub.add_parser('import-cancel', help='取消名单导入预览')
    cancel.add_argument('--token', required=True)
    status = sub.add_parser('import-status', help='查看导入批次与逐行结果统计')
    status.add_argument('--batch', required=True)
    a = p.parse_args()

    from app.access_control import load_principal
    principal = load_principal(a.actor)

    if a.command == 'list':
        from app.mail.prospects import ProspectService
        result = ProspectService().list(principal, a.q, a.status, a.limit)
    elif a.command == 'assign-owner':
        from app.mail.prospects import admin_assign
        owner = a.owner.strip()
        if not owner:
            raise SystemExit('请提供具体负责销售userid；未分配时保持为空，不由操作者代填。')
        result = admin_assign(a.actor, a.prospect, owner_userid=owner, reason=a.reason)
    elif a.command == 'attach-score':
        from app.mail.prospects import admin_assign
        try:
            snapshot = _score(a.json)
        except ValueError as error:
            raise SystemExit(str(error)) from None
        result = admin_assign(a.actor, a.prospect, score_snapshot=snapshot, reason=a.reason)
    elif a.command == 'attach-advice':
        from app.mail.prospects import ProspectService
        try:
            payload = _advice(a.json)
        except (OSError, ValueError) as error:
            raise SystemExit(f'评分结果读取失败：{error}；请提供评分模块真实 JSON 文件或内联对象') from None
        result = ProspectService().import_advice(principal, a.prospect, payload, a.reason)
    elif a.command == 'show-advice':
        from app.mail.prospects import ProspectService
        result = ProspectService().advice_for(principal, a.prospect)
    elif a.command == 'source-report':
        from app.mail.prospects import ProspectAction, ProspectService
        action = ProspectAction(action='source_report',
                                source_names=[item.strip() for item in a.sources.split(',') if item.strip()],
                                date_type=a.date_type, start_date=a.start_date, end_date=a.end_date,
                                observation_days=a.observation_days,
                                metrics=[item.strip() for item in a.metrics.split(',') if item.strip()])
        result = ProspectService().source_report(principal, action)
    elif a.command == 'retry-projection':
        principal.require('crm', 'write')
        from app.mail.prospects import ProspectService
        changed = ProspectService().retry_projection(a.prospect)
        result = {'state': 'requeued', 'prospects': changed,
                  'message': '已标记重排，下一次同步会重新比对邮件跟进表；未命中的编号未改动。'}
    elif a.command == 'import-preview':
        from app.mail.roster_import import RosterImportService
        hints = {}
        if a.mapping_hints:
            try:
                hints = json.loads(a.mapping_hints)
            except ValueError as error:
                raise SystemExit(f'--mapping-hints 不是合法JSON：{error}') from None
            if not isinstance(hints, dict):
                raise SystemExit('--mapping-hints 必须是对象：工作表名→{role,header_row,columns}')
        service = RosterImportService()
        if a.file_id:
            from app.mail.prospects import ProspectAction
            result = service.preview(principal, ProspectAction(
                action='import_preview', file_id=a.file_id, source_name=a.source_name,
                mapping_hints=hints, same_name_policy=a.same_name_policy,
                existing_policy=a.existing_policy))
        else:
            path = Path(a.file)
            try:
                content = path.read_bytes()
            except OSError as error:
                raise SystemExit(f'读取名单失败：{error}') from None
            result = service.preview_content(
                principal, path.name, content, source_name=a.source_name,
                mapping_hints=hints, same_name_policy=a.same_name_policy,
                existing_policy=a.existing_policy)
        if a.json_out:
            Path(a.json_out).write_text(json.dumps(result, ensure_ascii=False, indent=1,
                                                   default=str), encoding='utf-8')
            result = {key: result.get(key) for key in
                      ('state', 'confirmation_token', 'batch_code', 'expires_at',
                       'message', 'mapping_needed', 'conflicts', 'document_parse')}
            result['json_out'] = a.json_out
    elif a.command == 'import-confirm':
        from app.mail.roster_import import RosterImportService
        result = RosterImportService().confirm(principal, a.token)
    elif a.command == 'import-cancel':
        from app.mail.roster_import import RosterImportService
        result = RosterImportService().cancel(principal, a.token)
    elif a.command == 'import-status':
        from app.db import get_connection
        with get_connection() as conn, conn.cursor() as cur:
            cur.execute('''SELECT batch_code,actor_userid,filename,file_sha256,state,row_count,
                    summary,result,created_at,confirmed_at
                FROM mail_import_batches WHERE batch_code=%s''', (a.batch,))
            batch = cur.fetchone()
            if not batch:
                raise SystemExit('未找到该导入批次；请核对批次编号')
            if batch[1] != principal.userid and not principal.all('crm', 'read'):
                raise SystemExit('无权查看该批次；请使用批次操作者账号或具备CRM读权限的管理员')
            cur.execute('''SELECT state,COUNT(*) FROM mail_import_rows
                WHERE batch_code=%s GROUP BY state ORDER BY state''', (a.batch,))
            rows = cur.fetchall()
        result = {'state': 'import_status', 'batch': {
            'batch_code': batch[0], 'actor': batch[1], 'filename': batch[2],
            'file_sha256': batch[3], 'state': batch[4], 'row_count': batch[5],
            'summary': batch[6], 'result': batch[7],
            'created_at': batch[8], 'confirmed_at': batch[9]},
            'rows': {state: count for state, count in rows}}
    else:
        principal.require('crm', 'write')
        from app.mail.prospects import ProspectService
        result = ProspectService().sync_projection(a.actor, a.limit)
    print(json.dumps(result, ensure_ascii=False, default=str))


if __name__ == '__main__':
    main()
