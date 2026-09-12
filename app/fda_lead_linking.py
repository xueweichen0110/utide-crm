"""Conservative FDA entity linking; remote sheet is authoritative for links."""
import re
import unicodedata
from psycopg.rows import dict_row


class LinkValidationError(ValueError):
    """Safe, application-generated diagnostic without transport details."""


def normalize_company_name(value):
    # Keep suffixes, DBA names, city qualifiers, accents and token boundaries.
    value = unicodedata.normalize('NFKC', value or '').casefold()
    value = value.replace('’', "'")
    value = re.sub(r'(?<=\w)[.,](?=\s|$)', '', value)
    return ' '.join(value.split())


def link_ids(value):
    if value is None:
        return []
    if not isinstance(value, list) or any(
        not isinstance(item, dict) or not item.get('record_id') for item in value
    ):
        raise LinkValidationError('Unexpected relation cell format; refusing to overwrite')
    return sorted({item['record_id'] for item in value})


def choose_company(name, records, name_field, text_cell):
    key = normalize_company_name(name)
    if not key or not any(c.isalnum() for c in key):
        raise LinkValidationError('Empty company name')
    matches = [r for r in records if normalize_company_name(
        text_cell(r.get('values', {}).get(name_field))) == key]
    if len(matches) > 1:
        raise LinkValidationError('Ambiguous company name; manual review required')
    return matches[0] if matches else None


