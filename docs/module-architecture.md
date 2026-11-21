# 项目模块架构与代码归属

## 归类口径

按业务归属整理：mail 管邮箱与草稿，crm 管客户与业务记录，打分、公司查找、联系人查找分别作为原子能力。共享检索、抓取、模型调用及权限能力不复制进每个模块。

本文是当前目录的归属索引，不表示已经迁移路径或实现新的运行架构。目录调整先盘点引用与收益，再决定是否实施。当前业务仍是显式状态迁移与动作守卫。

```mermaid
flowchart TB
  entry[企微与 OpenClaw 工具入口] --> mail[mail：邮箱与草稿]
  entry --> crm[crm：客户与业务记录]
  entry --> company[原子能力：公司查找]
  scoring[原子能力：打分]
  contacts[原子能力：联系人查找]
  company --> shared[共享研究：搜索、读取、证据校验]
  contacts --> shared
  scoring --> own[独立 ICP 包内受控研究实现]
  mail --> company
```

图中表示归属和主要依赖，不表示原子能力都已接入企微，也不表示已经共享同一个执行器。新 ICP 包当前自带受控研究实现，尚未统一替换为 Node 检索器。

## 模块清单

| 模块 | 负责什么 | 当前主要路径 | 测试入口 |
| --- | --- | --- | --- |
| mail | 邮箱绑定、同步、线程、收发、草稿、邮件批次、回复分析、邮件工作台 | `app/mail/`、`deploy/mail-idle/`、`scripts/mail_*.py`、`app/mappings/mail_workbench.py` | `tests/test_mail*.py`、`tests/test_reply*.py` |
| crm | 客户、联系人、商机、销售活动及各自录入、修改、归属 | `app/crm/`、`app/api.py` 的 CRM 动作 | `tests/test_crm*.py`、`tests/test_resource_permissions.py` |
| 公司查找 | 公开公司调查、异步任务、结果读取、证据与质量复核 | `app/company_research.py`、`app/research_runner.py`、`app/research_quality.py` | `tests/test_company_research*.py`、`tests/test_research_quality.py` |
| 联系人查找 | 公开资料中寻找并校验具名人员、职务与联系方式，不创建 CRM 联系人 | `lead_scoring/contact_research.py`、`public_contacts.py`、`contact_routes.json` | `lead_scoring/tests/test_contact_research.py`、`test_public_contacts.py` |
| 打分 | 当前 ICP 固定规则评级、补证、复核、下一步建议；与旧 V4 入口分开 | 独立交付 `deploy/lead_scoring/`；旧评分工作区 `lead_scoring/` | `lead_scoring/tests/` 中对应 ICP 与部署测试 |
| 线索业务流程 | 筛选、入池、关联和推进 | `app/leads/`、`app/screening/` | `tests/test_screening_*.py`、`tests/test_*lead*.py` |
| 共享研究 | IQS、网页读取、Browserless、预算、证据来源与受控调用 | `modules/iqs_search/`；本地适配 `scripts/local_proxy_fetch.mjs`、`local_proxy_metadata.py` | 模块内 Node 测试 |
| 身份权限与数据隔离 | 可信用户身份、资源授权、对象归属约束、权限审计 | `app/access_control.py`、各模块授权与 owner 条件、`scripts/manage_resource_access.py`、权限相关 SQL | `tests/test_resource_permissions.py` |
| 接入与基础设施 | 可信身份、动作守卫、API、数据库、表格投影、模型用量、企微与工具适配 | `app/api.py`、`app/db.py`、`app/mappings/`、`app/sync_engine.py`、`utide-crm-tools/`、`modules/wecom_entry/` | 按实际调用与跨模块测试核验 |
| 部署与运维 | Compose、迁移、镜像、管理入口与发布包 | `deploy/`、`sql/`、`scripts/`、根目录 Compose 与 Dockerfile | 按目标环境核验 |

边界说明：首封开发信与草稿归 mail；CRM 联系人记录归 crm；联系人公开查找归原子能力。公司调查的独立任务存储和权限由后端承担。联系人模块借用了 `lead_scoring` 目录，不代表业务上属于打分。

## 正式与本地分开管理

| 模块 | 运行证据 | 本地扩展或缺口 | 处理结论 |
| --- | --- | --- | --- |
| mail | 正式 API 快照中存在相关文件，部分与本地不同 | 新 worker、脚本与回复投影文件存在差异 | 逐文件比较，不将全部本地版本覆盖正式 |
| crm | 正式 API 快照中存在 CRM 核心文件 | 核心文件部分不同；结构变更与热修需继续对照 | 保留正式快照与本地开发两条证据 |
| 公司查找 | 公司任务入口在正式 API 快照中 | `research_runner.py`、`research_quality.py` 有实际内容差异 | 原入口存在；本地增强不能宣称已上线 |
| 联系人查找 | 下载的过滤 API 快照中未见独立包 | 本地联网与离线验证记录存在，未部署 OpenClaw | 本地能力单列，服务器状态待核实 |
| 当前 ICP 打分 | 下载的过滤 API 快照中未见独立包 | 独立包有离线验证记录，Linux 安装与现网集成未验证 | 本地独立交付候选，不与旧 V4 混包 |

“快照未见”只说明该次导出未包含，不能证明其他目录、容器或服务器没有部署。历史测试数不作为本轮新验证结果。

## 工作方式

1. 每个模块维护入口、依赖、测试、部署证据及待发布差异，避免按某一天的补丁包推定模块版本。
2. 源码保持一份可追踪实现，发布包只作为历史交付与恢复材料；有行为差异的版本先核对，不为追求“一份”覆盖。
3. 真实 env、客户材料、运行缓存、原始生产配置与本地核对快照留在 GitHub 和镜像之外。
4. 目录迁移、统一模型客户端及配置重构尚未实施；先核查引用与收益，再决定是否变更。
