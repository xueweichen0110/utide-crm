# 当前邮箱服务的固定管理入口

<!-- docs-consolidated-20261026 -->
## 当前运维口径与人员接入（2026-10-26合并）

本节归入旧交接、运行总览和正式env指南中的有效操作原则。下文原“安装”和成本描述保留其2026-10-24版本上下文；不是重新执行的指令，也不代表本次重新验收。

### 配置入口

当前本地固定入口实现见`../scripts/mail_operations.py`及`../scripts/install_mail_operations.py`。运行组合为各环境`.env.mail-test/.env.mail-production`、本环境`compose.managed.json`和`compose.v5-r1.images.json`；覆盖文件名字中的v5-r1不证明当前镜像仍是v5-r1。

早期`mail-settings.json → compose.runtime.json`属于旧管理方式，不能同时作为第二个当前配置源。服务器是否已安装固定入口，仍须用实际文件和输出核对，不根据本地代码推断。Compose显式environment可能覆盖env_file，修改后要核对最终选中的服务配置，但不把完整配置或密钥发聊天。

| 设置 | 维护原则 |
| --- | --- |
| 用户名单、容量、邮箱映射 | UTIDE_MAIL_PILOT_USERS、UTIDE_MAIL_MAX_USERS、UTIDE_MAIL_ACCOUNTS_JSON需在API和监听保持一致 |
| 身份别名 | UTIDE_BRIDGE_ACTOR_MAP_JSON只映射核实的可信发送人，不按姓名猜测 |
| 后端桥接 | UTIDE_BRIDGE_KEY_PATH和可信来源网络与插件路由一致，测试正式密钥分开 |
| 业务数据库 | DB_*由本环境实际部署决定，正式utide_crm、测试utide_test，不用POSTGRES_*代替既有应用连接 |
| 批量模型 | KIMI_API_KEY、KIMI_BASE_URL、LEAD_SCREENING_MODEL单独配置，不继承OpenClaw模型 |
| 搜索/渲染 | 以当前调查包要求配置IQS；Browserless可选，密钥不入工作区 |

### 新增用户的正确顺序

1. 核实企微真实身份及本环境路由；通过管理员流程在agent_users登记启用。
2. 只授予本人邮箱资源所需read_own/write_own；CRM身份和权限按独立需求配置，不为发草稿额外授予CRM全局权限。
3. 合并本环境名单、邮箱映射和容量，保留其他人员；同步核对API与IDLE的实际配置。
4. 使用当前已安装管理入口的`up`使配置生效；`restart`不重新加载新环境变量，不能替代配置更新。
5. 在对应API容器运行交互绑定脚本，授权码隐藏输入。当前不要求签名、不启用网页；签名由人在邮箱维护。
6. 分别验收本人草稿、新收件、已发送记录及跨人拒绝。绑定成功不是持续同步成功。

用户已确认QiGang完成正式绑定；cxw、nep也有绑定记录。每人最新连接及同步状态应单独检查，不用users=3或容器healthy替代。

### 同步与数据查询

默认实时接入，不因重绑自动导入全部历史。管理员显式历史导入默认30天，支持30/90/365和0（可用全部历史）；登记请求不等于任务已完成。命令接口见`../scripts/manage_mail_sync.py`，操作时明确userid及expected-database，写操作须apply。

listening证明某目录进入监听；sync/ok且processed=0可以只是没有新增。结合各用户同步断点、last_error、synced_at及实际入库数量判断。接口返回sender等业务字段不保证数据库有同名物理列，SQL先核对DDL。

| 存储 | 权威用途 |
| --- | --- |
| customer_email_interactions | 实际收发正文及邮箱元数据 |
| mail_pilot_sync | 每人每邮箱每目录断点与状态 |
| mail_pilot_actions | 草稿提案、版本和执行结果 |
| mail_batches / mail_batch_items | 名单与逐项生成、保存状态 |
| agent_users / user_resource_permissions | 可信身份与资源授权 |
| 私有卷 | 加密绑定、实时初始化等运行状态 |

同一真实邮箱若两边绑定，外部草稿箱仍共用。部署、归档或回滚不清空正文、不删卷、不重置断点、不自动清理重复草稿。只停止需处理的服务，不用整个项目down替代。

