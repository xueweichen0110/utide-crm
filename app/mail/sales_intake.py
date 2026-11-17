"""Opt-in PG post-processing. Uncertain mail never creates a sales entity."""
import os
import re
from datetime import datetime
from email.utils import parseaddr
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from app.db import get_connection
from app.access_control import load_principal,audit
from app.mail.accounts import account_configs,authorize_mail
from app.mail.filtering import SECURITY
from fastapi import HTTPException

VERSION='sales-mail-v1'
PUBLIC_MAIL_DOMAINS={'gmail.com','outlook.com','hotmail.com','qq.com','163.com','126.com','yahoo.com','icloud.com','foxmail.com'}
EXCLUDED={'security_notice','promotion','failure_notice','auto_reply'}
SELLER=re.compile(r'\bwe\s+(?:can\s+)?(?:supply|offer|manufacture|produce|provide)\b|\bour\s+(?:peptides?|collagen|products?)\b|我们(?:生产|供应|提供)|我司(?:生产|供应|产品)',re.I)
BUYER=re.compile(r'\bwe\s+(?:are\s+looking\s+to|want\s+to|would\s+like\s+to)\s+(?:buy|purchase|source)\b|please\s+quote\s+us|我们(?:采购|求购|需要购买)|向贵司采购',re.I)
NONSALES=re.compile(r'\b(?:job\s+application|recruitment|resume\s+attached|out\s+of\s+(?:the\s+)?office|delivery\s+(?:failure|status\s+notification))\b|招聘|求职|简历|自动回复|退信',re.I)
COMPANY=re.compile(r'^\s*(?:(?:Target company|Customer company|目标公司|客户公司)\s*[:：]\s*([^\n]{2,120})|Dear\s+([^\n,]{2,120}?)\s+Team\s*[,，:]?)\s*$',re.I|re.M)


def existing_target_problem(snapshot,company,email):
    from app.leads.service import name_key
    if snapshot.get('blocked'):return '已有档案已关闭或禁止触达，请先核对状态，本次不自动登记销售跟进'
    if company and name_key(company)!=name_key(snapshot.get('company_name') or ''):
        return '正文明确公司名与已有档案不一致，请核对公司主体，不能仅凭相同邮箱关联'
    if email not in {value.strip().casefold() for value in snapshot.get('addresses') or []}:
        return '收件邮箱不属于已有档案联系人，请先核对联系人与公司关联'
    return None


def assess_sales_mail(row,internal_domains,product_terms):
    def result(state,reason,**data):return dict(state=state,reason=reason,**data)
    metadata=row.get('raw_data') if isinstance(row.get('raw_data'),dict) else {}
    category=metadata.get('mail_classification')
    if category in EXCLUDED or row.get('event_kind') in EXCLUDED:return result('excluded','广告、安全通知、退信或自动回复，不建立销售线索')
    if row.get('direction')!='outbound':return result('excluded','非已发送邮件；新来信不自动建立销售线索')
    if metadata.get('body_omitted') or '[邮件超过' in (row.get('body_text') or '') or '[正文超过' in (row.get('body_text') or ''):
        return result('needs_review','邮件正文不完整，无法判断销售业务')
    if parseaddr(row.get('sender_email') or '')[1].casefold()!=str(row.get('mailbox') or '').casefold():
        return result('needs_review','发件地址与可信绑定邮箱不一致，请核对代发或别名配置')
    subject=row.get('subject') or ''
    body=re.split(r'(?im)^\s*(?:On .+wrote:|From:|发件人[:：]|>).*$',row.get('body_text') or '',maxsplit=1)[0]
    body=re.split(r'(?im)^\s*(?:--\s*$|(?:best|kind|warm)\s+regards\b|regards[,，]?\s*$|此致|祝好)',body,maxsplit=1)[0]
    text=subject+'\n'+body
    if SECURITY.search(subject) or NONSALES.search(text):return result('excluded','账号通知、招聘或自动通知，非销售客户往来')
    if re.match(r'(?i)\s*(?:fw|fwd|转发)\s*[:：]',subject):return result('needs_review','转发邮件主体不明确，请核对实际销售对象')
    if BUYER.search(body):return result('excluded','本方为采购方，属于供应商往来，不建立销售客户线索')
    addresses={parseaddr(value)[1].strip().casefold() for value in row.get('recipient_emails') or []}
    external={value for value in addresses if re.fullmatch(r'[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+',value) and value not in internal_domains and value.rsplit('@',1)[1] not in internal_domains}
    if not external:return result('excluded','内部往来或没有有效外部收件人')
    if len(external)!=1:return result('needs_review','存在多个外部收件人，需核对公司与联系人对应关系')
    relevant=any(re.search(r'(?<!\w)'+re.escape(term)+r'(?!\w)',text,re.I) if term.isascii() else term in text for term in product_terms if term)
    if not relevant or not SELLER.search(body):return result('needs_review','缺少明确的本方销售角色或产品依据，不能仅凭报价、采购关键词建档')
    companies={re.sub(r'\s+',' ',match[0] or match[1]).strip() for match in COMPANY.findall(body)}
    companies={company for company in companies if company.casefold() not in {'sales','procurement','purchasing','marketing','your','the','all','customer','team'}}
    if len(companies)>1:return result('needs_review','正文存在多个目标公司，需先核对唯一主体')
    company=next(iter(companies),'')
    return result('eligible' if company else 'sales_candidate','销售业务与公司主体明确' if company else '销售业务明确，但正文缺少明确公司名；先尝试关联已有档案',
                  company_name=company,email=next(iter(external)))


