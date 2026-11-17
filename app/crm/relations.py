"""Validate parent identity on the same transaction used by CRM writers."""
from app.leads.store import IntakeConflictError


def require_customer_links(cur,customer_id,contact_id=None,opportunity_id=None):
    if contact_id is not None:
        cur.execute('SELECT customer_id FROM contacts WHERE id=%s FOR SHARE',(contact_id,))
        row=cur.fetchone()
        if not row or row[0]!=customer_id:
            raise IntakeConflictError('contact_customer_mismatch','关联联系人不属于本客户或已不可用，本行未保存；请核对联系人所属客户，历史关联请管理员处理')
    if opportunity_id is not None:
        cur.execute('SELECT customer_id,contact_id FROM opportunities WHERE id=%s FOR SHARE',(opportunity_id,))
        row=cur.fetchone()
        if not row or row[0]!=customer_id:
            raise IntakeConflictError('opportunity_customer_mismatch','关联商机不属于本客户或已不可用，本行未保存；请核对商机所属客户')
        if row[1] is not None:require_customer_links(cur,customer_id,row[1])
