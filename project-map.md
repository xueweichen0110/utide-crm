# 项目地图

## 运行核心文件分组（每组 10 个）

按运行职责选出 50 个核心文件。插件清单及入口源码包含在内，构建产物仍排除。定时、同步、发信和调查模块按部署配置启用。本节是核心导航，完整文件清单见下文。

### 1. 企微入口与插件

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| modules/wecom_entry/runtime/entry.mjs | 205 | 其他：CAPABILITIES、PAIRING_HINT、isEntryTurn（文件标题、模块说明或声明名称） |
| modules/wecom_entry/runtime/conversation-channel.mjs | 184 | 其他：conversationInput、conversationFinished、conversationLifecycle（文件标题、模块说明或声明名称） |
| modules/wecom_entry/runtime/attachment-order.mjs | 59 | 其他：AttachmentOrder、attachmentOrder（文件标题、模块说明或声明名称） |
| utide-crm-tools/src/index.ts | 463 | 入口：prettyPreview、validConfirmation、rejectIdentity（文件标题、模块说明或声明名称） |
| utide-crm-tools/openclaw.plugin.json | 141 | 配置（路径命名或配置后缀） |
| utide-crm-tools/bridge-routing.mjs | 71 | 其他：resolveActor、resolveBridge（文件标题、模块说明或声明名称） |
| utide-crm-tools/conversation.mjs | 273 | 其他：ConversationStore（文件标题、模块说明或声明名称） |
| utide-crm-tools/crm-review.mjs | 24 | 其他：saveCRMReview、readCRMReview、crmReviewAllows（文件标题、模块说明或声明名称） |
| utide-crm-tools/review-card.mjs | 36 | 其他：reviewCard、reviewCardAnswer、createReviewSender（文件标题、模块说明或声明名称） |
| utide-crm-tools/review-renderer.mjs | 97 | 其他：renderReviewText、crmReviewDocument、reviewCardPages（文件标题、模块说明或声明名称） |

### 2. API、权限与 CRM 录入

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| app/api.py | 678 | 入口：recover_approved_smtp_queue、enforce_identity、AgentChatInput（文件标题、模块说明或声明名称） |
| app/db.py | 18 | 其他：get_connection（文件标题、模块说明或声明名称） |
| app/access_control.py | 175 | 其他：Resource authorization and authenticated OpenClaw transport.（文件标题、模块说明或声明名称） |
| app/crm/operations.py | 308 | 其他：Thin independent-object coordinator over the existing CRM writers.（文件标题、模块说明或声明名称） |
| app/crm/customers.py | 64 | 其他：Existing customers write logic; caller owns authorization and transaction.（文件标题、模块说明或声明名称） |
| app/crm/contacts.py | 95 | 其他：Existing contacts write logic; caller owns authorization and transaction.（文件标题、模块说明或声明名称） |
| app/crm/opportunities.py | 174 | 其他：Existing opportunities write logic; caller owns authorization and transaction.（文件标题、模块说明或声明名称） |
| app/crm/activities.py | 139 | 其他：Existing activities write logic; caller owns authorization and transaction.（文件标题、模块说明或声明名称） |
| app/crm/batch.py | 187 | 其他：Bounded CRM batches reuse per-item persistent confirmation and idempotence.（文件标题、模块说明或声明名称） |
| app/crm/models.py | 97 | 其他：Existing CRM intake field contracts; no authorization or persistence.（文件标题、模块说明或声明名称） |

### 3. 邮箱与草稿

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| app/mail/accounts.py | 92 | 其他：Named mailbox routing. No fallback to the owner's password or signature.（文件标题、模块说明或声明名称） |
| app/mail/pilot.py | 647 | 其他：Allowlisted mailboxes: model proposes text; human confirms; IMAP only, never SMTP.（文件标题、模块说明或声明名称） |
| app/mail/attachments.py | 79 | 其他：Freeze owner-scoped originals for MIME; never parse documents or expose bytes to AI.（文件标题、模块说明或声明名称） |
| app/mail/draft_merge.py | 78 | 其他：Conservative plain-text three-way merge and signed mailbox revision proofs.（文件标题、模块说明或声明名称） |
| app/mail/draft_recovery.py | 159 | 其他：Bounded, evidence-based recovery of client-rewritten drafts; no model calls.（文件标题、模块说明或声明名称） |
| app/mail/sending.py | 213 | 其他：Explicit, owner-scoped SMTP submission. Draft editing stays in pilot.py.（文件标题、模块说明或声明名称） |
| app/mail/sending_batch.py | 198 | 其他：Freeze, sample-review, explicitly approve, then submit a serial background queue.（文件标题、模块说明或声明名称） |
| app/mail/send_batch_store.py | 82 | 其他：Durable owner-scoped send queue; SMTP outcomes remain in mail_send_actions.（文件标题、模块说明或声明名称） |
| app/mail/sync.py | 268 | 其他：Bounded IMAP batches. Checkpoints and final mailbox text, not model drafts, are authoritative.（文件标题、模块说明或声明名称） |
| app/mail/idle.py | 143 | 其他：IMAP IDLE is a wake-up signal; sync_user remains the only ingestion path.（文件标题、模块说明或声明名称） |

### 4. 线索、邮件跟进与企微同步

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| app/leads/service.py | 118 | 其他：Trusted-principal lead actions; registration never generates or sends mail.（文件标题、模块说明或声明名称） |
| app/leads/store.py | 387 | 其他：Short PostgreSQL transactions for sales leads. Never call mail or model providers.（文件标题、模块说明或声明名称） |
| app/mail/sales_intake.py | 192 | 其他：Opt-in PG post-processing. Uncertain mail never creates a sales entity.（文件标题、模块说明或声明名称） |
| app/mail/followup.py | 153 | 其他：Follow-up schedule: derive due briefs from synced sends and replies.（文件标题、模块说明或声明名称） |
| app/mail/engagement.py | 55 | 其他：Owner-scoped outreach evidence; non-auto receipt is not confirmed human intent.（文件标题、模块说明或声明名称） |
| app/mail/crm_projection.py | 157 | 其他：Opt-in PG -> dedicated WeCom mail table. PG remains the sole body master.（文件标题、模块说明或声明名称） |
| app/wecom_client.py | 475 | 其他：send_add_record、send_update_record、WeComAPIError（文件标题、模块说明或声明名称） |
| app/sync_engine.py | 1019 | 其他：build_wecom_values、mark_synced、mark_failed（文件标题、模块说明或声明名称） |
| run_sync.py | 58 | 其他：main（文件标题、模块说明或声明名称） |
| scheduler_service.py | 386 | 其他：Local scheduler for CRM sync, market intelligence, and email monitoring.（文件标题、模块说明或声明名称） |

### 5. 文件、调查与批量邮件

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| app/document_files.py | 151 | 其他：Owner-scoped attachments for general-purpose agent reading, independent of CRM/mail.（文件标题、模块说明或声明名称） |
| app/document_parsers.py | 124 | 其他：Thin adapters for existing document engines. No LLM calls or bespoke parsers.（文件标题、模块说明或声明名称） |
| app/company_research.py | 250 | 其他：Owner-scoped public company research. No mailbox or CRM service dependency.（文件标题、模块说明或声明名称） |
| app/research_runner.py | 68 | 其他：Shared bounded company research execution, independent of email and CRM.（文件标题、模块说明或声明名称） |
| app/research_quality.py | 232 | 其他：OpenClaw-led evidence workflow; backend performs no model calls.（文件标题、模块说明或声明名称） |
| app/search/aliyun.py | 79 | 其他：SearchNotConfigured、AliyunWebSearch（文件标题、模块说明或声明名称） |
| app/mail/research.py | 249 | 其他：Authorized batch research; reuse the bounded Node IQS/evidence implementation.（文件标题、模块说明或声明名称） |
| app/mail/research_store.py | 80 | 其他：Durable, owner-scoped state for background company research.（文件标题、模块说明或声明名称） |
| app/mail/batch.py | 368 | 其他：Contact batches: upload, suggestions, exact review, then draft-only execution.（文件标题、模块说明或声明名称） |
| app/mail/batch_generation.py | 82 | 其他：Generate suggestions from bounded external evidence and versioned approved facts.（文件标题、模块说明或声明名称） |

共 854 个文件。行数按物理文本行计，含空行。分类按路径、命名和后缀推断，分支清单只做关键字扫描，可能命中注释或字符串。

## .

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| .dockerignore | 24 | 其他（路径和后缀未命中上述分类） |
| .env.example | 146 | 其他（路径和后缀未命中上述分类） |
| .env.mail-production.example | 66 | 其他（路径和后缀未命中上述分类） |
| .env.mail-test.example | 26 | 其他（路径和后缀未命中上述分类） |
| .gitignore | 92 | 其他（路径和后缀未命中上述分类） |
| .node-version | 1 | 其他（路径和后缀未命中上述分类） |
| .python-version | 1 | 其他（路径和后缀未命中上述分类） |
| ACCESS_CONTROL.md | 48 | 其他：WeCom multi-user isolation（文件标题、模块说明或声明名称） |
| AGENTS.md | 22 | 配置：项目协作约定（文件标题、模块说明或声明名称） |
| Dockerfile | 13 | 入口（常见入口文件名） |
| README.md | 168 | 其他：Utide CRM（文件标题、模块说明或声明名称） |
| codex.md | 540 | 其他：现有代码整理与 OpenClaw 2026.9.5 对齐工作约定（文件标题、模块说明或声明名称） |
| compose.dev.ecr.yml | 10 | 配置（路径命名或配置后缀） |
| compose.dev.yml | 68 | 配置（路径命名或配置后缀） |
| compose.mail-production.yml | 49 | 配置（路径命名或配置后缀） |
| compose.mail-test.yml | 81 | 配置（路径命名或配置后缀） |
| compose.research-quality.yml | 7 | 配置（路径命名或配置后缀） |
| dev_supervisor.py | 158 | 其他：V7 Supervisor（文件标题、模块说明或声明名称） |
| docker-compose.external-db.yml | 22 | 配置（路径命名或配置后缀） |
| docker-compose.intelligence.yml | 15 | 配置（路径命名或配置后缀） |
| docker-compose.server-dual-network.yml | 26 | 配置（路径命名或配置后缀） |
| docker-compose.server-network.yml | 6 | 配置（路径命名或配置后缀） |
| docker-compose.yml | 78 | 配置（路径命名或配置后缀） |
| init.sql | 26 | 其他（路径和后缀未命中上述分类） |
| notification-delivery.mjs | 72 | 其他：deliverQueue（文件标题、模块说明或声明名称） |
| package-lock.json | 395 | 配置（路径命名或配置后缀） |
| package.json | 12 | 配置（路径命名或配置后缀） |
| requirements-dev.txt | 2 | 其他（路径和后缀未命中上述分类） |
| requirements.txt | 50 | 其他（路径和后缀未命中上述分类） |
| run_dev.py | 47 | 其他：V7 启动入口（文件标题、模块说明或声明名称） |
| run_sync.py | 58 | 其他：main（文件标题、模块说明或声明名称） |
| scheduler_service.py | 386 | 其他：Local scheduler for CRM sync, market intelligence, and email monitoring.（文件标题、模块说明或声明名称） |
| signed-transport.mjs | 26 | 其他：signedPost（文件标题、模块说明或声明名称） |
| stop_dev.py | 51 | 其他：V7 停止入口（文件标题、模块说明或声明名称） |
| wecom-bot.mjs | 159 | 其他（路径和后缀未命中上述分类） |

## .idea

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| .idea/misc.xml | 6 | 其他（路径和后缀未命中上述分类） |
| .idea/vcs.xml | 11 | 其他（路径和后缀未命中上述分类） |
| .idea/workspace.xml | 231 | 其他（路径和后缀未命中上述分类） |
| .idea/铭肽-PRO.iml | 10 | 其他（路径和后缀未命中上述分类） |

## .idea\inspectionProfiles

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| .idea/inspectionProfiles/Project_Default.xml | 6 | 其他（路径和后缀未命中上述分类） |
| .idea/inspectionProfiles/profiles_settings.xml | 6 | 其他（路径和后缀未命中上述分类） |

## .workbuddy\memory

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| .workbuddy/memory/2026-10-23.md | 18 | 其他：2026-10-23（文件标题、模块说明或声明名称） |
| .workbuddy/memory/2026-10-31.md | 18 | 其他：2026-10-31（文件标题、模块说明或声明名称） |
| .workbuddy/memory/2026-11-02.md | 66 | 其他：2026-11-02（文件标题、模块说明或声明名称） |
| .workbuddy/memory/2026-11-03.md | 48 | 其他：2026-11-03（文件标题、模块说明或声明名称） |
| .workbuddy/memory/2026-11-04.md | 44 | 其他：2026-11-04（文件标题、模块说明或声明名称） |

## .workbuddy\tmp

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| .workbuddy/tmp/weekly-20261102.xlsx | 二进制 | 其他（路径和后缀未命中上述分类） |

## app

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| app/__init__.py | 0 | 其他（路径和后缀未命中上述分类） |
| app/access_control.py | 175 | 其他：Resource authorization and authenticated OpenClaw transport.（文件标题、模块说明或声明名称） |
| app/api.py | 678 | 入口：recover_approved_smtp_queue、enforce_identity、AgentChatInput（文件标题、模块说明或声明名称） |
| app/company_research.py | 250 | 其他：Owner-scoped public company research. No mailbox or CRM service dependency.（文件标题、模块说明或声明名称） |
| app/db.py | 18 | 其他：get_connection（文件标题、模块说明或声明名称） |
| app/document_files.py | 151 | 其他：Owner-scoped attachments for general-purpose agent reading, independent of CRM/mail.（文件标题、模块说明或声明名称） |
| app/document_parsers.py | 124 | 其他：Thin adapters for existing document engines. No LLM calls or bespoke parsers.（文件标题、模块说明或声明名称） |
| app/fda_lead_linking.py | 161 | 其他：Conservative FDA entity linking; remote sheet is authoritative for links.（文件标题、模块说明或声明名称） |
| app/research_quality.py | 232 | 其他：OpenClaw-led evidence workflow; backend performs no model calls.（文件标题、模块说明或声明名称） |
| app/research_runner.py | 68 | 其他：Shared bounded company research execution, independent of email and CRM.（文件标题、模块说明或声明名称） |
| app/sync_common.py | 58 | 其他：mark_sync_success、mark_sync_failed（文件标题、模块说明或声明名称） |
| app/sync_engine.py | 1019 | 其他：build_wecom_values、mark_synced、mark_failed（文件标题、模块说明或声明名称） |
| app/wecom_client.py | 475 | 其他：send_add_record、send_update_record、WeComAPIError（文件标题、模块说明或声明名称） |
| app/wecom_smartsheet_roundtrip_test.py | 65 | 其他：Closed-loop test for the generic SmartSheet client: schema -> add -> query -> update.（文件标题、模块说明或声明名称） |

## app\agent

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| app/agent/__init__.py | 5 | 其他：Local sales-intelligence agent for the Mac MVP.（文件标题、模块说明或声明名称） |
| app/agent/exhibitors.py | 234 | 其他：Exhibitor batches: private staging, not CRM records. No external actions on upload.（文件标题、模块说明或声明名称） |
| app/agent/outreach.py | 163 | 其他：Header-only outreach evidence, replay-safe counts and conservative statuses.（文件标题、模块说明或声明名称） |
| app/agent/service.py | 599 | 其他：PendingAction、AgentRepository、run_project_command（文件标题、模块说明或声明名称） |

## app\collectors

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| app/collectors/fda_503b.py | 302 | 其他：normalize_columns、parse_date、parse_facility（文件标题、模块说明或声明名称） |

## app\crm

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| app/crm/__init__.py | 1 | 其他：Shared CRM business operations, independent of mail.（文件标题、模块说明或声明名称） |
| app/crm/activities.py | 139 | 其他：Existing activities write logic; caller owns authorization and transaction.（文件标题、模块说明或声明名称） |
| app/crm/batch.py | 187 | 其他：Bounded CRM batches reuse per-item persistent confirmation and idempotence.（文件标题、模块说明或声明名称） |
| app/crm/contacts.py | 95 | 其他：Existing contacts write logic; caller owns authorization and transaction.（文件标题、模块说明或声明名称） |
| app/crm/customers.py | 64 | 其他：Existing customers write logic; caller owns authorization and transaction.（文件标题、模块说明或声明名称） |
| app/crm/errors.py | 47 | 其他：Bounded, actionable CRM errors without exposing submitted values or internals.（文件标题、模块说明或声明名称） |
| app/crm/identity_review.py | 185 | 其他：Bounded identity review; recording a decision never writes CRM business objects.（文件标题、模块说明或声明名称） |
| app/crm/intake.py | 63 | 其他：Existing combined CRM intake transaction; retained SQL, ownership and audit.（文件标题、模块说明或声明名称） |
| app/crm/models.py | 97 | 其他：Existing CRM intake field contracts; no authorization or persistence.（文件标题、模块说明或声明名称） |
| app/crm/operations.py | 308 | 其他：Thin independent-object coordinator over the existing CRM writers.（文件标题、模块说明或声明名称） |
| app/crm/opportunities.py | 174 | 其他：Existing opportunities write logic; caller owns authorization and transaction.（文件标题、模块说明或声明名称） |
| app/crm/relations.py | 16 | 其他：Validate parent identity on the same transaction used by CRM writers.（文件标题、模块说明或声明名称） |

## app\intelligence

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| app/intelligence/__init__.py | 0 | 其他（路径和后缀未命中上述分类） |
| app/intelligence/cli_reader.py | 278 | 其他：Read-only WeCom CLI adapter. Remote context strings are never executed or forwarded.（文件标题、模块说明或声明名称） |
| app/intelligence/crm_sync.py | 437 | 其他：CRM synchronization for the two market-intelligence tables only.（文件标题、模块说明或声明名称） |
| app/intelligence/history.py | 90 | 其他：Explicit, document-bound historical run exclusions; strict by default.（文件标题、模块说明或声明名称） |
| app/intelligence/products.py | 26 | 其他（路径和后缀未命中上述分类） |
| app/intelligence/repository.py | 553 | 其他：save_lead_signal、start_intelligence_run、finish_intelligence_run（文件标题、模块说明或声明名称） |
| app/intelligence/runtime.py | 309 | 其他：Standalone collection / two-table synchronization command line.（文件标题、模块说明或声明名称） |
| app/intelligence/scoped_writer.py | 72 | 其他：Shared lookup for new scope rows, then the existing batched linked writer.（文件标题、模块说明或声明名称） |
| app/intelligence/scopes.py | 201 | 其他：Persistent per-collection work queue in the existing shared logs mount.（文件标题、模块说明或声明名称） |
| app/intelligence/service.py | 98 | 其他：research_product（文件标题、模块说明或声明名称） |

