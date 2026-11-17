# 邮箱联调交接与后续需求

更新日期：2026-10-20。对象：负责部署的后端工程师、产品负责人。

先看[邮箱功能与待办总览](mail-feature-status.md)，区分服务器已验证、本地完成待部署/验收、尚待开发。本文用于具体操作；旧包内同名文档是当时快照，不会随工作区文档更新自动变化。

IDLE测试修复已验收：用户替换修正文件并重建，服务器11项测试0.040秒全部通过。原v1模拟引用错误、单文件修复方法见[监听指南顶部说明](mail-idle-deploy.md)，不要从原包覆盖回旧测试。

2026-10-20 自动收信入库已通过：mail-idle已运行，日志确认nep的INBOX/Sent Messages均listening，自动sync/status=ok/processed=1；用户核对utide_test测试收件正文，反馈正常。已发送自动入库、断线补查仍需验收。维护见[IDLE监听部署指南](mail-idle-deploy.md)；此前每分钟cron仅留作备选，不与监听并行。

2026-10-20 展示修复：来源卡片和链接已可用；JSON过滤/阶段提示补丁已由用户回传写入成功，备份目录为 wecom-ui-before-20261020-024522-927269。具体重启和回滚见 [企微展示修复指南](wecom-ui-hotfix.md)。服务器完整阶段展示和JSON不外露仍需单独验收，不以邮箱草稿成功代替。

**当前开发任务：独立销售线索及正式复用，先在测试端验收。** 新代码尚未部署，按[线索版测试指南](sales-leads-test-guide.md)先构建独立标签、运行随机schema的PG集成测试，再安排实际测试库迁移及插件/监听配套升级。本人终端绑定、真实草稿、人工发送正文回流及新收件自动入库仍是已验收基线。回复处理、已发送自动触发、恢复及第二人的真实隔离验收继续保留。CRM源配置用户后续整理，双向同步未接通，见[CRM接入清单](crm-inbound-sync-handoff.md)。

## 首封邮件 Demo Skill（2026-10-19 新增）

已根据 `materials/mail-demo/` 的公司介绍、简版画像和邮件规范准备 `utide-first-contact-email`。源码在 `openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/`；初始部署包为 `dist/utide-first-contact-email-demo-v1.tar.gz`，后续Skill更新见 [首封邮件 Skill 部署指南](mail-demo-skill-deploy.md)。用户已回传Ready/Visible及读取全部参考资料的结果，后续真实草稿已成功；不需要重新覆盖整个工作区。

## 管理员终端绑定入口（2026-10-19新增）

`scripts/bind_mail_account.py`已在本地实现，复用当前r1的身份权限、一次性内部凭证、固定IMAP验证、加密保存和同步登记。只允许可信服务器管理员在交互终端运行，不接收聊天授权码，不提供密码命令参数，不改变网页入口的HTTPS要求。邮箱从管理员已登记的账号映射读取，需输入YES确认；授权码输入不显示，签名支持多行并以单独一行英文句号结束。旧绑定仅在验证成功后替换，同步断点保留。

新增6项终端测试及原33项邮件/API模拟测试共39项通过，真实PG类跳过；未连接真实邮箱。此脚本不在已发布的r1归档内，不重新生成同名r1包。当前安装只需上传该脚本到服务器`/root/utide-intel/scripts/`，再执行：

```sh
cd /root/utide-intel
docker cp scripts/bind_mail_account.py utide-mail-test-api-1:/tmp/bind_mail_account.py
docker exec -it utide-mail-test-api-1 python /tmp/bind_mail_account.py --userid nep
```

不要加`-T`、管道或重定向输入授权码。历史范围默认90天；邮箱侧目前选30天时实际可能只提供30天，终端程序不会扩大邮箱侧范围。绑定成功会保存签名及授权码并登记同步，未扫描、未发送邮件。同步登记失败时凭据仍可能已保存，按返回信息检查，不盲目重复绑定。

容器重建会移除/tmp脚本，可重新复制；加密配置在既有私有卷中保留。后续正常构建项目会包含scripts下的源码，此时可用`docker compose -f compose.mail-test.yml exec api python -m scripts.bind_mail_account --userid nep`运行，无需临时复制。不得为了保存脚本而重建或删除私有卷。

