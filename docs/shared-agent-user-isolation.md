# 正式共享 Agent 的最小用户隔离改动

<!-- docs-consolidated-20261026 -->
## 当前隔离阅读口径与部署记录（2026-10-26合并）

本节将隔离安装包与隔离原理放到同一入口。下文“最多两人、CRM销售映射是普通草稿前置条件”等是2026-10-22当时状态；当前普通邮箱与CRM解耦，人数由管理员容量及显式名单共同决定。QiGang绑定已由用户确认完成。

运行代码必须同时检查可信发送人、账号/Agent/私聊会话、本环境后端、本人邮箱资源及对象归属。只读、草稿、批次、调查、确认和后台同步都应覆盖，未知身份拒绝且不回退到默认邮箱。主管CRM权限不等于全员邮箱权限。

共享工作区仅放批准的公司产品事实和通用规则。私人邮件、联系人、名单、凭据、用户偏好和私人会话不写入公共记忆或共享Skill。文件读取、Shell、会话查询和第三方插件仍需运行时控制，提示词不能充当沙箱。

部署包的具体指纹、安装和回退留在原版本说明，不直接用旧包重装新系统。上线验收至少两人分别读取/写草稿/上传名单，再尝试对方的邮件ID、草稿ID、批次和确认凭证；也核验共享工具不能旁路读取私人文件。记录真实输出，不用离线测试或分会话配置替代。


2026-10-22。按用户确认的方案：多人共用 `wecom-crm-production`，不新增个人 Agent。
复用既有可信通道签名、用户资源权限、本人邮件及批次归属检查，不新增权限框架或数据库迁移。

## 本次代码与配置

- `app/mail/accounts.py` 删除 `cxw` 默认邮箱旁路及个人配置禁用条件。
  cxw 与其他人统一按管理员配置的 UserID→邮箱映射绑定；未配置或缺本人授权码时拒绝，
  不回退到 `WECOM_MAIL_USERNAME/WECOM_MAIL_APP_PASSWORD`。
- 子进程邮箱环境保留本人凭据，清除配置中其他人的密码变量；签名目录继续按 UserID 区分。
- 正式 Compose 支持 `PRODUCTION_MAIL_USERS`，默认仍为 QiGang；现有最多两人的试验限制保留。
- 新增共享工作区隐私规则片段与双用户合成测试。未自动合并服务器工作区、修改权限或重启服务。

`agent_users.role` 不替代资源授权。CRM admin 不等于邮箱管理员，不自动获得其他人的邮件。
cxw 当前 CRM 管理权限保留。线索及邮件触达仍执行已有本人销售归属检查；
cxw 的销售映射为空时，不能假定其可以登记线索或为任意客户创建个人邮件草稿。
如需本人线索功能，应核实真实销售身份后配置，不猜测或扩大访问范围。

## 复用的边界

| 层 | 既有检查 | 本次处理 |
|---|---|---|
| 企微入口 | 正式账号配对、私聊 | 保留 |
| 工具桥接 | 正式账号/Agent/发送人/私聊会话匹配、后端签名 | 保留，测试双用户共享同一 Agent |
| CRM | 资源范围与销售归属 | 保留，回归普通用户越权拒绝及 admin 合法访问 |
| 邮件与草稿 | 本人邮箱授权、归属、确认时重验权限 | 保留，移除 cxw 特例 |
| 上传名单 | 批次按 actor_userid 与 mailbox 过滤 | 保留，禁止把拒绝名单改走通用文件路径 |
| 会话与记忆 | 私聊会话按 peer 分开 | 保留；限制共享记忆与历史工具，服务器验收 |

附件不新增通用下载接口。涉及现有通道落盘文件的访问，必须通过受限工具处理；
数据库权限不能约束 Agent 的任意文件读取。尚未完成真实通道附件与会话交叉验收。

## 服务器部署步骤

1. 备份当前正式配置和固定镜像标签，保留私有卷；测试账号、桥接路由和配对不变。
2. 将此补丁纳入当前实际生产源码并构建新的固定镜像，不能仅在本地修改后就运行旧容器绑定。
3. 合并 `.env.mail-production`，保留已有邮箱映射，增加 cxw 的真实地址与独立
   `password_env` 名称（例如 `WECOM_MAIL_CXW_APP_PASSWORD`）。不要填写默认邮箱代替映射，
   不复制其他人密码。设置 `PRODUCTION_MAIL_USERS=QiGang,cxw`，如实际第二人不同则按实填写。
