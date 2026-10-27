from datetime import date
import os
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from app.mail import setup as mail_setup
from fastapi.responses import HTMLResponse, JSONResponse
from app import access_control as acl
from pydantic import BaseModel

from app.agent.service import LocalAgentService
from app.db import get_connection


app = FastAPI(
    title="Utide CRM API",
    version="0.1.0"
)

local_agent = LocalAgentService()
@app.middleware("http")
async def enforce_identity(request: Request, call_next):
    if not request.url.path.startswith('/api/'):
        return await call_next(request)
    outcome = 'error'
    try:
        request.state.principal = await acl.authenticate(request)
        acl.reject_identity_parameters(dict(request.query_params))
        if request.method in ('POST','PUT','PATCH'):
            import json
            try:
                if request.url.path in ('/api/agent/mail-batches/upload','/api/agent/exhibitors/upload'):
                    chunks=[]
                    size=0
                    async for chunk in request.stream():
                        size+=len(chunk)
                        if size>12*1024*1024: raise HTTPException(413,'文件过大')
                        chunks.append(chunk)
                    request._body=b''.join(chunks)
                body = json.loads(await request.body())
            except (ValueError, UnicodeDecodeError):
                raise HTTPException(400, '无效JSON请求')
            acl.reject_identity_parameters(body)
        response = await call_next(request)
        outcome = str(response.status_code)
        return response
    except HTTPException as exc:
        outcome = str(exc.status_code)
        return JSONResponse({'detail': exc.detail}, status_code=exc.status_code)
    except Exception:
        outcome = '503'
        return JSONResponse({'detail': '权限服务暂不可用'}, status_code=503)
    finally:
        # Store metadata only; never bodies, mail contents, credentials or signatures.
        acl.audit(getattr(request.state,'audit_actor',None), request.url.path,
                  request.method, outcome, getattr(request.state,'request_id','unknown'))



class AgentChatInput(BaseModel):
    message: str = ""
    confirmation_token: Optional[str] = None
    actor_userid: Optional[str] = None
    chat_type: Optional[str] = None
    mail_action: Optional[dict] = None
    lead_action: Optional[dict] = None
    mail_batch_action: Optional[dict] = None
    research_action: Optional[dict] = None


@app.get("/agent", response_class=HTMLResponse)
def local_agent_page():
    return '<html lang="zh-CN"><meta charset="utf-8"><p>CRM 操作已启用用户隔离，请在企业微信私聊机器人使用。</p></html>'


def save_grant(request):
    """Channel-issued, bridge-signed intent. Missing or invalid means: keep the review flow."""
    try:
        from app.mail.auto_save import verify_save_grant
        return verify_save_grant(request.headers, getattr(request.state, 'audit_actor', None))
    except Exception:
        return None