绑定后先在企微调用`utide_agent_command`，参数`{"message":"查看我的邮箱连接状态"}`检查保存状态；该命令不是实时IMAP健康检查。然后由管理员核实真实目录再手工小范围同步，按后文验收草稿、人工发送及回流。终端绑定无需启动mail-setup，不需要更改OpenClaw插件；聊天“配置我的邮箱”仍会走原网页流程，不能误认为会远程打开服务器终端。

## 1. 已完成的工作

以下状态依据用户回传的服务器命令及真实工具结果确认。

| 项目 | 当前状态 |
|---|---|
| 企微通道 | 已连接、运行正常 |
| 业务智能体 | 本人私聊路由到 `wecom-crm`，其他人保留 `main` 默认路由 |
| 对话划分 | `session.dmScope=per-channel-peer`，日志已确认本人独立会话 |
| CRM 插件 | `utide-crm-tools` 0.1.1 已启用并应用到 Gateway |
| 本人身份 | 企微通道发送人 ID 已映射到业务账号 `nep`；姓名 Hou，邮箱 `nep@utidebio.com` |
| 权限 | 本人客户、线索、邮箱各有读写权限，共六项；未授予全员数据访问 |
| 联调 API 与数据库 | API 正常；连接 `utide_test`；邮件表及视图已补齐 |
| 邮箱状态命令 | 已实际成功；初次查询为空是历史状态，当前已有真实同步/草稿测试 |
| 邮箱绑定 | nep已通过管理员终端绑定；网页入口仍需HTTPS，暂不启用 |
| 邮件闭环 | 用户回传已进入草稿，人工发送后同步并确认utide_test正文 |
| 自动到信同步 | IDLE已运行；新收件日志processed:1且用户确认测试库正文正常 |
| CRM反向同步 | 源表配置由用户后补；未实现在线客户/联系人反向导入，旧run_sync方向相反 |

**尚未完成：已发送自动入库/断线恢复专项验收、回复处理完整验收、CRM四表同步与归属核对、第二人隔离联调。**HTTPS绑定页是可选后续入口，当前已有终端绑定。共享Gateway不因此具备强多租户隔离。

## 2. 服务器 Docker 开发与联调环境状态

记录日期：2026-10-17。下表依据用户最近回传的启动、检查和测试结果，不代表此刻已重新登录服务器巡检。接手工程师应先用本节命令核对实时状态。

### 2.1 当前运行关系

| 环境/服务 | 容器或配置 | 端口/数据库 | 已确认状态与用途 |
|---|---|---|---|
| Docker 开发 API | `utide-dev-api-1`；`compose.dev.yml` + `compose.dev.ecr.yml` | 宿主机 `127.0.0.1:18000`；连接 `utide_dev` | 曾回传 Healthy、health 正常；用于开发和自动化测试，不等同于真实邮箱联调服务 |
| 开发 PostgreSQL | `utide-dev-postgres-1`；PostgreSQL 16 | 宿主机 `127.0.0.1:15432`；包含 `utide_dev`、`utide_test` | 曾回传 Healthy；两个库共用该容器及开发数据库账号，联调服务依赖它持续运行 |
| 邮箱联调 API | `utide-mail-test-api-1`；`compose.mail-test.yml` | 宿主机 `127.0.0.1:18001`；连接 `utide_test` | r1 已更新，Healthy；企微实际 status 查询成功 |
| 邮箱IDLE监听 | `compose.mail-test.yml` 的 `mail-idle`，需 `--profile idle` | 不开端口；沿用utide_test和mail_test_private | 已部署运行，两个目录均连接，新收件自动入库正文已确认；未重建API或OpenClaw |
| 邮箱绑定服务 | `compose.mail-test.yml` 中 `mail-setup`，需 `--profile mail` | 容器 `8011`；宿主机 `127.0.0.1:18011` | 尚无启动和 HTTPS 验收结果；是当前工程师待完成项 |
| OpenClaw/企微 | `openclaw_20260312` | 已映射 `18789` | Gateway 与企微通道探测成功，插件 0.1.1 已启用；它是独立现有容器，不在 dev Compose 中 |
| Nginx | `nginx-main` | 已映射公网 `80/443` | 现有容器；邮箱子域名、证书和绑定站点待配置，不因443映射就认定HTTPS可用 |
| 原业务 PostgreSQL | `pg_container` | 已知宿主机映射 `5432` | 本轮未改动；不要将其与开发PG混淆，也不将当前联调指向该库 |

