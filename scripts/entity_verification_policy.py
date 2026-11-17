"""Identity evidence controls escalation; optional backfill fields never veto it."""
def needs_identity_fallback(result):
    if result.get('error'):
        return True
    judgement=result.get('judgement',{})
    if judgement.get('status')!='官网与名称吻合':
        return True
    return any('证据编号' in flag or '状态不合法' in flag for flag in result.get('validation_flags',[]))

if __name__=='__main__':
    assert not needs_identity_fallback({'judgement':{'status':'官网与名称吻合'},'validation_flags':['legal_name未在所引原文中找到，已留空','phone未在所引原文中找到，已留空']})
    assert needs_identity_fallback({'judgement':{'status':'官网与名称吻合'},'validation_flags':['证据编号缺失或无效']})
    assert needs_identity_fallback({'judgement':{'status':'待确认'}})
    assert needs_identity_fallback({'error':'APIConnectionError'})
    print('4 escalation policy checks passed')
