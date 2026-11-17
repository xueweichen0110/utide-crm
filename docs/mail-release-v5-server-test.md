# v5-r1 历史部署记录：签名、草稿授权、名单调查

> 历史记录，仅用于追溯 2026-10-24 的 v5-r1 部署。此文中的“不修改数据库结构”、镜像名、插件版本和旧部署命令不适用于 2026-10-26 的 v5-r3。当前海外名单调查、PG 进度表、60 天清理及部署步骤见 [mail-overseas-research-deployment-20261026.md](mail-overseas-research-deployment-20261026.md)。

最新状态：2026-10-24管理员已回传测试/正式后端均切换v5-r1，各151项运行测试成功（2项数据库测试跳过）；共享业务插件0.1.6、渠道补丁和两边精简规则/Skill已更新。Gateway healthy、两个渠道账号running，正式API health成功。正式监听逐用户连接及真实邮箱/IQS验收仍待回传。本文下方的初始部署步骤及阶段记录保留追溯，不要当作“仍未安装”或重复执行依据；当前管理入口见development-source-layout-20261024.md。

2026-10-24 服务器进展：测试 API/监听已切换 v5-r1，用户回传 health ok、nep INBOX/Sent Messages 监听同步正常；服务器运行测试151项成功、2项跳过。插件仍0.1.5，渠道/规则/Skill尚未升级。真实IQS调用和草稿免二次确认尚待验收。

渠道预检发现服务器入口 SHA256 `8e0bc9abd11e0b3395c383abf75dcc54335c5f530ed411df1dcbd5e28488ad12`：实际上传源码与已支持v1唯一差异是在handleWelcome中增加禁用自动欢迎的early return。已补兼容，保留结构检查和未知版本拒绝；14项Python测试、17项Node测试通过。独立包 `utide-wecom-v5-compat-20261024-r1.tar.gz` 只更新解压后的安装器，不改运行插件、不重启、不需重建邮箱镜像。冻结完整r1包未覆盖；先应用兼容包，再重跑三项预检。

状态：r1修复初版测试资源遗漏，提供明确的运行测试入口；本地组合回归通过后提供服务器测试包；尚未连接服务器实际IMAP/IQS或正式发布。保留冻结v4，不覆盖。测试已部署过签名，正式尚未部署：本包以同一份代码补齐两边，保留各自环境、数据库、邮箱凭据和卷。

## 包含与边界

- 终端绑定只输入授权码，兼容旧加密凭据，忽略旧签名；新草稿不追加签名，历史草稿不追溯修改，网页绑定410。
- 原始用户消息签发当前轮授权；按可信机器人路由选桥接密钥，按用户+会话隔离。查询不取走授权，同轮支持多封/多组，下一条用户消息撤销旧授权，最多1小时。保存仍校验本人邮箱权限、版本、幂等；明确不保存只展示。
- 新附件建立任务。批次保存必须匹配授权中的附件批次；首封失败/结果不明即停止本组，保留其他记录。
- 附件调查通过原工具 `utide_agent_command` 的 `research_action`。后端校验本人批次和公司行，派生稳定预算，每公司2次搜索/4页抓取，失败计数、重复复用。模型不能通过另传actor/task/company重置该入口预算。
- 搜索提取带来源的业务事实和联系方式；批次生成直接加载精简证据，不重复把原始搜索JSON传给模型。公开提取不等于任职交叉核实或邮箱可投递验证，缺失不能编造。
- 调查结果带 `metrics.elapsed_ms` / `result_chars` / `reused` 与 `used/limit`；后端日志 `mail_research_metrics` 记录耗时、体积、成功与匿名用户标签，不记查询词或正文。没有实时美元成本计价；模型账单仍以供应商用量为准。
- 不修改数据库结构、不自动发送、不自动登记CRM。现有个人邮箱权限不因部署自动扩大。

重要限制：新受控调查目前针对已上传附件批次；不应把单公司口头调查宣称为相同硬预算已覆盖。原生exec/web_fetch/browser不属于此后端入口，若仍对销售Agent开放，提示约束不等于全工具硬限；正式放量前应核对服务器版本支持的Agent工具策略，不全局禁止其他Agent。原始文件+文字能否合并，仍取决于企微客户端协议；仅同一消息确有文字时直接关联，单独文件不擅自生成。

## 1. 服务器解压校验（不改变运行服务）

上传 `utide-mail-release-20261024-v5-r1.tar.gz` 和同名 `.sha256` 到 `/root`：

```bash
cd /root
sha256sum -c utide-mail-release-20261024-v5-r1.tar.gz.sha256
mkdir -p /root/utide-releases
tar -xzf utide-mail-release-20261024-v5-r1.tar.gz -C /root/utide-releases
cd /root/utide-releases/utide-mail-release-20261024-v5-r1
sha256sum -c SHA256SUMS
```

## 2. 先构建测试镜像，不切换

