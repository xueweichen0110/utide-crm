"""Object-level source performance report (one prospect_id is one object).

A prospect_id is a touch-target object, not a confirmed company entity: if the
same company was imported as two objects it is counted twice. Source groups may
overlap: an object tagged APC and FDA appears in both, while the global line
counts it once. Group numbers must never be added together. Percentages use
mature cohorts only; an immature observation window is shown separately and
never mixed into a rate.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.mail.engagement import business, evidence, excluded, identity, metadata

BEIJING = ZoneInfo('Asia/Shanghai')
DATE_TYPES = ('first_touch', 'reply', 'imported')
UNKNOWN_SOURCE = ''
UNKNOWN_SOURCE_NAME = '来源未知'
METRICS = ('objects', 'contacts', 'sent', 'replies', 'reply_rate', 'failures', 'all')
REPLY_TYPES = ('reply_unreviewed', 'human_reply')

NOTE = ('来源可能重叠，各来源数据不可直接相加；结果表示该来源所含客户的表现，'
        '不代表该来源独立贡献了回复。')
INQUIRY_NOTE = '尚未接入已确认的有效询盘判定；本报告不把普通人工回复当作有效询盘。'


def beijing_window(start_date='', end_date='', now=None):
    """Parse YYYY-MM-DD in Asia/Shanghai; end is exclusive."""
    now = now or datetime.now(BEIJING)
    today = now.astimezone(BEIJING).date()
    if not end_date:
        end_day = today + timedelta(days=1)
    else:
        try:
            end_day = date.fromisoformat(end_date)
        except ValueError as error:
            raise ValueError(f'结束日期格式无效：{end_date}；请使用 YYYY-MM-DD') from error
    if not start_date:
        start_day = end_day - timedelta(days=30)
    else:
        try:
            start_day = date.fromisoformat(start_date)
        except ValueError as error:
            raise ValueError(f'开始日期格式无效：{start_date}；请使用 YYYY-MM-DD') from error
    if start_day >= end_day:
        raise ValueError('开始日期必须早于结束日期；结束日期当天不计入，请用次日作为结束日期')
    if (end_day - start_day).days > 366:
        raise ValueError('查询范围超过 366 天；请缩小日期范围')
    start = datetime.combine(start_day, time.min, BEIJING)
    end = datetime.combine(end_day, time.min, BEIJING)
    return start, end, {'start_date': start_day.isoformat(), 'end_date_exclusive': end_day.isoformat(),
                        'timezone': 'Asia/Shanghai', 'defaulted': not (start_date and end_date)}


def _aware(value, name):
    if value is None or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f'{name}必须带时区，避免跨时区边界把日期算错')
    return value


def _new_bucket():
    return {'objects': set(), 'contacts': set(), 'sent': set(), 'human': set(),
            'human_objects': set(), 'replied_contacts': set(), 'confirmed_contacts': set(),
            'auto': set(), 'auto_objects': set(), 'failure': set(),
            'failure_objects': set(), 'bounced': set(), 'delivered': set(),
            'unconfirmed': set(), 'unverified': 0}


def _add(bucket, contribution):
    for key in ('objects', 'contacts', 'sent', 'human', 'human_objects',
                'replied_contacts', 'confirmed_contacts', 'auto', 'auto_objects',
                'failure', 'failure_objects', 'bounced', 'delivered', 'unconfirmed'):
        bucket[key].update(contribution[key])
    bucket['unverified'] += contribution['unverified']


def _contribution(object_id, result):
    sent = {identity(row) for row in result['outgoing']}
    delivered = {identity(row) for row in result['outgoing']
                 if metadata(row).get('delivery_status') in ('delivered', 'confirmed')}
    human = {identity(row) for row in result['human_rows']}
    auto = {identity(row) for row in result['auto_rows']}
    failure = {identity(row) for row in result['failure_rows']}
    return {'objects': {object_id}, 'contacts': set(result['contacts']), 'sent': sent,
            'human': human, 'human_objects': {object_id} if human else set(),
            'replied_contacts': set(result['replied']),
            'confirmed_contacts': set(result['confirmed']),
            'auto': auto, 'auto_objects': {object_id} if auto else set(),
            'failure': failure, 'failure_objects': {object_id} if failure else set(),
            'bounced': set(result['bounced']), 'delivered': delivered,
            'unconfirmed': sent - delivered, 'unverified': result['unverified']}


def _profile(rows, prospect, date_type, start, end, as_of, observation_days):
    sent = [row for row in rows if row.get('direction') == 'outbound'
            and row.get('event_kind') == 'sent' and business(row) and not excluded(row)]
    first = min((row['sent_at'] for row in sent if row.get('sent_at')), default=None)
    imported = prospect.get('imported_at')
    if date_type == 'reply':
        inbound = [row for row in rows if row.get('direction') == 'inbound'
                   and row.get('received_at') and start <= _aware(row['received_at'], '回复时间') < end]
        # Include all sends so a reply to an older send still matches its reference.
        result = evidence(sent + inbound)
        human = {identity(row) for row in result['human_rows']}
        auto = {identity(row) for row in result['auto_rows']}
        failure = {identity(row) for row in result['failure_rows']}
        if not human and not auto and not failure:
            return None
        contribution = {'objects': {prospect['id']}, 'contacts': set(), 'sent': set(),
                        'human': human, 'human_objects': {prospect['id']} if human else set(),
                        'replied_contacts': set(result['replied']),
                        'confirmed_contacts': set(result['confirmed']),
                        'auto': auto, 'auto_objects': {prospect['id']} if auto else set(),
                        'failure': failure, 'failure_objects': {prospect['id']} if failure else set(),
                        'bounced': set(result['bounced']), 'delivered': set(),
                        'unconfirmed': set(), 'unverified': 0}
        return {'mature': None, 'immature': False, 'contribution': contribution}
    base = first if date_type == 'first_touch' else imported
    if base is None:
        return None
    base = _aware(base, '首次触达时间' if date_type == 'first_touch' else '导入时间')
    if not start <= base < end:
        return None
    deadline = first + timedelta(days=observation_days) if first else None
    mature = bool(deadline and as_of >= deadline)
    window_end = min(as_of, deadline) if deadline else as_of
    window = [row for row in rows
              if row.get('sent_at') and first and first <= row['sent_at'] <= window_end]
    inbound = [row for row in rows if row.get('direction') == 'inbound' and row.get('received_at')
               and first and first <= row['received_at'] <= window_end]
    result = evidence(window + inbound)
    contribution = _contribution(prospect['id'], result)
    if not mature:
        return {'mature': False, 'immature': True, 'contribution': contribution}
    return {'mature': True, 'immature': False, 'contribution': contribution}


def _rate(numerator, denominator, unit, definition):
    return {'numerator': numerator, 'denominator': denominator,
            'value': numerator / denominator if denominator else None,
            'unit': unit, 'definition': definition,
            'note': '无可计算样本' if not denominator else None}


def _metrics(bucket):
    return {
        'human_reply_object_rate': _rate(
            len(bucket['human_objects']), len(bucket['objects']), '对象',
            '观察期内至少收到一封人工回复的对象数 / 已触达对象数（按 prospect_id 去重）；'
            'prospect_id 只是待触达对象，不等于已确认公司主体'),
        'human_reply_contact_rate': _rate(
            len(bucket['confirmed_contacts']), len(bucket['contacts']), '联系人',
            '确认人工回复的联系人数 / 实际发送的去重 To 联系人（排除 Cc 与本人地址）'),
        'non_auto_reply_contact_rate': _rate(
            len(bucket['replied_contacts']), len(bucket['contacts']), '联系人',
            '非自动回复联系人 / 实际发送的去重 To 联系人；仍待业务审核'),
        'hard_bounce_contact_rate': _rate(
            len(bucket['bounced']), len(bucket['contacts']), '联系人',
            '确认硬退信联系人 / 实际发送的去重 To 联系人'),
    }


def _counts(bucket):
    return {'contacted_objects': len(bucket['objects']),
            'contacts': len(bucket['contacts']), 'sent_messages': len(bucket['sent']),
            'submitted_messages': len(bucket['sent']),
            'human_replies': len(bucket['human']),
            'human_reply_objects': len(bucket['human_objects']),
            'confirmed_human_replied_contacts': len(bucket['confirmed_contacts']),
            'non_auto_replied_contacts': len(bucket['replied_contacts']),
            'auto_replies': len(bucket['auto']), 'auto_reply_objects': len(bucket['auto_objects']),
            'failure_notices': len(bucket['failure']),
            'failure_objects': len(bucket['failure_objects']),
            'confirmed_hard_bounce_contacts': len(bucket['bounced']),
            'confirmed_delivered_messages': len(bucket['delivered']),
            'delivery_unconfirmed_messages': len(bucket['unconfirmed']),
            'unverified_address_roles': bucket['unverified']}


def _group(source, roster, all_bucket, mature, immature, date_type):
    data = {'source_id': source['source_id'], 'source_name': source['source_name'],
            'roster_objects': len(roster),
            'contacted_objects': len(all_bucket['objects']),
            'mature_objects': len(mature['objects']),
            'immature_objects': len(immature['objects']),
            **_counts(all_bucket),
            'immature': _counts(immature),
            'valid_inquiries': {'state': 'not_evaluated', 'value': None, 'note': INQUIRY_NOTE}}
    data['metrics'] = None if date_type == 'reply' else _metrics(mature)
    data['note'] = ('按回复日期查询，不计算触达回复率；' if date_type == 'reply' else
                    '比率仅使用观察期已满的成熟对象；未满样本单列。')
    return data


def source_report(rows, prospects, *, date_type='first_touch', start, end, as_of,
                  observation_days=14, source_filter=None, requested_metrics=None):
    start = _aware(start, '开始时间'); end = _aware(end, '结束时间'); as_of = _aware(as_of, '数据截止时间')
    if date_type not in DATE_TYPES:
        raise ValueError('日期口径必须是 first_touch、reply 或 imported')
    if not start < end or type(observation_days) is not int or not 1 <= observation_days <= 365:
        raise ValueError('统计窗口或观察天数无效')
    if as_of < start:
        raise ValueError('数据截止时间早于查询开始时间；请核对系统时间')
    filter_ids = set(source_filter or [])
    prospect_map = {item['id']: item for item in prospects}
    by_prospect = {}
    for row in rows:
        if row.get('prospect_id') is not None:
            by_prospect.setdefault(row['prospect_id'], []).append(row)
    buckets = {}
    rosters = {}
    selected = {}
    for prospect in prospects:
        pid = prospect['id']
        tags = prospect.get('sources') or []
        for source in tags:
            rosters.setdefault(source['source_id'], set()).add(pid)
        if not tags:
            rosters.setdefault(UNKNOWN_SOURCE, set()).add(pid)
        profile = _profile(by_prospect.get(pid, []), prospect, date_type,
                           start, end, as_of, observation_days)
        if not profile:
            continue
        selected[pid] = profile
        contribution = profile['contribution']
        unique_tags = {source['source_id']: source for source in tags}
        groups = list(unique_tags.values()) or [
            {'source_id': UNKNOWN_SOURCE, 'source_name': UNKNOWN_SOURCE_NAME}]
        for source in groups:
            bucket = buckets.setdefault(source['source_id'], {'all': _new_bucket(),
                                                              'mature': _new_bucket(),
                                                              'immature': _new_bucket()})
            _add(bucket['all'], contribution)
            if date_type != 'reply':
                _add(bucket['mature'] if profile['mature'] else bucket['immature'], contribution)
    for source_id in rosters:
        buckets.setdefault(source_id, {'all': _new_bucket(), 'mature': _new_bucket(),
                                       'immature': _new_bucket()})
    names = {}
    for prospect in prospects:
        for source in prospect.get('sources') or []:
            names.setdefault(source['source_id'], source['source_name'])
    if UNKNOWN_SOURCE in rosters:
        names.setdefault(UNKNOWN_SOURCE, UNKNOWN_SOURCE_NAME)
    global_all = _new_bucket(); global_mature = _new_bucket(); global_immature = _new_bucket()
    global_ids = set()
    for pid, profile in selected.items():
        canonical = prospect_map[pid]
        tags = [source['source_id'] for source in canonical.get('sources') or []] or [UNKNOWN_SOURCE]
        if filter_ids and not (set(tags) & filter_ids):
            continue
        if pid not in global_ids:
            global_ids.add(pid)
            _add(global_all, profile['contribution'])
            if date_type != 'reply':
                _add(global_mature if profile['mature'] else global_immature,
                     profile['contribution'])
    groups = []
    for source_id in sorted(buckets):
        if source_id == UNKNOWN_SOURCE:
            continue
        if filter_ids and source_id not in filter_ids:
            continue
        source = {'source_id': source_id,
                  'source_name': names.get(source_id) or (UNKNOWN_SOURCE_NAME if not source_id else source_id)}
        groups.append(_group(source, rosters.get(source_id, set()),
                             buckets[source_id]['all'], buckets[source_id]['mature'],
                             buckets[source_id]['immature'], date_type))
    unknown = None
    if UNKNOWN_SOURCE in buckets and (not filter_ids or UNKNOWN_SOURCE in filter_ids):
        unknown = _group({'source_id': UNKNOWN_SOURCE, 'source_name': UNKNOWN_SOURCE_NAME},
                         rosters.get(UNKNOWN_SOURCE, set()),
                         buckets[UNKNOWN_SOURCE]['all'], buckets[UNKNOWN_SOURCE]['mature'],
                         buckets[UNKNOWN_SOURCE]['immature'], date_type)
    multi = [p['prospect_code'] for p in prospects
             if p['id'] in selected and len(p.get('sources') or []) > 1]
    gaps = [p['prospect_code'] for p in prospects
            if p['id'] in selected and p.get('traceability_gap')]
    global_roster = set()
    for source_id in (filter_ids or set(rosters)):
        global_roster.update(rosters.get(source_id, set()))
    global_group = _group({'source_id': '__all__',
                           'source_name': '全局（所选来源并集，按对象去重）'},
                          global_roster, global_all, global_mature, global_immature, date_type)
    return {
        'date_type': date_type, 'date_range': {'start': start.isoformat(), 'end_exclusive': end.isoformat()},
        'observation_days': observation_days, 'data_as_of': as_of.isoformat(),
        'sources': groups, 'unknown_source': unknown, 'global': global_group,
        'source_overlap': {'multi_source_objects': len(multi),
                           'prospect_codes': multi[:50],
                           'note': '同一待触达对象可带多个来源标签并进入多个来源组；'
                                   '全局按 prospect_id 去重，不能把分组数字相加。'},
        'subject_identity': {
            'dedup_key': 'prospect_id',
            'state': 'not_verified',
            'note': ('统计单位是待触达对象（prospect_id），不是已确认的公司主体。'
                     '同一公司若被拆成两个对象，仍会各计一次；只有导入时归一化公司名称相同、'
                     '经确认复用同一对象，才可能合并。已核实联系人与来源原记录ID只是追溯依据，'
                     '不能单独证明主体已确认；本报告不按名称相似、域名或联系人自动合并主体。'),
            'object_count': len(global_ids),
        },
        'traceability_gaps': {
            'objects': len(gaps), 'prospect_codes': gaps[:50],
            'note': ('追溯依据不足：既无已核实联系人，也无来源原记录ID。该标记只说明追溯材料不足，'
                     '不代表主体已确认，也不代表主体未确认；需人工核对主体关联，'
                     '不得仅凭联系人或来源ID认定同一公司。')},
        'immature': {'objects': len(global_immature['objects']),
                     'sent_messages': len(global_immature['sent']),
                     'human_replies': len(global_immature['human']),
                     'note': '观察期未满，不与成熟样本混算比率。'},
        'data_quality': {'linked_mail_rows': len(rows),
                         'unverified_address_roles': global_all['unverified'],
                         'unlinked_messages_excluded': True,
                         'note': '仅统计已关联待触达对象的业务邮件；未关联记录不计入，需另行核对。'},
        'data_freshness': {'mode': 'computed_on_request',
                           'note': '无统计缓存；后补来源或关联变化会在下次查询生效，并记录本次数据截止时间。'},
        'valid_inquiries': {'state': 'not_evaluated', 'value': None, 'note': INQUIRY_NOTE},
        'requested_metrics': list(requested_metrics or []),
        'requested_sources_not_found': sorted(filter_ids - set(rosters)),
        'note': NOTE,
        'definitions': {
            'objects': '统计单位是待触达对象（按 prospect_id 去重），不是已确认公司数；'
                       '同一公司若未在导入时复用同一对象，会分别计数。',
            'roster_objects': '该来源标签下、当前权限可见的待触达对象数（按 prospect_id 去重），含未触达。',
            'contacted_objects': '所选日期口径内进入样本且有业务外发的待触达对象数（按 prospect_id 去重）。',
            'contacts': '窗口内实际发送的去重 To 联系人；排除 Cc、本人地址；历史无地址头证据计入未验证。',
            'sent_messages': '窗口内业务外发邮件数；按 (身份,邮箱,逻辑键/Message-ID,方向) 去重。',
            'submitted_messages': '已提交并发送的外发邮件数；SMTP accepted 不等于确认送达。',
            'human_replies': '窗口内人工回复邮件数；按回复邮件身份去重；不含自动回复与退信。',
            'human_reply_objects': '窗口内至少收到一封人工回复的待触达对象数。',
            'confirmed_delivered_messages': '仅有明确投递确认的邮件；SMTP accepted 不计入。',
            'delivery_unconfirmed_messages': '已发送但无明确投递确认的邮件；不宣称已送达。',
            'observation_window': f'首次触达后 {observation_days} 天；观察期未满单列。',
        },
        'message': ('开发效果只能作为初步观察；统计单位为对象而非已确认公司，小样本不降低客户等级、'
                    '不修改评分规则，也不宣称来源无效。'),
    }
