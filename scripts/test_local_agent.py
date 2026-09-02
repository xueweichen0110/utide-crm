from app.agent.service import LocalAgentService


class FakeRepository:
    def get_user(self, wecom_userid):
        if wecom_userid == "QiGang":
            return {"wecom_userid": "QiGang", "role": "admin", "is_active": True}
        return None

    def audit(self, wecom_userid, command_text, result_type):
        pass

    def dashboard(self):
        return {
            "total": 20, "tier_s": 1, "tier_a": 3, "tier_b": 6,
            "contacted": 4, "replied": 1, "reviewed": 8,
            "enter_crm": 2, "reply_rate_pct": 25.0,
        }

    def priority_leads(self, limit=10):
        return [{"screening_id": "LS-000020", "company_name": "Example"}][:limit]

    def draft_targets(self, company_query):
        if company_query.casefold() == "hudson biotech":
            return [{
                "screening_id": "LS-000022",
                "company_name": "Hudson Biotech",
                "ai_lead_tier": "B",
                "contact_email": "contact@example.com",
            }]
        return []


def main():
    calls = []

    def runner(args, timeout):
        calls.append((args, timeout))
        return {"ok": True, "exit_code": 0, "output": "done"}

    class FakeSearch:
        def search(self, query, limit=5):
            return [{"title": "Official contact", "url": "https://example.com/contact", "snippet": query}]

    agent = LocalAgentService(FakeRepository(), runner, FakeSearch())
    assert agent.handle("查看回复率")["data"]["reply_rate_pct"] == 25.0
    assert agent.handle("列出前 5 家客户")["type"] == "leads"
    assert agent.handle("批量发送邮件")["type"] == "blocked"
    assert agent.handle("搜索 Hudson Biotech 联系方式")["type"] == "search_results"
    assert agent.handle("我的userid", actor_userid="someone")["type"] == "identity"
    assert agent.handle("查看回复率", actor_userid="someone")["type"] == "forbidden"
    assert agent.handle("查看回复率", actor_userid="QiGang")["type"] == "dashboard"

    pending = agent.handle("为 Hudson Biotech 撰写邮件草稿")
    assert pending["type"] == "confirmation"
    assert "Hudson Biotech" in pending["message"]
    done = agent.handle("", pending["confirmation_token"])
    assert done["type"] == "result"
    assert calls[-1][0][-1] == "--apply"

    missing = agent.handle("为 Unknown Company 撰写邮件草稿")
    assert missing["type"] == "error"

    pending = agent.handle("筛选 8 家中优先级市场情报")
    agent.handle("", pending["confirmation_token"])
    assert "8" in calls[-1][0]
    assert "medium" in calls[-1][0]

    print("local agent tests passed")


if __name__ == "__main__":
    main()