@app.post("/api/agent/chat")
def local_agent_chat(data: AgentChatInput, request: Request):
    data.actor_userid = request.state.principal.userid
    grant = save_grant(request)
    data.chat_type = 'single' 
    actions=sum(v is not None for v in (data.mail_action,data.lead_action,data.mail_batch_action,data.research_action))
    if actions>1 or (actions and (data.confirmation_token or data.message.strip())):
        return {'type':'error','message':'邮件批次、线索、单封邮件、自由文本及确认必须分开提交。'}
    if data.research_action is not None:
        from psycopg.errors import UndefinedTable
        try:
            if data.research_action.get('action') in ('company_start','company_status'):
                from app.company_research import handle_company_research
                return handle_company_research(request.state.principal,data.research_action)
            from app.mail.research import handle_research
            return handle_research(request.state.principal,data.research_action)
        except HTTPException:
            raise
        except UndefinedTable:
            return JSONResponse({'type':'error','error_code':'research_schema_missing','message':'公司调查数据库尚未完成迁移，请联系管理员；不要改用浏览器重试。'},status_code=503)
        except ValueError:
            return {'type':'error','message':'调查请求无效，请核对公司名称、官网或本人任务。'}
    from app.mail.pilot import PilotService, pilot_users
    if data.mail_batch_action is not None or (data.confirmation_token or '').startswith('mb.'):
        from app.mail.batch import BatchService
        try:
            service=BatchService()
            if data.confirmation_token:
                if data.message.strip(): raise ValueError('确认与自由文本必须分开提交。')
                return service.confirm(request.state.principal,data.confirmation_token)
            return service.handle(request.state.principal,data.mail_batch_action,grant=grant)
        except HTTPException:
            raise
        except ValueError:
            return {'type':'error','message':'邮件批次请求无效、审核已过期或内容/权限发生变化，请查看批次后重新审核。'}
    if data.lead_action is not None or (data.confirmation_token or '').startswith('lc.'):
        from app.leads.service import LeadService
        try:
            if data.mail_action is not None or data.message.strip():
                raise ValueError('线索、邮件和自由文本必须分开提交。')
            service = LeadService()
            if data.confirmation_token:
                if data.lead_action is not None or not data.confirmation_token.startswith('lc.'):
                    raise ValueError('确认与动作必须分开。')
                return service.confirm(request.state.principal,data.confirmation_token)
            return service.handle(request.state.principal,data.lead_action)
        except HTTPException:
            raise
        except ValueError:
            return {'type':'error','message':'线索请求无效、资料变化或存在冲突，请核对后重新审核。'}
    if data.mail_action is not None or (data.confirmation_token or '').startswith('mp.'):
        try:
            pilot = PilotService()
            if data.confirmation_token:
                if data.mail_action is not None or data.message.strip():
                    raise ValueError('确认与内容修改必须分开提交；修改后需要重新审核。')
                result = pilot.confirm(request.state.principal, data.confirmation_token)
            elif grant and grant.get('intent') == 'save' and (data.mail_action or {}).get('action') == 'draft':
                # Channel-verified request: generate/modify means save to the user's own drafts.
                result = pilot.save_reviewed(request.state.principal, data.mail_action, grant=grant)
            elif grant and grant.get('intent') == 'no_save' and (data.mail_action or {}).get('action') == 'draft':
                result = pilot.preview_only(request.state.principal, data.mail_action, grant=grant)
            else:
                if data.message.strip():
                    raise ValueError('结构化邮箱动作与聊天修改必须分开提交。')
                if (data.mail_action or {}).get('action')=='draft_read':
                    result = pilot.handle(request.state.principal,data.mail_action,grant=grant)
                else:result = pilot.handle(request.state.principal, data.mail_action)
            local_agent.repository.audit(data.actor_userid, 'mail_pilot', result['type'])
            return result
        except HTTPException:
            raise
        except ValueError:
            return {'type':'error','message':'邮箱请求无效、内容发生冲突或配置未就绪，请核对草稿/邮箱状态与输入。'}
    if data.actor_userid in pilot_users() and data.message.strip() in {'我的邮箱','邮箱状态','查看我的邮件','同步我的邮箱'}:
        action = {'我的邮箱':'status','邮箱状态':'status','查看我的邮件':'list','同步我的邮箱':'sync'}[data.message.strip()]
        return PilotService().handle(request.state.principal, {'action': action})
    if data.actor_userid and data.chat_type == 'group' and any(w in data.message for w in ('参展商','名单')):
        return {'type':'forbidden','message':'参展商名单及联系人结果请在机器人私聊中查看。'}
    if data.message.strip() in {'配置我的邮箱', '设置我的邮件签名', '查看我的邮箱连接状态'}:
        if data.message.strip() != '查看我的邮箱连接状态':
            return {'type':'result','message':'邮箱由管理员在服务器终端绑定。签名请在原邮箱自行填写，机器人不管理签名。'}
        # Only trusted local bot transport can issue identity-bound invitations.
        if data.chat_type != 'single':
            return {'type': 'forbidden', 'message': '邮箱配置只能在机器人私聊中操作，请勿在群聊发送授权码。'}
        try:
            mail_setup.authorized(data.actor_userid)
            if data.message.strip() == '查看我的邮箱连接状态':
                config = mail_setup.saved_account(data.actor_userid)
                return {'type': 'result', 'message': '已保存配置并通过过IMAP验证（非实时连接检测）。' if config else '尚未绑定本人邮箱，请联系管理员。'}
            link = mail_setup.issue(data.actor_userid)
            return {'type': 'result', 'message': f'请打开个人邮箱配置页面：{link}\n链接10分钟有效，仅本人使用，请勿转发。不要在聊天中发送授权码。'}
        except ValueError as exc:
            return {'type': 'error', 'message': str(exc)}
    if any(word in data.message for word in ('授权码', '密码')):
        return {'type': 'blocked', 'message': '请勿在聊天中提交密码或授权码，请联系管理员在服务器端配置。' if os.getenv('UTIDE_MAIL_SETUP_MODE') == 'admin' else '请勿在聊天中提交密码或授权码，请私聊发送“配置我的邮箱”。'}
    try:
        return local_agent.handle(
            data.message,
            data.confirmation_token,
            data.actor_userid,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail="操作失败，请联系管理员")