```bash
docker build --pull=false -f Dockerfile.backend \
  --build-arg BASE_IMAGE=utide-mail-api:20261022-tools-v2-test \
  -t utide-mail-api:20261024-v5-r1-test .
docker build --pull=false -f Dockerfile.backend \
  --build-arg BASE_IMAGE=utide-mail-idle:20261022-tools-v2-test \
  -t utide-mail-idle:20261024-v5-r1-test .

docker run --rm --network none --workdir /opt/utide-v5 \
  -e PYTHONPATH=/app --entrypoint python utide-mail-api:20261024-v5-r1-test \
  run_runtime_tests.py
```

构建按已取得服务器5个文件及已知签名修复版本预检；不符合则停止，不强制绕过。测试使用模拟凭据与邮箱，真实PG项默认跳过。镜像继承原CMD、环境和用户；不构建新数据库，不启动容器。镜像构建和容器测试在服务器实际执行前，不能声称已经通过。

## 3. 切换前只读确认真实Compose和配置状态

```bash
docker inspect --format '{{.Name}} image={{.Config.Image}} imageID={{.Image}} compose={{index .Config.Labels "com.docker.compose.project.config_files"}} dir={{index .Config.Labels "com.docker.compose.project.working_dir"}}' \
  utide-mail-test-api-1 utide-mail-test-mail-idle-1 \
  utide-mail-production-api-1 utide-mail-production-mail-idle-1
```

根据真实文件组合生成测试覆盖文件，不能猜测历史override。API/监听同批升级；继续使用原卷与桥接密钥。IQS现在由API执行：各自服务器env需有 `ALI_IQS_API_KEY`，密钥只在服务器填入，不回传、不打包、不放OpenClaw模型可写文件。缺失时结构化报错，不循环重试，也不退回exec。

OpenClaw先预检，不改配置：

```bash
python3 -m modules.wecom_entry.tools.patch_channel --plugin-dir <实际企微插件宿主机目录> --node-container openclaw_20260312
python3 -m modules.wecom_entry.tools.install_rules --workspace /root/openclaw-data/workspace/wecom-crm
python3 -m modules.wecom_entry.tools.install_mail_skills --workspace /root/openclaw-data/workspace/wecom-crm
```

尖括号为必须核实的实际路径；未知已安装补丁或Skill版本会停止，不能强行覆盖。包中插件0.1.6可安装包为 `plugin/openclaw-plugin-utide-crm-tools-0.1.6.tgz`。插件升级影响共享OpenClaw两个机器人，因此先备份完整OpenClaw配置、现有插件和官方通道目录，在测试维护窗口升级配套API/插件/通道依赖；不要让正式机器人在新插件+旧正式API混用时处理草稿。正式API尚未更新时，正式入口应保持维护状态或另选隔离窗口，不能宣称零影响。

本轮不要覆盖共享 `aliyun-iqs-search/scripts/search.mjs` 为需要任务令牌的新CLI。附件改走后端受控入口，旧共享脚本保留给其他Agent；正式销售Agent不得用它绕过预算。

## 4. 服务器业务验收

按同一固定样本验证测试后再更新正式：

1. 只上传文件不生成；文件+文字同消息使用新名单，六家公司不串旧三家；数量核对。
2. 只要求调查，2次搜索/4页停止，重复查询reused；缺失明确标记，不猜邮箱。查看耗时与返回字符，不把它当token或费用。
3. 要求生成：先总结，后展示正文并真实保存本人草稿；无收件人正确标记；只展示不写入。首封错误停止，未尝试的行保留。
4. 连续改稿保存无需第二次确认；多人、测试/正式机器人互不覆盖。旧凭据可用，新草稿无旧签名，历史草稿不改。
5. 邮箱人工改动冲突不覆盖；未知结果不重写；看实际邮箱核对成功数量。监听增量正常，不重复导入历史。

## 5. 正式与回滚

测试全部通过后，用相同Dockerfile分别继承 `utide-mail-api:20261022-tools-v2-production` 和 `utide-mail-idle:20261022-tools-v2-production`，输出 `20261024-v5-r1-production`，跑同组模拟测试。正式预检不同就停止，不靠改hash强行安装。

切换前记录两套镜像ID与全部Compose组合，备份部署配置、OpenClaw配置/插件/通道、工作区规则及私有加密绑定（仅服务器权限600目录保存）。不要求重绑旧账号，不复制测试凭据到正式。

回滚恢复该环境原API/监听镜像和原Compose组合，恢复配套插件/通道与规则。保留所有卷、邮件、数据库记录及预算账本，不删pending，不回滚整库。新绑定格式缺少signature，回滚旧代码前核对旧版本兼容性；必要时按账户恢复加密绑定备份。已创建草稿不会因回滚而消失，需人工核对避免重复。

## r1修正记录

初版v5镜像构建成功，但服务器测试发现缺少XLSX模板；同时直接discover混入了仅适用于完整开发仓库的发布包/迁移校验测试。r1补齐真实模板、测试辅助脚本和SQL，使用RUNTIME_TESTS.json明确运行测试范围。没有删除或跳过失败业务测试；开发仓库中的打包/迁移测试仍单独完整运行，发布镜像不重建历史包。

已构建v5-test的服务器可以使用独立test-assets修复包派生r1测试镜像，业务代码与初版v5完全一致，仅补充资源和运行测试入口，不必重装依赖或修改运行中的服务。正式环境尚未切换，后续使用完整r1包构建，不从测试镜像复制数据。