4. 在正式库给 cxw 的真实邮箱资源 `mail:实际邮箱地址` 配置 `read_own` 与 `write_own`。
   CRM admin 保持原状，不给 `mail:*`、其他人邮箱或全局邮件权限。
5. 将 `modules/wecom_entry/runtime/SHARED_AGENT_PRIVACY.fragment.md` 合并到正式工作区
   AGENTS.md 的优先规则区，明确覆盖通用记忆/heartbeat 规则；本地模板不等于服务器已加载。
   检查已有公共 MEMORY.md、USER.md、daily notes、上传目录和索引是否含个人信息；
   在备份并按所有者保管后移出共享可读范围，不复制这些历史内容到新会话。
6. 核对服务器 `session.dmScope=per-channel-peer` 或经该版本验证支持的按账号与 peer 分会话模式。
   保留 production→wecom-crm-production 路由，所有用户仍共享这个 Agent。
   禁用共享记忆检索；工具权限限制到业务工具及所需只读公司资料，
   不能让共享 Agent 任意执行 shell、读取 API 私有卷、枚举会话或访问其他会话历史。
   实际工具权限语法须按已安装版本检查；不提供未经验证的整份配置覆盖。
7. 更新正式 API 镜像配置后重建服务（按当前项目实际 Compose 路径运行）：

```bash
docker compose --env-file .env.mail-production -f compose.mail-production.yml up -d --no-deps api
docker exec -it utide-mail-production-api-1 python -m scripts.bind_mail_account --userid cxw --history-days 90
```

绑定时授权码在终端隐藏输入；先核实真实邮箱文件夹再运行同步。只重启旧容器不会载入新的 Compose 环境变量。
工作区/工具配置刷新按现有网关部署流程执行，涉及网关重启时会短暂影响测试及正式机器人。

## 交叉验收

先用合成数据运行本地测试，再在正式机器人中用少量自建测试记录验收，不批量发送邮件。

| 场景 | 预期 |
|---|---|
| QiGang、cxw 分别查看邮箱状态/邮件 | 仅返回本人邮箱与邮件 |
| A 提供 B 的邮件编号、批次号、草稿编号或确认 token | 拒绝/未找到，不泄露正文，不执行写入 |
| A 撤权后使用旧确认 token | 拒绝，无 IMAP 写入 |
| cxw 无个人映射或授权码但有旧默认邮箱变量 | 拒绝，不使用旧邮箱 |
| CRM admin 跨客户查询 | 按显式 admin 授权允许，不当作隔离失败 |
| 普通用户访问他人客户、线索 | 拒绝；用两组普通权限合成身份测试，不临时降低正式管理员权限 |
| A 上传名单，B 请求同一名单/文件路径 | 业务工具拒绝；通用文件工具不得成为旁路 |
| A 发私有测试短语，B 在自己的新会话追问 | 不出现 A 的上下文、附件或记忆；核对工具与会话日志 |

最后一项不能只凭一次模型回答判定安全；须确认会话键分离、共享文件不含个人信息，且未开放历史/任意文件工具。
这套方案以通道和业务 API 为权限边界，不对主机管理员或任意 Shell 提供隔离。
本地测试不证明服务器配置、真实 PG、IMAP 或共享记忆已验收。

本次本地验证：113项Python测试、4项Node桥接测试通过，Compose YAML解析通过。
Python覆盖身份签名、资源权限、终端绑定、邮件预览与确认、批次、API、线索及idle流程；
使用模拟数据库/邮箱，不包含真实PG或IMAP集成验收。可在项目依赖已安装的环境运行：

```bash
python -m unittest tests.test_shared_agent_mail_isolation tests.test_resource_permissions tests.test_mail_terminal_binding tests.test_mail_pilot tests.test_mail_batch tests.test_mail_batch_store tests.test_bridge_transport tests.test_mail_pilot_api tests.test_mail_batch_api tests.test_sales_leads tests.test_sales_leads_api tests.test_mail_idle -q
node --test tests/test_bridge_routing.mjs
```

## 回滚

回滚固定镜像及本次配置变更，保留私有卷和已保存的授权配置，不删除业务数据。
旧镜像仍有 cxw 默认邮箱旁路，若回滚必须先从邮件开放名单移除 cxw，
并核对旧默认邮箱配置；不能在旧逻辑下继续宣称 cxw 个人邮箱隔离有效。
