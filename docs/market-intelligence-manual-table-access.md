# 人工创建的市场情报智能表格：读取接入核查

日期：2026-10-17。范围：文档调查与现有代码核对，未登录用户企微、未改生产数据、未修改发布包。

## 数据库迁移在哪里

用户在服务器执行 runtime migrate 并返回 migration: ok，随后 preflight 返回 database: ok。
按用户确认的连接参数，变更发生在已有 pg_container 容器中的 utide_crm 数据库、public schema。
不是导出、跨库搬迁或同步到 CRM；表仍是 lead_signals 和 intelligence_runs。

002_runtime.sql 为两表增加 sync_create_attempted_at、sync_last_attempt_at，增加/补齐情报业务编号与 run_code，
添加唯一索引、编号触发器、来源键非空白检查，并把已有 CRM 关联的记录标记 pending 等待安全更新。
没有删除历史记录，也没有把这些数据写进新的 Docker 容器文件系统。

## 已经实测的失败边界

当前发布包使用 corpid + 自建应用 secret 获取 access_token，调用
/cgi-bin/wedoc/smartsheet/get_records。
两个子表使用同一 s3_ 开头的网页文档标识，返回 errcode=301085、errmsg=invalid docid。
此结果只能证明这条应用 OpenAPI 调用未接受该标识，不能证明所有官方读取方式都不可用。
普通浏览器文档链接 ID、应用 OpenAPI docid、CLI/MCP 文档身份不能直接假设互通。

## 受支持的候选通道

官方仓库 https://github.com/WecomTeam/wecom-cli 当前 README 支持扫码授权及智能表格读取。
https://github.com/WecomTeam/wecom-cli/blob/main/docs/cli-reference.md
明确 auth init、auth show --status、WECOM_CLI_CONFIG_DIR 及动态服务 schema；最低 Node.js 18。
https://github.com/WecomTeam/wecom-cli/blob/main/skills/wecomcli-smartsheet/references/smart-sheet-read.md
明确 sheets list、fields list、records query，且 records query 可显式返回 RECORD_ID。

维护者在 https://github.com/WecomTeam/wecom-cli/issues/73 说明历史小团队/企业模式身份差异。
该说明并不证明当前用户账号一定能读其人工表，必须做对象级只读实测。
不能从旧的企业人数限制推断当前服务必然不可用，也不能仅凭 authorized 判定已有表可读。

## 最小服务器验证

1. 先检查 node --version、npm --version、wecom-cli --version。
2. CLI 缺失时使用 npm install -g @wecom/cli；检查版本与服务实际 --help。
3. wecom-cli auth init --noninteractive --no-browser：用户在自己的服务器完成扫码。
4. wecom-cli auth show --status：只回传 authorized/unauthorized，不回传凭据文件。
5. 用用户已提供的文档标识执行 smartsheet sheets list --json，确认目标子表。
6. 确认真实名称/字段后，仅 SELECT RECORD_ID、业务编号等必要字段 LIMIT 1，测试两个子表。

## 接入同步包前的额外门槛

- 能根据业务编号精确查询，查询出错和无匹配必须区分；全部分页完整或服务端过滤有可靠完整性。
- 验证 CLI 返回 RECORD_ID 与旧数据库 wecom_record_id、Webhook record_id 的定位语义兼容。
- 只读权限可满足查重，不要求 CLI 写权限；Webhook 仍承接两表新增/更新。
- 凭据独立持久化，确认刷新/到期/重启后行为；授权失败时同步停止，不回退盲目新增。
- 当前 Python 镜像没有 Node/CLI，必须补运行时与适配器、配置、回归测试后重打包。
- 若对象级读取失败或行 ID 不兼容，则再评估 XLSX 历史对账方案；不声称快照能代替实时查重。

本机未安装/授权 wecom-cli，插件目录搜索也未返回可直接接入的企微插件。
需要用户在服务器完成扫码及只读探测，才能决定是否改包；现有数据库迁移无需重复。
