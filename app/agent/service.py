from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import re
import secrets
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Callable

import requests
from psycopg.rows import dict_row

from app.db import get_connection
from app.access_control import load_principal
from fastapi import HTTPException
from app.search.aliyun import AliyunWebSearch, SearchNotConfigured


ROOT = Path(__file__).resolve().parents[2]
CONFIRMATION_TTL = timedelta(minutes=10)


@dataclass
class PendingAction:
    kind: str
    args: dict[str, Any]
    description: str
    expires_at: datetime
    actor_userid: str | None = None


class AgentRepository:
    def outreach_summary(self):
        from app.agent.outreach import summary
        with get_connection() as conn:
            return summary(conn)

    def followup_queue(self, queue):
        filters = {
            'due': "next_followup_at <= NOW() AND NOT do_not_contact AND email_reply_status = 'awaiting'",
            'bounced': "email_delivery_status = 'bounced' OR email_reply_status = 'failure_notice'",
            'review': "email_reply_status IN ('unreviewed','auto_reply')",
            'blocked': "do_not_contact OR email_send_count > 1",
        }
        with get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute('''SELECT screening_id, company_name, ai_lead_tier,
                    email_send_count, email_delivery_status, email_reply_status,
                    next_action, next_followup_at, outreach_owner_userid
                    FROM lead_screening_results WHERE ''' + filters[queue] + '''
                    ORDER BY next_followup_at NULLS LAST, id LIMIT 30''')
                return [dict(row) for row in cur.fetchall()]

    def review_outreach(self, screening_id, status, principal):
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT outreach_owner_userid FROM lead_screening_results WHERE screening_id=%s FOR UPDATE', (screening_id,))
                target = cur.fetchone()
                if target is None:
                    raise HTTPException(404, '未找到可操作客户')
                principal.require('ai_crm', 'write', target[0])
                if status == 'blocked':
                    cur.execute('''UPDATE lead_screening_results SET do_not_contact = TRUE,
                        next_action = '已禁止触达', next_followup_at = NULL,
                        sync_status = 'pending', updated_at = NOW() WHERE screening_id = %s''', (screening_id,))
                elif status == 'bounced':
                    cur.execute('''UPDATE lead_screening_results SET email_delivery_status = 'bounced',
                        next_action = '更换并核验联系方式，禁止重发至原地址', next_followup_at = NULL,
                        sync_status = 'pending', updated_at = NOW() WHERE screening_id = %s''', (screening_id,))
                else:
                    cur.execute('''UPDATE lead_screening_results SET email_reply_status = %s,
                        outreach_status = 'replied', responded_at = COALESCE(responded_at, NOW()),
                        response_sentiment = %s, qualified_response = %s,
                        do_not_contact = CASE WHEN %s = 'negative' THEN TRUE ELSE do_not_contact END,
                        next_followup_at = NULL, next_action = '人工跟进已确认回复',
                        sync_status = 'pending', updated_at = NOW() WHERE screening_id = %s''',
                        (status, {'positive': 'positive', 'negative': 'negative'}.get(status, 'neutral'),
                         status == 'positive', status, screening_id))
                changed = cur.rowcount
            conn.commit()
        return changed

    def get_user(self, wecom_userid: str) -> dict[str, Any] | None:
        with get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    SELECT wecom_userid, display_name, crm_salesperson_userid,
                           job_title, role, is_active
                    FROM agent_users
                    WHERE wecom_userid = %s
                    """,
                    (wecom_userid,),
                )
                row = cur.fetchone()
                return dict(row) if row else None

    def audit(self, wecom_userid: str | None, command_text: str, result_type: str) -> None:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO agent_audit_log (wecom_userid, command_text, result_type)
                    VALUES (%s, %s, %s)
                    """,
                    (wecom_userid, command_text[:2000], result_type),
                )
            conn.commit()

    def dashboard(self) -> dict[str, Any]:
        with get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    SELECT
                        COUNT(*) AS total,
                        COUNT(*) FILTER (WHERE ai_lead_tier = 'S') AS tier_s,
                        COUNT(*) FILTER (WHERE ai_lead_tier = 'A') AS tier_a,
                        COUNT(*) FILTER (WHERE ai_lead_tier = 'B') AS tier_b,
                        COUNT(*) FILTER (
                            WHERE outreach_status IN ('contacted', 'replied', 'no_reply')
                        ) AS contacted,
                        COUNT(*) FILTER (WHERE outreach_status = 'replied') AS replied,
                        COUNT(*) FILTER (WHERE reviewed_at IS NOT NULL) AS reviewed,
                        COUNT(*) FILTER (WHERE should_enter_crm IS TRUE) AS enter_crm
                    FROM lead_screening_results
                    """
                )
                summary = dict(cur.fetchone())
        contacted = summary["contacted"] or 0
        replied = summary["replied"] or 0
        summary["reply_rate_pct"] = round(100 * replied / contacted, 1) if contacted else 0
        # Legacy outreach_status may contain automatic replies. Use reviewed
        # workbench states for the displayed reply rate after migration 013.
        outreach = self.outreach_summary()
        summary['contacted'] = outreach['sent']
        summary['replied'] = outreach['replied']
        summary['reply_rate_pct'] = outreach['reply_rate']
        return summary

    def priority_leads(self, limit: int = 10) -> list[dict[str, Any]]:
        with get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    SELECT screening_id, company_name, ai_lead_tier,
                           ai_priority_score, ai_expected_value_band,
                           contact_name, contact_email, outreach_status,
                           crm_relationship
                    FROM lead_screening_results
                    WHERE ai_lead_tier IN ('S', 'A', 'B')
                    ORDER BY
                        CASE ai_lead_tier WHEN 'S' THEN 1 WHEN 'A' THEN 2 ELSE 3 END,
                        ai_priority_score DESC NULLS LAST,
                        id DESC
                    LIMIT %s
                    """,
                    (limit,),
                )
                return [dict(row) for row in cur.fetchall()]

    def draft_targets(self, company_query: str) -> list[dict[str, Any]]:
        with get_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    SELECT result.screening_id, result.company_name,
                           result.ai_lead_tier, result.contact_name,
                           result.contact_email, result.ai_outreach_email_subject
                    FROM lead_screening_results AS result
                    WHERE result.company_name ILIKE %s
                      AND result.ai_lead_tier IN ('S', 'A', 'B')
                      AND NULLIF(BTRIM(result.contact_email), '') IS NOT NULL
                      AND NULLIF(BTRIM(result.ai_outreach_email_subject), '') IS NOT NULL
                      AND NULLIF(BTRIM(result.ai_outreach_email_body), '') IS NOT NULL
                      AND NOT EXISTS (
                          SELECT 1
                          FROM wecom_customer_snapshot AS customer
                          WHERE customer.normalized_customer_name = REGEXP_REPLACE(
                              LOWER(BTRIM(result.company_name)),
                              '[^[:alnum:]]+', '', 'g'
                          )
                      )
                    ORDER BY
                        CASE WHEN LOWER(result.company_name) = LOWER(%s) THEN 0 ELSE 1 END,
                        result.ai_priority_score DESC NULLS LAST,
                        result.id DESC
                    LIMIT 10
                    """,
                    (f"%{company_query}%", company_query),
                )
                return [dict(row) for row in cur.fetchall()]


def run_project_command(args: list[str], timeout: int = 900) -> dict[str, Any]:
    command = [sys.executable, *args]
    result = subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    output = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
    return {
        "ok": result.returncode == 0,
        "exit_code": result.returncode,
        "output": output[-12000:],
    }


class LocalAgentService:
    """Small, auditable command agent built around the project's safe scripts."""

    def __init__(
        self,
        repository: AgentRepository | None = None,
        command_runner: Callable[[list[str], int], dict[str, Any]] | None = None,
        search_client: AliyunWebSearch | None = None,
    ):
        self.repository = repository or AgentRepository()
        self.command_runner = command_runner or run_project_command
        self.search_client = search_client or AliyunWebSearch()
        self.pending: dict[str, PendingAction] = {}
        self.pending_lock = threading.Lock()

    def handle(self, message, confirmation_token=None, actor_userid=None):
        try:
            return self._handle(message, confirmation_token, actor_userid)
        except (HTTPException, ValueError):
            self._audit(actor_userid, 'authorization', 'forbidden')
            return {'type':'forbidden','message':'账号、资源或邮箱权限不足。'}

    def _handle(
        self,
        message: str,
        confirmation_token: str | None = None,
        actor_userid: str | None = None,
    ) -> dict[str, Any]:
        try:
            principal = load_principal(actor_userid)
            if (message or '').strip().lower() in {'我的userid','我的 userid','userid','user id'}:
                return {'type':'identity','message':f'你的企微 userid：{principal.userid}'}
        except (HTTPException, ValueError):
            self._audit(actor_userid, 'authorization', 'forbidden')
            return {'type':'forbidden','message':'账号、资源或邮箱权限不足。'}

        if confirmation_token:
            result = self._confirm(confirmation_token, actor_userid)
            self._audit(actor_userid, "确认执行", result["type"])
            return result

        text = (message or "").strip()
        if '参展商' in text or ('名单' in text and any(w in text for w in ('筛','联系人','联系方式'))):
            principal.require('ai_crm', 'read', principal.userid)
            from app.agent import exhibitors
            owner = actor_userid
            if any(w in text for w in ('结果','进度')):
                run = exhibitors.latest_run(owner)
                if not run:
                    return {'type':'result','message':'尚无参展商筛选任务，请先上传xlsx名单。'}
                ordered = sorted(run['results'], key=lambda r: r.get('score',-1), reverse=True)
                rows = []
                for row in ordered[:10]:
                    contacts = row.get('contacts') or []
                    rows.append({'company_name':row['company_name'], 'ai_lead_tier':row.get('tier','未完成'),
                        'ai_priority_score':row.get('score'), 'next_action':str(row.get('reason') or row.get('error',''))
                        + '\n联系方式状态：' + row.get('contact_status','未调查')
                        + ''.join('\n' + c['kind'] + ': ' + c['value'] + ' 来源：' + c['source_url'] for c in contacts)})
                return {'type':'leads','message':f"任务状态：{run['status']}；已处理{len(run['results'])}条。以下为本批次前10条，联系方式待核验；未录入CRM、未发邮件。",'data':rows}
            batch = exhibitors.latest_batch(owner)
            if not batch:
                return {'type':'result','message':'请在私聊发送参展商xlsx文件，再说“初筛参展商”或“筛选参展商并深挖联系人”。不会改为筛选数据库旧情报。'}
            import json
            total = len(json.loads(batch['rows']))
            match = re.search(r'(\d+)\s*(?:家|条|个)', text)
            limit = min(total, 500, max(1,int(match[1])) if match else (total if '全部' in text else 10))
            deep = any(w in text for w in ('深挖','联系人','联系方式')) and '仅初筛' not in text
            if deep and not self.search_client.configured:
                return {'type':'error','message':'名单已保存，但阿里云搜索未配置，暂不能深挖联系人。请先配置ALIYUN_SEARCH_API_KEY；也可以先说“初筛参展商”。'}
            return self._request_confirmation('exhibitors',
                {'owner':owner,'batch_id':batch['id'],'limit':limit,'deep':deep},
                f"将处理名单 {batch['name']} 的前{limit}/{total}家，按Utide画像初筛"
                + ('并深挖S/A级的公开联系人' if deep else '，本轮不联网查联系人')
                + '。调用模型可能产生费用；结果暂存待审核，不写CRM、不发邮件。', actor_userid)
        queue = next((kind for keyword, kind in (
            ('今日待跟进', 'due'), ('今天需要跟进', 'due'), ('退信客户', 'bounced'),
            ('待复核回复', 'review'), ('自动回复', 'review'), ('重复发送风险', 'blocked')
            ) if keyword in text), None)
        if queue:
            principal.require('ai_crm','read')
            rows = self.repository.followup_queue(queue)
            self._audit(actor_userid, text, 'leads')
            return {'type': 'leads', 'message': f'找到 {len(rows)} 条待办（最多30条）。', 'data': rows}
        if '外联概览' in text:
            principal.require('ai_crm','read')
            data = self.repository.outreach_summary()
            self._audit(actor_userid, text, 'dashboard')
            return {'type': 'dashboard', 'data': data, 'message': (
                f"独立客户 {data['accounts']}；发送次数 {data['attempts']}；"
                f"已发送客户 {data['sent']}；已确认退信 {data['bounced']}；"
                f"人工确认回复 {data['replied']}；有效回复 {data['qualified']}；"
                f"自动回复 {data['auto_reply']}；待复核 {data['needs_review']}；"
                f"今日待跟进 {data['due']}；回复率 {data['reply_rate']}%。"
                '分母为已发送且无已知退信的客户，不代表确认送达；无分母时显示None。')}
        review = re.fullmatch(r'(确认退信|确认人工回复|确认有效回复|确认负面回复|禁止触达)\s+(LS-\d{6})', text)
        if review:
            status = {'确认退信': 'bounced', '确认人工回复': 'human_reply',
                      '确认有效回复': 'positive', '确认负面回复': 'negative', '禁止触达': 'blocked'}[review[1]]
            result = self._request_confirmation('review_outreach',
                {'screening_id': review[2], 'status': status},
                f'将为 {review[2]} {review[1]}；更新数据库并标记待同步，不发送邮件。', actor_userid)
            self._audit(actor_userid, text, result['type'])
            return result
        if not text:
            result = self._help("请输入你希望智能体执行的任务。")
            self._audit(actor_userid, text, result["type"])
            return result

        if any(word in text for word in ("发送邮件", "批量发送", "直接发送")):
            result = {
                "type": "blocked",
                "message": (
                    "MVP 不会自动发送邮件。它可以生成带签名的企微邮箱草稿，"
                    "但最终发送仍需你在企微邮箱中确认。"
                ),
            }
            self._audit(actor_userid, text, result["type"])
            return result

        if any(word in text for word in ("帮助", "怎么用", "功能")):
            result = self._help()
            self._audit(actor_userid, text, result["type"])
            return result

        if any(word in text for word in ("概览", "仪表盘", "回复率", "统计")):
            principal.require('ai_crm','read')
            result = self._dashboard()
            self._audit(actor_userid, text, result["type"])
            return result

        if text.startswith(("搜索", "查找", "联网搜索")):
            principal.require('intelligence','read')
            query = re.sub(r"^(?:联网搜索|搜索|查找)\s*", "", text).strip()
            if not query:
                result = {"type": "error", "message": "请提供搜索内容。"}
            else:
                try:
                    rows = self.search_client.search(query, limit=5)
                    result = {
                        "type": "search_results",
                        "message": f"为“{query}”找到 {len(rows)} 条公开网页结果。请根据来源链接人工核实。",
                        "data": rows,
                    }
                except SearchNotConfigured as exc:
                    result = {"type": "error", "message": str(exc)}
                except requests.RequestException as exc:
                    result = {"type": "error", "message": f"阿里云联网搜索失败：{exc}"}
            self._audit(actor_userid, text, result["type"])
            return result

        if "监控" in text and any(word in text for word in ("邮件", "回复", "邮箱")):
            result = self._request_confirmation(
                "monitor",
                {},
                "只读扫描企微邮箱邮件头，并更新匹配到的发送/回复状态。",
                actor_userid,
            )
            self._audit(actor_userid, text, result["type"])
            return result

        if "草稿" in text:
            self._authorize_action(principal, "drafts")
            ids = sorted(set(re.findall(r"LS-\d{6}", text.upper())))
            if not ids:
                company_query = self._extract_company_for_draft(text)
                if not company_query:
                    result = {
                        "type": "error",
                        "message": "请提供目标客户名称，例如：为 Hudson Biotech 撰写邮件草稿。",
                    }
                    self._audit(actor_userid, text, result["type"])
                    return result
                matches = self.repository.draft_targets(company_query)
                exact = [
                    row for row in matches
                    if row["company_name"].strip().casefold() == company_query.casefold()
                ]
                selected = exact or matches
                unique_companies = {row["company_name"].strip().casefold() for row in selected}
                if not selected:
                    result = {
                        "type": "error",
                        "message": (
                            f"没有找到可安全创建草稿的目标客户“{company_query}”。"
                            "请检查客户名称、S/A/B 评级、联系人邮箱和邮件正文是否完整，"
                            "以及该客户是否已存在于 CRM。"
                        ),
                    }
                    self._audit(actor_userid, text, result["type"])
                    return result
                if len(unique_companies) > 1:
                    result = {
                        "type": "leads",
                        "message": "找到多个相似客户，请使用完整公司名称重新发送指令。",
                        "data": selected,
                    }
                    self._audit(actor_userid, text, result["type"])
                    return result
                ids = [selected[0]["screening_id"]]
                target_name = selected[0]["company_name"]
            else:
                target_name = "、".join(ids)
            result = self._request_confirmation(
                "drafts",
                {"ids": ids},
                f"将为目标客户 {target_name} 在企微邮箱创建带签名草稿。",
                actor_userid,
            )
            self._audit(actor_userid, text, result["type"])
            return result

        if "筛选" in text:
            count_match = re.search(r"(\d+)\s*(?:家|条|个)?", text)
            top = min(max(int(count_match.group(1)) if count_match else 10, 1), 100)
            priority = "medium" if "中" in text or "medium" in text.lower() else "high"
            result = self._request_confirmation(
                "screen",
                {"top": top, "priority": priority},
                f"将调用 AI 筛选最多 {top} 家去重后的客户，最低情报优先级为 {priority}，并同步企微。",
                actor_userid,
            )
            self._audit(actor_userid, text, result["type"])
            return result

        if any(word in text for word in ("客户", "线索", "优先级")):
            count_match = re.search(r"(\d+)\s*(?:家|条|个)?", text)
            limit = min(max(int(count_match.group(1)) if count_match else 10, 1), 50)
            principal.require('ai_crm','read')
            result = self._priority_leads(limit)
            self._audit(actor_userid, text, result["type"])
            return result

        result = self._help("我还不能可靠识别这条指令。")
        self._audit(actor_userid, text, result["type"])
        return result

    def _authorize_action(self, principal, kind):
        from app.mail.accounts import authorize_mail
        if kind in {'drafts','monitor'}:
            from app.mail.pilot import pilot_users
            if principal.userid in pilot_users():
                raise ValueError('试验邮箱请通过utide_agent_command的mail_action使用持久化流程。')
            authorize_mail(principal.userid, 'write' if kind == 'drafts' else 'read', principal)
            principal.require('ai_crm', 'read' if kind == 'drafts' else 'write')
        elif kind == 'review_outreach':
            principal.scope('ai_crm', 'write')
        elif kind in {'screen','exhibitors'}:
            principal.require('ai_crm', 'write')
        else:
            raise HTTPException(403, '未知操作')

    def _audit(self, actor_userid: str | None, command: str, result_type: str) -> None:
        if actor_userid:
            self.repository.audit(actor_userid, 'agent_command', result_type)

    def _request_confirmation(self, kind: str, args: dict[str, Any], description: str, actor_userid=None) -> dict[str, Any]:
        self._authorize_action(load_principal(actor_userid), kind)
        token = secrets.token_urlsafe(18)
        self.pending[token] = PendingAction(
            kind=kind,
            args=args,
            description=description,
            expires_at=datetime.now(timezone.utc) + CONFIRMATION_TTL,
            actor_userid=actor_userid,
        )
        return {
            "type": "confirmation",
            "message": description,
            "confirmation_token": token,
            "expires_in_minutes": 10,
        }

    def _confirm(self, token: str, actor_userid=None) -> dict[str, Any]:
        action = self.pending.get(token)
        if action and action.actor_userid != actor_userid:
            return {'type': 'forbidden', 'message': '只能由发起操作的用户确认。'}
        if action:
            try:
                self._authorize_action(load_principal(actor_userid), action.kind)
            except (HTTPException, ValueError):
                return {'type':'forbidden','message':'操作权限已失效。'}
        with self.pending_lock:
            claimed = self.pending.pop(token, None)
        if claimed is not action:
            return {'type':'error','message':'确认已被使用。'}
        if not action or action.expires_at < datetime.now(timezone.utc):
            return {"type": "error", "message": "确认已失效，请重新发出指令。"}

        if action.kind == 'exhibitors':
            from app.agent.exhibitors import start
            try:
                run, count = start(**action.args)
                return {'type':'result','message':f'已提交{count}家参展商筛选，任务{run[:8]}。请发送“查看参展商进度”或“查看参展商结果”。'}
            except (ValueError, RuntimeError) as exc:
                return {'type':'error','message':str(exc)}
        if action.kind == 'review_outreach':
            changed = self.repository.review_outreach(**action.args, principal=load_principal(actor_userid))
            return {'type': 'result' if changed else 'error',
                    'message': '已更新，等待下一次企微同步。' if changed else '未找到该线索编号。'}
        if action.kind in {'monitor', 'drafts'}:
            args = ['-m', 'scripts.run_user_mail', '--user', action.actor_userid,
                    '--action', action.kind]
            if action.kind == 'drafts':
                args += ['--ids', ','.join(action.args['ids'])]
            result = self.command_runner(args, 300)
        elif action.kind == "screen":
            result = self.command_runner(
                [
                    "-m",
                    "app.screening.lead_screening_runner",
                    "--top",
                    str(action.args["top"]),
                    "--minimum-priority",
                    action.args["priority"],
                    "--workers",
                    "3",
                ],
                1800,
            )
        else:
            return {"type": "error", "message": "不支持的操作。"}

        return {
            "type": "result" if result["ok"] else "error",
            "message": "操作完成。" if result["ok"] else "操作失败，请检查输出。",
            "output": "" if action.kind in {"monitor", "drafts"} else result["output"],
        }

    def _dashboard(self) -> dict[str, Any]:
        data = self.repository.dashboard()
        return {
            "type": "dashboard",
            "message": (
                f"已筛选 {data['total']} 条记录；S/A/B 分别为 "
                f"{data['tier_s']}/{data['tier_a']}/{data['tier_b']}；"
                f"已触达 {data['contacted']} 家，回复 {data['replied']} 家，"
                f"人工确认回复率 {data['reply_rate_pct']}%；已人工审阅 {data['reviewed']} 条。"
                '回复率分母为已发送且无已知退信客户；无分母时为None。'
            ),
            "data": data,
        }

    def _priority_leads(self, limit: int) -> dict[str, Any]:
        rows = self.repository.priority_leads(limit)
        return {
            "type": "leads",
            "message": f"找到 {len(rows)} 家优先客户。",
            "data": rows,
        }

    @staticmethod
    def _help(prefix: str | None = None) -> dict[str, Any]:
        examples = [
            '私聊上传参展商xlsx，再说“初筛参展商”',
            '筛选全部参展商并深挖联系人',
            '查看参展商结果',
            "查看外联概览",
            "今日待跟进",
            "查看退信客户",
            "查看待复核回复",
            "查看重复发送风险",
            "确认有效回复 LS-xxxxxx（替换为实际编号）",
            "查看仪表盘和回复率",
            "列出前 10 家优先客户",
            "筛选 10 家高优先级市场情报",
            "为指定目标客户撰写邮件草稿",
            "监控企微邮箱回复",
            "搜索 Hudson Biotech 的联系人和邮箱",
            "搜索 Tirzepatide 最新市场情报",
        ]
        message = (prefix + "\n" if prefix else "") + "你可以这样对我说：\n- " + "\n- ".join(examples)
        return {"type": "help", "message": message, "examples": examples}

    @staticmethod
    def _extract_company_for_draft(text: str) -> str:
        patterns = (
            r"(?:为|给)\s*(.+?)\s*(?:撰写|编写|生成|创建)(?:一封|一份)?(?:邮件)?草稿",
            r"(?:撰写|编写|生成|创建)(?:一封|一份)?(?:给|为)\s*(.+?)\s*的?(?:邮件)?草稿",
        )
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return match.group(1).strip(" ：:，,。.")
        return ""
