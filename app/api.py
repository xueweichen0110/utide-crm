import os
from typing import Optional, Literal

from fastapi import FastAPI, HTTPException, Request, Query
from app.mail import setup as mail_setup
from fastapi.responses import HTMLResponse, JSONResponse
from app import access_control as acl
from pydantic import BaseModel

from app.agent.service import LocalAgentService
from app.db import get_connection
from app.crm.models import (CustomerInput, ActorInput, ContactInput, ActivityInput, OpportunityInput, SalesIntake)
from app.crm.intake import execute_intake


app = FastAPI(
    title="Utide CRM API",
    version="0.1.0"
)

local_agent = LocalAgentService()


def _action_error(error, scope):
    """Report the real rejection stage without guessing email/config problems."""
    import logging
    import uuid
    from pydantic import ValidationError
    request_id = uuid.uuid4().hex[:12]
    logger = logging.getLogger('utide.mail.action')
    fields = []
    if isinstance(error, ValidationError):
        for item in error.errors():
            name = '.'.join(str(part) for part in item.get('loc', ()) if part != 'body')
            if name: fields.append(name)
        fields = sorted(set(fields))
        logger.warning('%s rejected: invalid_fields=%s request_id=%s', scope, ','.join(fields), request_id)
        label = '、'.join(fields) or '未命名字段'
        return {'type': 'error', 'state': 'invalid_request', 'error_code': 'invalid_fields',
                'request_id': request_id, 'fields': fields,
                'message': f'{scope}请求包含未定义或格式不符的字段（{label}），未写入。请只提交已定义字段并核对类型与长度后重试；错误编号 {request_id}。'}
    detail = str(error).strip()
    logger.warning('%s rejected: %s request_id=%s', scope, type(error).__name__, request_id)
    if detail:
        return {'type': 'error', 'state': 'invalid_request', 'error_code': 'request_rejected',
                'request_id': request_id, 'message': f'{detail}（错误编号 {request_id}）'}
    return {'type': 'error', 'state': 'invalid_request', 'error_code': 'request_rejected',
            'request_id': request_id,
            'message': f'{scope}请求已被拒绝，未写入；具体原因未能自动归类。请提供错误编号 {request_id} 由管理员核对，不要据此判断邮箱同步或配置故障。'}

@app.on_event('startup')
def recover_approved_smtp_queue():
    if os.getenv('UTIDE_MAIL_SEND_ENABLED')!='1':return
    from app.mail.sending_batch import BatchSendingService
    try:BatchSendingService().recover_queued()
    except Exception:
        import logging
        logging.getLogger('utide.mail.sending').warning('Approved SMTP queue recovery deferred; check migration/database. No unapproved messages started.')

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
                if request.url.path in ('/api/agent/mail-batches/upload','/api/agent/exhibitors/upload','/api/agent/files/upload'):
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
    mail_send_action: Optional[dict] = None
    mail_cleanup_action: Optional[dict] = None
    lead_action: Optional[dict] = None
    mail_batch_action: Optional[dict] = None
    research_action: Optional[dict] = None
    prospect_action: Optional[dict] = None


@app.get("/agent", response_class=HTMLResponse)
def local_agent_page():
    return '<html lang="zh-CN"><meta charset="utf-8"><p>CRM 操作已启用用户隔离，请在企业微信私聊机器人使用。</p></html>'


def save_grant(request):
    """Channel-issued, bridge-signed intent. Missing or invalid means: keep the review flow."""
    try:
        from app.mail.auto_save import verify_save_grant
        return mapped_mail_grant(request,verify_save_grant(request.headers, getattr(request.state, 'audit_actor', None)))
    except Exception:
        return None

def mapped_mail_grant(request,claims):
    """Only authenticate() establishes this transport-to-business relationship."""
    if not claims:return None
    transport=getattr(request.state,'audit_actor',None)
    if not transport or claims.get('actor')!=transport:return None
    return {**claims,'transport_actor':transport,'actor':request.state.principal.userid}