def run(conn, *, config, limit=1, facility_id=None, apply=False):
    from app.sync_engine import build_wecom_values
    from app.wecom_client import (list_smartsheet_records, _plain_text_cell_value,
                                  send_add_record, send_update_record)
    from app.mappings.lead_screening_results import LEAD_SCREENING_FIELD_MAP as lm
    from app.mappings.lead_screening_results import LEAD_SCREENING_FIELD_TYPES as lt
    from app.mappings.fda_503b_facilities import FDA_503B_FIELD_MAP as fm
    from app.mappings.fda_503b_facilities import FDA_503B_FIELD_TYPES as ft

    if limit is not None and limit < 1:
        raise LinkValidationError('limit must be positive')
    for key in ('fda_record_ids', 'contact_name', 'contact_phone'):
        if not lm.get(key):
            raise LinkValidationError('Missing screening mapping: ' + key)
    for key in ('ai_lead_record_ids', 'entered_ai_screening'):
        if not fm.get(key):
            raise LinkValidationError('Missing FDA mapping: ' + key)
    source_field = lm.get('contact_source_url')

    # Session lock spans commits and remote writes; a second linking run fails closed.
    with conn.cursor() as cur:
        cur.execute('SELECT pg_try_advisory_lock(503, 503)')
        if not cur.fetchone()[0]:
            raise LinkValidationError('Another FDA linking run is active')
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM fda_503b_facilities WHERE (%s::bigint IS NULL OR id=%s) ORDER BY id LIMIT %s',
                        (facility_id, facility_id, limit))
            facilities = cur.fetchall()
        conn.commit()
        def read(sheet):
            return list_smartsheet_records(**config[sheet])
        leads = read('leads')
        fda = {r['record_id']: r for r in read('fda')}
        report = []
        for facility in facilities:
            fid = facility['id']
            rid = facility.get('wecom_record_id')
            if not rid or rid not in fda:
                report.append({'facility_id': fid, 'action': 'blocked', 'reason': 'FDA record not synced or absent'})
                continue
            try:
                lead = choose_company(facility['facility_name'], leads, lm['company_name'], _plain_text_cell_value)
                old = link_ids(fda[rid].get('values', {}).get(fm['ai_lead_record_ids']))
                if old and (not lead or old != [lead['record_id']]):
                    raise LinkValidationError('Existing FDA link conflicts with name match')
                if not apply:
                    report.append({'facility_id': fid, 'action': 'link' if lead else 'create',
                                   'company_name': facility['facility_name']})
                    continue
                # Durable intent before add: uncertain POST outcome must never auto-add again.
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute('SELECT * FROM fda_503b_lead_links WHERE facility_id=%s', (fid,))
                    journal = cur.fetchone()
                if journal and journal['lead_record_id']:
                    if not lead or lead['record_id'] != journal['lead_record_id']:
                        raise LinkValidationError('Saved lead differs from live sheet; manual review required')
                if not lead:
                    if journal:
                        raise LinkValidationError('Prior create outcome uncertain; reconcile live sheet before retry')
                    # Unsynced local leads cannot be safely ignored.
                    with conn.cursor(row_factory=dict_row) as cur:
                        cur.execute('SELECT company_name FROM lead_screening_results WHERE wecom_record_id IS NULL')
                        pending = cur.fetchall()
                    if any(normalize_company_name(r['company_name']) == normalize_company_name(facility['facility_name']) for r in pending):
                        raise LinkValidationError('Matching local lead pending sync; sync it first')
                    if not facility.get('source_url'):
                        raise LinkValidationError('Missing FDA source URL')
                    payload = {'company_name': facility['facility_name'], 'source': 'FDA 503B',
                               'contact_source_url': facility['source_url'],
                               'contact_name': facility.get('contact_name'),
                               'contact_phone': facility.get('contact_phone')}
                    if not source_field:
                        payload.pop('contact_source_url')
                        payload['source'] = 'FDA 503B\n' + facility['source_url']
                    fields = {k: lm[k] for k in payload}
                    values = build_wecom_values(payload, fields, lt)
                    with conn.cursor() as cur:
                        cur.execute("INSERT INTO fda_503b_lead_links(facility_id, normalized_name, status) VALUES (%s,%s,'create_started')",
                                    (fid, normalize_company_name(facility['facility_name'])))
                    conn.commit()
                    lead_id = send_add_record(config['lead_webhook'], values)
                    lead = {'record_id': lead_id, 'values': values}
                    leads.append(lead)
                lead_id = lead['record_id']
                with conn.cursor() as cur:
                    cur.execute("""INSERT INTO fda_503b_lead_links(facility_id, normalized_name, lead_record_id, status)
                        VALUES (%s,%s,%s,'link_pending') ON CONFLICT(facility_id) DO UPDATE
                        SET lead_record_id=EXCLUDED.lead_record_id, status='link_pending', updated_at=now()""",
                        (fid, normalize_company_name(facility['facility_name']), lead_id))
                conn.commit()
                # Re-read before read/merge/write to retain manual and other facility links.
                fresh = {r['record_id']: r for r in read('leads')}
                lead = fresh[lead_id]
                merged = sorted(set(link_ids(lead.get('values', {}).get(lm['fda_record_ids']))) | {rid})
                send_update_record(config['lead_webhook'], lead_id, build_wecom_values(
                    {'fda_record_ids': merged}, {'fda_record_ids': lm['fda_record_ids']}, lt))
                current_fda = {r['record_id']: r for r in read('fda')}[rid]
                current_links = link_ids(current_fda.get('values', {}).get(fm['ai_lead_record_ids']))
                if current_links and current_links != [lead_id]:
                    raise LinkValidationError('FDA relation changed concurrently; manual review required')
                send_update_record(config['fda_webhook'], rid, build_wecom_values(
                    {'ai_lead_record_ids': [lead_id], 'entered_ai_screening': True},
                    {k: fm[k] for k in ('ai_lead_record_ids', 'entered_ai_screening')}, ft))
                with conn.cursor() as cur:
                    cur.execute("UPDATE fda_503b_lead_links SET status='linked', updated_at=now() WHERE facility_id=%s", (fid,))
                    cur.execute('UPDATE fda_503b_facilities SET ai_lead_record_id=%s, entered_ai_screening=TRUE WHERE id=%s', (lead_id, fid))
                conn.commit()
                report.append({'facility_id': fid, 'action': 'linked', 'lead_record_id': lead_id})
            except Exception as exc:
                conn.rollback()
                # Do not serialize requests exceptions: their text can contain webhook secrets.
                report.append({'facility_id': fid, 'action': 'blocked', 'error_type': type(exc).__name__,
                               'reason': str(exc) if isinstance(exc, LinkValidationError) else 'Operation failed; reconcile and retry'})
                if apply:
                    break  # An uncertain write must stop the entire batch.
        return report
    finally:
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute('SELECT pg_advisory_unlock(503, 503)')
        conn.commit()
