"""Source label normalization for the prospect workbench.

Display names and stable internal ids are separate. Aliases are configured, not
inferred; unknown sources stay unknown and are never guessed.
"""
from __future__ import annotations

import json
import os
import re

UNKNOWN_ID = ''
UNKNOWN_NAME = '来源未知'
_ALIAS_ENV = 'UTIDE_MAIL_PROSPECT_SOURCE_ALIASES_JSON'
_SPLIT = re.compile(r'[\s_\-./]+')


def normalize_source(value):
    """Fold case, spaces and common punctuation for stable grouping."""
    return _SPLIT.sub('', str(value or '').strip().casefold())


def source_aliases():
    raw = os.getenv(_ALIAS_ENV) or '{}'
    try:
        data = json.loads(raw)
    except ValueError:
        raise ValueError(f'{_ALIAS_ENV} 不是合法JSON；请配置来源别名，例如 '
                         '{"APC":"apc","FDA CDER":"fda"}') from None
    if not isinstance(data, dict):
        raise ValueError(f'{_ALIAS_ENV} 必须是对象：键为来源名称或编号，值为稳定来源ID')
    result = {}
    for key, value in data.items():
        normalized = normalize_source(key)
        if not normalized:
            continue
        if isinstance(value, str):
            result[normalized] = {'id': normalize_source(value) or value.strip().casefold(),
                                  'name': value.strip()}
        elif isinstance(value, dict) and isinstance(value.get('id'), str):
            result[normalized] = {'id': normalize_source(value['id']) or value['id'].strip().casefold(),
                                  'name': str(value.get('name') or value['id']).strip()}
        else:
            raise ValueError(f'{_ALIAS_ENV} 的“{key}”必须映射为来源ID文本或 {{"id","name"}}')
    return result


def canonical_source(source_id='', source_name='', aliases=None):
    """Return {'source_id','source_name'}; empty stays '来源未知'."""
    raw_id = str(source_id or '').strip()
    raw_name = str(source_name or '').strip()
    key = normalize_source(raw_id or raw_name)
    if not key or raw_id in ('来源未知', '未知') or raw_name in ('来源未知', '未知'):
        return {'source_id': UNKNOWN_ID, 'source_name': UNKNOWN_NAME}
    aliases = aliases if aliases is not None else source_aliases()
    entry = aliases.get(key) or aliases.get(normalize_source(raw_name))
    if entry:
        return {'source_id': entry['id'], 'source_name': entry.get('name') or raw_name or raw_id}
    return {'source_id': key, 'source_name': raw_name or raw_id}


def canonical_sources(rows, aliases=None):
    """Canonicalize stored source rows; duplicate labels collapse for reporting."""
    aliases = aliases if aliases is not None else source_aliases()
    result = {}
    for row in rows or []:
        source = canonical_source(row.get('source_id'), row.get('source_name'), aliases)
        if not source['source_id']:
            continue
        current = result.get(source['source_id'])
        imported = row.get('imported_at')
        if not current:
            result[source['source_id']] = {'source_id': source['source_id'],
                                           'source_name': source['source_name'],
                                           'imported_at': imported}
        elif imported and (not current['imported_at'] or imported < current['imported_at']):
            current['imported_at'] = imported
    return list(result.values())