### 成功标准

管理脚本check是配置检查，status是容器与数据库名称对照；没有实际连接DB或邮箱时不能称连通成功。新版修复仍需小样本“新建→邮箱人工修改→聊天续改→真实收发同步”验收。搜索预算、调用用量和业务成功分别统计，没有统一实时美元硬上限。


日期：2026-10-24。只适用于本次已迁移的两份env、managed Compose和v5-r1镜像覆盖文件，不重建这些配置。安装默认仅预检，--apply才备份并替换mail-stack.sh，同时安装mail-stack-v5.py；不启动、停止、重启服务，不改变数据库、邮箱绑定或Docker卷。

## 安装

将运维包和校验文件上传/root，解压到/root/utide-releases并校验SHA256SUMS。

```bash
python3 install_mail_operations.py
python3 install_mail_operations.py --apply --backup-root /root/utide-mail-backups
```

两个环境先全部验证，任一配置不匹配则不写入。未知路径、缺失API/监听或数据库错配均停止；原脚本备份后保留，服务文件和旧mail-settings.json不删除，但它不再是当前邮箱配置来源。

## 管理命令

测试入口：/root/utide-intel/.private/mail-tools-v2-test-r2/mail-stack.sh。
正式入口：/root/utide-intel/.private/mail-tools-v2-production/mail-stack.sh。

```bash
# 以下以测试为例，正式换成上面的正式路径。
/root/utide-intel/.private/mail-tools-v2-test-r2/mail-stack.sh check
/root/utide-intel/.private/mail-tools-v2-test-r2/mail-stack.sh status
/root/utide-intel/.private/mail-tools-v2-test-r2/mail-stack.sh logs --service mail-idle --tail 40
/root/utide-intel/.private/mail-tools-v2-test-r2/mail-stack.sh up
/root/utide-intel/.private/mail-tools-v2-test-r2/mail-stack.sh stop --service mail-idle
/root/utide-intel/.private/mail-tools-v2-test-r2/mail-stack.sh restart --service mail-idle
```

up只作用于api/mail-idle，固定--no-deps --no-build --pull never，不生成配置。修改env后使用up使变化生效；restart只重启已有容器，不加载新env。无变化up通常不重建。脚本不透传任意Compose参数，不提供down、删除卷、镜像构建或自动回滚。回滚须选定匹配的历史镜像与插件/规则，不能只恢复旧管理脚本就当业务回滚完成。

check只验证解析后的项目、数据库配置名称、两服务和固定镜像，并输出搜索/模型配置是否存在；不会试用API Key。status读取容器实际镜像、运行状态、重启次数、健康和数据库配置名称，对照当前Compose；它不直接连接数据库，因此database_matches不证明数据库连通。API健康以已有容器healthcheck为准，health未配置不代表故障。

监听容器running不等于每个邮箱连接成功。查看listening、sync status=ok日志，正式三人状态仍需分别确认；不把starting users=3当三人成功。日志按现有服务输出，勿向聊天粘贴完整客户邮件或凭据。

安装器及管理入口不输出完整Compose或完整docker inspect，不输出密码/模型Key；会捕获解析错误并压制原始错误内容，避免配置意外外露。Compose解析优先使用该环境env，移除同名外层shell变量，避免旧终端变量覆盖已整理env。

## 关于token和IQS的范围

这次代码控制已覆盖research_action的每公司2次搜索/4页抓取、失败计数、重复复用和结构化证据交接。AGENTS职责段减少约72%字符，非整轮token或费用减少72%。Skill按任务加载，不为每家公司反复读取全套资料；实际效果需新会话小样本验证。

OpenClaw对话模型、批量生成模型、IQS分别产生用量或费用；缓存读取也可能计费。程序目前记录搜索/抓取次数、耗时和返回字符，并无统一实时美元硬上限；字符不是token。旧会话未清空，原生exec/browser等旁路尚未统一硬限制。真实草稿保存和IQS端到端验收未回传，不能承诺固定公司数的实际价格。

本次运维包不会修改Skill、搜索、模型或邮箱业务代码，避免为整理启动入口再次改变业务行为。