## app\intelligence\collectors

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| app/intelligence/collectors/__init__.py | 0 | 其他（路径和后缀未命中上述分类） |
| app/intelligence/collectors/clinical_trials.py | 281 | 其他：search_studies、extract_company_signals、calculate_clinical_trial_score（文件标题、模块说明或声明名称） |

## app\intelligence\collectors\openfda

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| app/intelligence/collectors/openfda/__init__.py | 0 | 其他（路径和后缀未命中上述分类） |
| app/intelligence/collectors/openfda/client.py | 76 | 其他：OpenFDAError、request_openfda（文件标题、模块说明或声明名称） |
| app/intelligence/collectors/openfda/drugsfda.py | 166 | 其他：search_drugsfda、extract_drugsfda_signals（文件标题、模块说明或声明名称） |
| app/intelligence/collectors/openfda/enforcement.py | 159 | 其他：search_enforcement、extract_enforcement_signals（文件标题、模块说明或声明名称） |
| app/intelligence/collectors/openfda/label.py | 211 | 其他：search_labels、extract_label_signals（文件标题、模块说明或声明名称） |
| app/intelligence/collectors/openfda/ndc.py | 219 | 其他：search_ndc、classify_ndc_signal、extract_ndc_signals（文件标题、模块说明或声明名称） |
| app/intelligence/collectors/openfda/orangebook.py | 538 | 其他：search_orangebook_by_application、extract_orangebook_signals（文件标题、模块说明或声明名称） |
| app/intelligence/collectors/openfda/shortages.py | 188 | 其他：search_shortages、extract_shortage_signals（文件标题、模块说明或声明名称） |

## app\leads

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| app/leads/__init__.py | 1 | 其他：Sales leads, separate from the AI screening pool.（文件标题、模块说明或声明名称） |
| app/leads/service.py | 118 | 其他：Trusted-principal lead actions; registration never generates or sends mail.（文件标题、模块说明或声明名称） |
| app/leads/store.py | 387 | 其他：Short PostgreSQL transactions for sales leads. Never call mail or model providers.（文件标题、模块说明或声明名称） |

## app\mail

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| app/mail/__init__.py | 1 | 其他：Mailbox binding, drafts, and synchronization services.（文件标题、模块说明或声明名称） |
| app/mail/accounts.py | 92 | 其他：Named mailbox routing. No fallback to the owner's password or signature.（文件标题、模块说明或声明名称） |
| app/mail/attachments.py | 79 | 其他：Freeze owner-scoped originals for MIME; never parse documents or expose bytes to AI.（文件标题、模块说明或声明名称） |
| app/mail/auto_save.py | 119 | 其他：Channel-issued draft-saving authorization.（文件标题、模块说明或声明名称） |
| app/mail/batch.py | 368 | 其他：Contact batches: upload, suggestions, exact review, then draft-only execution.（文件标题、模块说明或声明名称） |
| app/mail/batch_generation.py | 82 | 其他：Generate suggestions from bounded external evidence and versioned approved facts.（文件标题、模块说明或声明名称） |
| app/mail/batch_preview.py | 136 | 其他：Read-only upload summary. Cross-owner lookup exposes existence and salesperson names only.（文件标题、模块说明或声明名称） |
| app/mail/batch_store.py | 115 | 其他：PostgreSQL batch state; all public accesses are scoped to actor AND mailbox.（文件标题、模块说明或声明名称） |
| app/mail/batch_xlsx.py | 198 | 其他：Bounded XLSX contact preview. Does not execute formulas or external links.（文件标题、模块说明或声明名称） |
| app/mail/cleanup.py | 163 | 其他：Explicit version-bound MOVE to Trash. Historical and send ledgers are retained.（文件标题、模块说明或声明名称） |
| app/mail/crm_projection.py | 157 | 其他：Opt-in PG -> dedicated WeCom mail table. PG remains the sole body master.（文件标题、模块说明或声明名称） |
| app/mail/draft_html.py | 134 | 其他：Edit mapped visible words while preserving existing HTML markup, never render it.（文件标题、模块说明或声明名称） |
| app/mail/draft_merge.py | 78 | 其他：Conservative plain-text three-way merge and signed mailbox revision proofs.（文件标题、模块说明或声明名称） |
| app/mail/draft_recovery.py | 159 | 其他：Bounded, evidence-based recovery of client-rewritten drafts; no model calls.（文件标题、模块说明或声明名称） |
| app/mail/engagement.py | 55 | 其他：Owner-scoped outreach evidence; non-auto receipt is not confirmed human intent.（文件标题、模块说明或声明名称） |
| app/mail/filtering.py | 16 | 其他：Cheap header triage; uncertain messages are never declared customer replies.（文件标题、模块说明或声明名称） |
| app/mail/followup.py | 153 | 其他：Follow-up schedule: derive due briefs from synced sends and replies.（文件标题、模块说明或声明名称） |
| app/mail/idle.py | 143 | 其他：IMAP IDLE is a wake-up signal; sync_user remains the only ingestion path.（文件标题、模块说明或声明名称） |
| app/mail/pilot.py | 647 | 其他：Allowlisted mailboxes: model proposes text; human confirms; IMAP only, never SMTP.（文件标题、模块说明或声明名称） |
| app/mail/quality.py | 21 | 其他：Shared deterministic checks for the current single or batch send snapshot.（文件标题、模块说明或声明名称） |
| app/mail/research.py | 249 | 其他：Authorized batch research; reuse the bounded Node IQS/evidence implementation.（文件标题、模块说明或声明名称） |
| app/mail/research_store.py | 80 | 其他：Durable, owner-scoped state for background company research.（文件标题、模块说明或声明名称） |
| app/mail/sales_intake.py | 192 | 其他：Opt-in PG post-processing. Uncertain mail never creates a sales entity.（文件标题、模块说明或声明名称） |
| app/mail/send_batch_store.py | 82 | 其他：Durable owner-scoped send queue; SMTP outcomes remain in mail_send_actions.（文件标题、模块说明或声明名称） |
| app/mail/sending.py | 213 | 其他：Explicit, owner-scoped SMTP submission. Draft editing stays in pilot.py.（文件标题、模块说明或声明名称） |
| app/mail/sending_batch.py | 198 | 其他：Freeze, sample-review, explicitly approve, then submit a serial background queue.（文件标题、模块说明或声明名称） |
| app/mail/setup.py | 196 | 其他：Private-chat bearer invitations and encrypted mailbox configuration storage.（文件标题、模块说明或声明名称） |
| app/mail/setup_api.py | 61 | 其他：Expose ONLY this app through a trusted HTTPS reverse proxy, never app.api.（文件标题、模块说明或声明名称） |
| app/mail/store.py | 309 | 其他：PostgreSQL persistence for the opt-in mail pilot. No mailbox credentials here.（文件标题、模块说明或声明名称） |
| app/mail/sync.py | 268 | 其他：Bounded IMAP batches. Checkpoints and final mailbox text, not model drafts, are authoritative.（文件标题、模块说明或声明名称） |
| app/mail/sync_control.py | 9 | 其他：Administrator rollout gate; binding and drafts do not enable historical imports.（文件标题、模块说明或声明名称） |

## app\mappings

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| app/mappings/__init__.py | 0 | 其他（路径和后缀未命中上述分类） |
| app/mappings/contacts.py | 66 | 其他（路径和后缀未命中上述分类） |
| app/mappings/customers.py | 77 | 其他（路径和后缀未命中上述分类） |
| app/mappings/fda_503b_facilities.py | 59 | 其他（路径和后缀未命中上述分类） |
| app/mappings/intelligence_runs.py | 32 | 其他（路径和后缀未命中上述分类） |
| app/mappings/lead_screening_results.py | 237 | 其他（路径和后缀未命中上述分类） |
| app/mappings/lead_signals.py | 97 | 其他（路径和后缀未命中上述分类） |
| app/mappings/opportunities.py | 71 | 其他（路径和后缀未命中上述分类） |
| app/mappings/sales_activities.py | 109 | 其他（路径和后缀未命中上述分类） |

## app\screening

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| app/screening/__init__.py | 0 | 其他（路径和后缀未命中上述分类） |
| app/screening/candidate_screening_runner.py | 353 | 其他：fetch_candidates、candidate_code、build_candidate_prompt（文件标题、模块说明或声明名称） |
| app/screening/lead_screening_runner.py | 1086 | 其他：get_client、fetch_signals、fetch_top_signals（文件标题、模块说明或声明名称） |

## app\search

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| app/search/__init__.py | 5 | 其他：Public-web search connectors used by the local agent.（文件标题、模块说明或声明名称） |
| app/search/aliyun.py | 79 | 其他：SearchNotConfigured、AliyunWebSearch（文件标题、模块说明或声明名称） |

## app\tools

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| app/tools/__init__.py | 0 | 工具（脚本或工具目录） |
| app/tools/intelligence.py | 121 | 工具：search_intelligence（文件标题、模块说明或声明名称） |

## archive

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| archive/intelligence_service_fda_legacy.py | 333 | 其他：归档模块：openFDA 采集的历史（死）实现。（文件标题、模块说明或声明名称） |
| archive/test_fda_service_legacy.py | 60 | 测试：归档脚本：openFDA 历史（死）实现的验证脚本。（文件标题、模块说明或声明名称） |
| archive/test_intelligence_runs_sync_legacy.py | 40 | 测试：归档脚本：运行记录表同步的历史测试脚本。（文件标题、模块说明或声明名称） |

## archive\app

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| archive/app/api_backup.py | 446 | 其他（路径和后缀未命中上述分类） |
| archive/app/sync_engine_old.py | 723 | 其他（路径和后缀未命中上述分类） |

## archive\app\agent

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| archive/app/agent/ui.py | 53 | 其他（路径和后缀未命中上述分类） |

## archive\app\wechat

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| archive/app/wechat/wechat_doc_info_service.py | 353 | 其他：Python version of WechatDocInfoService.java.（文件标题、模块说明或声明名称） |

## database

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| database/schema.sql | 538 | 其他（路径和后缀未命中上述分类） |

## deploy\cron

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| deploy/cron/utide-mail-test-sync | 5 | 其他（路径和后缀未命中上述分类） |

## deploy\mail-idle

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| deploy/mail-idle/.env.mail-runtime.example | 28 | 其他（路径和后缀未命中上述分类） |
| deploy/mail-idle/Dockerfile | 15 | 入口（常见入口文件名） |
| deploy/mail-idle/requirements.txt | 1 | 其他（路径和后缀未命中上述分类） |

## deploy\mail-skills

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| deploy/mail-skills/install-workspace-skills.sh | 44 | 其他（路径和后缀未命中上述分类） |

## deploy\market-intelligence

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| deploy/market-intelligence/.dockerignore | 7 | 其他（路径和后缀未命中上述分类） |
| deploy/market-intelligence/.env.example | 42 | 其他（路径和后缀未命中上述分类） |
| deploy/market-intelligence/Dockerfile | 22 | 入口（常见入口文件名） |
| deploy/market-intelligence/README.md | 130 | 其他：市场情报独立包：CLI 读取 + Webhook 写入（文件标题、模块说明或声明名称） |
| deploy/market-intelligence/VALIDATION.md | 36 | 其他：20261017-cli 验证记录（文件标题、模块说明或声明名称） |
| deploy/market-intelligence/compose.yaml | 67 | 配置（路径命名或配置后缀） |
| deploy/market-intelligence/requirements.txt | 5 | 其他（路径和后缀未命中上述分类） |

## deploy\market-intelligence\sql

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| deploy/market-intelligence/sql/001_intelligence_tables.sql | 55 | 其他（路径和后缀未命中上述分类） |
| deploy/market-intelligence/sql/002_runtime.sql | 97 | 其他（路径和后缀未命中上述分类） |

## dev

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| dev/Dockerfile | 14 | 入口（常见入口文件名） |
| dev/bridge.key | 1 | 其他（路径和后缀未命中上述分类） |
| dev/customer_email_interactions.sql | 42 | 其他（路径和后缀未命中上述分类） |
| dev/init.sql | 90 | 其他（路径和后缀未命中上述分类） |

