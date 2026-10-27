"""Shared lookup for new scope rows, then the existing batched linked writer."""
import os
import time
from psycopg.rows import dict_row
from app.intelligence.crm_sync import TABLES, build_values, sync_linked_batch, RowSyncError
from app.intelligence.history import guard_new_run
from app.wecom_client import _plain_text_cell_value, send_add_record


def sync_scope_batch(conn, config, row_ids):
    from app.intelligence.cli_reader import read_batch, reserve_requests
    if config.provider != 'cli' or config.table not in TABLES or not 1 <= len(row_ids) <= 50:
        raise ValueError('Scoped writer requires CLI and 1..50 rows')
    reserve_requests(3)
    table, code_column = config.table, TABLES[config.table]
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(f'SELECT * FROM {table} WHERE id = ANY(%s) ORDER BY id', (row_ids,))
        rows = cur.fetchall()
    conn.commit()
    missing = set(row_ids) - {r['id'] for r in rows}
    if missing:
        raise RowSyncError(min(missing), 'Scope source row missing')
    unlinked = [r for r in rows if not r['wecom_record_id']]
    if unlinked:
        codes = [r[code_column] for r in unlinked]
        seen_codes = set()
        for row in unlinked:
            if not row[code_column] or row[code_column] in seen_codes:
                raise RowSyncError(row['id'], 'Missing or duplicate scope business code')
            seen_codes.add(row[code_column])
        existing = read_batch(config, [], codes, {config.fields[code_column]})
        for position, snapshot in enumerate(unlinked):
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(f'SELECT * FROM {table} WHERE id = %s FOR UPDATE', (snapshot['id'],))
                row = cur.fetchone()
                if row is None or row[code_column] != snapshot[code_column]:
                    raise ValueError('Source changed during scope preparation')
                if row['wecom_record_id']:
                    conn.commit()
                    continue
                if table == 'intelligence_runs' and row['run_status'] not in ('success', 'failed'):
                    raise RowSyncError(row['id'], 'Scope contains nonterminal run')
                matches = [r['record_id'] for r in existing
                           if _plain_text_cell_value(r['values'].get(config.fields[code_column])) == row[code_column]]
                if len(matches) > 1:
                    raise RowSyncError(row['id'], 'Duplicate remote scope code')
                if matches:
                    remote_id = matches[0]
                else:
                    if row['sync_create_attempted_at']:
                        raise RowSyncError(row['id'], 'Scope creation outcome unknown; manual reconciliation required')
                    try:
                        guard_new_run(config, row)
                        payload = build_values(row, config.fields, config.types)
                    except ValueError as exc:
                        raise RowSyncError(row['id'], str(exc)) from None
                    cur.execute(f"UPDATE {table} SET sync_create_attempted_at = clock_timestamp(), "
                                "sync_status = 'creating' WHERE id = %s", (row['id'],))
                    conn.commit()
                    if position:
                        time.sleep(max(0, min(60, float(os.getenv('CRM_WRITE_INTERVAL_SECONDS', '2')))))
                    remote_id = send_add_record(config.webhook, payload)
                cur.execute(f"UPDATE {table} SET wecom_record_id = %s, sync_status = 'pending' "
                            f'WHERE id = %s AND {code_column} = %s '
                            "AND (wecom_record_id IS NULL OR wecom_record_id = '' OR wecom_record_id = %s) "
                            f'AND NOT EXISTS (SELECT 1 FROM {table} other WHERE other.wecom_record_id = %s AND other.id <> %s)',
                            (remote_id, row['id'], row[code_column], remote_id, remote_id, row['id']))
                if cur.rowcount != 1:
                    raise RuntimeError('Scope remote link could not be persisted; creation intent retained')
            conn.commit()
    # Returned IDs are durable even if this shared verification is rate limited.
    return sync_linked_batch(conn, config, row_ids)