开发 Compose 项目名为 `utide-dev`，联调项目名为 `utide-mail-test`。开发网络为 `utide-dev_dev`；联调 API 同时加入该数据库网络与 `root_default`，后者连接 OpenClaw/Nginx。原业务 PG 在 `pg-network`，不是当前联调数据库的网络路径。

**重要区别：**开发环境不是“一套完整 OpenClaw”。它运行项目 API 和独立 PG，镜像包含插件代码、SDK/CLI 供构建与测试；真实机器人由另一个 OpenClaw 容器运行。联调 API 接到了该机器人，开发 API 没有因此自动接入。

### 2.2 已完成验证与剩余限制

- r1 更新前，开发环境的29项邮件模拟测试及1项隔离PG集成测试均有服务器成功回传。
- r1 更新的是联调 API；用户回传容器更新、5项传输测试和33项邮件/API模拟测试均 OK。本次 r1 在服务器的PG集成测试尚未回传重跑结果，不能与前一次测试混记。
- `utide_test` 的实际 `public` 结构原先缺邮件对象，随后已补齐 `outreach_email_events`、`customer_email_interactions`、`mail_pilot_sync`、`mail_pilot_actions` 和 `mail_pilot_messages` 视图，企微真实查询已成功。
- 初次 `sync=[]`、`drafts=[]` 是历史结果；后续本人绑定、草稿、人工发送正文同步及新收件自动入库均已验证。客户回复线程、改稿冲突和已发送自动入库仍需各自验收。
- 宿主机新构建并标记的镜像为 `utide-dev-api:latest`，不代表两个 API 容器自动同时升级。r1 已确认重建的是联调容器；开发容器实际镜像ID/代码版本需工程师核对，不能根据镜像标签相同就认定运行版本相同。
- Docker 曾回传版本29.1.3，Compose 2.40.3。Docker Hub直连曾超时，已通过 ECR 基础镜像成功构建；当前不需要重装Docker或重做网络排障。

### 2.3 接手时的只读检查

在服务器 SSH 终端执行，不在企微聊天框执行：

```sh
cd /root/utide-intel
docker ps -a --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
docker compose -f compose.dev.yml -f compose.dev.ecr.yml ps
docker compose -f compose.mail-test.yml --profile mail ps
curl --fail --show-error http://127.0.0.1:18000/health
curl --fail --show-error http://127.0.0.1:18001/health
```

核对两个容器实际运行的镜像ID（不会打印环境变量或密钥）：

```sh
docker inspect --format '{{.Name}} image={{.Config.Image}} imageID={{.Image}}' utide-dev-api-1 utide-mail-test-api-1
```

DBeaver访问开发PG使用现有SSH隧道，数据库主机填服务器侧 `127.0.0.1`、端口 `15432`，按用途选择 `utide_dev` 或 `utide_test`；不为此开放15432公网访问。

### 2.4 当前维护约束

1. 不停用或删除 `utide-dev-postgres-1`：它同时承载两个库，停止开发PG也会中断邮箱联调。
2. 不执行 `down -v`、清卷或Docker全局清理来解决普通代码/配置问题；数据与邮箱凭据保存在独立卷中。
3. 若只需暂停开发API，可只停 `api`，不要停整套开发栈。修改镜像后需选择性更新目标容器，避免把测试改动一并应用到其他服务。
4. 不更改原业务库及现有网站；密钥、`.env.mail-test`、私有卷和更新前备份均须保留。

## 3. 工程师需要使用的现有配置