class SalesMailRepository:
    def reconcile(self,p,mailbox):
        # Reuse bounded, owner-scoped thread matching for historical replies
        # that arrived before their sent message acquired a sales target.
        from app.mail.sync import reconcile_threads
        from app.mail.store import MailStore
        with get_connection() as conn:reconcile_threads(conn,p,mailbox,MailStore())
    def retry(self,p,mailbox,ids):
        ids=list(dict.fromkeys(ids))
        if not ids or len(ids)>50 or any(type(value) is not int or value<1 for value in ids):raise ValueError('请明确提供1至50个有效邮件编号')
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute("""UPDATE customer_email_interactions
                SET raw_data=(raw_data-'sales_intake')||jsonb_build_object('sales_intake_previous',raw_data->'sales_intake')
                WHERE id=ANY(%s) AND actor_userid=%s AND mailbox=%s
                AND raw_data->'sales_intake'->>'state'='needs_review' RETURNING id""",(ids,p.userid,mailbox))
            changed=[row['id'] for row in cur.fetchall()]
            audit(p.userid,'crm','mail_sales_retry',str(changed),'mail-retry',conn)
            return changed
    def status(self,actor,mailbox):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute("""SELECT id,raw_data->'sales_intake'->>'state' AS state,
                raw_data->'sales_intake'->>'reason' AS reason FROM customer_email_interactions
                WHERE actor_userid=%s AND mailbox=%s AND raw_data->'sales_intake' IS NOT NULL
                ORDER BY id DESC LIMIT 100""",(actor,mailbox))
            return list(cur.fetchall())
    def rows(self,actor,mailbox,since,limit):
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute("""SELECT * FROM customer_email_interactions WHERE actor_userid=%s AND mailbox=%s
                AND direction='outbound' AND sent_at>=%s
                AND COALESCE(raw_data->'sales_intake'->>'version','')<>%s
                ORDER BY sent_at,id LIMIT %s""",(actor,mailbox,since,VERSION,limit))
            return list(cur.fetchall())

    def process(self,p,mailbox,row,assess):
        from app.leads.store import LeadStore
        from app.leads.service import registration
        from app.mail.store import MailStore
        with get_connection() as conn,conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM customer_email_interactions WHERE id=%s AND actor_userid=%s AND mailbox=%s FOR UPDATE',(row['id'],p.userid,mailbox))
            current=cur.fetchone()
            if not current:raise ValueError('本人邮件已变化或不可用')
            current=dict(current)
            prior=(current.get('raw_data') or {}).get('sales_intake') or {}
            if prior.get('version')==VERSION:return dict(state='already_processed',reason='本邮件已处理，不重复登记')
            decision=assess(current)
            if decision['state'] in ('eligible','sales_candidate'):
                targets=[(kind,current.get(column)) for kind,column in [('lead','lead_id'),('business_lead','business_lead_id'),('customer','customer_id')] if current.get(column)]
                if len(targets)>1:decision=dict(state='needs_review',reason='原邮件存在多个业务关联，需核对唯一目标')
                else:
                    target=targets[0] if targets else MailStore().match(p,current.get('sender_email') or '',[decision['email']],'sent')
                    if target[0]:
                        try:
                            snapshot=MailStore().target_snapshot(p,*target)
                            problem=existing_target_problem(snapshot,decision['company_name'],decision['email'])
                            outcome=dict(stage='needs_review',reason=problem) if problem else dict(stage='matched',target_kind=target[0],target_id=target[1])
                        except (HTTPException,ValueError):
                            outcome=dict(stage='needs_review',reason='已有档案的权限、负责人或状态发生变化，请当前负责人或管理员核对；不会修改负责人')
                    elif not decision['company_name']:outcome=dict(stage='needs_review')
                    else:
                        # Manual admins may resolve another sender's history. An
                        # unattended worker must not choose between initial owners.
                        from app.leads.store import registration_lock
                        registration_lock(cur)
                        cur.execute("""SELECT 1 FROM customer_email_interactions WHERE actor_userid IS DISTINCT FROM %s
                            AND direction='outbound' AND (LOWER(BTRIM(sender_email))=%s
                            OR EXISTS(SELECT 1 FROM unnest(recipient_emails) AS a WHERE LOWER(BTRIM(a))=%s)) LIMIT 1""",
                            (p.userid,decision['email'],decision['email']))
                        if cur.fetchone():
                            outcome=dict(stage='needs_review',reason='该邮箱存在其他发信人的历史往来，初始负责人需管理员核对，不自动抢占归属')
                        else:
                            data=registration(dict(company_name=decision['company_name'],contact_name='',email=decision['email'],website='',source='mail_history:'+str(current['id'])))
                            outcome=LeadStore()._ensure(cur,conn,p,data)
                    if outcome['stage'] in ('matched','lead_ready','customer_ready'):
                        kind=outcome.get('target_kind') or 'customer';target_id=outcome['target_id']
                        column={'lead':'lead_id','business_lead':'business_lead_id','customer':'customer_id'}[kind]
                        if not targets:
                            cur.execute(f"""UPDATE customer_email_interactions SET {column}=%s,match_status='matched'
                                WHERE id=%s AND actor_userid=%s AND mailbox=%s
                                AND lead_id IS NULL AND business_lead_id IS NULL AND customer_id IS NULL""",(target_id,current['id'],p.userid,mailbox))
                            if cur.rowcount!=1:raise ValueError('邮件关联变化，已回滚本次登记')
                        decision=dict(state='linked',reason='已关联销售档案；保留原发件事实，不修改当前负责人',target_kind=kind,target_id=target_id)
                        audit(p.userid,'crm','mail_auto_lead','success','mail:'+str(current['id']),conn)
                    else:decision=dict(state='needs_review',reason=outcome.get('reason') or '主体缺失、重复或归属冲突；请核对已有客户/线索及负责人')
            state=dict(version=VERSION,**decision)
            cur.execute("""UPDATE customer_email_interactions SET raw_data=jsonb_set(COALESCE(raw_data,'{}'::jsonb),'{sales_intake}',%s)
                WHERE id=%s AND actor_userid=%s AND mailbox=%s""",(Jsonb(state),current['id'],p.userid,mailbox))
            return state