## docs

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| docs/Docker镜像开发与部署入门指南.md | 820 | 其他：Docker 镜像开发与部署入门指南（文件标题、模块说明或声明名称） |
| docs/OpenClaw业务助手架构与开发技术需求.md | 482 | 其他（路径和后缀未命中上述分类） |
| docs/README.local.md | 39 | 其他：项目文档导航（本地工作副本）（文件标题、模块说明或声明名称） |
| docs/README.md | 32 | 其他：项目文档（文件标题、模块说明或声明名称） |
| docs/api-reference.md | 592 | 其他：接口参考（API Reference）（文件标题、模块说明或声明名称） |
| docs/batch_scoring.md | 36 | 其他：Batch scoring（文件标题、模块说明或声明名称） |
| docs/company-decision-maker-research-20261030.md | 33 | 其他：公司识别与决策人调查调整（文件标题、模块说明或声明名称） |
| docs/company-direct-research-20261027.md | 231 | 其他：公司调查与邮件续改统一更新（2026-10-27）（文件标题、模块说明或声明名称） |
| docs/company-research-batch-optimization-20261026.md | 41 | 其他：海外名单调查：引擎与后台批量任务优化（文件标题、模块说明或声明名称） |
| docs/crm-batch-card-r12-2.md | 31 | 其他：CRM 批次与卡片修正 r12-2（2026-11-03）（文件标题、模块说明或声明名称） |
| docs/crm-flexible-management-design-20261103.md | 237 | 其他：CRM 灵活录入技术方案与实施分工（2026-11-03）（文件标题、模块说明或声明名称） |
| docs/crm-flexible-management-prd-20261103.md | 133 | 其他：CRM 自然语言灵活录入需求（2026-11-03）（文件标题、模块说明或声明名称） |
| docs/crm-four-sync-20261102-r1.md | 78 | 其他：R9 四表独立同步补充（文件标题、模块说明或声明名称） |
| docs/crm-inbound-sync-handoff.md | 58 | 其他：CRM 四表回读、清理与受控回传：接入清单（文件标题、模块说明或声明名称） |
| docs/crm-intake-blockers-adjustment-20261103.md | 37 | 其他：CRM 写入阻塞调整记录（2026-11-03）（文件标题、模块说明或声明名称） |
| docs/crm-intake-blockers-r1-20261103.md | 40 | 其他：CRM 写入阻塞最小修复 r1（2026-11-03）（文件标题、模块说明或声明名称） |
| docs/crm-intake-e2e-matrix-20261103.md | 86 | 其他：CRM 录入闭环端到端验收矩阵（2026-11-03）（文件标题、模块说明或声明名称） |
| docs/crm-pg-relationship-findings-20261103.md | 53 | 其他：PG关联核查结果（用户回传，2026-11-03）（文件标题、模块说明或声明名称） |
| docs/crm-r12-delivery-20261103.md | 41 | 其他：历史候选记录（已被统一交付替代）（文件标题、模块说明或声明名称） |
| docs/crm-r13-2-acceptance-20261104.md | 408 | 其他：r13-2 测试 API 业务验收用例（2026-11-04）（文件标题、模块说明或声明名称） |
| docs/crm-r13-deployment-20261103.md | 30 | 其他：CRM 闭环与发送通道依赖统一候选 r13-1（文件标题、模块说明或声明名称） |
| docs/crm-unified-r12-20261103.md | 83 | 其他：CRM / 邮件自动线索统一部署 r12-1（文件标题、模块说明或声明名称） |
| docs/crm-unified-verification-20261103.json | 34 | 配置（路径命名或配置后缀） |
| docs/development-alignment.md | 47 | 其他：开发前 PRD 与技术设计核对（文件标题、模块说明或声明名称） |
| docs/development-source-layout-20261024.md | 75 | 其他：开发源码、发布与服务器目录（文件标题、模块说明或声明名称） |
| docs/development.md | 150 | 其他：共同开发环境（文件标题、模块说明或声明名称） |
| docs/docs整理评估-20261026.md | 146 | 其他：docs 整理评估（文件标题、模块说明或声明名称） |
| docs/document-parser-reuse-audit-20261031.md | 52 | 其他：文件解析现成能力核查（2026-10-31）（文件标题、模块说明或声明名称） |
| docs/document-reader-design-20261031.md | 21 | 其他：通用文件读取工具设计与实施记录（文件标题、模块说明或声明名称） |
| docs/draft-content-fix-20261024-v2.md | 13 | 其他：草稿内容比较修复 v2（文件标题、模块说明或声明名称） |
| docs/draft-header-loss-investigation-20261026.md | 49 | 其他：邮箱手改后原稿无法定位：只读核查（文件标题、模块说明或声明名称） |
| docs/draft-identity-deploy-20261026.md | 64 | 其他：v5 草稿定位增量包部署（文件标题、模块说明或声明名称） |
| docs/draft-identity-fix-20261026.md | 47 | 其他：草稿续改定位修复（2026-10-26）（文件标题、模块说明或声明名称） |
| docs/draft-identity-investigation-20261024.md | 17 | 其他：草稿重复与内容冲突核查（文件标题、模块说明或声明名称） |
| docs/exhibitor_screening.md | 30 | 其他：参展商名单筛选（文件标题、模块说明或声明名称） |
| docs/fda_503b_lead_linking.md | 49 | 其他：FDA 503B → AI客户线索筛选（文件标题、模块说明或声明名称） |
| docs/fix-identity-table-20261102-r11.md | 161 | 其他：r11 修复：无 sender 轮次的身份兜底 + 表格按行聚合（文件标题、模块说明或声明名称） |
| docs/handoff-dedupe-grading-20261104.md | 166 | 其他：交接提示词：CRM 查重规则分级（2026-11-04）（文件标题、模块说明或声明名称） |
| docs/handoff-fix-intake-blockers-20261103.md | 414 | 其他：交接任务书：CRM 批量录入写入链路阻塞修复（2026-11-03）（文件标题、模块说明或声明名称） |
| docs/handoff-package-send-channel-20261103.md | 246 | 其他：交接：下次打包必须补齐发送通道文件，并验收发送端（文件标题、模块说明或声明名称） |
| docs/handoff-prompt-crm-card-r12-20261103.md | 370 | prompt模板：交接提示词：CRM 录入确认流程与卡片可用性改造（r12）（文件标题、模块说明或声明名称） |
| docs/handoff-prompt-crm-confirm-paging-20261102.md | 218 | prompt模板：交接：CRM 批量确认「异常行摘要 + 文本分页 + 行摘要绑定」（文件标题、模块说明或声明名称） |
| docs/handoff-prompt-send-auth-20261102.md | 163 | prompt模板：交接提示词：修复企微邮件「发送授权」链路（文件标题、模块说明或声明名称） |
| docs/handoff-prompt-session-freshness-20261102.md | 55 | prompt模板：交接提示词：客户查询正确性与旧会话规则刷新（文件标题、模块说明或声明名称） |
| docs/handoff-r13-2-test-state-20261104.md | 113 | 其他：交接提示词：r13-2 验收现状与测试方法（2026-11-04 15:30）（文件标题、模块说明或声明名称） |
| docs/handoff-single-writer-architecture-20261103.md | 228 | 其他：架构决策与任务书：PG 单一事实源，智能表格只读呈现（2026-11-03）（文件标题、模块说明或声明名称） |
| docs/html-draft-deploy-20261026.md | 90 | 其他：HTML保留与网页邮箱重存稿恢复（文件标题、模块说明或声明名称） |
| docs/leads-customer-funnel.md | 76 | 其他：线索与客户漏斗数据模型（文件标题、模块说明或声明名称） |
| docs/live-draft-merge-20261024-v3.md | 25 | 其他：邮箱实时草稿合并 v3（文件标题、模块说明或声明名称） |
| docs/mail-acceptance-fix-20261024.md | 49 | 其他：邮箱验收修复候选 v1（2026-10-24）（文件标题、模块说明或声明名称） |
| docs/mail-acceptance-fix-verification-20261024.md | 13 | 其他：验收修复包验证记录（文件标题、模块说明或声明名称） |
| docs/mail-attachment-lookup-deploy-20261102.md | 96 | 其他：附件读取与保存授权修复（文件标题、模块说明或声明名称） |
| docs/mail-auto-sync.md | 77 | 其他：邮件自动入库：每分钟轮询备选（已被 IDLE 方案取代）（文件标题、模块说明或声明名称） |
| docs/mail-batch-deploy.md | 100 | 其他：XLSX 线索批量邮件：集成与验收（文件标题、模块说明或声明名称） |
| docs/mail-batch-draft-link-20261027.md | 26 | 其他：批量草稿与单封续改衔接（文件标题、模块说明或声明名称） |
| docs/mail-batch-lockfix-20261021-v2.md | 22 | 其他：邮件批次修复 v2（文件标题、模块说明或声明名称） |
| docs/mail-batch-lockfix-20261021.md | 31 | 其他：批次生成/恢复锁超时修复（文件标题、模块说明或声明名称） |
| docs/mail-business-technical-cost-review.md | 99 | 其他：邮箱模块：业务、实际流程、技术与成本评估（文件标题、模块说明或声明名称） |
| docs/mail-conversation-deploy-20261031.md | 40 | 其他：邮箱统一处理与企微文字选择：增量交付（文件标题、模块说明或声明名称） |
| docs/mail-conversation-scope-20261031.md | 69 | 其他：邮箱统一入口与企微任务续接：需求核对（文件标题、模块说明或声明名称） |
| docs/mail-crm-projection-20261031.md | 75 | 其他：邮件到企微 CRM 投影（2026-10-31，默认关闭）（文件标题、模块说明或声明名称） |
| docs/mail-current-flow.md | 129 | 其他：邮箱试验当前链路与功能（文件标题、模块说明或声明名称） |
| docs/mail-demo-skill-deploy.md | 204 | 其他：首封邮件 Skill：部署和验收（文件标题、模块说明或声明名称） |
| docs/mail-draft-presence-fix-20261030.md | 106 | 其他：草稿实时存在性修复 r3（包含r2）（文件标题、模块说明或声明名称） |
| docs/mail-draft-replace-dual-deploy-20261102.md | 109 | 其他：双环境邮件草稿替换修复（文件标题、模块说明或声明名称） |
| docs/mail-dual-openclaw.md | 63 | 其他：共用 OpenClaw 的正式／测试机器人（文件标题、模块说明或声明名称） |
| docs/mail-feature-status.md | 107 | 其他：邮箱模块功能与待办总览（文件标题、模块说明或声明名称） |
| docs/mail-field-assessment.md | 68 | 其他：询盘回复字段评估（2026-10-16）（文件标题、模块说明或声明名称） |
| docs/mail-generation-usage.md | 26 | 其他：批量邮件后端模型用量（文件标题、模块说明或声明名称） |
| docs/mail-html-browserless-deployment-20261026.md | 168 | 其他：HTML 草稿与 Browserless 合并发布（2026-10-26）（文件标题、模块说明或声明名称） |
| docs/mail-idle-deploy.md | 139 | 其他：邮箱到信自动入库：IDLE 监听部署指南（文件标题、模块说明或声明名称） |
| docs/mail-module-handoff.md | 90 | 其他：邮箱模块交接清单（2026-10-16）（文件标题、模块说明或声明名称） |
| docs/mail-operations-overview.md | 66 | 其他：邮箱模块运行总览（文件标题、模块说明或声明名称） |
| docs/mail-operations-v5.md | 98 | 其他：当前邮箱服务的固定管理入口（文件标题、模块说明或声明名称） |
| docs/mail-optimization-handoff-20261023.md | 218 | 其他：邮箱优化交接（2026-10-23）（文件标题、模块说明或声明名称） |
| docs/mail-overseas-research-deployment-20261026.md | 117 | 其他：海外名单调查更新部署说明（2026-10-26）（文件标题、模块说明或声明名称） |
| docs/mail-pilot-plan.md | 38 | 其他：两人邮箱试验实施记录（2026-10-15）（文件标题、模块说明或声明名称） |
| docs/mail-pilot.md | 137 | 其他：两人共用OpenClaw的邮箱试验（文件标题、模块说明或声明名称） |
| docs/mail-production-env-guide.md | 33 | 其他：QiGang 正式邮件配置模板（2026-10-21）（文件标题、模块说明或声明名称） |
| docs/mail-production-first-step.md | 37 | 其他：正式复用与线索开发：先做什么（文件标题、模块说明或声明名称） |
| docs/mail-production-leads-scope.md | 123 | 其他：邮箱功能复用到正式环境与销售线索流程（文件标题、模块说明或声明名称） |
| docs/mail-production-rollout.md | 215 | 其他：QiGang 邮件模块正式部署与切换方案（文件标题、模块说明或声明名称） |
| docs/mail-production-schema-review.md | 79 | 其他：正式数据库结构核对结果（文件标题、模块说明或声明名称） |
| docs/mail-products-design.md | 123 | 其他：邮件回复中的公司产品资料（2026-10-16）（文件标题、模块说明或声明名称） |
| docs/mail-release-install.md | 98 | 其他：邮箱联调统一包 r1 安装说明（文件标题、模块说明或声明名称） |
| docs/mail-release-review.md | 41 | 其他：邮箱联调统一交付复核（2026-10-17，r1）（文件标题、模块说明或声明名称） |
| docs/mail-release-v5-server-test.md | 99 | 其他：v5-r1 历史部署记录：签名、草稿授权、名单调查（文件标题、模块说明或声明名称） |
| docs/mail-research-flow-draft.md | 52 | 其他：首次触达前背调、画像与邮件回流设计草案（文件标题、模块说明或声明名称） |
| docs/mail-send-auth-deploy-20261102.md | 97 | 其他：邮件发送授权增量候选包 r4（文件标题、模块说明或声明名称） |
| docs/mail-send-auth-progress-20261102.md | 53 | 其他：邮件发送授权修复核对（2026-11-02）（文件标题、模块说明或声明名称） |
| docs/mail-sending-deployment-20261030.md | 165 | 其他：邮件发送模块统一部署：20261030-smtp-r1（文件标题、模块说明或声明名称） |
| docs/mail-server-test-guide.md | 285 | 其他：邮箱联调交接与后续需求（文件标题、模块说明或声明名称） |
| docs/mail-signature-hotfix-deploy-20261024.md | 60 | 其他：签名与终端绑定增量包（2026-10-24）（文件标题、模块说明或声明名称） |
| docs/mail-skills-products-update.md | 60 | 其他：邮件Skill与产品资料更新包（文件标题、模块说明或声明名称） |
| docs/mail-smtp-plain-fix-20261030.md | 96 | 其他：SMTP纯文本草稿兼容修复 r2（文件标题、模块说明或声明名称） |
| docs/mail-tools-dual-deploy.md | 125 | 其他：邮箱工具 v2：正式与测试部署（文件标题、模块说明或声明名称） |
| docs/mail-unified-release.md | 73 | 其他：线索与XLSX批量邮件统一交付包（文件标题、模块说明或声明名称） |
| docs/mail-usage-compact-deploy-20261026.md | 91 | 其他：v5 用量统计与精简邮件 Skill 增量包（文件标题、模块说明或声明名称） |
| docs/market-intelligence-history-update.md | 72 | 其他：历史待处理清单兼容更新（2026-10-19）（文件标题、模块说明或声明名称） |
| docs/market-intelligence-manual-table-access.md | 54 | 其他：人工创建的市场情报智能表格：读取接入核查（文件标题、模块说明或声明名称） |
| docs/market-intelligence-rate-update.md | 58 | 其他：2026-10-17 调用限制修复更新（文件标题、模块说明或声明名称） |
| docs/market-intelligence-scoped-update.md | 76 | 其他：2026-10-20 按采集批次同步更新（文件标题、模块说明或声明名称） |
| docs/outreach_workbench.md | 122 | 其他：企微外联工作台 MVP — 配置与验收（文件标题、模块说明或声明名称） |
| docs/project-handover.md | 223 | 其他：项目交接与运维手册（文件标题、模块说明或声明名称） |
| docs/sales-leads-test-guide.md | 92 | 其他：销售线索邮件版：测试验收指南（文件标题、模块说明或声明名称） |
| docs/server-deployment.md | 86 | 其他：服务器联调与环境变量（文件标题、模块说明或声明名称） |
| docs/session-freshness-investigation-20261031.md | 42 | 其他：会话实时性与统一规则更新排查（文件标题、模块说明或声明名称） |
| docs/shared-agent-isolation-package.md | 107 | 其他：共享正式 Agent 用户隔离增量部署包（文件标题、模块说明或声明名称） |
| docs/shared-agent-user-isolation.md | 106 | 其他：正式共享 Agent 的最小用户隔离改动（文件标题、模块说明或声明名称） |
| docs/shared-crm-batch-attachment-refresh-20261102.md | 65 | 其他：批量CRM、附件时序与原生规则刷新（文件标题、模块说明或声明名称） |
| docs/unified-deploy-20261031-r7.md | 245 | 其他：统一部署包 2026-10-31 r7（文件标题、模块说明或声明名称） |
| docs/unified-deploy-20261031.md | 262 | 其他：统一部署包 2026-10-31 r6（文件标题、模块说明或声明名称） |
| docs/unified-deploy-20261102-r10-1.md | 102 | 其他：R10.1 预览可读性与去重（文件标题、模块说明或声明名称） |
| docs/unified-deploy-20261102-r10.md | 197 | 其他：R10 CRM 确认链路修复（文件标题、模块说明或声明名称） |
| docs/unified-deploy-20261102-r9.md | 77 | 其他：统一增量 r9：CRM录入、附件时序与确认分页（文件标题、模块说明或声明名称） |
| docs/unified-deploy-r8-20261102.md | 67 | 其他：统一部署 r7 + r8 通道修复：服务器执行记录（2026-11-02）（文件标题、模块说明或声明名称） |
| docs/wecom-task-display-fix-20261027.md | 61 | 其他：附件引用与企微排版修复（文件标题、模块说明或声明名称） |
| docs/wecom-ui-hotfix.md | 121 | 其他：企微展示修复：隐藏卡片 JSON 与显示执行阶段（文件标题、模块说明或声明名称） |
| docs/xlsx-flexible-intake-20261031.md | 27 | 其他：非模板XLSX解析调整（文件标题、模块说明或声明名称） |
| docs/代码运行与OpenClaw调用详解.md | 402 | 其他（路径和后缀未命中上述分类） |
| docs/双环境邮件发布固定流程.md | 34 | 其他：上面通过，并已暂停两机器人任务后：（文件标题、模块说明或声明名称） |

## docs\.obsidian

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| docs/.obsidian/app.json | 9 | 配置（路径命名或配置后缀） |
| docs/.obsidian/appearance.json | 1 | 配置（路径命名或配置后缀） |
| docs/.obsidian/core-plugins.json | 32 | 配置（路径命名或配置后缀） |
| docs/.obsidian/workspace.json | 230 | 配置（路径命名或配置后缀） |

## docs\archive\2026-10-26

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| docs/archive/2026-10-26/README.md | 68 | 其他：历史文档归档（2026-10-26）（文件标题、模块说明或声明名称） |
| docs/archive/2026-10-26/acceptance-followup-20261024.md | 25 | 其他：v3 真实验收后续排查（文件标题、模块说明或声明名称） |
| docs/archive/2026-10-26/archive-manifest.json | 342 | 配置（路径命名或配置后缀） |
| docs/archive/2026-10-26/live-draft-merge-verification-20261024.md | 17 | 其他：v3 合并验证与接手状态（文件标题、模块说明或声明名称） |
| docs/archive/2026-10-26/market-intelligence-cleanup-assessment.md | 38 | 其他：市场情报拆分后的原项目清理评估（文件标题、模块说明或声明名称） |
| docs/archive/2026-10-26/market-intelligence-package-design.md | 55 | 其他：市场情报独立部署包设计（文件标题、模块说明或声明名称） |
| docs/archive/2026-10-26/merge-manifest.json | 224 | 配置（路径命名或配置后缀） |
| docs/archive/2026-10-26/openclaw-alignment-audit.md | 151 | 其他：OpenClaw 对齐盘点与执行记录（文件标题、模块说明或声明名称） |
| docs/archive/2026-10-26/token-consumption-analysis-20261024.md | 659 | 其他：Token 消耗分析与降本方案（2026-10-24）（文件标题、模块说明或声明名称） |
| docs/archive/2026-10-26/合并记录.md | 37 | 其他：文档合并结果（2026-10-26）（文件标题、模块说明或声明名称） |

## docs\archive\2026-10-26\merged

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| docs/archive/2026-10-26/merged/OpenClaw双Agent配置复用手册.md | 163 | 其他：OpenClaw 测试与正式双 Agent 配置复用手册（文件标题、模块说明或声明名称） |
| docs/archive/2026-10-26/merged/PROJECT-HANDOVER.md | 271 | 其他：Utide 项目交接与运维手册（文件标题、模块说明或声明名称） |
| docs/archive/2026-10-26/merged/codex-global-preferences.md | 13 | 其他：用户长期工作偏好（文件标题、模块说明或声明名称） |
| docs/archive/2026-10-26/merged/docker.md | 47 | 其他：Docker 运行说明（文件标题、模块说明或声明名称） |
| docs/archive/2026-10-26/merged/邮件模块现状.md | 32 | 其他（路径和后缀未命中上述分类） |
| docs/archive/2026-10-26/merged/项目架构与环境通道总览.md | 168 | 其他：项目架构、路由与开发阶段总览（文件标题、模块说明或声明名称） |

## docs\archive\2026-10-26\superpowers\plans

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| docs/archive/2026-10-26/superpowers/plans/2026-10-16-market-intelligence-package.md | 52 | 其他：Market Intelligence Package Implementation Plan（文件标题、模块说明或声明名称） |
| docs/archive/2026-10-26/superpowers/plans/2026-10-17-intelligence-cli-reader.md | 17 | 其他：CLI 读取适配实施记录（文件标题、模块说明或声明名称） |
| docs/archive/2026-10-26/superpowers/plans/2026-10-20-intelligence-scoped-sync.md | 9 | 其他：Per-collection intelligence synchronization（文件标题、模块说明或声明名称） |
| docs/archive/2026-10-26/superpowers/plans/2026-10-20-sales-leads-mail.md | 79 | 其他：Sales Leads Mail Implementation Plan（文件标题、模块说明或声明名称） |
| docs/archive/2026-10-26/superpowers/plans/2026-10-20-xlsx-lead-mail-batch-progress.md | 21 | 其他：SDD ledger — plan: docs/superpowers/plans/2026-10-20-xlsx-lead-mail-batch.md（文件标题、模块说明或声明名称） |
| docs/archive/2026-10-26/superpowers/plans/2026-10-20-xlsx-lead-mail-batch.md | 89 | 其他：XLSX 线索邮件批次 Implementation Plan（文件标题、模块说明或声明名称） |
| docs/archive/2026-10-26/superpowers/plans/2026-10-24-mail-operations-entry.md | 8 | 其他：邮箱运维入口整理（文件标题、模块说明或声明名称） |

## docs\archive\2026-10-26\superpowers\specs

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| docs/archive/2026-10-26/superpowers/specs/2026-10-20-sales-leads-mail-design.md | 131 | 其他：销售线索与邮件闭环设计（文件标题、模块说明或声明名称） |
| docs/archive/2026-10-26/superpowers/specs/2026-10-20-xlsx-lead-mail-batch-design.md | 52 | 其他：XLSX 线索邮件批次（文件标题、模块说明或声明名称） |

## docs\superpowers\plans

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| docs/superpowers/plans/2026-10-23-mail-task-boundaries.md | 15 | 其他：邮箱独立化与任务边界实施计划（文件标题、模块说明或声明名称） |
| docs/superpowers/plans/2026-10-24-live-draft-merge.md | 12 | 其他：实时草稿合并实施计划与精简设计（文件标题、模块说明或声明名称） |
| docs/superpowers/plans/2026-10-26-browserless-research-fallback.md | 33 | 其他：Browserless 调查抓取后备实现计划（文件标题、模块说明或声明名称） |
| docs/superpowers/plans/2026-10-26-html-draft-recovery.md | 14 | 其他：HTML草稿恢复与保留格式实施（文件标题、模块说明或声明名称） |
| docs/superpowers/plans/2026-10-30-company-decision-makers.md | 26 | 其他：公司决策人调查实施计划（文件标题、模块说明或声明名称） |
| docs/superpowers/plans/2026-10-30-mail-sending.md | 53 | 其他：独立SMTP发送模块实施计划（文件标题、模块说明或声明名称） |
| docs/superpowers/plans/2026-10-31-mail-complete-loop.md | 31 | 其他：邮箱完整闭环统一实施计划（文件标题、模块说明或声明名称） |
| docs/superpowers/plans/2026-10-31-mail-conversation.md | 21 | 其他：邮箱与企微续接实施计划（文件标题、模块说明或声明名称） |
| docs/superpowers/plans/2026-11-02-shared-crm.md | 89 | 其他：10人共享 CRM 统一实施与验收计划（文件标题、模块说明或声明名称） |
| docs/superpowers/plans/2026-11-03-crm-identity-resolution.md | 82 | 其他：CRM 主体核实与录入闭环实施计划（文件标题、模块说明或声明名称） |
| docs/superpowers/plans/2026-11-03-crm-r12.md | 40 | 其他：CRM r12 Implementation Plan（文件标题、模块说明或声明名称） |

