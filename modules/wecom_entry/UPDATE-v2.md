# 入口模块v2：常见天气请求直接回复

本页为先前天气调整包的说明。最新同版本文件汇总修订请使用 [FILE-SUMMARY-v2.md](FILE-SUMMARY-v2.md)，它还包含后端API更新。

2026-10-22。适用于已安装本项目入口v1的官方企微通道2026.7.2。

## 修改范围

- `runtime/entry.mjs`：增加“我想查询天气”“我想知道今天天气”“帮我看看明天天气”“查一下天气”等完整请求匹配，固定回复不调用业务模型。带有客户、物流、交期、回复邮件等额外业务内容的完整句子仍放行；不是包含“天气”就拒绝。模糊或未覆盖说法仍可能调用模型。
- `runtime/AGENTS.fragment.md`：升级为V2职责段落。模型兜底拒绝仅一句话，不推荐替代应用，不主动提起历史任务。模型兜底仍消耗Token，且遵循效果需企微实测。
- `tools/patch_channel.py`：识别已发布v1入口文件的准确SHA256，仅更新已知v1文件；未知定制停止，不覆盖。入口接线、配对、名单上传和后台业务逻辑保持原样。
- `tools/install_rules.py`：识别已发布V1规则段，备份后原位升级为V2，保留前后其他规则；未知定制、重复/损坏标记会停止。同版重跑不重复写入。
- 对应匹配、业务放行、v1升级、规则保留测试；更新打包器和说明。旧v1压缩包冻结不改。

## 1. 上传到原部署目录并校验

```bash
cd /root/utide-intel
tar -xzf utide-wecom-entry-20261022-v2.tar.gz
cd utide-wecom-entry-20261022-v2
sha256sum -c SHA256SUMS
```

## 2. 只运行入口安装器，不运行旧展示安装器

下面路径来自本次用户回传的实际Source。若之后升级过插件，应先重新查 `openclaw plugins info wecom-openclaw-plugin` 并核对宿主机映射。

```bash
export UTIDE_WECOM_PLUGIN='/root/openclaw-data/npm/projects/wecom-wecom-openclaw-plugin-18f843d908__openclaw-generation__g-7568b6c00499b705/node_modules/@wecom/wecom-openclaw-plugin'

python3 -m modules.wecom_entry.tools.patch_channel \
  --plugin-dir "$UTIDE_WECOM_PLUGIN" \
  --node-container openclaw_20260312
```

预检通过后，在同一终端应用：

```bash
python3 -m modules.wecom_entry.tools.patch_channel \
  --plugin-dir "$UTIDE_WECOM_PLUGIN" \
  --node-container openclaw_20260312 \
  --apply --backup-root /root/utide-intel/plugin-backups
```

现有v1且两个共享helper未变时，只写入 `dist/src/utide-entry.mjs`，保留monitor和dm-policy接线。不要执行 `scripts/patch_wecom_ui.py` 或 `scripts/patch_wecom_mail_batch.py` 重装旧补丁。

## 3. 两个工作区分别预检、升级职责规则

```bash
python3 -m modules.wecom_entry.tools.install_rules \
  --workspace /root/openclaw-data/workspace/wecom-crm
python3 -m modules.wecom_entry.tools.install_rules \
  --workspace /root/openclaw-data/workspace/wecom-crm-production
```

两处都预检通过后执行：

```bash
python3 -m modules.wecom_entry.tools.install_rules \
  --workspace /root/openclaw-data/workspace/wecom-crm \
  --apply --backup-root /root/utide-intel/plugin-backups
python3 -m modules.wecom_entry.tools.install_rules \
  --workspace /root/openclaw-data/workspace/wecom-crm-production \
  --apply --backup-root /root/utide-intel/plugin-backups
```

记录三次安装输出的备份路径。若提示规则经过定制，停止核对，不删除旧段落或整个AGENTS.md。

## 4. 统一重启与验收

选择没有进行中任务时执行一次：

```bash
docker restart openclaw_20260312
docker exec openclaw_20260312 openclaw channels status --probe
```

刚启动时若ECONNREFUSED，稍等后仅重跑状态检查，不另启Gateway。两个账号应恢复 `running, works`。

分别在两个机器人中发送“我想查询天气”，应精确返回：

> 我主要处理 Utide 销售、客户和邮件工作，暂不提供天气查询。

再测试“我想知道今天天气”“帮我看看明天天气”，以及“天气影响客户收货，帮我回复交期”。前三条应固定回复，业务句应继续处理。是否没有模型调用以调用日志/计量为准，不能凭转圈速度判断。未知表达若由模型拒绝，应不再提起旧任务；职责规则可能受旧会话缓存影响，应另开新会话验证。

## 回退

使用本次v2的插件备份恢复入口helper，并分别用两次职责安装的备份恢复AGENTS.md。备份后若有其他编辑，只还原相应职责段，保留后续修改。然后统一重启并检查通道。不要用最初v1安装前的备份回退本次小更新，否则会连入口功能一起撤回。
