# IQS 搜索入口候选（v2：证据片段 + 可信任务预算）

2026-10-31：以下直接脚本/手动入口的2/4规则保留兼容。当前公司调查统一由OpenClaw的research_action company_start/status/step推进，后端不调用模型；单家、多家、本人XLSX共用后台队列。quality_search/quality_fetch默认6次搜索/12页/4次渲染，最大服务端配置12/24/8，同一scope账本历史用量不清零。正文供OpenClaw分页核对，不把原始review_packet交给写信。详见[当前设计](../../docs/company-decision-maker-research-20261030.md)，不要用本页的旧规则覆盖新版Skill。

替换旧 search.mjs 时必须同时安装 budget.mjs、evidence.mjs、task-scope.mjs、fetch.mjs，并更新调用规则。

## 调用方式

```bash
UTIDE_IQS_TASK_TOKEN=<可信运行器签发的任务凭证> node <技能目录>/scripts/search.mjs "查询词"
UTIDE_IQS_TASK_TOKEN=<同上> node <技能目录>/scripts/fetch.mjs "https://官方联系页"
```

`--task`/`--company` 等模型参数**不再**作为身份：缺少可信凭证时不联网并返回 `trusted_task_scope_required`。任务凭证由可信运行器用 HMAC 签发（载荷含 actor/task/company/exp），换参数不能重置同一公司的预算；密钥只存在于可信运行器环境（`UTIDE_IQS_TASK_KEY` 或 `UTIDE_IQS_TASK_KEY_FILE`，密钥文件权限不得对其他用户开放）。

- 每个任务/公司最多 2 次真实搜索、4 个不同页面的抓取；重复查询复用精简结果，失败计数，未完成调用不自动重试。
- 账本目录按 actor 隔离（`UTIDE_IQS_BUDGET_DIR/<actor哈希>`），未配置用户级隔离前不作为多租户服务发布。
- 排他锁 + 先记次数后联网。进程异常留下锁时会停止该公司，管理员确认无运行任务后再检查，不自动删锁。

## 输出：证据片段而非截断

- `description` 仍限制 800 字符，仅作概览；**不**代表已阅读全文。
- `evidence` 给出与各来源绑定的证据片段：邮箱/电话/联系人（含姓名职位）及业务事实，每条带 `source`、截断标记和 `evidence_status`。
- 长正文末尾的联系方式通过全文扫描提取，不会被静默丢弃；缺失的邮箱/电话列入 `missing`，不得推测或跨公司拼接。
- 单次最多 4 条结果；证据总量上限约 6000 字符；20 秒超时、响应 2MiB 上限；不输出密钥或原始错误响应。

## 抓取补全

`fetch.mjs` 用于在同一 4 页预算内补齐官网联系页/团队页证据；同一 URL（忽略 `#` 与常见跟踪参数）只计一次，`http(s)` 之外的协议拒绝。

## 部署与限制

- 这只是该脚本入口的硬预算。模型改 env、调用其他脚本或直接 exec 联网仍可能绕过；通道级全工具约束尚未完成，不能宣称已全局强制。
- 服务器共享技能 `company-contact-workflow` 的旧 6 次搜索与额外换词规则必须替换为 2 次总额（任何失败/补查都计入），不重复启动 contact-hunter 独立搜索。
- 无网络测试：`node --test modules/iqs_search/*.test.mjs`（10 项）。供应商接口仍需在服务器做小样本验收，且要比较"长页末尾联系方式是否保留"。