# ============================================================
# Input Models
# ============================================================

@app.post('/api/agent/mail-batches/upload')
async def mail_batch_upload(request: Request):
    import base64
    import binascii
    from app.mail.batch import BatchService
    try:
        data=await request.json()
        if not isinstance(data,dict) or set(data)-{'filename','content','sheet','preflight'}:
            raise ValueError('上传字段无效。')
        service=BatchService()
        if data.get('preflight') is True:
            service.authorize(request.state.principal,True)
            return {'ok':True}
        if not isinstance(data.get('filename'),str) or not isinstance(data.get('content'),str):
            raise ValueError('请提供xlsx文件名及内容。')
        if data.get('sheet') is not None and (not isinstance(data['sheet'],str) or len(data['sheet'])>100):
            raise ValueError('工作表名称无效。')
        return service.upload(request.state.principal,data['filename'],base64.b64decode(data['content'],validate=True),data.get('sheet'))
    except HTTPException:
        raise
    except (ValueError,binascii.Error) as exc:
        raise HTTPException(400,str(exc)) from None

@app.post('/api/agent/exhibitors/upload')
async def exhibitor_upload(request: Request):
    import base64
    import json
    from app.agent import exhibitors
    request.state.principal.require('ai_crm', 'write')
    content = b''
    async for chunk in request.stream():
        content += chunk
        if len(content) > 12 * 1024 * 1024: raise HTTPException(413, '文件过大')
    try:
        data = json.loads(content)
        actor = request.state.principal.userid
        user = local_agent.repository.get_user(actor)
        if not user or not user['is_active']:
            raise HTTPException(403, '仅允许启用的管理员在私聊上传')
        if data.get('preflight'):
            return {'ok':True}
        result = exhibitors.upload(actor, data['filename'], base64.b64decode(data['content'],validate=True))
        return {'message':f"已接收{result['original']}条，精确去重后{result['count']}家。请发送“初筛参展商”或“筛选参展商并深挖联系人”。未调用AI、未录入CRM。"}
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(400, '文件读取失败：请使用8MB以内含公司名称列的xlsx名单') from None

class CustomerInput(BaseModel):
    customer_name: str
    customer_type: Optional[str] = None
    country_region: Optional[str] = None
    source: Optional[str] = None

class ActorInput(BaseModel):
    wecom_userid: str
    display_name: Optional[str] = None

class ContactInput(BaseModel):
    contact_name: str
    position: Optional[str] = None
    department: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None


class ActivityInput(BaseModel):
    activity_type: Optional[str] = None
    channel: Optional[str] = None

    raw_text: str
    ai_summary: Optional[str] = None

    product_name: Optional[str] = None
    subject: Optional[str] = None

    customer_request: Optional[str] = None

    demand_quantity_g: Optional[float] = None
    demand_unit: Optional[str] = None

    target_unit_price: Optional[float] = None
    target_price_currency: Optional[str] = None

    is_quoted: Optional[bool] = None
    quoted_unit_price: Optional[float] = None
    quote_currency: Optional[str] = None

    estimated_deal_amount: Optional[float] = None
    estimated_deal_currency: Optional[str] = None

    main_competitor: Optional[str] = None
    main_obstacle: Optional[str] = None

    next_action: Optional[str] = None
    next_followup_date: Optional[date] = None

    lost_reason: Optional[str] = None
    pause_reason: Optional[str] = None

    duration_minutes: Optional[int] = None
    is_effective: Optional[bool] = None
    is_sample_sent: Optional[bool] = None

    notes: Optional[str] = None

    salesperson: Optional[str] = None


class OpportunityInput(BaseModel):
    should_create_or_update: bool = False

    product_name: Optional[str] = None
    stage: Optional[str] = None
    expected_quantity_g: Optional[float] = None
    purchase_frequency: Optional[str] = None

    customer_supply_chain_role: Optional[str] = None
    purchase_source: Optional[str] = None
    purchase_specifications: Optional[str] = None
    unit: Optional[str] = None
    core_quality_kpi: Optional[str] = None

    decision_maker: Optional[str] = None
    customer_need: Optional[str] = None
    core_concern: Optional[str] = None
    next_action: Optional[str] = None
    expected_close_cycle: Optional[str] = None


