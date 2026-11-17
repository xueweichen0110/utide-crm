# 后端模型选择与正式镜像同步

2026-11-07。用户要求按 `LEAD_SCREENING_MODEL` 切换服务，并使本地和服务器行为一致。
依据：`codex.md`、`docs/lead-scoring-spec.md`、`lead_scoring/README.md`。
本次只调整模型客户端选择，不发布本地尚未在服务器核对的 V4 评分拆分，不更改业务表。

## 已确认的服务器状态

- 正式 API：`utide-mail-production-api-1`；基础镜像 `utide-mail-production-api:r13-1-20261104-092049`。
- 无源码挂载；磁盘文件编辑不更新运行容器。
- 运行函数仍在 `/app/app/screening/lead_screening_runner.py`，只用 Kimi。
- 相对基础镜像，容器已更新 `api.py`、`leads/store.py`、`crm/activity_update.py`、
  `crm/operations.py`、`crm/batch.py`、`crm/identity_review.py` 六份源码。
- Compose 文件依次为 `.private/mail-tools-v2-production/` 下的 `compose.managed.json`、
  `compose.v5-r1.images.json`、`compose.crm-sync-env.json`、`compose.r13-api-image.json`。
  最后一层才是本次应核对的正式 API 镜像覆盖入口。

## 范围与方案

`deepseek` 开头（忽略大小写与两端空格）选 DeepSeek；其余沿用 Kimi。
只检查所选服务的 Key 和 Base URL；二者必填。缺配置必须点名变量，不能混用另一家的 Key。
本地统一入口为 `lead_scoring.engine.get_client`；服务器仅替换旧模块中的同名函数。
两者读取相同环境配置，不要求把新评分模块一起发布。

先导出运行容器中的六份修复和原 runner，再仅替换 runner 的已确认函数。
以当前基础镜像叠加这七份源码；不导出凭据、容器环境或私有数据到镜像。
未知旧函数、其他 Python 源码变化、基础镜像标签变动或目标镜像已存在时停止。
新镜像离线检查七份文件校验值和两家服务选择，通过后输出回执。

## 服务器准备（不切换服务）

只需上传 `scripts/prepare_mail_model_switch.py` 至 `/root/utide-releases/`，执行：

```bash
python3 /root/utide-releases/prepare_mail_model_switch.py \
  --output-dir "/root/utide-mail-model-switch-$(date +%Y%m%d-%H%M%S)"
```

准备目录权限 700，含原文件备份 `before/`、构建目录和 `receipt.json`。
默认新镜像：`utide-mail-production-api:model-switch-20261107-r1`。
脚本不修改运行容器、不更新 Compose、不重启服务、不执行数据库或真实模型请求。
凭据检查只输出是否存在，不输出值；模型选择不会自动配置或补齐容器环境变量。
将最后的 `IMAGE_FILES_AND_MODEL_ROUTING_OK` 及 JSON 回执输出回传核对。

## 后续正式切换要求

准备完成不代表已上线。先确认所选模型的 Key 和地址已进入最终合并后的 API 环境，
并核对准备后容器源码没有新增修改、没有进行中的生成或草稿保存任务。
备份并只更新 `compose.r13-api-image.json` 中 API 镜像，保留其他配置；
使用以上四份 Compose 和正式 `.env.mail-production`，只重新创建 API。
不能运行只包含旧两份配置的命令去丢掉 CRM 环境与 r13 镜像覆盖。
监听容器保持原状。切换后核对函数、API 健康及六份修复的文件指纹；
失败时恢复镜像覆盖备份，按相同四份 Compose 重新创建 API。

## 验证与未验证

本地 70 项离线测试通过：含函数边界、未知基线拒绝、六文件清单检查、
新旧模块服务选择一致，以及评分、邮件用量和批量邮件回归。
本地未运行 Docker 构建或真实模型；服务器构建、配置核对与正式切换均待执行，
没有据此宣称正式容器已更新。
