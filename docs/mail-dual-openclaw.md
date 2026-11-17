# 共用 OpenClaw 的正式／测试机器人

此包是 OpenClaw 插件与渠道适配更新，不是数据库迁移或正式服务启动包。它不包含机器人 Secret、桥接密钥、邮箱授权码或运行配置，不自动启用正式机器人。

## 已核实的依据

服务器使用 WeCom 官方插件 2026.7.2。用户回传的 accounts.js 表明：存在 accounts 时仅枚举 accounts 内明确声明的账号；账号配置会覆盖并继承顶层配置。monitor.js 使用真实 account.accountId 解析 Agent 路由，再把 AccountId 和 SessionKey 传入上下文。不能只增加 production 而遗漏 default，也不能让正式账号继承测试凭据。

现有 default 的本人 peer 绑定 wecom-crm，其他用户绑定 main。保留这些绑定；新增 production 到 wecom-crm-production。绑定按可信渠道账号匹配，不按聊天内容匹配。

## 实现与边界

CRM 插件 0.1.4 新增 accountRoutes。每个条目明确声明 agentId、apiOrigin、bridgeKeyPath。运行时验证渠道、真实账号、Agent、真实发送人和本人私聊会话；账号不存在、Agent 不匹配、群聊、不同发送人会话均拒绝。

两个账号必须使用不同 Agent、后端 origin 和密钥路径。运维启用前还必须检查两个密钥文件内容确实不同。渠道账号选择只发生于可信上下文，模型参数不能指定。请求不跟随重定向，失败不访问另一后端。accountRoutes 一旦存在，禁止回退到旧的全局 apiOrigin 或密钥。尚未启用 accountRoutes 时兼容原单 default 配置，便于先升级插件验证测试链路。

XLSX 上传和六个模型工具共用 bridge-routing.mjs。渠道部署时复制同一文件为 dist/src/utide-bridge-routing.mjs，并改写上传辅助文件的导入位置。上传拒绝时不继续把该名单作为普通 CRM 附件交给模型。展示过滤覆盖 wecom-crm 与 wecom-crm-production。

保留当前 per-channel-peer 会话设置，使用不同 Agent 隔离正式和测试会话；也支持核心的带 accountId 私聊会话格式。工作区、Agent 存储目录和记忆必须分别创建，不复制测试会话、记忆、凭据或私人资料到正式工作区。Skills 和经审核的公司产品资料可分别安装。不是针对主机管理员或任意 Shell 执行的隔离沙箱。

正式 API 继续使用独立 utide_crm 角色、正式私有卷、QiGang 白名单与本人邮箱授权。测试 API 保留 utide_test 和 nep。后端签名和数据库资源权限仍是必须通过的第二层检查。QiGang 真实渠道发送人 ID 尚需核实，不应假定它等于数据库的 QiGang；必要时只在正式后端配置精确别名映射。

## 分阶段安装

1. 校验 SHA256SUMS；备份整个现有 OpenClaw 配置、CRM 插件和渠道将修改的文件。不能回传配置全文。
2. 使用正常 OpenClaw 本地归档安装流程安装 plugin/openclaw-plugin-utide-crm-tools-0.1.4.tgz，沿用现有配置；先核对插件版本及测试机器人查询。安装可能更新 Gateway generation，后续重新查询 WeCom 插件实际路径。
3. 使用本包 scripts/patch_wecom_mail_batch.py 和 scripts/patch_wecom_ui.py 对实际 WeCom 2026.7.2 路径做不带 --apply 的预检。确认后 --apply 并指定 --backup-root；脚本保留原文件及哈希，未知版本或未知补丁拒绝覆盖。不要改历史发布包内的脚本来代替本包。
4. 正式数据库应用账号、独立桥接密钥、正式 API 健康检查和 QiGang 终端邮箱绑定完成后，才准备账号路由配置。正式机器人 Secret 仅在服务器填写。
5. 从当前配置生成候选并审阅差异：明确 default 与 production 各自的 botId/secret；固定 defaultAccount=default；保留原 default 的策略，正式账号设置独立私聊白名单并禁用群聊；检查 dynamicAgents，不能让动态路由绕过指定 Agent。保留原 default 两条绑定，新增 production 的 Agent 绑定。显式声明 main、测试及正式 Agent 时保留原默认 main 行为。不要用示例整份覆盖服务器配置。
6. 合并 accountRoutes（见下例）；两个密钥路径均指向 OpenClaw 容器内部。正式 API 使用与正式条目相同的密钥，不能让邮箱私有存储挂载进 OpenClaw。
7. 用服务器所安装版本的配置校验命令验证候选，安排一次共用网关重载／重启。两套机器人连接成功后分别验证查询、本人邮箱状态、不同用户会话、XLSX 上传，以及正式/测试互不串库。

渠道预检必须从解压后的包根目录以模块方式运行（不能直接运行 scripts/ 下文件）。先重新查询插件实际路径，再将 UTIDE_WECOM_PLUGIN 设置为服务器宿主机可读取的对应目录：容器路径 /root/.openclaw/ 对应宿主机 /root/openclaw-data/。下面两条命令不写入文件，也不重启：

```bash
python3 -m scripts.patch_wecom_mail_batch --plugin-dir "$UTIDE_WECOM_PLUGIN" --node-container openclaw_20260312
python3 -m scripts.patch_wecom_ui --plugin-dir "$UTIDE_WECOM_PLUGIN" --node-container openclaw_20260312
```

accountRoutes 配置形状如下。测试地址和测试密钥路径必须读取现有值保留；以下测试占位符不是可直接执行的配置。

```json
{
  "accountRoutes": {
    "default": {
      "agentId": "wecom-crm",
      "apiOrigin": "http://REPLACE_WITH_EXISTING_TEST_API:8000",
      "bridgeKeyPath": "/REPLACE_WITH_EXISTING_TEST_KEY_PATH"
    },
    "production": {
      "agentId": "wecom-crm-production",
      "apiOrigin": "http://utide-mail-production-api:8000",
      "bridgeKeyPath": "/root/.openclaw/secrets/utide-mail-production-bridge.key"
    }
  }
}
```

## 验证与回退

本地测试覆盖两端 origin/密钥签名、错账号/错 Agent/错会话拒绝、旧单账号兼容、正式失败不回退、XLSX 同路由以及渠道补丁重复执行。服务器中文发行版的实际加载、多机器人连接和真实草稿验收仍须在服务器完成，不能以本地单元测试替代。

只升级插件但保持旧配置时可按备份恢复旧插件。启用 accountRoutes 后，回退旧插件必须同时恢复旧配置，并先停用 production 账号；旧 0.1.3 不认识新配置。恢复渠道文件使用本次补丁备份。无需通过回滚数据库解决聊天入口配置问题。两套机器人仍共享网关进程与渠道插件，重启和升级会影响两端。