| 配置项 | 当前值或位置 |
|---|---|
| 服务器项目目录 | `/root/utide-intel` |
| 本轮唯一 Compose | `compose.mail-test.yml`，独立使用，不与开发或生产 Compose 合并 |
| 联调环境变量 | `/root/utide-intel/.env.mail-test`，保留已有密码、身份映射和邮箱配置 |
| API 容器 | `utide-mail-test-api-1` |
| 联调镜像 | `utide-dev-api`；若维护者另设 `UTIDE_TEST_API_IMAGE`，需核对实际标签 |
| 联调数据库 | `utide_test`，位于 `utide-dev-postgres-1` |
| API 宿主机入口 | `127.0.0.1:18001` |
| 绑定服务入口 | `app.mail.setup_api:app`，容器端口 `8011`，宿主机回环端口 `18011` |
| 绑定服务 Docker 别名 | `utide-mail-test-setup` |
| Nginx 容器 | `nginx-main`，已映射宿主机 80/443；不代表证书已经配置 |
| 代理共享网络 | `root_default`，Nginx、OpenClaw、联调绑定服务使用该网络互访 |
| Nginx 站点目录 | `/root/etc/nginx/conf.d` → `/etc/nginx/conf.d` |
| Nginx 证书目录 | `/root/etc/nginx/ssl` → `/etc/nginx/ssl` |
| Nginx 主配置 | `/root/etc/nginx/nginx.conf` → `/etc/nginx/nginx.conf` |

环境区分：`18000` 是连接 `utide_dev` 的开发 API，`18001` 是连接 `utide_test` 的邮箱联调 API。两库当前共用开发 PG 容器和数据库账号，正式部署前另行规划账号及备份隔离。原业务库 `pg_container` 不在本次变更范围。

邮件对象：`customer_email_interactions` 保存正文与收发记录；`mail_pilot_sync` 保存断点；`mail_pilot_actions` 保存草稿审核及执行；`mail_pilot_messages` 是视图；`outreach_email_events` 是事件表。现已存在，不要再次清库或按旧排障记录重建。

## 4. 当前交付任务：部署 HTTPS 绑定页

### 4.1 域名与证书

后端工程师负责：

1. 确认公司可控制的子域名及 DNS 修改权限，记录最终地址，例如 `mail-config.<公司域名>`。
2. 配置解析到实际服务器；核对 A/AAAA 与实际网络能力，确认 80/443 的访问路径。
3. 申请浏览器信任且覆盖该域名的证书，配置证书和私钥文件权限、自动续期及续期后的 Nginx reload。
4. 检查现有 Nginx 站点用途；新增独立站点，保留原站点和现有企微服务。

**交付结果：一个可从销售电脑访问、证书校验正常的 HTTPS 根地址。**不以自签名证书、关闭浏览器校验或改代码允许 HTTP 代替。

### 4.2 应用配置与服务启动

编辑 `.env.mail-test`，仅修改或添加以下项目，保留其他配置：

```dotenv
MAIL_SETUP_PUBLIC_URL=https://实际绑定页子域名
```

必须使用真实 HTTPS origin，不带 `/mail` 等额外路径、查询参数或账号密码。API 生成链接，绑定服务校验来源，两者需要读取相同的值。

修改后，在服务器执行：

```sh
cd /root/utide-intel
docker compose -f compose.mail-test.yml --profile mail config --quiet
```

检查无误后启动或更新两个服务，使新环境变量生效：

```sh
docker compose -f compose.mail-test.yml --profile mail up -d --no-build --pull never --wait api mail-setup
```

本轮仅修改环境和 Nginx，不需要重新构建镜像或重装插件。`--wait` 不替代 HTTPS 页面与邮箱授权的实际验收。

API 和绑定服务已通过 Compose 共享受保护的邮箱配置卷。不要给 OpenClaw 挂载整个私有卷，也不要将邮箱授权码放入聊天或共享工作区。

### 4.3 Nginx 转发要求

| 项目 | 要求 |
|---|---|
| 站点域名 | 与 `MAIL_SETUP_PUBLIC_URL` 一致 |
| HTTPS 上游 | `http://utide-mail-test-setup:8011` |
| 网络 | 确认 Nginx 和绑定服务都在 `root_default`，且别名可解析 |
| 路径 | 原样转发根路径、`/info`、`/save`，不增加路径前缀 |
| 请求 | 保留浏览器 `Origin`、`Authorization`、JSON 请求体及正常代理头 |
| 公开范围 | 只公开绑定服务，不把整个 CRM API 或 PG 暴露到公网 |
| 日志 | 不记录请求正文、Authorization、授权码或完整个人绑定链接 |

