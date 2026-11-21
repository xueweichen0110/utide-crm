# 邮件关联与线索同步

本模块把本人邮箱中的邮件与线索、客户建立可追溯关联，维护首次触达、回复投影和 AI 线索表同步。仅包含可直接运行的源码与测试，不含部署入口、真实凭据、生产数据和历史回填报告。

## 入口

| 入口 | 作用 |
| --- | --- |
| `scripts/mail_association_backfill.py` | 预览或回填既有邮件表格中已确认的线索/联系人关联，默认只检查 |
| `scripts/mail_followup_worker.py` | 常驻 worker：按邮件事件做线索对账与投影 |
| `scripts/mail_webhook_sync.py` | 邮件表格 Webhook worker，默认检查，需显式 apply |
| `scripts/sync_one_ai_lead_20261119.py` | 单条已确认 AI 线索同步，默认检查 |
| `scripts/refetch_mail_headers_20261119.py` | 只读回取单封邮件头，`--apply` 仅在字段为空时补齐 |
| `scripts/inspect_one_mail_company_20261119.py` | 单封历史邮件检查与公司身份抽取，不写库、不写表 |

## 核心实现

| 文件 | 职责 |
| --- | --- |
| `app/mail/webhook_sync.py` | 投影主流程：授权邮箱、读取线索、写回邮件表格 |
| `app/mail/lead_link.py` | 邮件与线索的候选、可见性与关联落库 |
| `app/mail/business_screening.py` | 业务邮件识别、外部地址判定、投影门禁 |
| `app/mail/identity_intake.py` | 依据邮件头与已验证域名对账公司身份 |
| `app/mail/public_contact_intake.py` | 公司公共邮箱的保守自动录入 |
| `app/mail/lead_mail_state.py`、`threading.py` | 线索邮件状态与线程归并 |
| `app/mail/followup_scope.py`、`followup_signal.py` | 跟进范围判定与唤醒信号 |
| `app/mail/first_touch.py` | 首次触达判定 |
| `app/mail/reply_projection.py`、`reply_analysis.py` | 回复分析结果校验与投影 |
| `app/screening/intake.py`、`intake_service.py`、`followup.py` | 线索录入、证据校验与跟进 |
| `app/screening/ai_lead_sync.py` | AI 线索表同步 |
| `app/mappings/ai_leads.py`、`wecom_cells.py`、`mail_workbench.py` | 字段、单元格与工作台编码 |

## 依赖与边界

- 共享能力：`app/access_control.py`（可信身份与资源授权）、`app/mail/accounts.py`（邮箱账号与凭据访问）、`app/wecom_client.py`（表格传输）、`app/db.py`（数据库连接）。本模块不复制这些实现。
- 读取邮件需要本人邮箱授权；写入线索需要 `ai_crm` 显式授权，两者不能互相替代。
- 投影前统一经过 `projection_gate`；外部地址、非业务邮件、正文缺失或未授权邮箱时失败关闭，不写入。
- 回填与同步默认只检查，写操作需显式参数；外部提交结果未知时不自动重复提交。
- `app/mail/verified_domains.py` 仅保留示例域名映射，不包含真实客户域名。

## 验证

2026-11-21 离线运行 28 个测试模块，197 项通过，0 失败。未连接真实邮箱、数据库或远端表格，未执行真实外发、Webhook 提交或部署。

```powershell
.\.venv\Scripts\python.exe -m unittest `
  tests.test_ai_lead_sync tests.test_ai_leads_mapping `
  tests.test_business_screening tests.test_business_screening_jsonb `
  tests.test_lead_mail_state tests.test_mail_association_backfill `
  tests.test_mail_first_touch tests.test_mail_followup_scope `
  tests.test_mail_followup_signal tests.test_mail_followup_worker `
  tests.test_mail_identity_intake tests.test_mail_lead_link `
  tests.test_mail_manual_advice_edit tests.test_mail_refill_payload `
  tests.test_mail_refill_submission tests.test_mail_screening_projection_gate `
  tests.test_mail_threading tests.test_mail_webhook_fixed_mapping `
  tests.test_mail_webhook_sync tests.test_mail_workbench_mapping `
  tests.test_one_mail_company tests.test_public_contact_intake `
  tests.test_refetch_mail_headers tests.test_reply_analysis `
  tests.test_reply_projection tests.test_screening_followup `
  tests.test_screening_intake tests.test_screening_intake_service -q
```

## 不含

- 部署入口、镜像构建、服务器核验与容器配置。
- 真实 `.env`、授权码、密钥、邮件正文、客户名单和运行日志。
- 一次性生产修复脚本、历史批次报告及其对应的单对象 SQL。
