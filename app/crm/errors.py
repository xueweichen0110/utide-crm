"""Bounded, actionable CRM errors without exposing submitted values or internals."""
from fastapi import HTTPException
from pydantic import ValidationError
from app.leads.store import IntakeConflictError
from app.crm.identity_review import IdentityReviewError


def intake_error_message(error):
    if isinstance(error,IdentityReviewError):return str(error)[:200]
    if isinstance(error,IntakeConflictError):return str(error)[:120]
    if isinstance(error,ValidationError):
        errors=error.errors(include_input=False,include_url=False)
        errors.sort(key=lambda item:(item['type']!='missing',str(item['loc'])))
        first=errors[0]
        field='.'.join(map(str,first['loc']))
        labels={'customer.customer_name':'客户名称','contact.contact_name':'联系人姓名','activity.raw_text':'销售活动内容','customer_id':'已有客户编号','customer.status':'客户状态'}
        label=labels.get(field,field)
        if first['type']=='missing':text='缺少'+label+'，请补充后重新预览'
        elif first['type'] in ('string_type','int_parsing','int_type','date_from_datetime_parsing','float_parsing'):
            text=label+'格式不正确，请修正后重新预览'
        else:text=(label+'：' if label else '')+first['msg']
        return text[:120]
    if isinstance(error,HTTPException):return '当前账号无权录入，或关联对象不可用；请核对CRM权限和客户编号'
    known={'已有客户，请明确选择已有客户编号重新预览':'已有匹配客户：请在「客户查询」搜索公司名，选择已有客户编号补充资料；查不到请管理员核对，不要重复新建',
           '主体核实凭据须附对应版本，请使用核实工具返回的完整资料重新预览':'主体核实资料不完整，请使用核实工具返回的完整资料重新预览',
           '主体核实建议已变化，请重新查看并预览':'主体核实建议已变化，旧预览不能录入；请重新查看并预览',
           '主体核实凭据只能用于对应的新增客户预览':'主体核实结果与本次录入对象不一致，请重新预览',
           '请求编号对应的资料不同或属于旧预览，请查看原批次后重新预览':'该请求已有不同资料或旧版本预览，请先查询原批次结果，再重新预览',
           '没有联系人，请明确选择只录公司后再执行':'没有联系人，请明确选择「只录公司」后再执行',
           '预览过期，请重新核对':'预览已过期，请重新预览并确认',
           '关联资料已变化，请重新预览':'关联资料已变化，请重新预览并确认',
           '疑似重复客户，请查询公司名后选择已有客户编号；查不到请管理员核对':'疑似重复：请在「客户查询」搜索本行公司名，核实已有客户编号后重新预览；查不到请管理员核对',
           '查重服务暂不可用，请稍后重新预览；不是资料填写错误':'暂时无法完成重复检查，本行未录入；请稍后重试，持续失败请联系管理员；无需修改客户资料',
           '疑似重复或查重不可用，请先核对，不可放宽录入':'查重未通过，请重新预览获取重复候选或服务失败的具体原因'}
    return known.get(str(error),'录入资料或确认范围不符合要求，请核对字段、客户编号及当前预览')


def intake_error_code(error):
    text=str(error)
    if '疑似重复客户' in text:return 'possible_duplicate'
    if '已有客户，请明确' in text:return 'existing_customer'
    if '查重服务暂不可用' in text:return 'duplicate_lookup_unavailable'
    if '预览过期' in text:return 'preview_expired'
    if '关联资料已变化' in text:return 'related_data_changed'
    if isinstance(error,HTTPException):return 'permission_or_target_unavailable'
    if isinstance(error,IntakeConflictError):return error.code
    return 'invalid_intake'