class SalesIntake(BaseModel):
    actor: Optional[ActorInput] = None
    customer: CustomerInput
    contact: Optional[ContactInput] = None
    activity: ActivityInput
    opportunity: Optional[OpportunityInput] = None


# ============================================================
# Health Check
# ============================================================

@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "service": "utide-crm-api"
    }
# ============================================================
# CRM Search - Customers
# ============================================================

@app.get("/api/customers/search")
def search_customers(
    request: Request,
    q: str,
    limit: int = 10,
):
    owner = request.state.principal.scope('crm', 'read')
    q = q.strip()

    if not q:
        return {
            "results": [],
            "count": 0,
        }

    limit = max(1, min(limit, 20))

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        id,
                        db_customer_code,
                        customer_name,
                        customer_type,
                        country_region,
                        state,
                        city,
                        source,
                        status,
                        customer_rating,
                        salesperson_userid,
                        salesperson_name,
                        wecom_record_id
                    FROM customers
                    WHERE
                        LOWER(customer_name)
                        LIKE LOWER(%s)
                        AND (%s::text IS NULL OR salesperson_userid = %s)
                    ORDER BY
                        CASE
                            WHEN LOWER(customer_name)
                                 = LOWER(%s)
                            THEN 0
                            ELSE 1
                        END,
                        customer_name
                    LIMIT %s
                    """,
                    (
                        f"%{q}%",
                        owner, owner,
                        q,
                        limit,
                    ),
                )

                rows = cur.fetchall()

        results = []

        for row in rows:
            results.append(
                {
                    "id": row[0],
                    "db_customer_code": row[1],
                    "customer_name": row[2],
                    "customer_type": row[3],
                    "country_region": row[4],
                    "state": row[5],
                    "city": row[6],
                    "source": row[7],
                    "status": row[8],
                    "customer_rating": row[9],
                    "salesperson_userid": row[10],
                    "salesperson_name": row[11],
                    "wecom_record_id": row[12],
                }
            )

        return {
            "results": results,
            "count": len(results),
        }

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="操作失败，请联系管理员",
        )
# ============================================================
# CRM Search - Contacts
# ============================================================

@app.get("/api/contacts/search")
def search_contacts(
    request: Request,
    q: str,
    customer_name: Optional[str] = None,
    limit: int = 10,
):
    owner = request.state.principal.scope('crm', 'read')
    q = q.strip()

    if not q:
        return {
            "results": [],
            "count": 0,
        }

    limit = max(1, min(limit, 20))

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:

                params = [
                    f"%{q}%",
                    f"%{q}%",
                    f"%{q}%",
                    f"%{q}%",
                ]

                customer_filter = " AND (%s::text IS NULL OR cu.salesperson_userid = %s)"
                params.extend([owner, owner])

                if customer_name:
                    customer_filter += " AND LOWER(cu.customer_name) LIKE LOWER(%s)"
                    params.append(f"%{customer_name.strip()}%")

                params.append(limit)

                cur.execute(
                    f"""
                    SELECT
                        c.id,
                        c.db_contact_code,
                        c.contact_name,
                        c.position,
                        c.department,
                        c.email,
                        c.phone,
                        c.whatsapp,
                        c.linkedin_url,
                        c.preferred_contact_channel,
                        c.status,
                        c.salesperson_userid,
                        c.salesperson_name,

                        cu.id AS customer_id,
                        cu.customer_name

                    FROM contacts c

                    JOIN customers cu
                        ON c.customer_id = cu.id

                    WHERE
                        (
                            LOWER(c.contact_name)
                                LIKE LOWER(%s)

                            OR LOWER(
                                COALESCE(c.email, '')
                            )
                                LIKE LOWER(%s)

                            OR LOWER(
                                COALESCE(c.phone, '')
                            )
                                LIKE LOWER(%s)

                            OR LOWER(cu.customer_name)
                                LIKE LOWER(%s)
                        )

                        {customer_filter}

                    ORDER BY
                        CASE
                            WHEN LOWER(c.contact_name)
                                 = LOWER(%s)
                            THEN 0
                            ELSE 1
                        END,
                        c.contact_name

                    LIMIT %s
                    """,
                    (
                        *params[:-1],
                        q,
                        params[-1],
                    ),
                )

                rows = cur.fetchall()

        results = []

        for row in rows:
            results.append(
                {
                    "id": row[0],
                    "db_contact_code": row[1],
                    "contact_name": row[2],
                    "position": row[3],
                    "department": row[4],
                    "email": row[5],
                    "phone": row[6],
                    "whatsapp": row[7],
                    "linkedin_url": row[8],
                    "preferred_contact_channel": row[9],
                    "status": row[10],
                    "salesperson_userid": row[11],
                    "salesperson_name": row[12],
                    "customer_id": row[13],
                    "customer_name": row[14],
                }
            )

        return {
            "results": results,
            "count": len(results),
        }

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="操作失败，请联系管理员",
        )
# ============================================================
# Sales Intake
# ============================================================

@app.post("/api/sales-intake")
def create_sales_intake(data: SalesIntake, request: Request):
    principal = request.state.principal
    principal.scope('crm', 'write')
    data.actor = ActorInput(wecom_userid=principal.salesperson_id or principal.userid,
                            display_name=principal.display_name)
    data.activity.salesperson = principal.display_name

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:

                # ==================================================
                # 1. CUSTOMER
                # ==================================================

                from app.leads.store import guard_customer_intake
                resolved_customer=guard_customer_intake(cur,principal,data.customer.customer_name,
                                                       data.contact.email if data.contact else '')
                matches=[]
                if resolved_customer is not None:
                    cur.execute('SELECT id,salesperson_userid FROM customers WHERE id=%s FOR UPDATE',(resolved_customer,))
                    matches=cur.fetchall()
                for match in matches:
                    principal.require('crm', 'write', match[1])
                row = matches[0] if matches else None

                if row:
                    customer_id = row[0]
                    customer_created = False

                else:
                    cur.execute(
                        """
                        INSERT INTO customers (
                            customer_name,
                            customer_type,
                            country_region,
                            source,
                            salesperson_userid,
                            salesperson_name,
                            sync_status
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, 'pending')
                        RETURNING id
                        """,
                        (
                        data.customer.customer_name,
                        data.customer.customer_type,
                        data.customer.country_region,
                        data.customer.source,
                        data.actor.wecom_userid,
                        data.actor.display_name
                        )
                    )

                    customer_id = cur.fetchone()[0]

                    db_customer_code = f"DBCUST-{customer_id:06d}"

                    cur.execute(
                        """
                        UPDATE customers
                        SET db_customer_code = %s
                        WHERE id = %s
                        """,
                        (
                            db_customer_code,
                            customer_id
                        )
                    )

                    customer_created = True

                # ==================================================
                # 2. CONTACT
                # ==================================================

                contact_id = None
                contact_created = False

                if data.contact:

                    existing_contact = None

                    if data.contact.email:
                        cur.execute(
                            """
                            SELECT id
                            FROM contacts
                            WHERE LOWER(email) = LOWER(%s) AND customer_id = %s
                            LIMIT 1
                            """,
                            (data.contact.email, customer_id)
                        )

                        existing_contact = cur.fetchone()

                    if not existing_contact:
                        cur.execute(
                            """
                            SELECT id
                            FROM contacts
                            WHERE
                                customer_id = %s
                                AND LOWER(contact_name) = LOWER(%s)
                            LIMIT 1
                            """,
                            (
                                customer_id,
                                data.contact.contact_name
                            )
                        )

                        existing_contact = cur.fetchone()

                    if existing_contact:
                        contact_id = existing_contact[0]

                    else:
                        cur.execute(
                            """
                            INSERT INTO contacts (
                                customer_id,
                                contact_name,
                                position,
                                department,
                                email,
                                phone,
                                salesperson_userid,
                                salesperson_name,
                                sync_status
                            )
                            VALUES (
                                %s, %s, %s, %s, %s, %s,
                                %s, %s, 'pending'
                            )
                            RETURNING id
                            """,
                            (
                                customer_id,
                                data.contact.contact_name,
                                data.contact.position,
                                data.contact.department,
                                data.contact.email,
                                data.contact.phone,
                                data.actor.wecom_userid,
                                data.actor.display_name
                            )
                        )

                        contact_id = cur.fetchone()[0]

                        db_contact_code = f"DBCONT-{contact_id:06d}"

                        cur.execute(
                            """
                            UPDATE contacts
                            SET db_contact_code = %s
                            WHERE id = %s
                            """,
                            (
                                db_contact_code,
                                contact_id
                            )
                        )

                        contact_created = True

                # ==================================================
                # 3. OPPORTUNITY
                # ==================================================

                opportunity_id = None
                opportunity_created = False

                if (
                    data.opportunity
                    and data.opportunity.should_create_or_update
                ):

                    cur.execute(
                        """
                        SELECT id
                        FROM opportunities
                        WHERE
                            customer_id = %s
                            AND LOWER(COALESCE(product_name, ''))
                                = LOWER(COALESCE(%s, ''))
                            AND status = 'open'
                        LIMIT 1
                        """,
                        (
                            customer_id,
                            data.opportunity.product_name
                        )
                    )

                    existing_opportunity = cur.fetchone()

                    if existing_opportunity:
                        opportunity_id = existing_opportunity[0]


                        cur.execute(
                            """
                            UPDATE opportunities
                            SET
                                contact_id = COALESCE(%s, contact_id),
                                stage = COALESCE(%s, stage),
                                expected_quantity_g =
                                    COALESCE(%s, expected_quantity_g),
                                purchase_frequency =
                                    COALESCE(%s, purchase_frequency),

                                customer_supply_chain_role =
                                    COALESCE(%s, customer_supply_chain_role),
                                purchase_source =
                                    COALESCE(%s, purchase_source),
                                purchase_specifications =
                                    COALESCE(%s, purchase_specifications),
                                unit =
                                    COALESCE(%s, unit),
                                core_quality_kpi =
                                    COALESCE(%s, core_quality_kpi),

                                decision_maker =
                                    COALESCE(%s, decision_maker),
                                customer_need =
                                    COALESCE(%s, customer_need),
                                core_concern =
                                    COALESCE(%s, core_concern),
                                next_action =
                                    COALESCE(%s, next_action),
                                expected_close_cycle =
                                    COALESCE(%s, expected_close_cycle),

                                sync_status = 'pending',
                                updated_at = CURRENT_TIMESTAMP
                            WHERE id = %s
                            """,
                            (
                                contact_id,
                                data.opportunity.stage,
                                data.opportunity.expected_quantity_g,
                                data.opportunity.purchase_frequency,

                                data.opportunity.customer_supply_chain_role,
                                data.opportunity.purchase_source,
                                data.opportunity.purchase_specifications,
                                data.opportunity.unit,
                                data.opportunity.core_quality_kpi,

                                data.opportunity.decision_maker,
                                data.opportunity.customer_need,
                                data.opportunity.core_concern,
                                data.opportunity.next_action,
                                data.opportunity.expected_close_cycle,
                                opportunity_id,
                            ),
                        )
                    else:
                        cur.execute(
                            """
                            INSERT INTO opportunities (
                                customer_id,
                                contact_id,
                                product_name,
                                stage,
                                expected_quantity_g,
                                purchase_frequency,

                                customer_supply_chain_role,
                                purchase_source,
                                purchase_specifications,
                                unit,
                                core_quality_kpi,

                                decision_maker,
                                customer_need,
                                core_concern,
                                next_action,
                                expected_close_cycle,

                                salesperson_userid,
                                salesperson_name,
                                sync_status
                            )
                            VALUES (
                                %s, %s, %s, %s, %s, %s,
                                %s, %s, %s, %s, %s,
                                %s, %s, %s, %s, %s,
                                %s, %s, 'pending'
                            )
                            RETURNING id
                            """,
                            (
                                customer_id,
                                contact_id,
                                data.opportunity.product_name,
                                data.opportunity.stage,
                                data.opportunity.expected_quantity_g,
                                data.opportunity.purchase_frequency,

                                data.opportunity.customer_supply_chain_role,
                                data.opportunity.purchase_source,
                                data.opportunity.purchase_specifications,
                                data.opportunity.unit,
                                data.opportunity.core_quality_kpi,

                                data.opportunity.decision_maker,
                                data.opportunity.customer_need,
                                data.opportunity.core_concern,
                                data.opportunity.next_action,
                                data.opportunity.expected_close_cycle,

                                data.actor.wecom_userid,
                                data.actor.display_name,
                            ),
                        )
                        opportunity_id = cur.fetchone()[0]

                        db_opportunity_code = (
                            f"DBOPP-{opportunity_id:06d}"
                        )

                        cur.execute(
                            """
                            UPDATE opportunities
                            SET db_opportunity_code = %s
                            WHERE id = %s
                            """,
                            (
                                db_opportunity_code,
                                opportunity_id
                            )
                        )

                        opportunity_created = True

                # ==================================================
                # 4. SALES ACTIVITY
                # ==================================================

                cur.execute(
                    """
                    INSERT INTO sales_activities (
                        customer_id,
                        contact_id,
                        opportunity_id,

                        activity_type,
                        channel,
                        raw_text,
                        ai_summary,

                        product_name,
                        subject,

                        customer_request,
                        demand_quantity_g,
                        demand_unit,

                        target_unit_price,
                        target_price_currency,

                        is_quoted,
                        quoted_unit_price,
                        quote_currency,

                        estimated_deal_amount,
                        estimated_deal_currency,

                        main_competitor,
                        main_obstacle,

                        next_action,
                        next_followup_date,

                        lost_reason,
                        pause_reason,

                        duration_minutes,
                        is_effective,
                        is_sample_sent,

                        notes,

                        salesperson,
                        salesperson_userid,
                        salesperson_name,

                        sync_status
                    )
                    VALUES (
                        %s, %s, %s,
                        %s, %s, %s, %s,
                        %s, %s,
                        %s, %s, %s,
                        %s, %s,
                        %s, %s, %s,
                        %s, %s,
                        %s, %s,
                        %s, %s,
                        %s, %s,
                        %s, %s, %s,
                        %s,
                        %s, %s, %s,
                        'pending'
                    )
                    RETURNING id
                    """,
                    (
                        customer_id,
                        contact_id,
                        opportunity_id,

                        data.activity.activity_type,
                        data.activity.channel,
                        data.activity.raw_text,
                        data.activity.ai_summary,

                        data.activity.product_name,
                        data.activity.subject,

                        data.activity.customer_request,
                        data.activity.demand_quantity_g,
                        data.activity.demand_unit,

                        data.activity.target_unit_price,
                        data.activity.target_price_currency,

                        data.activity.is_quoted,
                        data.activity.quoted_unit_price,
                        data.activity.quote_currency,

                        data.activity.estimated_deal_amount,
                        data.activity.estimated_deal_currency,

                        data.activity.main_competitor,
                        data.activity.main_obstacle,

                        data.activity.next_action,
                        data.activity.next_followup_date,

                        data.activity.lost_reason,
                        data.activity.pause_reason,

                        data.activity.duration_minutes,
                        data.activity.is_effective,
                        data.activity.is_sample_sent,

                        data.activity.notes,

                        data.activity.salesperson,
                        data.actor.wecom_userid,
                        data.actor.display_name,
                    ),
                )
                activity_id = cur.fetchone()[0]

                db_activity_code = (
                    f"DBACT-{activity_id:06d}"
                )

                cur.execute(
                    """
                    UPDATE sales_activities
                    SET db_activity_code = %s
                    WHERE id = %s
                    """,
                    (
                        db_activity_code,
                        activity_id
                    )
                )

            acl.audit(principal.userid, 'crm', 'sales_intake', 'success',
                      request.state.request_id, conn=conn)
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
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail="操作失败，请联系管理员"
        )


@app.get('/api/ai-customers/search')
def search_ai_customers(request: Request, q: str = '', limit: int = 20):
    owner = request.state.principal.scope('ai_crm', 'read')
    from psycopg.rows import dict_row
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("""SELECT screening_id,company_name,ai_lead_tier,contact_name,
                contact_email,outreach_owner_userid FROM lead_screening_results
                WHERE company_name ILIKE %s AND (%s::text IS NULL OR outreach_owner_userid=%s)
                ORDER BY id DESC LIMIT %s""", ('%'+q+'%',owner,owner,max(1,min(limit,50))))
            rows = [dict(r) for r in cur.fetchall()]
    return {'results': rows, 'count': len(rows)}


@app.get('/api/intelligence/search')
def search_intelligence(request: Request, product_name: str = '', company_name: str = '',
                        signal_category: str = '', signal_source: str = '', jurisdiction: str = '', limit: int = 10):
    request.state.principal.require('intelligence','read')
    from app.tools.intelligence import search_intelligence as search_market_intelligence
    return search_market_intelligence(product_name=product_name or None, company_name=company_name or None,
        signal_category=signal_category or None, signal_source=signal_source or None,
        jurisdiction=jurisdiction or None, limit=max(1,min(limit,50)))
