"""Administrator read-only diagnosis of one test draft; never saves or sends."""
import argparse
import ast
import hashlib
import json
from email import policy
from email.parser import BytesParser
from pathlib import Path


def simulate(raw, old, proposed, recovered=False):
    from app.mail import draft_html
    from app.mail.draft_recovery import parse_live

    # Only literal error messages from the deployed mapper may leave this process.
    tree = ast.parse(Path(draft_html.__file__).read_text(encoding='utf-8-sig'))
    reasons = {node.args[0].value for node in ast.walk(tree)
               if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
               and node.func.id == 'ValueError' and node.args
               and isinstance(node.args[0], ast.Constant)
               and isinstance(node.args[0].value, str)}
    message = BytesParser(policy=policy.default).parsebytes(raw)
    report = {'mime_types': [p.get_content_type() for p in message.walk()],
              'raw_bytes': len(raw), 'stage': 'parse_live',
              'mapper_sha256': hashlib.sha256(Path(draft_html.__file__).read_bytes()).hexdigest()}
    try:
        live = parse_live(raw, old, recovered=recovered)
        body, html = live['payload']['body'], live['html_body']
        report.update(plain_characters=len(body), plain_lines=len(body.splitlines()),
                      html_characters=len(html) if html is not None else 0,
                      proposed_lines=len(proposed.splitlines()), stage='update_html')
        if html is not None:
            draft_html.update_html(html, body, proposed)
        report.update(simulation_allowed=True, stage='complete')
    except Exception as error:
        report.update(simulation_allowed=False, error_type=type(error).__name__,
                      reason=str(error) if str(error) in reasons else 'not_exported',
                      error_code=getattr(error, 'code', None))
    return report


def main():
    import uuid
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--draft-id', required=True, type=uuid.UUID)
    parser.add_argument('--proposed-file', required=True, type=Path,
                        help='UTF-8 complete proposed body, read locally; never printed')
    args = parser.parse_args()
    from app.db import get_connection
    from app.access_control import load_principal
    from app.mail.pilot import PilotService, exact_draft_candidates, quote_folder, DraftConflict

    box = None
    stage = 'database'
    try:
        proposed = args.proposed_file.read_text(encoding='utf-8-sig')
        if len(proposed) > 30000:
            raise ValueError('proposed_body_too_large')
        with get_connection() as conn:
            conn.execute('SET TRANSACTION READ ONLY')
            conn.execute("SET LOCAL statement_timeout='10s'")
            if conn.execute('SELECT current_database()').fetchone()[0] != 'utide_test':
                raise ValueError('test_database_required')
            row = conn.execute('SELECT actor_userid FROM mail_pilot_actions WHERE id=%s',
                               (str(args.draft_id),)).fetchone()
        if not row:
            raise ValueError('draft_not_found')
        stage = 'authorize'
        principal = load_principal(row[0])
        pilot = PilotService()
        address = pilot.authorize(principal, 'read')
        old = pilot.store.draft(principal, address, str(args.draft_id))
        stage = 'readonly_mailbox'
        box, folder = pilot.connector(principal.userid)
        if box.select(quote_folder(folder), readonly=True)[0] != 'OK':
            raise ValueError('readonly_select_failed')
        recovered = False
        try:
            _, raw = exact_draft_candidates(box, old)
        except DraftConflict as error:
            if error.code != 'draft_not_found':
                raise
            stage = 'readonly_identity_recovery'
            from app.mail.draft_recovery import recover_snapshot, _fetch
            snapshot = recover_snapshot(box, old)
            raw = _fetch(box, snapshot['uid'].encode('ascii'))
            # Recovery has verified identity/uniqueness; freeze the second read too.
            if hashlib.sha256(raw.replace(b'\r\n', b'\n')).hexdigest() != snapshot['raw_hash']:
                raise ValueError('draft_changed_during_diagnosis')
            recovered = True
        report = simulate(raw, old, proposed, recovered=recovered)
        report['identity_recovered'] = recovered
        print(json.dumps(dict(report, read_only=True, smtp_attempted=False,
                              business_write_performed=False), ensure_ascii=False, indent=2))
    except Exception as error:
        print(json.dumps({'stage': stage, 'error_type': type(error).__name__,
                          'error_code': getattr(error, 'code', None),
                          'read_only': True, 'smtp_attempted': False}, ensure_ascii=False))
        raise SystemExit(1)
    finally:
        if box:
            try:
                box.logout()
            except Exception:
                pass


if __name__ == '__main__':
    main()