Nginx 容器内 `127.0.0.1` 指向 Nginx 自己，不能用 `proxy_pass http://127.0.0.1:18011` 代替上述 Docker 上游。先启动绑定服务，再测试 Nginx 配置并平滑加载：

```sh
docker exec nginx-main nginx -t
```

只有测试通过后执行：

```sh
docker exec nginx-main nginx -s reload
```

如已有证书/站点，不覆盖整份配置。DNS、证书申请命令及 Nginx 站点文件由工程师根据实际域名和现有部署确定，不套用未知环境的一键脚本。

### 4.4 本阶段验收标准

- [ ] HTTPS 页面可从销售电脑打开，无证书警告；原网站、企微机器人正常。
- [ ] 本人在企微要求调用 `utide_agent_command`，参数仅为 `{"message":"配置我的邮箱"}`，返回绑定本人身份的链接。
- [ ] 本人打开链接能看到自己的邮箱，填写授权码、纯文本签名及历史范围后保存成功。
- [ ] 过期/已使用链接不能再次保存；无效授权码返回准确错误，不声称成功。
- [ ] 工程师提供最终域名、证书续期方式、站点配置位置和启停方式，不交付明文密码。

绑定链接10分钟有效；保存尝试会消费链接，失败后重新申请。不要把本人链接或授权码转发到公共群。直接打开无令牌的根页面可能只能显示页面，不能替代带有效链接的本人绑定验收。

## 5. 下一阶段：真实邮箱业务验收

负责人：工程师负责技术检查，Hou 负责种子邮件和业务确认。先用内部种子邮箱，不向真实客户批量测试。

1. **确认 IMAP 与目录**：允许本人授权码登录，核实已发送/草稿箱实际名称；当前 `Sent Messages`、`Drafts` 是配置值，不能当作已验证目录。聊天改稿另需 UIDPLUS，未满足时应拒绝覆盖。
2. **建立本人测试客户**：在 `customers`、`contacts` 或线索表中建立归属 `nep` 的合成目标及内部邮箱。真实 CRM 同步可暂缓，但表字段和个人归属检查不能跳过。
3. **小范围同步**：本人申请同步，后台先手工执行一次；检查收发正文、目录断点、客户关联和错误状态。同步请求只登记任务，不等于已执行。
4. **草稿与改稿**：生成正文建议 → 展示完整预览 → 人工确认 → 草稿箱可见；聊天改稿再次确认；邮箱中人工修改后不被静默覆盖。
5. **人工发送回流**：销售在原邮箱修改并发送，之后同步实际发出的正文；客户回复同步入库，自动回复和失败通知不直接算有效商机。
6. **重复与恢复**：重复扫描不重复计数，重复确认不重复创建草稿；写入结果不明不盲目重试；服务重启后已保存动作和断点仍在。

手工同步命令（会真实访问已绑定邮箱并写入测试库）：

```sh
docker compose -f compose.mail-test.yml exec api python -m scripts.run_mail_pilot --apply
```

每次每目录最多处理一批，按断点和状态继续。验收后再安排唯一周期任务；不要启动全功能旧 scheduler 或第二个企微接收入口来代替邮箱同步。

**通过标准：真实草稿、人工发送和回复回流均有邮箱端与数据库端证据。**容器 Healthy、模拟测试通过或模型口头声称成功均不能替代。

## 6. 后续需求清单（尚未完整实现）

以下是后续产品开发，不属于当前 HTTPS 配置任务，也不包含在 r1 联调包的新增能力中。

