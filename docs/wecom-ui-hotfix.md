# 企微展示修复：隐藏卡片 JSON 与显示执行阶段

2026-10-20｜通道补丁 v1，邮件 Skill v1.2。

## 已核实的问题

用户截图显示有效来源卡片已经渲染，但另外一段卡片 JSON 留在普通消息里。对照并验证官方 npm 包 `@wecom/wecom-openclaw-plugin@2026.7.2`：有效卡片被提取，格式错误的卡片留在 remainingText；最终帧直接发送剩余文字，因此可能出现字段外露。使用“一张有效卡片＋一张错误卡片”的离线样例已复现，尚未取得截图那一段的完整原始载荷，不能断言其具体语法错误。

## 本次改动

- 仅对 `wecom-crm` 的企微私聊启用，不给 main 或群聊新增阶段提示。
- 普通输出的最终帧和流式帧过滤 JSON 代码块及未闭合卡片载荷，保留正常邮件正文、签名预览和普通来源链接。
- 原始模型文本仍交给原生卡片解析器；过滤仅在展示出口进行，保留有效卡片的正常发送。
- 开始执行时显示“已开始：准备处理你的请求”；工具回调显示读取资料、查询公开资料、核实网页、查询本人客户或处理邮箱操作。工具返回仅说“正在整理已返回的信息”，不把返回等同成功。
- 进行中约每15秒更新一次当前阶段，使用当前请求的原 streamId；仅展示固定状态词，不包含工具参数、URL令牌、邮件正文之外的工具返回或模型内部推理。提示发送失败最多等待4秒，继续原任务。
- 阶段提示会受网络和 SDK 回执节流影响，不保证逐条即时出现。不提供程序级搜索次数/耗时限制，也不修复尚未定位的网页工具错误。
- Skill v1.2 要求对销售使用业务语言，不解释内部字段或客户 ID，不将尚未发送的草稿记为已触达。卡片仍有内部 JSON 渲染载荷，用户界面的兜底过滤由通道补丁完成。

不改变邮箱发送权限、审批 token、签名、数据库或人员路由；不启用第二个机器人接收入口。

## 文件与部署范围

本地源码：`openclaw-handoff/channel-ui/utide-wecom-ui.mjs`、`scripts/patch_wecom_ui.py`、既有邮件 Skill。独立交付包：`dist/utide-wecom-ui-20261020-v1.tar.gz`。

补丁脚本只支持官方通道 2026.7.2：校验包名、版本、关键代码位置，保留已有 `onPartialReply` 定制；仅为 monitor.js 和 message-sender.js 合并展示调用，并增加一个 helper 文件。结构不匹配、已有自定义工具阶段回调或 Node 语法失败时停止，不强行覆盖整份官方文件。

这是试验阶段的可回滚本地热补丁。以后升级/重装官方通道或切换 Gateway generation 可能覆盖它；本次不改安装注册表、信任状态或安装策略。若官方完整性/信任检查拒绝加载，按下文回滚，不关闭校验。后续可把已验收改动转成正式维护的通道版本。

## 1. 上传并检查

将部署包上传到 `/root/utide-intel/`，执行：

```bash
cd /root/utide-intel
tar -xzf utide-wecom-ui-20261020-v1.tar.gz
cd utide-wecom-ui-20261020-v1
sha256sum -c SHA256SUMS
```

包内只包含补丁脚本、helper、Skill、说明及校验清单，没有原始邮箱、密钥或官方完整插件。无需重建邮箱 API 镜像或迁移数据库。

## 2. 对已确认的实际安装目录只做检查

根据用户 2026-10-20 回传的 Source，宿主机路径为：

```bash
UTIDE_WECOM_PLUGIN=/root/openclaw-data/npm/projects/wecom-wecom-openclaw-plugin-18f843d908__openclaw-generation__g-7568b6c00499b705/node_modules/@wecom/wecom-openclaw-plugin
printf '插件目录：%s\n' "$UTIDE_WECOM_PLUGIN"
test -f "$UTIDE_WECOM_PLUGIN/package.json" && echo '插件目录存在'
python3 scripts/patch_wecom_ui.py --plugin-dir "$UTIDE_WECOM_PLUGIN" --node-container openclaw_20260312
```

预期显示“版本、结构和 Node 语法检查通过”以及“仅检查，尚未修改”。Python在宿主机执行，Node语法检查在现有OpenClaw容器内通过标准输入执行，不依赖宿主机安装Node。如果提示路径、版本或结构不匹配，保留报错并停止，不换成网上其他版本代码覆盖。

