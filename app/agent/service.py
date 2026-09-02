from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import re
import secrets
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

import requests
from psycopg.rows import dict_row

from app.db import get_connection
from app.search.aliyun import AliyunWebSearch, SearchNotConfigured


ROOT = Path(__file__).resolve().parents[2]
CONFIRMATION_TTL = timedelta(minutes=10)


@dataclass
class PendingAction:
    kind: str
    args: dict[str, Any]
    description: str
    expires_at: datetime


class AgentRepository:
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

    def handle(
        self,
        message: str,
        confirmation_token: str | None = None,
        actor_userid: str | None = None,
    ) -> dict[str, Any]:
        # The localhost page has no remote identity and remains a Mac-owner console.
        # Every WeCom request includes actor_userid and is denied unless configured.
        if actor_userid and (message or "").strip().lower() in {
            "我的userid", "我的 userid", "userid", "user id"
        }:
            return {"type": "identity", "message": f"你的企微 userid：{actor_userid}"}

        user = None
        if actor_userid:
            user = self.repository.get_user(actor_userid)
            if not user or not user.get("is_active"):
                return {
                    "type": "forbidden",
                    "message": (
                        f"你的企微 userid 是 {actor_userid}。当前账号尚未获得 CRM 机器人权限，"
                        "请联系管理员配置角色。"
                    ),
                }

        if confirmation_token:
            result = self._confirm(confirmation_token)
            self._audit(actor_userid, "确认执行", result["type"])
            return result

        text = (message or "").strip()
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
            result = self._dashboard()
            self._audit(actor_userid, text, result["type"])
            return result

        if text.startswith(("搜索", "查找", "联网搜索")):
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
            )
            self._audit(actor_userid, text, result["type"])
            return result

        if "草稿" in text:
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
            )
            self._audit(actor_userid, text, result["type"])
            return result

        if any(word in text for word in ("客户", "线索", "优先级")):
            count_match = re.search(r"(\d+)\s*(?:家|条|个)?", text)
            limit = min(max(int(count_match.group(1)) if count_match else 10, 1), 50)
            result = self._priority_leads(limit)
            self._audit(actor_userid, text, result["type"])
            return result

        result = self._help("我还不能可靠识别这条指令。")
        self._audit(actor_userid, text, result["type"])
        return result

    def _audit(self, actor_userid: str | None, command: str, result_type: str) -> None:
        if actor_userid:
            self.repository.audit(actor_userid, command, result_type)

    def _request_confirmation(self, kind: str, args: dict[str, Any], description: str) -> dict[str, Any]:
        token = secrets.token_urlsafe(18)
        self.pending[token] = PendingAction(
            kind=kind,
            args=args,
            description=description,
            expires_at=datetime.now(timezone.utc) + CONFIRMATION_TTL,
        )
        return {
            "type": "confirmation",
            "message": description,
            "confirmation_token": token,
            "expires_in_minutes": 10,
        }

    def _confirm(self, token: str) -> dict[str, Any]:
        action = self.pending.pop(token, None)
        if not action or action.expires_at < datetime.now(timezone.utc):
            return {"type": "error", "message": "确认已失效，请重新发出指令。"}

        if action.kind == "monitor":
            result = self.command_runner(["scripts/monitor_wecom_email_replies.py"], 180)
        elif action.kind == "drafts":
            result = self.command_runner(
                [
                    "scripts/create_wecom_mail_drafts.py",
                    "--ids",
                    ",".join(action.args["ids"]),
                    "--apply",
                ],
                300,
            )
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
            "output": result["output"],
        }

    def _dashboard(self) -> dict[str, Any]:
        data = self.repository.dashboard()
        return {
            "type": "dashboard",
            "message": (
                f"已筛选 {data['total']} 家；S/A/B 分别为 "
                f"{data['tier_s']}/{data['tier_a']}/{data['tier_b']}；"
                f"已触达 {data['contacted']} 家，回复 {data['replied']} 家，"
                f"回复率 {data['reply_rate_pct']}%；已人工审阅 {data['reviewed']} 家。"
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