## docs\superpowers\specs

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| docs/superpowers/specs/2026-11-03-crm-identity-resolution-design.md | 122 | 其他：CRM 录入、主体核实与恢复闭环设计（r13）（文件标题、模块说明或声明名称） |
| docs/superpowers/specs/2026-11-03-crm-r12-design.md | 46 | 其他：CRM r12 设计与核对记录（文件标题、模块说明或声明名称） |

## materials\mail-batch

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| materials/mail-batch/README.md | 18 | 其他：邮件名单填写（文件标题、模块说明或声明名称） |
| materials/mail-batch/邮件名单模板.xlsx | 二进制 | 其他（路径和后缀未命中上述分类） |
| materials/mail-batch/邮件名单模板.xlsx.inspect.ndjson | 12 | 其他（路径和后缀未命中上述分类） |

## materials\mail-demo

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| materials/mail-demo/UTIDE_公司知识库_AI参考.md | 40 | 其他：UTIDE 公司介绍（文件标题、模块说明或声明名称） |
| materials/mail-demo/Utide_客户画像与评分.md | 55 | 其他（路径和后缀未命中上述分类） |
| materials/mail-demo/Utide_理想客户画像_ICP_V1.0.md | 242 | 其他：Utide 理想客户画像（ICP）与客户开发筛选标准（文件标题、模块说明或声明名称） |
| materials/mail-demo/Utide_首次触达邮件_参考与要求.md | 105 | 其他：Utide首次触达邮件：参考与要求（文件标题、模块说明或声明名称） |

## mcp

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| mcp/crm_server.py | 295 | 其他：normalize_opportunity、crm_search_customers、crm_search_contacts（文件标题、模块说明或声明名称） |

## modules\document_reader

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| modules/document_reader/pdf.mjs | 31 | 其他（路径和后缀未命中上述分类） |

## modules\iqs_search

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| modules/iqs_search/README.md | 35 | 其他：IQS 搜索入口候选（v2：证据片段 + 可信任务预算）（文件标题、模块说明或声明名称） |
| modules/iqs_search/browserless.mjs | 79 | 其他：renderWithBrowserless、BROWSERLESS_LIMITS（文件标题、模块说明或声明名称） |
| modules/iqs_search/browserless.test.mjs | 86 | 测试（测试路径或命名） |
| modules/iqs_search/budget.mjs | 108 | 其他：qualityLimits、budgetedSearch、budgetedFetch（文件标题、模块说明或声明名称） |
| modules/iqs_search/budget.test.mjs | 116 | 测试（测试路径或命名） |
| modules/iqs_search/evidence.mjs | 197 | 其他：extractEvidence、mergeEvidence（文件标题、模块说明或声明名称） |
| modules/iqs_search/fetch.mjs | 162 | 其他：fetchPage（文件标题、模块说明或声明名称） |
| modules/iqs_search/public-fetch.mjs | 53 | 其他：publicAddress、publicFetch（文件标题、模块说明或声明名称） |
| modules/iqs_search/quality.test.mjs | 59 | 测试（测试路径或命名） |
| modules/iqs_search/runner.mjs | 150 | 其他：storedEvidence、runResearch（文件标题、模块说明或声明名称） |
| modules/iqs_search/runner.test.mjs | 116 | 测试（测试路径或命名） |
| modules/iqs_search/search.mjs | 113 | 其他：compactResults、search（文件标题、模块说明或声明名称） |
| modules/iqs_search/search.test.mjs | 71 | 测试（测试路径或命名） |
| modules/iqs_search/task-scope.mjs | 91 | 其他：issueTaskScope、verifyTaskScope、resolveTaskScope（文件标题、模块说明或声明名称） |

## modules\wecom_entry

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| modules/wecom_entry/DEPLOYMENT.md | 95 | 其他：Utide 企微入口分流与附件要求（文件标题、模块说明或声明名称） |
| modules/wecom_entry/FILE-SUMMARY-v2.md | 123 | 其他：企微入口v2 · 文件接收汇总与疑似查重修订（文件标题、模块说明或声明名称） |
| modules/wecom_entry/MAIL-ADMIN-v2.md | 76 | 其他：v2-r2：管理员开通多人邮箱（文件标题、模块说明或声明名称） |
| modules/wecom_entry/MAILBOX-DRAFTS-v2.md | 82 | 其他：企微入口 v2：邮箱草稿与 CRM 解耦（文件标题、模块说明或声明名称） |
| modules/wecom_entry/README.md | 51 | 其他：企微销售助手入口模块（文件标题、模块说明或声明名称） |
| modules/wecom_entry/UPDATE-v2.md | 88 | 其他：入口模块v2：常见天气请求直接回复（文件标题、模块说明或声明名称） |

## modules\wecom_entry\runtime

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| modules/wecom_entry/runtime/AGENTS.fragment.md | 15 | 其他（路径和后缀未命中上述分类） |
| modules/wecom_entry/runtime/SHARED_AGENT_PRIVACY.fragment.md | 25 | 其他（路径和后缀未命中上述分类） |
| modules/wecom_entry/runtime/attachment-order.mjs | 59 | 其他：AttachmentOrder、attachmentOrder（文件标题、模块说明或声明名称） |
| modules/wecom_entry/runtime/conversation-channel.mjs | 184 | 其他：conversationInput、conversationFinished、conversationLifecycle（文件标题、模块说明或声明名称） |
| modules/wecom_entry/runtime/customer-query.mjs | 50 | 其他：customerListScope、customerListRequest、runCustomerList（文件标题、模块说明或声明名称） |
| modules/wecom_entry/runtime/entry.mjs | 205 | 其他：CAPABILITIES、PAIRING_HINT、isEntryTurn（文件标题、模块说明或声明名称） |
| modules/wecom_entry/runtime/research-budget.mjs | 46 | 其他：createResearchBudget、researchSummary、writingHandoff（文件标题、模块说明或声明名称） |
| modules/wecom_entry/runtime/save-grant.mjs | 104 | 其他：issueSaveGrant、verifySaveGrant、grantFile（文件标题、模块说明或声明名称） |
| modules/wecom_entry/runtime/save-intent.mjs | 74 | 其他：classifySaveIntent、isNewTaskBoundary、classifySendIntent（文件标题、模块说明或声明名称） |

## modules\wecom_entry\tests

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| modules/wecom_entry/tests/test_admin_package.py | 21 | 测试：AdminPackageTests（文件标题、模块说明或声明名称） |
| modules/wecom_entry/tests/test_entry.mjs | 122 | 测试（测试路径或命名） |
| modules/wecom_entry/tests/test_mail_skills_install.py | 71 | 测试：MailSkillInstallTests（文件标题、模块说明或声明名称） |
| modules/wecom_entry/tests/test_merge_continuation.mjs | 33 | 测试（测试路径或命名） |
| modules/wecom_entry/tests/test_patch.py | 90 | 测试：EntryPatchTests（文件标题、模块说明或声明名称） |
| modules/wecom_entry/tests/test_rules.py | 80 | 测试：RulesTests（文件标题、模块说明或声明名称） |
| modules/wecom_entry/tests/test_server_compat.py | 63 | 测试：Regression against the actual pre-v5 server channel, without secrets or config.（文件标题、模块说明或声明名称） |
| modules/wecom_entry/tests/test_task_boundary.mjs | 133 | 测试（测试路径或命名） |

## modules\wecom_entry\tests\fixtures

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| modules/wecom_entry/tests/fixtures/dispatch.mjs | 60 | 测试（测试路径或命名） |
| modules/wecom_entry/tests/fixtures/first-contact-deployed-v1.5.md | 138 | 测试：Utide 首次触达邮件（文件标题、模块说明或声明名称） |
| modules/wecom_entry/tests/fixtures/rules-server-20261024.md | 18 | 测试（测试路径或命名） |
| modules/wecom_entry/tests/fixtures/rules-v4.md | 37 | 测试（测试路径或命名） |
| modules/wecom_entry/tests/fixtures/rules-v5-expanded.md | 43 | 测试（测试路径或命名） |

## modules\wecom_entry\tests\fixtures\server-20261024

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| modules/wecom_entry/tests/fixtures/server-20261024/package.json | 81 | 测试（测试路径或命名） |

## modules\wecom_entry\tools

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| modules/wecom_entry/tools/build_admin_package.py | 40 | 工具：Immutable admin-mail v2-r2 package including mailbox-decoupling dependencies.（文件标题、模块说明或声明名称） |
| modules/wecom_entry/tools/build_package.py | 49 | 工具：Build an immutable, allowlisted channel-entry patch archive; no official code or secrets.（文件标题、模块说明或声明名称） |
| modules/wecom_entry/tools/install_mail_skills.py | 61 | 工具：Update only verified deployed mail Skill text; preserve product references and other workspace files.（文件标题、模块说明或声明名称） |
| modules/wecom_entry/tools/install_rules.py | 61 | 配置：Append the scoped sales rules, preserving an existing workspace AGENTS.md.（文件标题、模块说明或声明名称） |
| modules/wecom_entry/tools/patch_channel.py | 235 | 工具：Guarded entry flow for the verified WeCom 2026.7.2 channel; preview by default.（文件标题、模块说明或声明名称） |

## openclaw-handoff

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| openclaw-handoff/HANDOFF.md | 493 | 其他：Utide WeCom / OpenClaw Engineering Handoff（文件标题、模块说明或声明名称） |
| openclaw-handoff/dual-agent.config.fragment.json | 46 | 配置（路径命名或配置后缀） |
| openclaw-handoff/openclaw.config.sanitized.json | 494 | 配置（路径命名或配置后缀） |

## openclaw-handoff\channel-ui

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| openclaw-handoff/channel-ui/utide-mail-batch.mjs | 63 | 其他：importMailBatch（文件标题、模块说明或声明名称） |
| openclaw-handoff/channel-ui/utide-wecom-ui.mjs | 176 | 其他：isUiTurn、enableUiFrame、sanitizeUiText（文件标题、模块说明或声明名称） |

## openclaw-handoff\workspace\wecom-crm

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| openclaw-handoff/workspace/wecom-crm/AGENTS.md | 222 | 配置：AGENTS.md - Your Workspace（文件标题、模块说明或声明名称） |
| openclaw-handoff/workspace/wecom-crm/HEARTBEAT.md | 5 | 其他：Keep this file empty (or with only comments) to skip heartbeat API calls.（文件标题、模块说明或声明名称） |
| openclaw-handoff/workspace/wecom-crm/IDENTITY.md | 25 | 其他：IDENTITY.md - Who Am I?（文件标题、模块说明或声明名称） |
| openclaw-handoff/workspace/wecom-crm/SOUL.md | 42 | 配置：SOUL.md - Who You Are（文件标题、模块说明或声明名称） |
| openclaw-handoff/workspace/wecom-crm/TOOLS.md | 33 | 其他：TOOLS.md - Local Notes（文件标题、模块说明或声明名称） |
| openclaw-handoff/workspace/wecom-crm/USER.md | 21 | 其他：USER.md - About Your Human（文件标题、模块说明或声明名称） |

## openclaw-handoff\workspace\wecom-crm\skills\utide-company-research

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| openclaw-handoff/workspace/wecom-crm/skills/utide-company-research/SKILL.md | 47 | skill定义：公司识别与决策人调查（文件标题、模块说明或声明名称） |

## openclaw-handoff\workspace\wecom-crm\skills\utide-first-contact-email

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/SKILL.md | 66 | skill定义：邮件草稿（文件标题、模块说明或声明名称） |

## openclaw-handoff\workspace\wecom-crm\skills\utide-first-contact-email\references

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/references/company.md | 58 | 其他：UTIDE 公司介绍（文件标题、模块说明或声明名称） |
| openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/references/customer-profile.md | 55 | 其他（路径和后缀未命中上述分类） |
| openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/references/email-guidelines.md | 152 | 其他：Utide首次触达邮件：参考与要求（文件标题、模块说明或声明名称） |
| openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/references/products.md | 83 | 其他：Utide 多肽产品目录（文件标题、模块说明或声明名称） |
| openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/references/sales-workflow.md | 96 | 配置：销售与名单邮件专项流程（文件标题、模块说明或声明名称） |

## openclaw-handoff\workspace\wecom-crm\skills\utide-inquiry-reply

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| openclaw-handoff/workspace/wecom-crm/skills/utide-inquiry-reply/SKILL.md | 96 | skill定义：Utide 询盘回复 v1.2（文件标题、模块说明或声明名称） |

## openclaw-handoff\workspace\wecom-crm\skills\utide-inquiry-reply\references

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| openclaw-handoff/workspace/wecom-crm/skills/utide-inquiry-reply/references/company.md | 58 | 其他：UTIDE 公司介绍（文件标题、模块说明或声明名称） |
| openclaw-handoff/workspace/wecom-crm/skills/utide-inquiry-reply/references/email-guidelines.md | 105 | 其他：Utide首次触达邮件：参考与要求（文件标题、模块说明或声明名称） |
| openclaw-handoff/workspace/wecom-crm/skills/utide-inquiry-reply/references/products.md | 83 | 其他：Utide 多肽产品目录（文件标题、模块说明或声明名称） |

## openclaw-handoff\workspace\wecom-crm\skills\utide-lead-customer-management

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| openclaw-handoff/workspace/wecom-crm/skills/utide-lead-customer-management/SKILL.md | 104 | skill定义：Utide CRM业务管理（文件标题、模块说明或声明名称） |

