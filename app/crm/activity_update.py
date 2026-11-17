"""Existing activity updates share intake confirmation and preserve record identity."""
import hashlib
import json
from datetime import date, datetime
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator


class ActivityUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: int = Field(ge=1)
    next_action: str | None = None
    next_followup_date: date | None = None
    append_notes: str | None = None
    activity_date: datetime | None = None
    activity_type: str | None = None
    channel: str | None = None
    raw_text: str | None = None
    ai_summary: str | None = None
    customer_request: str | None = None
    product_name: str | None = None
    subject: str | None = None
    is_effective: bool | None = None

    @model_validator(mode='after')
    def has_changes(self):
        changes=self.model_dump(exclude_unset=True,exclude={'id'},exclude_none=True)
        if self.activity_date is not None and self.activity_date.tzinfo is None:
            raise ValueError('活动日期需要明确时区')
        if any(isinstance(value,str) and not value.strip() for value in changes.values()):
            raise ValueError('补录字段不能是空文本；空白请省略')
        if not changes:
            raise ValueError('请提供下一步动作、跟进日期或追加备注')
        return self


def inspect_update(cur, principal, customer_id, update):
    cur.execute("""SELECT a.customer_id,a.salesperson_userid,c.salesperson_userid,
        a.next_action,a.next_followup_date,a.notes,a.updated_at,row_to_json(a)
        FROM sales_activities a JOIN customers c ON c.id=a.customer_id
        WHERE a.id=%s FOR UPDATE OF a,c""", (update.id,))
    row = cur.fetchone()
    if not row:
        raise HTTPException(404, '未找到销售活动')
    if row[0] != customer_id:
        raise ValueError('销售活动不属于指定客户，请核对活动编号和客户编号')
    principal.require('crm', 'write', row[1])
    principal.require('crm', 'write', row[2])
    return row


def snapshot_update(cur, principal, customer_id, update, diagnostics):
    row = inspect_update(cur, principal, customer_id, update)
    notes = row[5] or ''
    addition = (update.append_notes or '').strip()
    if addition and addition not in notes:
        notes = notes.rstrip() + ('\n' if notes.strip() else '') + addition
    after = dict(next_action=update.next_action if update.next_action is not None else row[3],
                 next_followup_date=update.next_followup_date if update.next_followup_date is not None else row[4],
                 notes=notes)
    existing=row[7] if len(row)>7 else {}
    for field,value in update.model_dump(exclude_unset=True,exclude_none=True,exclude={'id','append_notes','next_action','next_followup_date'}).items():
        after[field]=value
    before=dict(next_action=row[3],next_followup_date=row[4],notes=row[5])
    before.update({field:existing.get(field) for field in after if field not in before})
    diagnostics['activity_update'] = dict(id=update.id,
        before=before, after=after)
    return hashlib.sha256(json.dumps(row, default=str).encode()).hexdigest()


def apply_update(cur, principal, payload):
    diagnostics = {}
    snapshot_update(cur, principal, payload.customer_id, payload.activity_update, diagnostics)
    after = diagnostics['activity_update']['after']
    # Keys originate exclusively from the validated update model.
    assignments=','.join(field+'=%s' for field in after)
    cur.execute('UPDATE sales_activities SET '+assignments+
        ",updated_at=NOW(),sync_status='pending' WHERE id=%s",
        (*after.values(),payload.activity_update.id))
    return {'customer': {'id': payload.customer_id, 'created': False},
            'activity': {'id': payload.activity_update.id, 'created': False}}