@app.post("/api/agent/chat")
def local_agent_chat(data: AgentChatInput, request: Request):
    data.actor_userid = request.state.principal.userid
    grant = save_grant(request)
    data.chat_type = 'single' 
    actions=sum(v is not None for v in (data.mail_action,data.lead_action,data.mail_batch_action,data.research_action,data.prospect_action,data.mail_send_action,data.mail_cleanup_action))
    if actions>1 or (actions and (data.confirmation_token or data.message.strip())):
        return {'type':'error','message':'邮件批次、线索、单封邮件、自由文本及确认必须分开提交。'}
    if data.mail_cleanup_action is not None:
        from app.mail.cleanup import CleanupService
        from app.mail.auto_save import verify_save_grant
        try:
            actor=getattr(request.state,'audit_actor',None)
            confirmation=mapped_mail_grant(request,verify_save_grant({'x-utide-grant':request.headers.get('x-utide-cleanup-grant')},actor,intents=('cleanup',)))
            context=mapped_mail_grant(request,verify_save_grant({'x-utide-grant':request.headers.get('x-utide-context-grant')},actor))
            return CleanupService().handle(request.state.principal,data.mail_cleanup_action,confirmation,context)
        except ValueError:return {'type':'error','state':'cleanup_blocked','message':'清理目标、版本或格式无法核实；未自动重试，请查看清理状态。'}
    if data.research_action is not None:
        from psycopg.errors import UndefinedTable
        try:
            if data.research_action.get('action') in ('company_start','company_status','company_step'):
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
    if data.prospect_action is not None or (data.confirmation_token or '').startswith(('pp.', 'ri.')):
        from psycopg.errors import UndefinedTable
        from app.mail.prospects import handle_prospect_action
        try:
            if data.confirmation_token:
                if data.prospect_action is not None or data.message.strip():
                    raise ValueError('待触达确认必须单独提交，不能附新资料或自由文本。')
                payload = {'action': 'confirm', 'confirmation_token': data.confirmation_token}
            else:
                if data.message.strip():
                    raise ValueError('待触达录入、查询与自由文本必须分开提交。')
                payload = data.prospect_action
            return handle_prospect_action(request.state.principal, payload)
        except HTTPException:
            raise
        except UndefinedTable:
            return JSONResponse({'type': 'error', 'error_code': 'prospect_schema_missing',
                                 'message': '待触达数据库尚未完成迁移（sql/031_mail_prospects.sql）；本次未写入，请联系管理员执行迁移后重试。'}, status_code=503)
        except ValueError as error:
            return _action_error(error, '待触达')
    if data.mail_send_action is not None:
        if data.confirmation_token:raise HTTPException(400,'发送与旧确认令牌不可混用')
        from app.mail.sending import SendingService
        from app.mail.pilot import DraftConflict,draft_conflict_result
        from app.mail.auto_save import verify_send_grant,verify_batch_send_grant,verify_save_grant
        from psycopg.errors import UndefinedTable,UniqueViolation
        try:
            if str(data.mail_send_action.get('action','')).startswith('batch_'):
                from app.mail.sending_batch import BatchSendingService
                context=mapped_mail_grant(request,verify_save_grant({'x-utide-grant':request.headers.get('x-utide-context-grant')},getattr(request.state,'audit_actor',None)))
                return BatchSendingService().handle(request.state.principal,data.mail_send_action,
                    mapped_mail_grant(request,verify_batch_send_grant(request.headers,getattr(request.state,'audit_actor',None))),context)
            return SendingService().handle(request.state.principal,data.mail_send_action,
                mapped_mail_grant(request,verify_send_grant(request.headers,getattr(request.state,'audit_actor',None))),
                mapped_mail_grant(request,verify_save_grant({'x-utide-grant':request.headers.get('x-utide-context-grant')},getattr(request.state,'audit_actor',None))))
        except DraftConflict as error:
            result=draft_conflict_result(error)
            result['state']='send_blocked'
            return result
        except UniqueViolation:
            return {'type':'error','state':'send_blocked','message':'本轮发送授权已使用，请查状态；不要重复发送。'}
        except UndefinedTable:
            return JSONResponse({'type':'error','error_code':'send_schema_missing','message':'发送记录尚未迁移；未发送。'},status_code=503)
        except ValueError:
            return {'type':'error','state':'send_blocked','message':'发送参数无效、预览过期或草稿变化，请重新核对；不要重试发送。'}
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
        except ValueError as error:
            return _action_error(error, '邮件批次')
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
                result = pilot.confirm(request.state.principal, data.confirmation_token, identity_verified=True)
            elif grant and grant.get('intent') == 'save' and (data.mail_action or {}).get('action') == 'draft':
                # Channel-verified request: generate/modify means save to the user's own drafts.
                result = pilot.save_reviewed(request.state.principal, data.mail_action, grant=grant, identity_verified=True)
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
        except ValueError as error:
            return _action_error(error, '邮箱')
    if data.actor_userid in pilot_users() and data.message.strip() in {'我的邮箱','邮箱状态','查看我的邮件','同步我的邮箱'}:
        action = {'我的邮箱':'status','邮箱状态':'status','查看我的邮件':'list','同步我的邮箱':'sync'}[data.message.strip()]
        return PilotService().handle(request.state.principal, {'action': action})
    if data.actor_userid and data.chat_type == 'group' and any(w in data.message for w in ('参展商','名单')):
        return {'type':'forbidden','message':'参展商名单及联系人结果请在机器人私聊中查看。'}
    if data.message.strip() in {'配置我的邮箱', '查看我的邮箱连接状态'}:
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