## scripts

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| scripts/accept_crm_r13_2.py | 473 | 工具：r13-2 测试 API 单人验收（A 三表分流 / C 单条回归 / B 客户改派）。（文件标题、模块说明或声明名称） |
| scripts/apc_poc.py | 217 | 工具：text_or_blank、attr_or_blank、normalize_website（文件标题、模块说明或声明名称） |
| scripts/apc_to_ai_leads.py | 738 | 工具：normalize_company_name、get_pending_apc、get_existing_leads（文件标题、模块说明或声明名称） |
| scripts/apc_us_collector.py | 250 | 工具：text_or_blank、attr_or_blank、normalize_website（文件标题、模块说明或声明名称） |
| scripts/apply_crm_unified_backend.py | 17 | 工具：Apply the unified CRM source plan; preview by default, no restart or DB operations.（文件标题、模块说明或声明名称） |
| scripts/apply_r9_monitor_baseline.py | 47 | 工具：Apply reviewed r9 monitor fingerprints to release metadata only; no live channel writes.（文件标题、模块说明或声明名称） |
| scripts/apply_shared_crm_backend.py | 42 | 工具：Preview-first backend source installation; exact known baselines only.（文件标题、模块说明或声明名称） |
| scripts/audit_crm_relationships.py | 84 | 工具：Read-only PG relationship audit. Run inside the matching API container.（文件标题、模块说明或声明名称） |
| scripts/audit_intelligence_runs.py | 115 | 工具：Read-only historical CRM run audit. Exports evidence; never modifies CRM or DB.（文件标题、模块说明或声明名称） |
| scripts/backfill_ai_screening_status_wecom.py | 118 | 工具：main（文件标题、模块说明或声明名称） |
| scripts/backfill_fda_503b_ai_leads.py | 234 | 工具：clean、make_address、main（文件标题、模块说明或声明名称） |
| scripts/backfill_linked_intelligence_runs.py | 102 | 工具：Preview or update existing linked run rows only. Never creates or deletes CRM rows.（文件标题、模块说明或声明名称） |
| scripts/backfill_screening_contacts_from_evidence.py | 154 | 工具：extract_contact、main（文件标题、模块说明或声明名称） |
| scripts/backup_mail_sending_client.py | 53 | 工具：Back up the exact installed client before upgrade; never displays credentials.（文件标题、模块说明或声明名称） |
| scripts/batch_score_leads.py | 1734 | 工具：normalize_company_name、shorten、clamp（文件标题、模块说明或声明名称） |
| scripts/bind_mail_account.py | 52 | 工具：Trusted administrator terminal only; no passwords in arguments, logs or AI.（文件标题、模块说明或声明名称） |
| scripts/build_company_research_release.py | 120 | 工具：Build a guarded overlay for public company research on existing HTML mail images.（文件标题、模块说明或声明名称） |
| scripts/build_crm_r12_2.py | 44 | 工具：Build a uniquely named hotfix against the reviewed and deployed r12 sources.（文件标题、模块说明或声明名称） |
| scripts/build_crm_r12_release.py | 96 | 工具：Build the r12 review candidate from existing packaging and known r10-1 baselines.（文件标题、模块说明或声明名称） |
| scripts/build_crm_r13.py | 72 | 工具：Freeze a new candidate; never rebuild or overwrite a published archive name.（文件标题、模块说明或声明名称） |
| scripts/build_development_source_zip.py | 89 | 工具：Curated development snapshot, excluding live configuration, state and old releases.（文件标题、模块说明或声明名称） |
| scripts/build_draft_content_fix.py | 41 | 工具：Freeze a reviewed backend-only increment over acceptance-v1 for both environments.（文件标题、模块说明或声明名称） |
| scripts/build_draft_identity_fix.py | 88 | 工具：Freeze a backend-only increment over the shipped v5 + acceptance-v3 image.（文件标题、模块说明或声明名称） |
| scripts/build_html_draft_fix.py | 68 | 工具：Backend + two small Skill changes on frozen usage-compact-r1; no rebuild of old releases.（文件标题、模块说明或声明名称） |
| scripts/build_intelligence_history_patch.py | 33 | 工具：Allowlisted source patch for the explicit historical run registry.（文件标题、模块说明或声明名称） |
| scripts/build_intelligence_package.py | 105 | 工具：Whitelist export; never copy .env, logs, caches or unrelated business modules.（文件标题、模块说明或声明名称） |
| scripts/build_intelligence_rate_patch.py | 31 | 工具：Build an allowlisted source-only patch; never include credentials or state.（文件标题、模块说明或声明名称） |
| scripts/build_intelligence_scoped_patch.py | 32 | 工具：Allowlisted patch for per-collection synchronization; no credentials/state.（文件标题、模块说明或声明名称） |
| scripts/build_live_draft_merge.py | 76 | 工具：Package one reviewed live-draft workflow for both isolated environments.（文件标题、模块说明或声明名称） |
| scripts/build_mail_acceptance_fix.py | 77 | 工具：Freeze the same acceptance fix for both v5-r1 environments; no live configuration.（文件标题、模块说明或声明名称） |
| scripts/build_mail_attachment_intent_20261102.py | 32 | 工具：Single-channel-file hotfix on the deployed send-auth r4 baseline.（文件标题、模块说明或声明名称） |
| scripts/build_mail_attachment_lookup_20261102.py | 40 | 工具：Isolated API+channel patch; no shared CRM/API/plugin source sweep.（文件标题、模块说明或声明名称） |
| scripts/build_mail_conversation.py | 78 | 工具：Build a new, allowlisted delta; never overwrite historical releases.（文件标题、模块说明或声明名称） |
| scripts/build_mail_draft_presence_fix.py | 43 | 工具：Draft-presence verification fix, including r2 plain compatibility.（文件标题、模块说明或声明名称） |
| scripts/build_mail_draft_replace_20261102.py | 44 | 工具：Frozen module baselines; identical mail targets for test and production.（文件标题、模块说明或声明名称） |
| scripts/build_mail_dual_openclaw_package.py | 47 | 工具：Freeze the dual-account bridge adapter. No runtime configs or secrets.（文件标题、模块说明或声明名称） |
| scripts/build_mail_future_package.py | 50 | 工具：Future-only mail scope update. No prose documents or server secrets in the package.（文件标题、模块说明或声明名称） |
| scripts/build_mail_html_browserless_release.py | 112 | 工具：Merge the Browserless overlay onto the currently deployed HTML-draft release.（文件标题、模块说明或声明名称） |
| scripts/build_mail_idle_package.py | 36 | 工具：Mail watcher overlay only. Never repack an existing version or include secrets.（文件标题、模块说明或声明名称） |
| scripts/build_mail_lockfix_package.py | 24 | 工具：Issue a minimal, immutable patch on the existing 20261020 candidate image.（文件标题、模块说明或声明名称） |
| scripts/build_mail_operations_package.py | 20 | 工具：Package only management scripts and their guide, never server settings.（文件标题、模块说明或声明名称） |
| scripts/build_mail_optimization_candidate.py | 66 | 工具：Explicitly scoped test candidate; no production installer or private artifacts.（文件标题、模块说明或声明名称） |
| scripts/build_mail_optimization_v4.py | 116 | 工具：Build the mail-optimization v4 test candidate. Never overwrites an existing package.（文件标题、模块说明或声明名称） |
| scripts/build_mail_pilot_package.py | 69 | 工具：Build one mail-only overlay and one versioned plugin, never server secrets.（文件标题、模块说明或声明名称） |
| scripts/build_mail_production_apply_package.py | 48 | 工具：Package exactly the 020 SQL proven in the 2026-10-21 rehearsal, with a production-only wrapper.（文件标题、模块说明或声明名称） |
| scripts/build_mail_rehearsal_package.py | 114 | 工具：Build a psql-only, exact-target rehearsal package; never contains production credentials.（文件标题、模块说明或声明名称） |
| scripts/build_mail_release_v5.py | 138 | 工具：Unified server-test release. Same payload for test and production; no live config.（文件标题、模块说明或声明名称） |
| scripts/build_mail_send_auth_20261102.py | 82 | 工具：Build a scoped update on the immutable r8 archive, never sweep the shared tree.（文件标题、模块说明或声明名称） |
| scripts/build_mail_sending_release.py | 165 | 工具：Freeze the complete SMTP module over the immutable company-research release.（文件标题、模块说明或声明名称） |
| scripts/build_mail_signature_hotfix.py | 103 | 工具：Build a minimal exact-server-source overlay. Does not package unrelated refactors.（文件标题、模块说明或声明名称） |
| scripts/build_mail_skills_products_package.py | 42 | 工具：Build the two mail skills + exact user product reference; never overwrite releases.（文件标题、模块说明或声明名称） |
| scripts/build_mail_smtp_plain_fix.py | 44 | 工具：Immutable compatibility release over the verified SMTP r1 package.（文件标题、模块说明或声明名称） |
| scripts/build_mail_tools_images.py | 56 | 工具：Build and offline-test both mailbox environments; never replaces running containers.（文件标题、模块说明或声明名称） |
| scripts/build_mail_usage_compact.py | 101 | 工具：Freeze usage metrics + progressive mail Skill loading over draft-identity-r1.（文件标题、模块说明或声明名称） |
| scripts/build_production_idle_package.py | 31 | 工具：Build the immutable unified-project listener package, without prose documents.（文件标题、模块说明或声明名称） |
| scripts/build_r9_crm_tool_contracts.py | 35 | 工具：Fix static CRM tool declarations in frozen r9 plugin package, no runtime code changes.（文件标题、模块说明或声明名称） |
| scripts/build_r9_monitor_baseline.py | 30 | 工具：Review-specific small patch, leaving the original r9 archive immutable.（文件标题、模块说明或声明名称） |
| scripts/build_shared_agent_isolation_package.py | 70 | 工具：Immutable incremental mail isolation package; explicit public-file allowlist.（文件标题、模块说明或声明名称） |
| scripts/build_shared_crm_release.py | 84 | 工具：Build reviewable CRM increment with checksum manifests; no production side effects.（文件标题、模块说明或声明名称） |
| scripts/build_unified_20261031.py | 99 | 工具：Unified frozen delta, explicit runtime scope and known baseline guards.（文件标题、模块说明或声明名称） |
| scripts/build_unified_20261031_r10.py | 181 | 工具：Unified r7: mail attachments/cleanup/filtering, CRM projection (opt-in) and refreshed materials.（文件标题、模块说明或声明名称） |
| scripts/build_unified_20261031_r10_1.py | 181 | 工具：Unified r7: mail attachments/cleanup/filtering, CRM projection (opt-in) and refreshed materials.（文件标题、模块说明或声明名称） |
| scripts/build_unified_20261031_r7.py | 146 | 工具：Unified r7: mail attachments/cleanup/filtering, CRM projection (opt-in) and refreshed materials.（文件标题、模块说明或声明名称） |
| scripts/build_unified_20261031_r8.py | 148 | 工具：Unified r7: mail attachments/cleanup/filtering, CRM projection (opt-in) and refreshed materials.（文件标题、模块说明或声明名称） |
| scripts/build_unified_20261031_r9.py | 181 | 工具：Unified r7: mail attachments/cleanup/filtering, CRM projection (opt-in) and refreshed materials.（文件标题、模块说明或声明名称） |
| scripts/build_unified_mail_package.py | 102 | 工具：One self-contained mail candidate source archive. Explicit allowlist; no server secrets.（文件标题、模块说明或声明名称） |
| scripts/build_v5_test_assets_fix.py | 27 | 工具：Repair test resources in already-built v5 images; never changes business code.（文件标题、模块说明或声明名称） |
| scripts/build_wecom_progress_patch.py | 39 | 工具：Build an exact-source guarded progress patch from the supplied server snapshot.（文件标题、模块说明或声明名称） |
| scripts/build_wecom_task_display_fix.py | 51 | 工具：Package two guarded channel helper updates; never replace the channel monitor.（文件标题、模块说明或声明名称） |
| scripts/build_wecom_v5_compact_rules.py | 55 | 配置：Build a guarded overlay for compact persistent rules and their installer.（文件标题、模块说明或声明名称） |
| scripts/build_wecom_v5_compat_fix.py | 61 | 工具：Ship only the reviewed installer compatibility fix; leave frozen r1 intact.（文件标题、模块说明或声明名称） |
| scripts/build_wecom_v5_rules_fix.py | 31 | 配置：Package the reviewed server AGENTS scope compatibility, without live config.（文件标题、模块说明或声明名称） |
| scripts/check_dev.py | 42 | 工具：Explicit offline checks shared by local developers and the dev container.（文件标题、模块说明或声明名称） |
| scripts/cleanup_test_customers.py | 228 | 工具：清理测试客户：先迁出智能表格记录，再按外键顺序删 PG。（文件标题、模块说明或声明名称） |
| scripts/configure_mail_sending.py | 106 | 配置：Select tested SMTP images and API-only send switch; preview by default.（文件标题、模块说明或声明名称） |
| scripts/create_wecom_mail_drafts.py | 211 | 工具：required、load_safe_drafts、load_signature（文件标题、模块说明或声明名称） |
| scripts/crm-four-sync-production.cron | 3 | 工具（脚本或工具目录） |
| scripts/crm_channel_payload.py | 34 | 工具：One explicit source list for CRM and send-authorization channel dependencies.（文件标题、模块说明或声明名称） |
| scripts/crm_function_patch.py | 34 | 工具：Exact function-level patches preserve unrelated API and mail changes.（文件标题、模块说明或声明名称） |
| scripts/debug_shortages.py | 26 | 工具：main（文件标题、模块说明或声明名称） |
| scripts/deploy_crm_r12_2.py | 122 | 工具：Server-side r12-2 deployment. Default: export and preflight only.（文件标题、模块说明或声明名称） |
| scripts/deploy_crm_r13.py | 168 | 工具：Server-side r13 candidate deployment. Default: export, verify and preflight only.（文件标题、模块说明或声明名称） |
| scripts/deploy_mail_release.py | 120 | 工具：Repeatable dual-stack release switching; default is a non-mutating preflight.（文件标题、模块说明或声明名称） |
| scripts/diagnose_batch_rejections.py | 63 | 工具：只读诊断：重放某批次里 needs_review 行的载荷，打印后端真实异常。（文件标题、模块说明或声明名称） |
| scripts/diagnose_draft_identity.py | 95 | 工具：Targeted read-only test mailbox identity diagnosis; never print message content.（文件标题、模块说明或声明名称） |
| scripts/diagnose_live_draft_headers.py | 125 | 工具：Read-only draft diagnosis. Never exports bodies, addresses or credentials.（文件标题、模块说明或声明名称） |
| scripts/diagnose_mail_acceptance.py | 105 | 工具：Read-only, targeted test acceptance diagnostics. No APPEND, STORE, EXPUNGE or searches online.（文件标题、模块说明或声明名称） |
| scripts/diagnose_mail_confirmations.py | 94 | 工具：Read-only, redacted OpenClaw transcript diagnostics. No network or writes.（文件标题、模块说明或声明名称） |
| scripts/diagnose_mail_draft_lookup.py | 71 | 工具：Read-only DB/IMAP candidate diagnostics. No message content, SMTP or mailbox writes.（文件标题、模块说明或声明名称） |
| scripts/diagnose_mail_exec.py | 127 | 工具：Read-only metadata drilldown for one mail task; never prints raw content.（文件标题、模块说明或声明名称） |
| scripts/diagnose_mail_token_root_cause.py | 161 | 工具：Read-only root-cause diagnosis for mail draft confirmation tokens.（文件标题、模块说明或声明名称） |
| scripts/diagnose_mail_usage.py | 97 | 工具：Read-only transcript usage summary. Never exports message/tool contents.（文件标题、模块说明或声明名称） |
| scripts/diagnose_openclaw_session.mjs | 81 | 工具（脚本或工具目录） |
| scripts/diagnose_openclaw_session.test.mjs | 33 | 测试（测试路径或命名） |
| scripts/diagnose_research_cache.py | 61 | 工具：Read only one test batch's existing research ledger; no networking or budget reset.（文件标题、模块说明或声明名称） |
| scripts/diagnose_send_draft.py | 65 | 工具：Read one draft with BODY.PEEK; report structure only. Never SMTP or writes.（文件标题、模块说明或声明名称） |
| scripts/diagnose_send_grant.sh | 73 | 工具（脚本或工具目录） |
| scripts/docker_healthcheck.py | 21 | 工具：Read-only API and database readiness probe; never print connection secrets.（文件标题、模块说明或声明名称） |
| scripts/enable_mail_browserless.py | 190 | 工具：Safely add the existing Browserless network and credentials to one mail API stack.（文件标题、模块说明或声明名称） |
| scripts/enrich_company_contact_channels.py | 515 | 工具：clean_domain、is_blocked_domain、extract_emails（文件标题、模块说明或声明名称） |
| scripts/enrich_company_contacts.py | 1067 | 工具：clean_text、domain_of、normalize_words（文件标题、模块说明或声明名称） |
| scripts/enrich_company_websites.py | 347 | 工具：clean_domain、is_blocked_domain、normalize_company_words（文件标题、模块说明或声明名称） |
| scripts/export_crm_intake_baseline.py | 27 | 工具：Export only allowlisted CRM source from a running API; no DB access or restart.（文件标题、模块说明或声明名称） |
| scripts/generate_b_lead_email_drafts.py | 99 | 工具：product_names、make_draft、main（文件标题、模块说明或声明名称） |
| scripts/import_apc_candidates.py | 136 | 工具：blank_to_none、load_rows、main（文件标题、模块说明或声明名称） |
| scripts/import_wecom_customer_snapshot.py | 96 | 工具：normalize_company_name、clean、main（文件标题、模块说明或声明名称） |
| scripts/import_wecom_email_signature.py | 87 | 工具：decode_subject、decoded_part、main（文件标题、模块说明或声明名称） |
| scripts/insert_customer.py | 44 | 工具（脚本或工具目录） |
| scripts/inspect_crm_rules_refresh.py | 32 | 配置：Read-only refresh preflight for OpenClaw; never open session SQLite or secrets.（文件标题、模块说明或声明名称） |
| scripts/install_compact_mail_skill.py | 52 | 工具：Upgrade only the verified v3 first-contact Skill and its progressive reference.（文件标题、模块说明或声明名称） |
| scripts/install_company_research_skill.py | 37 | 工具：Update only the reviewed company research Skill, backing up each workspace.（文件标题、模块说明或声明名称） |
| scripts/install_crm_r12_channel.py | 19 | 工具：Preview-first r12 card transport on known channel fingerprints.（文件标题、模块说明或声明名称） |
| scripts/install_html_mail_skills.py | 45 | 工具：Back up and install only verified HTML-recovery mail Skill changes.（文件标题、模块说明或声明名称） |
| scripts/install_mail_conversation.py | 103 | 工具：Preview-first addition to the existing official WeCom 2026.7.2 entry patch.（文件标题、模块说明或声明名称） |
| scripts/install_mail_conversation_workspace.py | 46 | 工具：Update only verified managed rules and the sales workflow reference; preview by default.（文件标题、模块说明或声明名称） |
| scripts/install_mail_operations.py | 62 | 工具：Preview or install backed-up management wrappers; never restart or modify service config.（文件标题、模块说明或声明名称） |
| scripts/install_mail_sending_channel.py | 55 | 工具：Upgrade exactly three reviewed channel helpers; preserve monitor/UI and config.（文件标题、模块说明或声明名称） |
| scripts/install_mail_sending_workspace.py | 46 | 工具：Install reviewed mail Skills and only the managed AGENTS fragment, with backups.（文件标题、模块说明或声明名称） |
| scripts/install_sales_update_skills.py | 42 | 工具：Preflight all selected workspaces, then back up and update reviewed Skills only.（文件标题、模块说明或声明名称） |
| scripts/install_shared_crm_channel.py | 44 | 工具：Install this release's channel increment only on a fingerprinted known monitor.（文件标题、模块说明或声明名称） |
| scripts/install_unified_channel.py | 55 | 工具：Preview first: known helper hashes, existing conversation patch and file intake.（文件标题、模块说明或声明名称） |
| scripts/install_wecom_progress_patch.py | 46 | 工具：Preview by default; apply requires an explicit flag and creates a backup.（文件标题、模块说明或声明名称） |
| scripts/install_wecom_task_display_fix.py | 55 | 工具：Check exact helper baselines, back up, then apply only two helper files.（文件标题、模块说明或声明名称） |
| scripts/mail_crm_sync.py | 11 | 工具：Explicit existing-mail projection entry. Preview never writes CRM.（文件标题、模块说明或声明名称） |
| scripts/mail_operations.py | 126 | 工具：Manage the current env + two-Compose mail stack without regenerating configuration.（文件标题、模块说明或声明名称） |
| scripts/manage_mail_stack.py | 82 | 工具：Materialize API and listener settings from one administrator-owned source.（文件标题、模块说明或声明名称） |
| scripts/manage_mail_sync.py | 85 | 工具：Trusted administrator only: rollout initialization, explicit history import, status.（文件标题、模块说明或声明名称） |
| scripts/manage_resource_access.py | 42 | 工具：Local-operator permission management; never exposed as a model tool.（文件标题、模块说明或声明名称） |
| scripts/mark_market_intelligence_candidates.py | 160 | 工具：main（文件标题、模块说明或声明名称） |
| scripts/market_intelligence_to_leads.py | 809 | 工具：normalize_company_name、get_pending_signals、get_existing_leads（文件标题、模块说明或声明名称） |
| scripts/migrate_company_research.py | 36 | 工具：Explicit owner-scoped public research migration, independent of email schema.（文件标题、模块说明或声明名称） |
| scripts/migrate_mail_batches.py | 46 | 工具：Explicit, versioned test-only mail-batch migration. No production support.（文件标题、模块说明或声明名称） |
| scripts/migrate_mail_production.py | 270 | 工具：正式库 utide_crm 的显式版本化迁移与副本演练校验。仅由管理员按 docs/mail-production-rollout.md 执行手册运行。（文件标题、模块说明或声明名称） |
| scripts/migrate_mail_research.py | 48 | 工具：Explicit migration for durable batch research in utide_dev, utide_test or utide_crm.（文件标题、模块说明或声明名称） |
| scripts/migrate_mail_sending.py | 30 | 工具：Explicit preview/apply migration for SMTP submission records; never sends mail.（文件标题、模块说明或声明名称） |
| scripts/migrate_outreach_workbench.py | 24 | 工具：Run only the additive, transaction-wrapped outreach migration. Default: preview.（文件标题、模块说明或声明名称） |
| scripts/migrate_sales_leads.py | 56 | 工具：Explicit test-only upgrade. Never executed by an API connection.（文件标题、模块说明或声明名称） |
| scripts/monitor_wecom_email_replies.py | 153 | 工具：required、normalize_message_id、decode_subject（文件标题、模块说明或声明名称） |
| scripts/notification_recipients.py | 36 | 工具（脚本或工具目录） |
| scripts/openclaw_search_intelligence.py | 108 | 工具：serialize_value、main（文件标题、模块说明或声明名称） |
| scripts/patch_attachment_order.py | 53 | 工具：Guarded monitor transform: reserve attachment identity before download, bind after registration.（文件标题、模块说明或声明名称） |
| scripts/patch_crm_entry_errors.py | 15 | 工具：Identify the failing entry stage without logging payloads or claiming rollback.（文件标题、模块说明或声明名称） |
| scripts/patch_crm_review_cards.py | 21 | 工具：Add card transport only to the existing CRM conversation hooks.（文件标题、模块说明或声明名称） |
| scripts/patch_wecom_mail_batch.py | 73 | 工具：Reversible mail XLSX ingress hook for the verified WeCom channel 2026.7.2.（文件标题、模块说明或声明名称） |
| scripts/patch_wecom_ui.py | 151 | 工具：Guarded, reversible presentation hotfix for the installed WeCom 2026.7.2 plugin.（文件标题、模块说明或声明名称） |
| scripts/plan_intelligence_history.py | 100 | 工具：Offline review plan from a run audit JSON. No DB/network imports or delete mode.（文件标题、模块说明或声明名称） |
| scripts/preflight_mail_attachment_lookup.py | 32 | 工具：Aggregate all two-file baseline failures without writing or displaying data.（文件标题、模块说明或声明名称） |
| scripts/preflight_mail_send_auth.py | 64 | 工具：Read-only, aggregate actual API/channel/workspace conflicts before installation.（文件标题、模块说明或声明名称） |
| scripts/prepare_crm_intake_blockers.py | 54 | 工具：Prepare a narrow fix from the r9 files matching reported production MD5s.（文件标题、模块说明或声明名称） |
| scripts/prepare_crm_r12_2.py | 31 | 工具：Strict offline staging only. No Docker, database, restart or remote access.（文件标题、模块说明或声明名称） |
| scripts/prepare_crm_r13.py | 36 | 工具：Strict staging-only planner; preserve unrelated API and sync source functions.（文件标题、模块说明或声明名称） |
| scripts/prepare_mail_acceptance_fix.py | 72 | 工具：Back up and select an acceptance image for one or both mail environments.（文件标题、模块说明或声明名称） |
| scripts/prepare_mail_stack.py | 93 | 工具：Consolidate resolved Compose config once, leaving existing deployment files intact.（文件标题、模块说明或声明名称） |
| scripts/prepare_openclaw_dual_config.py | 191 | 配置：Prepare (never activate) the reviewed shared-OpenClaw production bot config.（文件标题、模块说明或声明名称） |
| scripts/prepare_production_mail_idle.py | 95 | 工具：Generate a private listener-only Compose file from the running production API.（文件标题、模块说明或声明名称） |
| scripts/probe_wecom_mail_mcp.py | 54 | 工具：Read-only MCP discovery; never calls a mail tool or prints the private URL.（文件标题、模块说明或声明名称） |
| scripts/prune_company_research.py | 47 | 工具：Preview/apply pruning of terminal public research and caches older than 60 days.（文件标题、模块说明或声明名称） |
| scripts/prune_mail_research.py | 97 | 工具：Prune terminal company-research results older than 60 days; preview unless --apply.（文件标题、模块说明或声明名称） |
| scripts/publish_crm_rules.py | 45 | 配置：Preview-first company CRM Skill release; preserve existing workspace rules.（文件标题、模块说明或声明名称） |
| scripts/reconcile_intelligence_links.py | 104 | 工具：Preview or explicitly restore missing lead_signals CRM links. Never writes to CRM.（文件标题、模块说明或声明名称） |
| scripts/reconcile_screening_against_customer_snapshot.py | 89 | 工具：main（文件标题、模块说明或声明名称） |
| scripts/record_lead_screening_outcome.py | 96 | 工具：main（文件标题、模块说明或声明名称） |
| scripts/register_intelligence_history.py | 39 | 工具：Register only explicitly reviewed audit IDs. No database or CRM writes.（文件标题、模块说明或声明名称） |
| scripts/repair_intelligence_run_links.py | 98 | 工具：Preview or restore unique historical run links; never writes CRM or deletes rows.（文件标题、模块说明或声明名称） |
| scripts/report_lead_screening_performance.py | 75 | 工具：main（文件标题、模块说明或声明名称） |
| scripts/restore_mail_sending_stack.py | 29 | 工具：Restore one recorded stack backup; refuse unknown files or later manual changes.（文件标题、模块说明或声明名称） |
| scripts/run_apc_source_sync.py | 241 | 工具：get_apc_rows、make_payload、main（文件标题、模块说明或声明名称） |
| scripts/run_candidate_screening.py | 12 | 工具（脚本或工具目录） |
| scripts/run_crm_four_sync.py | 117 | 工具：Bounded four-table projection. Default is a read-only configuration probe.（文件标题、模块说明或声明名称） |
| scripts/run_daily_intelligence.py | 112 | 工具：main（文件标题、模块说明或声明名称） |
| scripts/run_fda_503b_lead_linking.py | 55 | 工具：Default is a read-only, one-facility preview. No emails or AI screening.（文件标题、模块说明或声明名称） |
| scripts/run_fda_503b_lead_linking_local.py | 296 | 工具：get_data、build_lead_index、make_new_lead_payload（文件标题、模块说明或声明名称） |
| scripts/run_fda_503b_sync.py | 36 | 工具：main（文件标题、模块说明或声明名称） |
| scripts/run_mail_idle.py | 39 | 工具：Opt-in background mailbox watcher. No OpenClaw/model/SMTP calls.（文件标题、模块说明或声明名称） |
| scripts/run_mail_pilot.py | 27 | 工具：Run only opted-in mailbox syncs; no SMTP, CRM webhook, intelligence or bot receiver.（文件标题、模块说明或声明名称） |
| scripts/run_mail_runtime_tests.py | 28 | 工具：Run the deployed business contract; build/archive tests belong to the source checkout.（文件标题、模块说明或声明名称） |
| scripts/run_mail_sales_intake.py | 18 | 工具：Read PG and preview sales-mail decisions; --apply explicitly permits CRM writes.（文件标题、模块说明或声明名称） |
| scripts/run_mail_setup.py | 11 | 工具：Dedicated setup listener. Put only this listener behind HTTPS.（文件标题、模块说明或声明名称） |
| scripts/run_sync_background.sh | 6 | 工具（脚本或工具目录） |
| scripts/run_user_mail.py | 37 | 工具：Authorized admin mailbox worker; subprocess-only env isolation.（文件标题、模块说明或声明名称） |
| scripts/seed_mail_crm_test.py | 46 | 工具：Synthetic test-only CRM/mail fixture. Preview first; never SMTP or CRM HTTP.（文件标题、模块说明或声明名称） |
| scripts/smoke_company_research.py | 34 | 工具：Admin smoke test through the real signed API; never prints bridge credentials.（文件标题、模块说明或声明名称） |
| scripts/source_to_leads.py | 865 | 工具：normalize_company_name、load_existing_leads、load_market_candidates（文件标题、模块说明或声明名称） |
| scripts/stage_crm_owner_tool.py | 37 | 工具：Stage the legacy owner field and display changes. This omits confirmation guards; do not deploy standalone.（文件标题、模块说明或声明名称） |
| scripts/summarize_mail_generation_usage.py | 40 | 工具：Summarize backend usage from Docker logs; no model/network/database calls.（文件标题、模块说明或声明名称） |
| scripts/sync_b_email_drafts_to_wecom.py | 104 | 工具：chunks、main（文件标题、模块说明或声明名称） |
| scripts/sync_customers_to_wecom.py | 246 | 工具：get_pending_customers、build_wecom_values、insert_wecom_record（文件标题、模块说明或声明名称） |
| scripts/test_apc_browser.py | 77 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_clinical_trials.py | 87 | 测试（测试路径或命名） |
| scripts/test_drugsfda.py | 55 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_drugsfda_repository.py | 65 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_email_monitor_scheduler.py | 45 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_enforcement.py | 42 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_enforcement_repository.py | 65 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_exhibitors.py | 61 | 测试：workbook、Search（文件标题、模块说明或声明名称） |
| scripts/test_intelligence_run_logging.py | 43 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_intelligence_service.py | 53 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_label.py | 45 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_label_repository.py | 64 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_lead_screening_results_sync.py | 40 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_lead_screening_v2.py | 180 | 测试：FakeCursor、FakeConnection、main（文件标题、模块说明或声明名称） |
| scripts/test_lead_signal_idempotency.py | 101 | 测试：Cursor、Connection、run_case（文件标题、模块说明或声明名称） |
| scripts/test_local_agent.py | 73 | 测试：FakeRepository、main（文件标题、模块说明或声明名称） |
| scripts/test_mail_accounts.py | 37 | 测试：Cursor、Conn（文件标题、模块说明或声明名称） |
| scripts/test_mail_setup.py | 50 | 测试：Mailbox（文件标题、模块说明或声明名称） |
| scripts/test_market_intelligence_code.py | 87 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_market_intelligence_scheduler.py | 59 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_ndc.py | 42 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_ndc_repository.py | 63 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_notification_delivery.mjs | 40 | 测试（测试路径或命名） |
| scripts/test_openfda_client.py | 23 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_orangebook.py | 100 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_orangebook_repository.py | 71 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_outreach_workbench.py | 116 | 测试：Offline regression tests: no DB, mailbox, AI, or WeCom connections.（文件标题、模块说明或声明名称） |
| scripts/test_sales_activity_sync.py | 43 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_search_intelligence.py | 29 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_shortages.py | 46 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_shortages_repository.py | 64 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/test_signed_transport.mjs | 43 | 测试（测试路径或命名） |
| scripts/test_wecom_user_field.py | 51 | 测试：main（文件标题、模块说明或声明名称） |
| scripts/verify_crm_r13_2.py | 120 | 工具：r13-2 测试库只读核对（2026-11-04）。（文件标题、模块说明或声明名称） |
| scripts/wecom_mapping.py | 7 | 工具（脚本或工具目录） |

