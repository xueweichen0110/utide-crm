"""Existing combined CRM intake transaction; retained SQL, ownership and audit.

This is the compatibility executor, not the new preview/confirmation contract.
"""
from fastapi import HTTPException
import logging
from app import access_control as acl
from app.crm.models import ActorInput, SalesIntake
from app.crm.customers import write_customer
from app.crm.contacts import write_contact
from app.crm.opportunities import write_opportunity
from app.crm.activities import write_activity

LOG = logging.getLogger(__name__)


def execute_intake(data: SalesIntake, principal, request_id, connection_factory):
    principal.scope('crm', 'write')
    data.actor = ActorInput(wecom_userid=principal.salesperson_id or principal.userid,
                            display_name=principal.display_name)
    data.activity.salesperson = principal.display_name

    try:
        with connection_factory() as conn:
            with conn.cursor() as cur:

                customer_id, customer_created = write_customer(cur, data, principal)
                contact_id, contact_created = write_contact(cur, data, customer_id)
                opportunity_id, opportunity_created = write_opportunity(cur, data, customer_id, contact_id)
                activity_id = write_activity(cur, data, customer_id, contact_id, opportunity_id)

            acl.audit(principal.userid, 'crm', 'sales_intake', 'success',
                      request_id, conn=conn)
            conn.commit()

        return {
            "status": "success",

            "customer": {
                "id": customer_id,
                "created": customer_created
            },

            "contact": {
                "id": contact_id,
                "created": contact_created
            } if data.contact else None,

            "opportunity": {
                "id": opportunity_id,
                "created": opportunity_created
            } if data.opportunity else None,

            "activity": {
                "id": activity_id,
                "created": True
            }
        }

    except HTTPException:
        raise
    except Exception as error:
        # Raw database/transport errors may include credentials or customer data.
        LOG.error('crm_intake_failed request_id=%s error_type=%s',
                  request_id, type(error).__name__)
        raise HTTPException(
            status_code=500,
            detail=f"本次客户及关联资料录入结果暂时无法确认，请勿重复提交；请联系管理员核对，并提供请求编号：{request_id}"
        )