| 优先级 | 需求 | 主要内容与验收目标 |
|---|---|---|
| P1 | 第二名销售接入与隔离验收 | 登记本人身份、邮箱、权限及路由；分别验证客户、邮件、草稿和凭据不跨人访问。当前代码最多两名试验用户。 |
| P1 | CRM → PG 同步及字段归属 | 核实实际客户/联系人字段和主键；明确 CRM 权威字段与 AI 补全字段，避免快照覆盖人工补全。不能把客户所属销售与通道 ID 混用。 |
| P1 | 统一人员管理入口 | 管理员新增人员、角色、邮箱及本人数据权限；受控绑定企微身份；销售自助授权；展示身份/权限/邮箱/同步各层状态。停用时停止访问和同步、撤销凭据、保留审计并处理客户交接。日常加人不再手工改多处配置。 |
| P2 | 公共客户画像 | 从负责人确认的业务资料及成交复盘形成版本化画像，支持审核发布；所有销售读取有效版本，不能由个人聊天直接改全公司规则。 |
| P2 | 首次触达前背调 | 检查禁联/历史触达，调研公司业务与需求迹象；保留来源、时间、画像版本、匹配度和置信度；证据不足转人工核实。 |
| P2 | 联系人补全及审核落库 | 展示拟新增/修改内容，审核后写客户/联系人表；推测邮箱不当作已验证邮箱；已有确认字段冲突时不静默覆盖。 |
| P2 | 背调到正文建议的编排 | 复用审核通过的客户背景、联系人和产品事实生成建议，再走人工确认/草稿流程。公司产品表快照与引用仍需实现。 |
| P3 | 回复分析、跟进与评估 | 在原始收发事实之外提炼意图、需求和下一步；增加未回复提醒、策略评估、周报及画像修改建议。不能把现有 AI 字段当作分析功能已完成。 |

人员入口目标：`管理员添加人员 → 本人受控绑定企微身份 → 本人授权邮箱 → 使用`。管理页面不能替代底层权限检查；共享 Gateway、公共记忆与个人技能隔离仍需单独验收。

首次触达完整设计见[背调与画像草案](mail-research-flow-draft.md)。当前运行关系见[链路说明](mail-current-flow.md)。直接发送、自动批量营销、WhatsApp/领英接入与个人技能管理不在当前已验收功能中；是否开展另定范围。

## 7. 交付分工与记录

| 负责人 | 本轮应交付 |
|---|---|
| 后端工程师 | 域名/DNS、证书及续期、Nginx站点、绑定服务、网络及数据库检查、日志与故障定位、唯一同步任务方案 |
| 产品负责人/Hou | 本人授权、邮件签名、测试客户/种子邮件、草稿效果及实际收发验收 |
| 后续开发 | 人员管理、画像与背调、审核落库、CRM同步和反馈功能；另行明确范围及开发验收 |

完成后在交接记录中填写：最终HTTPS地址、配置文件位置、证书续期负责人、绑定/同步/草稿/发送/回复各项结果、未解决问题。记录不包含密钥、授权码或个人绑定令牌。正式业务库迁移及上线审批不由本次测试通过自动触发。

## 已部署开发环境：日常使用与更新

仅保留维护入口，首次构建和历史排障见[开发指南](development.md)，r1安装步骤见[统一包安装说明](mail-release-install.md)。旧诊断包及旧网络组合不再作为本轮操作入口；本文更新不会自动修改已经校验过的r1归档。

联调状态及健康检查：

```sh
cd /root/utide-intel
docker compose -f compose.mail-test.yml --profile mail ps
curl --fail --show-error http://127.0.0.1:18001/health
```

查看业务日志，先过滤周期健康检查；回传前遮去正文或个人令牌：

```sh
docker compose -f compose.mail-test.yml --profile mail logs --tail 100 api mail-setup
```

代码修改需重新构建镜像再 `up` 更新容器；只修改环境变量需 `up` 更新容器，单纯 `restart` 不会读取新的容器环境。不要清空卷或重新安装插件来修复普通应用配置问题。保留 `.env.mail-test`、`.private`、密钥及至少一份更新前备份。

已补齐的邮件对象不要依据旧排障记录重复初始化。集成测试创建临时结构，不能证明 `public` 中的实际业务结构齐全；新环境应单独核对表、字段、约束与本人权限。正式库移除全局 Message-ID 唯一约束前，需检查其他程序是否依赖 `ON CONFLICT(message_id)`，不能直接照搬测试库修补。