## sql

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| sql/001_create_customers.sql | 93 | 其他（路径和后缀未命中上述分类） |
| sql/002_create_contacts.sql | 90 | 其他（路径和后缀未命中上述分类） |
| sql/003_add_market_intelligence_code.sql | 63 | 其他（路径和后缀未命中上述分类） |
| sql/004_add_lead_screening_v2_fields.sql | 42 | 其他（路径和后缀未命中上述分类） |
| sql/005_add_lead_screening_v3_value_fields.sql | 18 | 其他（路径和后缀未命中上述分类） |
| sql/005_create_customer_candidates.sql | 30 | 其他（路径和后缀未命中上述分类） |
| sql/006_link_customer_candidates_to_screening.sql | 16 | 其他（路径和后缀未命中上述分类） |
| sql/007_add_lead_screening_contact_fields.sql | 12 | 其他（路径和后缀未命中上述分类） |
| sql/008_add_lead_screening_location_coordinates.sql | 16 | 其他（路径和后缀未命中上述分类） |
| sql/009_add_email_reply_tracking.sql | 12 | 其他（路径和后缀未命中上述分类） |
| sql/010_create_wecom_customer_snapshot.sql | 22 | 其他（路径和后缀未命中上述分类） |
| sql/011_create_agent_users.sql | 38 | 其他（路径和后缀未命中上述分类） |
| sql/012_add_lead_screening_social_fields.sql | 7 | 其他（路径和后缀未命中上述分类） |
| sql/013_add_outreach_workbench.sql | 32 | 其他（路径和后缀未命中上述分类） |
| sql/014_fda_503b_lead_links.sql | 11 | 其他（路径和后缀未命中上述分类） |
| sql/015_resource_permissions.sql | 45 | 其他（路径和后缀未命中上述分类） |
| sql/015_resource_permissions_schema_only.sql | 18 | 其他（路径和后缀未命中上述分类） |
| sql/016_mail_pilot.sql | 58 | 其他（路径和后缀未命中上述分类） |
| sql/017_mail_production_preflight_readonly.sql | 92 | 其他（路径和后缀未命中上述分类） |
| sql/018_sales_leads.sql | 53 | 其他（路径和后缀未命中上述分类） |
| sql/019_mail_batches.sql | 22 | 其他（路径和后缀未命中上述分类） |
| sql/020_mail_production_upgrade.sql | 216 | 其他（路径和后缀未命中上述分类） |
| sql/021_message_id_constraint.sql | 29 | 其他（路径和后缀未命中上述分类） |
| sql/022_mail_message_id_scope.sql | 34 | 其他（路径和后缀未命中上述分类） |
| sql/023_mail_research_jobs.sql | 23 | 其他（路径和后缀未命中上述分类） |
| sql/024_company_research_jobs.sql | 13 | 其他（路径和后缀未命中上述分类） |
| sql/025_mail_send_actions.sql | 15 | 其他（路径和后缀未命中上述分类） |
| sql/026_mail_send_batches.sql | 21 | 其他（路径和后缀未命中上述分类） |
| sql/027_mail_followups.sql | 21 | 其他（路径和后缀未命中上述分类） |
| sql/crm_intake_batches.sql | 13 | 其他（路径和后缀未命中上述分类） |
| sql/crm_lead_registration_previews.sql | 17 | 其他（路径和后缀未命中上述分类） |
| sql/crm_operation_previews.sql | 12 | 其他（路径和后缀未命中上述分类） |