@app.post('/api/agent/files/upload')
async def document_file_upload(request: Request):
    import base64
    import binascii
    from app.document_files import FileService
    try:
        data=await request.json()
        if not isinstance(data,dict) or set(data)-{'filename','content','preflight'}:raise ValueError('文件上传字段无效')
        if data.get('preflight') is True:return {'ok':True}
        if not isinstance(data.get('filename'),str) or not isinstance(data.get('content'),str):raise ValueError('缺少文件名或内容')
        return FileService().upload(request.state.principal,data['filename'],base64.b64decode(data['content'],validate=True))
    except (ValueError,binascii.Error):raise HTTPException(400,'文件无效；支持8MB以内PDF、DOCX和XLSX，请核对实际格式。') from None


@app.post('/api/agent/files/action')
def document_file_action(data:dict,request:Request):
    from app.document_files import FileService
    try:return FileService().handle(request.state.principal,data)
    except ValueError:raise HTTPException(400,'文件读取参数或引用无效，请核对本人file_id与动作。') from None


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
    q: str = '',
    limit: int = Query(10, ge=1, le=50),
    offset: int = Query(0, ge=0),
    scope: Literal['own', 'accessible'] = 'accessible',
):
    principal = request.state.principal
    owner = principal.scope('crm', 'read')
    if scope == 'own':
        if not principal.salesperson_id:
            raise HTTPException(403, '缺少本人销售身份映射')
        owner = principal.salesperson_id
    q = q.strip()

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
                        customer_name, id
                    LIMIT %s OFFSET %s
                    """,
                    (
                        f"%{q}%",
                        owner, owner,
                        q,
                        limit + 1, offset,
                    ),
                )

                rows = cur.fetchall()

        has_more = len(rows) > limit
        rows = rows[:limit]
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
            "requested_scope": scope,
            "actual_scope": 'own' if owner is not None else 'accessible',
            "limit": limit,
            "offset": offset,
            "has_more": has_more,
            "truncated": has_more,
            "next_offset": offset + len(results) if has_more else None,
            "request_id": request.state.request_id,
            "query_status": "success",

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

@app.post('/api/crm/batches/preview')
def preview_crm_batch(data: dict, request: Request):
    from app.crm.batch import BatchPreview, BatchService
    try:
        return BatchService().preview(request.state.principal,BatchPreview.model_validate(data))
    except ValueError as error:
        from app.crm.errors import intake_error_message
        raise HTTPException(400,intake_error_message(error))


@app.post('/api/crm/identity/review')
def review_crm_identity(data: dict, request: Request):
    from app.crm.identity_review import IdentityReviewAction,IdentityReviewService,IdentityReviewError
    from app.crm.errors import intake_error_message
    try:
        action=IdentityReviewAction.model_validate(data)
        service=IdentityReviewService()
        if action.action=='inspect':
            if not action.batch_id or not action.row or action.review_token or action.decisions:
                raise IdentityReviewError('查询候选须指定原批次和行号，不附核实结论')
            return service.inspect(request.state.principal,str(action.batch_id),action.row)
        if not action.review_token or action.batch_id or action.row:
            raise IdentityReviewError('核实建议须使用本次核实凭据，不附其他批次或行号')
        return service.propose(request.state.principal,action.review_token,
                               [item.model_dump() for item in action.decisions])
    except ValueError as error:
        raise HTTPException(400,intake_error_message(error))


@app.post('/api/crm/batches/action')
def crm_batch_action(data: dict, request: Request):
    from app.crm.batch import BatchAction, BatchService
    try:
        action=BatchAction.model_validate(data)
        if action.action in ('confirm','resume') and not action.scope_hash:
            raise HTTPException(400,'确认缺少原预览范围凭据，请重新核对')
        return BatchService().handle(request.state.principal,action.action,str(action.batch_id),request.state.request_id,expected_scope_hash=action.scope_hash,include_company_only=action.include_company_only,selected_rows=action.selected_rows)
    except ValueError as error:
        from app.crm.errors import intake_error_code, intake_error_message
        raise HTTPException(409,intake_error_message(error),headers={'x-utide-error-code':intake_error_code(error)})


@app.post('/api/crm/records/read')
def read_crm_record(data: dict, request: Request):
    from app.crm.record_read import RecordRead, read_record
    try:
        model=RecordRead.model_validate(data)
    except ValueError:
        raise HTTPException(400,'读取记录请提供有效的对象类型、记录编号和客户编号')
    return read_record(request.state.principal,model,connect=get_connection)


@app.post('/api/crm/intake/preview')
def preview_crm_intake(data: dict, request: Request):
    from app.crm.operations import IntakePayload, IntakeService
    try:
        return IntakeService(connect=get_connection).preview(request.state.principal, IntakePayload.model_validate(data))
    except ValueError as error:
        import logging
        from app.crm.errors import intake_error_code, intake_error_message
        logging.getLogger('uvicorn.error').info(
            'CRM intake preview rejected request_id=%s reason=%s',
            getattr(request.state,'request_id',None),intake_error_code(error))
        raise HTTPException(400,intake_error_message(error))


@app.post('/api/crm/intake/confirm')
def confirm_crm_intake(data: dict, request: Request):
    from app.crm.operations import IntakeService
    if not {'confirmation_token'}<=set(data)<={'confirmation_token','include_company_only'} or not isinstance(data['confirmation_token'],str) or len(data['confirmation_token'])>200 or type(data.get('include_company_only',False)) is not bool:
        raise HTTPException(400, '确认必须单独提交原预览凭证')
    try:
        return IntakeService(connect=get_connection).confirm(request.state.principal, data['confirmation_token'], request.state.request_id,include_company_only=data.get('include_company_only',False))
    except ValueError as error:
        from app.crm.errors import intake_error_code, intake_error_message
        raise HTTPException(409,intake_error_message(error),headers={'x-utide-error-code':intake_error_code(error)})


@app.post("/api/sales-intake")
def create_sales_intake(data: SalesIntake, request: Request):
    return execute_intake(data, request.state.principal, request.state.request_id, get_connection)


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