步骤2与步骤3应在同一个终端执行；换窗口后先重新设置 UTIDE_WECOM_PLUGIN。若旧交付脚本去解压目录寻找 package.json，说明变量为空或指向当前目录，并未应用补丁，重新设置变量后检查即可；无需重新上传。当前源码已新增空参提示，已交付压缩包保持不变。

## 3. 备份并应用

确认检查通过后，在同一个终端执行：

```bash
mkdir -p /root/utide-intel/plugin-backups
chmod 700 /root/utide-intel/plugin-backups
python3 scripts/patch_wecom_ui.py --plugin-dir "$UTIDE_WECOM_PLUGIN" --node-container openclaw_20260312 --apply --backup-root /root/utide-intel/plugin-backups
```

脚本先对全部候选内容做语法检查，备份原文件和校验清单后才写入；会打印具体 `wecom-ui-before-...` 备份目录，记录好它。重复执行同版补丁不重复修改。它不自动重启容器。

另备份并更新 Skill（原三个 references 文件保持不变）：

```bash
cp -p /root/openclaw-data/workspace/wecom-crm/skills/utide-first-contact-email/SKILL.md "/root/utide-intel/plugin-backups/first-contact-before-ui-$(date +%Y%m%d-%H%M%S).md" && cp openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/SKILL.md /root/openclaw-data/workspace/wecom-crm/skills/utide-first-contact-email/SKILL.md
```

## 4. 重启与验收

最后需重启现有 OpenClaw 容器一次，会短暂影响共用这个容器的 main 和 wecom-crm；选择没有进行中对话时执行：

```bash
docker restart openclaw_20260312
```

待启动完成后检查，不要在启动初期 ECONNREFUSED 时再启动第二个 Gateway：

```bash
docker exec openclaw_20260312 openclaw channels status --probe
docker exec openclaw_20260312 openclaw plugins info wecom-openclaw-plugin
docker exec openclaw_20260312 openclaw skills info utide-first-contact-email --agent wecom-crm
```

确认仍使用上述已补丁路径。然后在本人企微私聊中发送：

> 请重新读取 utide-first-contact-email，确认版本为 Demo v1.2。根据我提供的客户资料生成首封邮件，附来源卡片，不保存草稿或发送。界面只展示业务文字、正常邮件正文和来源卡片。

验收：

1. 实际开始执行后出现“已开始”，联网时阶段跟随工具变化；若没有调用某工具，不显示该工具阶段。
2. 来源卡片和普通链接可用，最终正文及流式中间消息不显示卡片 JSON 字段；失败的卡片不拖掉正常邮件建议。
3. 运行结束后停止阶段更新；异常结束显示未完整完成，不假称邮件已发送或网页已成功获取。
4. main 私聊继续原有表现；没有新增权限、跨人来源或第二机器人入口。
5. 阶段事件若没有触发，保留观察结果排查实际 Core 回调，不把只有开始提示当作全部阶段验收通过。

不要为验证展示效果实际创建客户、草稿或发送邮件。后续业务闭环仍按原流程独立验收。

## 5. 回滚

使用脚本打印的真实备份目录，先查看其中 `manifest.json` 确认 plugin 路径。将下面的占位符换成该目录，恢复原来的两个文件；新增 helper 可以留在原处，它已不再被引用：

```bash
cp /root/utide-intel/plugin-backups/这里换成实际备份目录/dist/src/monitor.js "$UTIDE_WECOM_PLUGIN/dist/src/monitor.js"
cp /root/utide-intel/plugin-backups/这里换成实际备份目录/dist/src/message-sender.js "$UTIDE_WECOM_PLUGIN/dist/src/message-sender.js"
docker restart openclaw_20260312
```

需要撤回 Skill 时恢复步骤3产生的那一份 SKILL.md 备份。不要整份恢复旧 OpenClaw 配置，也不要删除 npm 项目目录、私有邮箱卷或历史对话。

## 验证依据与限制

本地使用官方 2026.7.2 包的完整性校验样本，验证畸形卡片残留、过滤、阶段回调、原生卡片解析、主智能体范围、异常收尾和补丁备份/拒绝策略。合成测试没有连接企业微信、真实邮箱、客户数据库，也不证明服务器上所有历史手工定制都已覆盖；先检查再应用仍是必要步骤。

官方包来源：`https://registry.npmjs.org/@wecom/wecom-openclaw-plugin/-/wecom-openclaw-plugin-2026.7.2.tgz`，npm integrity：`sha512-7kqdBIOF3SgDDoBoFtO6jxnxofbYSgbKdxZDNabD0y0jg2xKcVqlXZOOJ9+XQho/QOtIFrnRH2IRnPukFEYwJg==`。下载文件仅作本地核对，不随交付包分发。