## tests

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| tests/test_access_api_postgres.py | 135 | 测试：PostgreSQL integration tests: isolated schema, synthetic data, no mail/sync.（文件标题、模块说明或声明名称） |
| tests/test_attachment_order.mjs | 87 | 测试（测试路径或命名） |
| tests/test_attachment_order_patch.py | 17 | 测试：AttachmentOrderPatchTests（文件标题、模块说明或声明名称） |
| tests/test_batch_score_leads.py | 89 | 测试：Tests（文件标题、模块说明或声明名称） |
| tests/test_bridge_routing.mjs | 77 | 测试（测试路径或命名） |
| tests/test_bridge_transport.py | 102 | 测试：Transport boundary tests: synthetic credentials, no database or network.（文件标题、模块说明或声明名称） |
| tests/test_build_mail_tools_images.py | 30 | 测试：BuildImagesTests（文件标题、模块说明或声明名称） |
| tests/test_company_research.py | 119 | 测试：MemoryStore、DirectCompanyResearchTests（文件标题、模块说明或声明名称） |
| tests/test_company_research_api.py | 28 | 测试：CompanyResearchApiTests（文件标题、模块说明或声明名称） |
| tests/test_company_research_migration.py | 25 | 测试：Result、Conn、CompanyMigrationTests（文件标题、模块说明或声明名称） |
| tests/test_company_research_prune.py | 41 | 测试：Result、Cursor、Conn（文件标题、模块说明或声明名称） |
| tests/test_company_research_release.py | 38 | 测试：CompanyReleaseTests（文件标题、模块说明或声明名称） |
| tests/test_conversation.mjs | 363 | 测试（测试路径或命名） |
| tests/test_conversation_patch.py | 41 | 测试：ConversationPatchTests（文件标题、模块说明或声明名称） |
| tests/test_conversation_release.py | 55 | 测试：ConversationReleaseTests（文件标题、模块说明或声明名称） |
| tests/test_crm_api_contract.py | 48 | 测试：Execute only CRM endpoint definitions; no app startup, transport, or database.（文件标题、模块说明或声明名称） |
| tests/test_crm_batch_resume.py | 87 | 测试：MemoryStore、BatchResumeTests、BatchLockTests（文件标题、模块说明或声明名称） |
| tests/test_crm_batch_states.py | 127 | 测试：PreviewErrorsTests、ApprovalRangeTests、BatchSelectionTests（文件标题、模块说明或声明名称） |
| tests/test_crm_card_patch.py | 32 | 测试：CardPatchTests、EntryErrorsTests（文件标题、模块说明或声明名称） |
| tests/test_crm_four_sync.py | 54 | 测试：Four-table runner stays read-only unless explicitly applied; synthetic services only.（文件标题、模块说明或声明名称） |
| tests/test_crm_function_patch.py | 14 | 测试：FunctionPatchTests（文件标题、模块说明或声明名称） |
| tests/test_crm_identity_review.py | 126 | 测试：IdentityPolicyTests、MemoryIdentityDatabase、IdentityLifecycleTests（文件标题、模块说明或声明名称） |
| tests/test_crm_independent_intake.py | 82 | 测试：Independent CRM operations use shared writers, without network or database.（文件标题、模块说明或声明名称） |
| tests/test_crm_intake_extraction.py | 86 | 测试：Characterize legacy intake before extracting it; synthetic DB only.（文件标题、模块说明或声明名称） |
| tests/test_crm_intake_similar.py | 116 | 测试：Duplicate hints must decorate the intake preview without ever blocking it.（文件标题、模块说明或声明名称） |
| tests/test_crm_orphan_history_baseline.py | 98 | 测试：Unlinked mail history and linked CRM ownership are evaluated separately.（文件标题、模块说明或声明名称） |
| tests/test_crm_pairing_lifecycle.py | 64 | 测试：Batch service + real customer/contact SQL writers; only the database driver is simulated.（文件标题、模块说明或声明名称） |
| tests/test_crm_production_candidate.py | 45 | 测试：Test the narrow candidate built from reported production source, not r12 drafts.（文件标题、模块说明或声明名称） |
| tests/test_crm_r12_release.py | 72 | 测试：Candidate package integrity and reversible channel installation on a synthetic baseline.（文件标题、模块说明或声明名称） |
| tests/test_crm_r13_deploy.py | 67 | 测试：R13DeploymentTests（文件标题、模块说明或声明名称） |
| tests/test_crm_r13_package.py | 44 | 测试：R13PackageTests（文件标题、模块说明或声明名称） |
| tests/test_crm_relation_guards.py | 17 | 测试：RelationshipWriteGuardTests、ProjectionRelationshipTests（文件标题、模块说明或声明名称） |
| tests/test_crm_relationship_audit.py | 22 | 测试：RelationshipAuditTests（文件标题、模块说明或声明名称） |
| tests/test_crm_review.mjs | 16 | 测试（测试路径或命名） |
| tests/test_crm_rule_release.py | 23 | 测试：RuleReleaseTests（文件标题、模块说明或声明名称） |
| tests/test_crm_sync_uncertain.py | 19 | 测试：Unknown remote creation must not be replayed; no real database or HTTP.（文件标题、模块说明或声明名称） |
| tests/test_customer_query_contract.py | 54 | 测试：Synthetic customer query contract; no database or network access.（文件标题、模块说明或声明名称） |
| tests/test_customer_query_turn.mjs | 43 | 测试（测试路径或命名） |
| tests/test_deploy_mail_release.py | 44 | 测试：ReleaseDeploymentTests（文件标题、模块说明或声明名称） |
| tests/test_development_source_zip.py | 23 | 测试：DevelopmentSourceZipTests（文件标题、模块说明或声明名称） |
| tests/test_diagnose_send_draft.py | 25 | 测试：DiagnosticTests（文件标题、模块说明或声明名称） |
| tests/test_document_files.py | 96 | 测试：parsed、FileTests（文件标题、模块说明或声明名称） |
| tests/test_draft_candidate_isolation.py | 19 | 测试：CandidateIsolationTests（文件标题、模块说明或声明名称） |
| tests/test_draft_html.py | 46 | 测试：DraftHtmlTests（文件标题、模块说明或声明名称） |
| tests/test_draft_identity_diagnostics.py | 36 | 测试：DraftIdentityTests（文件标题、模块说明或声明名称） |
| tests/test_draft_identity_package.py | 67 | 测试：Release installer checks against frozen v3 bytes; no Docker or network.（文件标题、模块说明或声明名称） |
| tests/test_draft_presence.py | 41 | 测试：DraftPresenceTests（文件标题、模块说明或声明名称） |
| tests/test_draft_recovery.py | 249 | 测试：ClientAddressEncodingTests、Mailbox、DraftRecoveryTests（文件标题、模块说明或声明名称） |
| tests/test_enable_mail_browserless.py | 99 | 测试：EnableMailBrowserlessTests（文件标题、模块说明或声明名称） |
| tests/test_fda_lead_linking.py | 154 | 测试：load、MatchingTests、ReaderTests（文件标题、模块说明或声明名称） |
| tests/test_html_browserless_release.py | 64 | 测试：HtmlBrowserlessReleaseTests（文件标题、模块说明或声明名称） |
| tests/test_html_draft_package.py | 65 | 测试：HtmlDraftPackageTests（文件标题、模块说明或声明名称） |
| tests/test_intake_normalization.mjs | 19 | 测试（测试路径或命名） |
| tests/test_intelligence_audit_plan.py | 51 | 测试：HistoryPlanTests（文件标题、模块说明或声明名称） |
| tests/test_intelligence_history_registry.py | 119 | 测试：HistoryRegistryTests（文件标题、模块说明或声明名称） |
| tests/test_intelligence_package.py | 204 | 测试：CollectionTests、SyncTests（文件标题、模块说明或声明名称） |
| tests/test_intelligence_package_cli.py | 183 | 测试：CliTests（文件标题、模块说明或声明名称） |
| tests/test_intelligence_package_postgres.py | 153 | 测试：Opt-in real PostgreSQL checks; never use an application's production DSN.（文件标题、模块说明或声明名称） |
| tests/test_intelligence_rate_limit.py | 135 | 测试：RateLimitTests、BatchReadTests、BatchSyncTests（文件标题、模块说明或声明名称） |
| tests/test_intelligence_reconcile.py | 44 | 测试：ReconcileTests（文件标题、模块说明或声明名称） |
| tests/test_intelligence_release.py | 55 | 测试：Release checks run in the main repository; not included in the server package.（文件标题、模块说明或声明名称） |
| tests/test_intelligence_runs_audit.py | 46 | 测试：AuditTests（文件标题、模块说明或声明名称） |
| tests/test_intelligence_runs_backfill.py | 39 | 测试：BackfillTests（文件标题、模块说明或声明名称） |
| tests/test_intelligence_runs_links.py | 38 | 测试：RunLinksTests（文件标题、模块说明或声明名称） |
| tests/test_intelligence_scoped_sync.py | 192 | 测试：ScopeTests、NewBatchTests（文件标题、模块说明或声明名称） |
| tests/test_live_draft_header_diagnostics.py | 94 | 测试：LiveDraftHeaderDiagnosticsTests（文件标题、模块说明或声明名称） |
| tests/test_mail_acceptance_diagnostics.py | 23 | 测试：AcceptanceDiagnosticTests（文件标题、模块说明或声明名称） |
| tests/test_mail_attachment_workflow.py | 93 | 测试：AttachmentWorkflowTests（文件标题、模块说明或声明名称） |
| tests/test_mail_attachments.py | 51 | 测试：AttachmentTests（文件标题、模块说明或声明名称） |
| tests/test_mail_auto_save.py | 212 | 测试：Synthetic tests for channel-issued draft-saving authorization. No mailbox, no database.（文件标题、模块说明或声明名称） |
| tests/test_mail_batch.py | 348 | 测试：MemoryBatches、Inline、BatchTests（文件标题、模块说明或声明名称） |
| tests/test_mail_batch_api.py | 51 | 测试：BatchApiTests（文件标题、模块说明或声明名称） |
| tests/test_mail_batch_draft_link.py | 223 | 测试：memory_links、BatchDraftLinkTests、BatchDraftLinkStoreTests（文件标题、模块说明或声明名称） |
| tests/test_mail_batch_postgres.py | 134 | 测试：Explicit isolated-schema integration; never connects without opt-in *_test/*_dev.（文件标题、模块说明或声明名称） |
| tests/test_mail_batch_preview.py | 111 | 测试：PreviewTests（文件标题、模块说明或声明名称） |
| tests/test_mail_batch_send_intent.mjs | 34 | 测试（测试路径或命名） |
| tests/test_mail_batch_store.py | 43 | 测试：StoreTests（文件标题、模块说明或声明名称） |
| tests/test_mail_batch_xlsx.py | 133 | 测试：workbook、XlsxTests（文件标题、模块说明或声明名称） |
| tests/test_mail_bound_send.py | 39 | 测试：BoundSendTests（文件标题、模块说明或声明名称） |
| tests/test_mail_cleanup.py | 47 | 测试：CleanupTests（文件标题、模块说明或声明名称） |
| tests/test_mail_compact_skill.py | 33 | 测试：Routing/content invariants, not a substitute for live model acceptance.（文件标题、模块说明或声明名称） |
| tests/test_mail_crm_projection.py | 26 | 测试：ProjectionTests（文件标题、模块说明或声明名称） |
| tests/test_mail_draft_identity.py | 103 | 测试：Synthetic broad IMAP search results; no network or database.（文件标题、模块说明或声明名称） |
| tests/test_mail_draft_lookup_diagnostic.py | 15 | 测试：LookupDiagnosticTests（文件标题、模块说明或声明名称） |
| tests/test_mail_draft_merge.py | 142 | 测试：DraftMergeTests、LiveDraftWorkflowTests（文件标题、模块说明或声明名称） |
| tests/test_mail_dual_openclaw_package.py | 27 | 测试：DualPackage（文件标题、模块说明或声明名称） |
| tests/test_mail_engagement.py | 27 | 测试：EngagementTests（文件标题、模块说明或声明名称） |
| tests/test_mail_filtering.py | 27 | 测试：MailFilteringTests（文件标题、模块说明或声明名称） |
| tests/test_mail_future_package.py | 22 | 测试：FuturePackageTests（文件标题、模块说明或声明名称） |
| tests/test_mail_future_sync.py | 109 | 测试：Future-only initialization never searches or reads old message bodies.（文件标题、模块说明或声明名称） |
| tests/test_mail_generation_usage.py | 148 | 测试：Response usage accounting without network, credentials or customer logs.（文件标题、模块说明或声明名称） |
| tests/test_mail_idle.py | 232 | 测试：IDLE notifications use synthetic connections; no mailbox or database access.（文件标题、模块说明或声明名称） |
| tests/test_mail_operations.py | 99 | 测试：config、MailOperationsTests（文件标题、模块说明或声明名称） |
| tests/test_mail_pilot.py | 493 | 测试：Synthetic-only pilot tests: never connect to a mailbox or production database.（文件标题、模块说明或声明名称） |
| tests/test_mail_pilot_api.py | 142 | 测试：Exercise the signed-identity API boundary with synthetic principals and no I/O.（文件标题、模块说明或声明名称） |
| tests/test_mail_pilot_postgres.py | 170 | 测试：Opt-in integration: isolated schema, synthetic mail, no IMAP or production data.（文件标题、模块说明或声明名称） |
| tests/test_mail_production_migration.py | 65 | 测试：正式迁移运行器的目标库守卫测试：不需要数据库连接，只校验拒绝逻辑与文件在位。（文件标题、模块说明或声明名称） |
| tests/test_mail_production_package.py | 18 | 测试：ProductionPackageTests（文件标题、模块说明或声明名称） |
| tests/test_mail_research.py | 128 | 测试：Research entry resolves scope from the authorized batch, never model identity.（文件标题、模块说明或声明名称） |
| tests/test_mail_research_prune.py | 78 | 测试：Cursor、Connection、Result（文件标题、模块说明或声明名称） |
| tests/test_mail_review.mjs | 72 | 测试（测试路径或命名） |
| tests/test_mail_sales_intake.py | 135 | 测试：SalesMailAssessmentTests、SalesMailProcessingTests、SalesMailServiceTests（文件标题、模块说明或声明名称） |
| tests/test_mail_send_api.py | 56 | 测试：SendApiTests（文件标题、模块说明或声明名称） |
| tests/test_mail_send_intent.mjs | 48 | 测试（测试路径或命名） |
| tests/test_mail_send_migration.py | 23 | 测试：MigrationTests（文件标题、模块说明或声明名称） |
| tests/test_mail_send_postgres.py | 82 | 测试：Opt-in, synthetic, isolated-schema ledger tests. Never SMTP; never production.（文件标题、模块说明或声明名称） |
| tests/test_mail_sending.py | 130 | 测试：SMTP、SendingTests、Ledger（文件标题、模块说明或声明名称） |
| tests/test_mail_sending_batch.py | 170 | 测试：QualityTests、Receipts、Jobs（文件标题、模块说明或声明名称） |
| tests/test_mail_sending_release.py | 90 | 测试：SendingDeploymentTests、SendingPackageTests（文件标题、模块说明或声明名称） |
| tests/test_mail_skills_products.py | 49 | 测试：SkillPackageTests（文件标题、模块说明或声明名称） |
| tests/test_mail_standalone.py | 107 | 测试：Mailbox-only drafts: no CRM identity, no recipient yet, explicit review and confirmation.（文件标题、模块说明或声明名称） |
| tests/test_mail_terminal_binding.py | 101 | 测试：Administrator terminal binding; synthetic credentials and no real mailbox.（文件标题、模块说明或声明名称） |
| tests/test_mail_token_receipt.py | 69 | 测试：Root-cause evidence for failed confirmations: redaction vs real submitted value.（文件标题、模块说明或声明名称） |
| tests/test_mail_turn_guard.mjs | 50 | 测试（测试路径或命名） |
| tests/test_mail_usage_package.py | 93 | 测试：Frozen baseline, package integrity and progressive Skill installer contracts.（文件标题、模块说明或声明名称） |
| tests/test_mail_user_limit.py | 31 | 测试：Configurable mailbox allowlist capacity; no database or network.（文件标题、模块说明或声明名称） |
| tests/test_manage_mail_sync.py | 66 | 测试：ManageSyncTests（文件标题、模块说明或声明名称） |
| tests/test_native_rules_refresh.mjs | 37 | 测试（测试路径或命名） |
| tests/test_openclaw_dual_config.py | 97 | 测试：fixture、CandidateTests（文件标题、模块说明或声明名称） |
| tests/test_prepare_mail_acceptance_fix.py | 84 | 测试：AcceptanceDeployTests（文件标题、模块说明或声明名称） |
| tests/test_prepare_mail_stack.py | 56 | 测试：Synthetic dual-environment preparation; no Docker or database access.（文件标题、模块说明或声明名称） |
| tests/test_production_mail_idle.py | 61 | 测试：ProductionIdleConfigTests（文件标题、模块说明或声明名称） |
| tests/test_r9_monitor_baseline.py | 69 | 测试：R9MonitorBaselineTests（文件标题、模块说明或声明名称） |
| tests/test_research_cache_diagnostics.py | 30 | 测试：ResearchCacheDiagnosticsTests（文件标题、模块说明或声明名称） |
| tests/test_research_quality.py | 121 | 测试：assessment、QualityResearchTests（文件标题、模块说明或声明名称） |
| tests/test_resource_permissions.py | 79 | 测试：principal、Repo、PermissionsTest（文件标题、模块说明或声明名称） |
| tests/test_review_card.mjs | 25 | 测试（测试路径或命名） |
| tests/test_review_renderer.mjs | 45 | 测试（测试路径或命名） |
| tests/test_sales_lead_mail.py | 63 | 测试：BusinessLeadMailTests（文件标题、模块说明或声明名称） |
| tests/test_sales_leads.py | 235 | 测试：Synthetic principals and in-memory collaborators; no environment, DB or IMAP.（文件标题、模块说明或声明名称） |
| tests/test_sales_leads_api.py | 48 | 测试：LeadApiTests（文件标题、模块说明或声明名称） |
| tests/test_sales_leads_migration.py | 17 | 测试：MigrationGuards（文件标题、模块说明或声明名称） |
| tests/test_sales_leads_postgres.py | 193 | 测试：Opt-in disposable schema only; uses synthetic CRM and mail, never IMAP.（文件标题、模块说明或声明名称） |
| tests/test_sales_update_skills.py | 31 | 测试：SalesSkillsTests（文件标题、模块说明或声明名称） |
| tests/test_send_channel_package.py | 17 | 测试：SendChannelPackageTests（文件标题、模块说明或声明名称） |
| tests/test_send_plain_compat.py | 33 | 测试：PlainCompatibilityTests（文件标题、模块说明或声明名称） |
| tests/test_shared_agent_mail_isolation.py | 64 | 测试：Shared agent, distinct trusted users; synthetic mailboxes only.（文件标题、模块说明或声明名称） |
| tests/test_shared_mail_settings.py | 47 | 测试：SharedMailSettingsTests（文件标题、模块说明或声明名称） |
| tests/test_ten_sales_isolation.py | 31 | 测试：Ten synthetic sales: resource and mailbox cross-access matrix, no external I/O.（文件标题、模块说明或声明名称） |
| tests/test_unified_crm_r9_release.py | 88 | 测试：Verify r9 payload, old baseline retention and runtime channel imports offline.（文件标题、模块说明或声明名称） |
| tests/test_unified_mail_release.py | 29 | 测试：UnifiedReleaseTests（文件标题、模块说明或声明名称） |
| tests/test_wecom_attachment_context.mjs | 17 | 测试（测试路径或命名） |
| tests/test_wecom_live_progress.mjs | 15 | 测试（测试路径或命名） |
| tests/test_wecom_mail_batch.mjs | 73 | 测试（测试路径或命名） |
| tests/test_wecom_mail_batch_patch.py | 43 | 测试：PatchTests（文件标题、模块说明或声明名称） |
| tests/test_wecom_paragraphs.mjs | 22 | 测试（测试路径或命名） |
| tests/test_wecom_task_display_package.py | 47 | 测试：TaskDisplayPackageTests（文件标题、模块说明或声明名称） |
| tests/test_wecom_ui.mjs | 119 | 测试（测试路径或命名） |
| tests/test_wecom_ui_dispatch.mjs | 91 | 测试（测试路径或命名） |
| tests/test_wecom_ui_patch.py | 113 | 测试：WecomUiArguments、WecomUiPatch（文件标题、模块说明或声明名称） |

## tests\fixtures

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| tests/fixtures/conversation-dispatch.mjs | 22 | 测试（测试路径或命名） |

## utide-crm-tools

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| utide-crm-tools/DEPLOYMENT-NOTES.zh-CN.md | 43 | 其他：Utide CRM Tools 服务器交付说明（文件标题、模块说明或声明名称） |
| utide-crm-tools/README.md | 20 | 其他：Utide CRM Tools（文件标题、模块说明或声明名称） |
| utide-crm-tools/bridge-routing.d.mts | 12 | 类型定义：BridgeConfig、BridgeContext、resolveActor（文件标题、模块说明或声明名称） |
| utide-crm-tools/bridge-routing.mjs | 71 | 其他：resolveActor、resolveBridge（文件标题、模块说明或声明名称） |
| utide-crm-tools/conversation.d.mts | 7 | 类型定义：ConversationStore（文件标题、模块说明或声明名称） |
| utide-crm-tools/conversation.mjs | 273 | 其他：ConversationStore（文件标题、模块说明或声明名称） |
| utide-crm-tools/crm-review.d.mts | 3 | 类型定义：saveCRMReview、readCRMReview、crmReviewAllows（文件标题、模块说明或声明名称） |
| utide-crm-tools/crm-review.mjs | 24 | 其他：saveCRMReview、readCRMReview、crmReviewAllows（文件标题、模块说明或声明名称） |
| utide-crm-tools/intake-normalization.d.mts | 1 | 类型定义：normalizeCRMPreview（文件标题、模块说明或声明名称） |
| utide-crm-tools/intake-normalization.mjs | 22 | 其他：normalizeCRMPreview（文件标题、模块说明或声明名称） |
| utide-crm-tools/mail-review.d.mts | 4 | 类型定义：rememberReview、bindSendingReview、takeReview（文件标题、模块说明或声明名称） |
| utide-crm-tools/mail-review.mjs | 61 | 其他：bindSendingReview、verifyReview、rememberReview（文件标题、模块说明或声明名称） |
| utide-crm-tools/openclaw.plugin.json | 141 | 配置（路径命名或配置后缀） |
| utide-crm-tools/package-lock.json | 6650 | 配置（路径命名或配置后缀） |
| utide-crm-tools/package.json | 54 | 配置（路径命名或配置后缀） |
| utide-crm-tools/review-card.mjs | 36 | 其他：reviewCard、reviewCardAnswer、createReviewSender（文件标题、模块说明或声明名称） |
| utide-crm-tools/review-renderer.d.mts | 3 | 类型定义：crmReviewDocument、renderReviewText、reviewCardPages（文件标题、模块说明或声明名称） |
| utide-crm-tools/review-renderer.mjs | 97 | 其他：renderReviewText、crmReviewDocument、reviewCardPages（文件标题、模块说明或声明名称） |
| utide-crm-tools/save-grant.d.mts | 3 | 类型定义：grantDirFromEnv、grantFile、readGrant（文件标题、模块说明或声明名称） |
| utide-crm-tools/save-grant.mjs | 38 | 其他：grantDirFromEnv、grantFile、readGrant（文件标题、模块说明或声明名称） |
| utide-crm-tools/tsconfig.json | 14 | 配置（路径命名或配置后缀） |
| utide-crm-tools/turn-guard.d.mts | 7 | 类型定义：blockTurn、turnBlocked、researchToolDecision（文件标题、模块说明或声明名称） |
| utide-crm-tools/turn-guard.mjs | 65 | 其他：blockTurn、turnBlocked、rememberMergeConflict（文件标题、模块说明或声明名称） |
| utide-crm-tools/vitest.config.ts | 8 | 配置（路径命名或配置后缀） |

## utide-crm-tools\src

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| utide-crm-tools/src/conversation.test.ts | 201 | 测试（测试路径或命名） |
| utide-crm-tools/src/index.test.ts | 362 | 测试（测试路径或命名） |
| utide-crm-tools/src/index.ts | 463 | 入口：prettyPreview、validConfirmation、rejectIdentity（文件标题、模块说明或声明名称） |
| utide-crm-tools/src/preview-format.test.ts | 49 | 测试（测试路径或命名） |

## 非核心项目代码

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| 非核心项目代码/工具收口诊断.md | 232 | 其他：Utide CRM 工具收口诊断（文件标题、模块说明或声明名称） |
| 非核心项目代码/整理.md | 349 | 其他：铭肽-PRO 模块整理（各模块实现什么功能）（文件标题、模块说明或声明名称） |

## 非核心项目代码\docs\superpowers\plans

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| 非核心项目代码/docs/superpowers/plans/2026-10-14-utide-ai-sales-platform-plan.md | 291 | 其他：Utide 多用户 AI 销售平台 Implementation Plan（文件标题、模块说明或声明名称） |

## 非核心项目代码\docs\superpowers\specs

| 路径 | 行数 | 用途（依据） |
|---|---:|---|
| 非核心项目代码/docs/superpowers/specs/2026-10-14-utide-ai-sales-platform-design.md | 261 | 其他：Utide 多用户 AI 销售平台架构方案（文件标题、模块说明或声明名称） |

## Prompt / system message 模板候选（4）

- docs/handoff-prompt-crm-card-r12-20261103.md
- docs/handoff-prompt-crm-confirm-paging-20261102.md
- docs/handoff-prompt-send-auth-20261102.md
- docs/handoff-prompt-session-freshness-20261102.md

## 规则、流程配置和常量候选（47）

- AGENTS.md
- compose.dev.ecr.yml
- compose.dev.yml
- compose.mail-production.yml
- compose.mail-test.yml
- compose.research-quality.yml
- deploy/market-intelligence/compose.yaml
- docker-compose.external-db.yml
- docker-compose.intelligence.yml
- docker-compose.server-dual-network.yml
- docker-compose.server-network.yml
- docker-compose.yml
- docs/.obsidian/app.json
- docs/.obsidian/appearance.json
- docs/.obsidian/core-plugins.json
- docs/.obsidian/workspace.json
- docs/archive/2026-10-26/archive-manifest.json
- docs/archive/2026-10-26/merge-manifest.json
- docs/crm-unified-verification-20261103.json
- modules/wecom_entry/tests/fixtures/rules-server-20261024.md
- modules/wecom_entry/tests/fixtures/rules-v4.md
- modules/wecom_entry/tests/fixtures/rules-v5-expanded.md
- modules/wecom_entry/tests/fixtures/server-20261024/package.json
- modules/wecom_entry/tests/test_rules.py
- modules/wecom_entry/tools/install_rules.py
- openclaw-handoff/dual-agent.config.fragment.json
- openclaw-handoff/openclaw.config.sanitized.json
- openclaw-handoff/workspace/wecom-crm/AGENTS.md
- openclaw-handoff/workspace/wecom-crm/SOUL.md
- openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/references/sales-workflow.md
- package-lock.json
- package.json
- scripts/build_wecom_v5_compact_rules.py
- scripts/build_wecom_v5_rules_fix.py
- scripts/configure_mail_sending.py
- scripts/inspect_crm_rules_refresh.py
- scripts/prepare_openclaw_dual_config.py
- scripts/publish_crm_rules.py
- tests/test_crm_rule_release.py
- tests/test_mail_attachment_workflow.py
- tests/test_native_rules_refresh.mjs
- tests/test_openclaw_dual_config.py
- utide-crm-tools/openclaw.plugin.json
- utide-crm-tools/package-lock.json
- utide-crm-tools/package.json
- utide-crm-tools/tsconfig.json
- utide-crm-tools/vitest.config.ts

## 超过 50 行且命中分支或异常关键字（323）

- app/access_control.py
- app/agent/exhibitors.py
- app/agent/outreach.py
- app/agent/service.py
- app/api.py
- app/collectors/fda_503b.py
- app/company_research.py
- app/crm/batch.py
- app/crm/contacts.py
- app/crm/customers.py
- app/crm/identity_review.py
- app/crm/intake.py
- app/crm/operations.py
- app/crm/opportunities.py
- app/document_files.py
- app/document_parsers.py
- app/fda_lead_linking.py
- app/intelligence/cli_reader.py
- app/intelligence/collectors/clinical_trials.py
- app/intelligence/collectors/openfda/client.py
- app/intelligence/collectors/openfda/drugsfda.py
- app/intelligence/collectors/openfda/enforcement.py
- app/intelligence/collectors/openfda/label.py
- app/intelligence/collectors/openfda/ndc.py
- app/intelligence/collectors/openfda/orangebook.py
- app/intelligence/collectors/openfda/shortages.py
- app/intelligence/crm_sync.py
- app/intelligence/history.py
- app/intelligence/repository.py
- app/intelligence/runtime.py
- app/intelligence/scoped_writer.py
- app/intelligence/scopes.py
- app/intelligence/service.py
- app/leads/service.py
- app/leads/store.py
- app/mail/accounts.py
- app/mail/attachments.py
- app/mail/auto_save.py
- app/mail/batch.py
- app/mail/batch_generation.py
- app/mail/batch_preview.py
- app/mail/batch_store.py
- app/mail/batch_xlsx.py
- app/mail/cleanup.py
- app/mail/crm_projection.py
- app/mail/draft_html.py
- app/mail/draft_merge.py
- app/mail/draft_recovery.py
- app/mail/engagement.py
- app/mail/followup.py
- app/mail/idle.py
- app/mail/pilot.py
- app/mail/research.py
- app/mail/research_store.py
- app/mail/sales_intake.py
- app/mail/send_batch_store.py
- app/mail/sending.py
- app/mail/sending_batch.py
- app/mail/setup.py
- app/mail/setup_api.py
- app/mail/store.py
- app/mail/sync.py
- app/mappings/fda_503b_facilities.py
- app/mappings/lead_screening_results.py
- app/research_quality.py
- app/research_runner.py
- app/screening/candidate_screening_runner.py
- app/screening/lead_screening_runner.py
- app/search/aliyun.py
- app/sync_common.py
- app/sync_engine.py
- app/tools/intelligence.py
- app/wecom_client.py
- app/wecom_smartsheet_roundtrip_test.py
- archive/app/agent/ui.py
- archive/app/api_backup.py
- archive/app/sync_engine_old.py
- archive/app/wechat/wechat_doc_info_service.py
- archive/intelligence_service_fda_legacy.py
- archive/test_fda_service_legacy.py
- dev_supervisor.py
- mcp/crm_server.py
- modules/iqs_search/browserless.mjs
- modules/iqs_search/budget.mjs
- modules/iqs_search/budget.test.mjs
- modules/iqs_search/evidence.mjs
- modules/iqs_search/fetch.mjs
- modules/iqs_search/public-fetch.mjs
- modules/iqs_search/quality.test.mjs
- modules/iqs_search/runner.mjs
- modules/iqs_search/runner.test.mjs
- modules/iqs_search/search.mjs
- modules/iqs_search/task-scope.mjs
- modules/wecom_entry/runtime/attachment-order.mjs
- modules/wecom_entry/runtime/conversation-channel.mjs
- modules/wecom_entry/runtime/entry.mjs
- modules/wecom_entry/runtime/save-grant.mjs
- modules/wecom_entry/runtime/save-intent.mjs
- modules/wecom_entry/tests/fixtures/dispatch.mjs
- modules/wecom_entry/tests/test_mail_skills_install.py
- modules/wecom_entry/tests/test_patch.py
- modules/wecom_entry/tests/test_rules.py
- modules/wecom_entry/tests/test_task_boundary.mjs
- modules/wecom_entry/tools/install_mail_skills.py
- modules/wecom_entry/tools/install_rules.py
- modules/wecom_entry/tools/patch_channel.py
- notification-delivery.mjs
- openclaw-handoff/channel-ui/utide-mail-batch.mjs
- openclaw-handoff/channel-ui/utide-wecom-ui.mjs
- run_sync.py
- scheduler_service.py
- scripts/accept_crm_r13_2.py
- scripts/apc_poc.py
- scripts/apc_to_ai_leads.py
- scripts/apc_us_collector.py
- scripts/audit_crm_relationships.py
- scripts/audit_intelligence_runs.py
- scripts/backfill_ai_screening_status_wecom.py
- scripts/backfill_fda_503b_ai_leads.py
- scripts/backfill_linked_intelligence_runs.py
- scripts/backfill_screening_contacts_from_evidence.py
- scripts/backup_mail_sending_client.py
- scripts/batch_score_leads.py
- scripts/bind_mail_account.py
- scripts/build_company_research_release.py
- scripts/build_crm_r12_release.py
- scripts/build_crm_r13.py
- scripts/build_development_source_zip.py
- scripts/build_draft_identity_fix.py
- scripts/build_html_draft_fix.py
- scripts/build_intelligence_package.py
- scripts/build_live_draft_merge.py
- scripts/build_mail_acceptance_fix.py
- scripts/build_mail_conversation.py
- scripts/build_mail_html_browserless_release.py
- scripts/build_mail_optimization_candidate.py
- scripts/build_mail_optimization_v4.py
- scripts/build_mail_pilot_package.py
- scripts/build_mail_rehearsal_package.py
- scripts/build_mail_release_v5.py
- scripts/build_mail_send_auth_20261102.py
- scripts/build_mail_sending_release.py
- scripts/build_mail_signature_hotfix.py
- scripts/build_mail_tools_images.py
- scripts/build_mail_usage_compact.py
- scripts/build_shared_agent_isolation_package.py
- scripts/build_shared_crm_release.py
- scripts/build_unified_20261031.py
- scripts/build_unified_20261031_r10.py
- scripts/build_unified_20261031_r10_1.py
- scripts/build_unified_20261031_r7.py
- scripts/build_unified_20261031_r8.py
- scripts/build_unified_20261031_r9.py
- scripts/build_unified_mail_package.py
- scripts/build_wecom_task_display_fix.py
- scripts/build_wecom_v5_compact_rules.py
- scripts/build_wecom_v5_compat_fix.py
- scripts/cleanup_test_customers.py
- scripts/configure_mail_sending.py
- scripts/create_wecom_mail_drafts.py
- scripts/deploy_crm_r12_2.py
- scripts/deploy_crm_r13.py
- scripts/deploy_mail_release.py
- scripts/diagnose_batch_rejections.py
- scripts/diagnose_draft_identity.py
- scripts/diagnose_live_draft_headers.py
- scripts/diagnose_mail_acceptance.py
- scripts/diagnose_mail_confirmations.py
- scripts/diagnose_mail_draft_lookup.py
- scripts/diagnose_mail_exec.py
- scripts/diagnose_mail_token_root_cause.py
- scripts/diagnose_mail_usage.py
- scripts/diagnose_openclaw_session.mjs
- scripts/diagnose_research_cache.py
- scripts/diagnose_send_draft.py
- scripts/diagnose_send_grant.sh
- scripts/enable_mail_browserless.py
- scripts/enrich_company_contact_channels.py
- scripts/enrich_company_contacts.py
- scripts/enrich_company_websites.py
- scripts/generate_b_lead_email_drafts.py
- scripts/import_apc_candidates.py
- scripts/import_wecom_customer_snapshot.py
- scripts/import_wecom_email_signature.py
- scripts/install_compact_mail_skill.py
- scripts/install_mail_conversation.py
- scripts/install_mail_operations.py
- scripts/install_mail_sending_channel.py
- scripts/install_unified_channel.py
- scripts/install_wecom_task_display_fix.py
- scripts/mail_operations.py
- scripts/manage_mail_stack.py
- scripts/manage_mail_sync.py
- scripts/mark_market_intelligence_candidates.py
- scripts/market_intelligence_to_leads.py
- scripts/migrate_mail_production.py
- scripts/migrate_sales_leads.py
- scripts/monitor_wecom_email_replies.py
- scripts/openclaw_search_intelligence.py
- scripts/patch_attachment_order.py
- scripts/patch_wecom_mail_batch.py
- scripts/patch_wecom_ui.py
- scripts/plan_intelligence_history.py
- scripts/preflight_mail_send_auth.py
- scripts/prepare_crm_intake_blockers.py
- scripts/prepare_mail_acceptance_fix.py
- scripts/prepare_mail_stack.py
- scripts/prepare_openclaw_dual_config.py
- scripts/prepare_production_mail_idle.py
- scripts/probe_wecom_mail_mcp.py
- scripts/prune_mail_research.py
- scripts/reconcile_intelligence_links.py
- scripts/reconcile_screening_against_customer_snapshot.py
- scripts/record_lead_screening_outcome.py
- scripts/repair_intelligence_run_links.py
- scripts/report_lead_screening_performance.py
- scripts/run_apc_source_sync.py
- scripts/run_crm_four_sync.py
- scripts/run_daily_intelligence.py
- scripts/run_fda_503b_lead_linking.py
- scripts/run_fda_503b_lead_linking_local.py
- scripts/source_to_leads.py
- scripts/sync_b_email_drafts_to_wecom.py
- scripts/sync_customers_to_wecom.py
- scripts/test_apc_browser.py
- scripts/test_drugsfda.py
- scripts/test_drugsfda_repository.py
- scripts/test_enforcement_repository.py
- scripts/test_intelligence_service.py
- scripts/test_label_repository.py
- scripts/test_lead_screening_v2.py
- scripts/test_lead_signal_idempotency.py
- scripts/test_local_agent.py
- scripts/test_market_intelligence_code.py
- scripts/test_market_intelligence_scheduler.py
- scripts/test_ndc_repository.py
- scripts/test_orangebook.py
- scripts/test_orangebook_repository.py
- scripts/test_outreach_workbench.py
- scripts/test_shortages_repository.py
- scripts/test_wecom_user_field.py
- scripts/verify_crm_r13_2.py
- stop_dev.py
- tests/test_access_api_postgres.py
- tests/test_attachment_order.mjs
- tests/test_batch_score_leads.py
- tests/test_bridge_transport.py
- tests/test_company_research.py
- tests/test_conversation.mjs
- tests/test_conversation_release.py
- tests/test_crm_batch_resume.py
- tests/test_crm_batch_states.py
- tests/test_crm_four_sync.py
- tests/test_crm_identity_review.py
- tests/test_crm_intake_extraction.py
- tests/test_crm_intake_similar.py
- tests/test_crm_pairing_lifecycle.py
- tests/test_crm_r12_release.py
- tests/test_crm_r13_deploy.py
- tests/test_draft_recovery.py
- tests/test_enable_mail_browserless.py
- tests/test_fda_lead_linking.py
- tests/test_html_browserless_release.py
- tests/test_html_draft_package.py
- tests/test_intelligence_history_registry.py
- tests/test_intelligence_package.py
- tests/test_intelligence_package_cli.py
- tests/test_intelligence_package_postgres.py
- tests/test_intelligence_release.py
- tests/test_intelligence_scoped_sync.py
- tests/test_live_draft_header_diagnostics.py
- tests/test_mail_attachment_workflow.py
- tests/test_mail_auto_save.py
- tests/test_mail_batch.py
- tests/test_mail_batch_api.py
- tests/test_mail_batch_draft_link.py
- tests/test_mail_batch_postgres.py
- tests/test_mail_batch_preview.py
- tests/test_mail_batch_xlsx.py
- tests/test_mail_draft_identity.py
- tests/test_mail_draft_merge.py
- tests/test_mail_future_sync.py
- tests/test_mail_generation_usage.py
- tests/test_mail_idle.py
- tests/test_mail_operations.py
- tests/test_mail_pilot.py
- tests/test_mail_pilot_api.py
- tests/test_mail_pilot_postgres.py
- tests/test_mail_production_migration.py
- tests/test_mail_research.py
- tests/test_mail_research_prune.py
- tests/test_mail_review.mjs
- tests/test_mail_sales_intake.py
- tests/test_mail_send_postgres.py
- tests/test_mail_sending.py
- tests/test_mail_sending_batch.py
- tests/test_mail_sending_release.py
- tests/test_mail_standalone.py
- tests/test_mail_token_receipt.py
- tests/test_mail_usage_package.py
- tests/test_manage_mail_sync.py
- tests/test_openclaw_dual_config.py
- tests/test_prepare_mail_stack.py
- tests/test_production_mail_idle.py
- tests/test_r9_monitor_baseline.py
- tests/test_research_quality.py
- tests/test_resource_permissions.py
- tests/test_sales_lead_mail.py
- tests/test_sales_leads.py
- tests/test_sales_leads_postgres.py
- tests/test_shared_agent_mail_isolation.py
- tests/test_unified_crm_r9_release.py
- tests/test_wecom_mail_batch.mjs
- tests/test_wecom_ui_dispatch.mjs
- tests/test_wecom_ui_patch.py
- utide-crm-tools/bridge-routing.mjs
- utide-crm-tools/conversation.mjs
- utide-crm-tools/mail-review.mjs
- utide-crm-tools/review-renderer.mjs
- utide-crm-tools/src/index.test.ts
- utide-crm-tools/src/index.ts
- utide-crm-tools/turn-guard.mjs
- wecom-bot.mjs

## 排除项

目录排除依名称，涵盖依赖、Git 元数据、构建与发布产物、虚拟环境、缓存、私有运行状态、日志和备份。另跳过压缩包等产物、环境凭据文件、符号链接和本地图自身。以下列出实际遇到的排除项。

- .env.mail-test
- .git/
- .private/
- .venv/
- __pycache__/
- app/__pycache__/
- app/agent/__pycache__/
- app/collectors/__pycache__/
- app/crm/__pycache__/
- app/intelligence/__pycache__/
- app/intelligence/collectors/__pycache__/
- app/intelligence/collectors/openfda/__pycache__/
- app/leads/__pycache__/
- app/mail/__pycache__/
- app/mappings/__pycache__/
- app/screening/__pycache__/
- app/search/__pycache__/
- app/tools/__pycache__/
- app/wechat/__pycache__/
- archive/__pycache__/
- archive/app/__pycache__/
- archive/app/agent/__pycache__/
- deploy/mail-idle/wheels/imapclient-3.1.0-py2.py3-none-any.whl
- dist/
- logs/
- modules/wecom_entry/tests/__pycache__/
- modules/wecom_entry/tests/fixtures/server-20261024/dist/
- modules/wecom_entry/tools/__pycache__/
- outputs/
- scripts/__pycache__/
- tests/__pycache__/
- utide-crm-tools/dist/
- utide-crm-tools/node_modules/
- utide-crm-tools/utide-crm-tools-0.1.16.tgz
- utide-runtime-20261015.tar.gz