def sync_sales_mail(actor,*,dry_run=False,status=False,retry_ids=None,repository=None):
    if os.getenv('UTIDE_MAIL_SALES_INTAKE_ENABLED')!='1':return dict(state='disabled',counts={})
    if actor not in (os.getenv('UTIDE_MAIL_SALES_INTAKE_USERS') or '').split(','):return dict(state='actor_not_enabled',counts={})
    since=datetime.fromisoformat(os.environ['UTIDE_MAIL_SALES_INTAKE_SINCE'])
    if since.tzinfo is None:raise ValueError('历史邮件起始时间必须包含时区')
    p=load_principal(actor);mailbox=authorize_mail(actor,'read',p)
    if not p.salesperson_id:raise ValueError('缺少可信CRM销售身份')
    p.require('crm','write',p.salesperson_id)
    repo=repository or SalesMailRepository()
    if status:return dict(state='status',items=repo.status(actor,mailbox))
    if retry_ids is not None:
        if dry_run:raise ValueError('重新排队需明确使用--apply，不会自动放宽分类或权限')
        return dict(state='requeued',ids=repo.retry(p,mailbox,retry_ids))
    domains={value.strip().casefold() for value in (os.getenv('UTIDE_MAIL_INTERNAL_DOMAINS') or '').split(',') if value.strip()}
    domains.update(config['address'].rsplit('@',1)[1].casefold() for config in account_configs().values() if config['address'].rsplit('@',1)[1].casefold() not in PUBLIC_MAIL_DOMAINS)
    domains.update(config['address'].casefold() for config in account_configs().values())
    terms={value.strip() for value in (os.getenv('UTIDE_MAIL_SALES_PRODUCT_TERMS') or '').split(',') if value.strip()}
    if not terms:raise ValueError('请配置本公司销售产品关键词，未配置时不自动建线索')
    counts={};items=[]
    assess=lambda row:assess_sales_mail(row,domains,terms)
    rows=repo.rows(actor,mailbox,since,50)
    for row in rows:
        try:
            fresh=load_principal(actor)
            if authorize_mail(actor,'read',fresh)!=mailbox:raise ValueError('邮箱绑定变化')
            fresh.require('crm','write',fresh.salesperson_id)
            result=assess(row) if dry_run else repo.process(fresh,mailbox,row,assess)
        except Exception:
            result=dict(state='error',reason='处理失败，本邮件未完成；保留原邮件，稍后重试或由管理员核对')
        counts[result['state']]=counts.get(result['state'],0)+1
        items.append(dict(id=row['id'],state=result['state'],reason=result['reason']))
    reconciliation='not_run'
    if not dry_run:
        try:
            fresh=load_principal(actor)
            if authorize_mail(actor,'read',fresh)!=mailbox:raise ValueError('邮箱绑定变化')
            fresh.require('crm','write',fresh.salesperson_id)
            repo.reconcile(fresh,mailbox);reconciliation='ok'
        except Exception:reconciliation='待核对：历史回复关联未完成，将在后续轮次重试，不回滚已登记线索'
    return dict(state='preview' if dry_run else 'processed',counts=counts,items=items,has_more=len(rows)==50,reconciliation=reconciliation)
