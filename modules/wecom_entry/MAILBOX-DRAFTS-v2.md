# 企微入口 v2：邮箱草稿与 CRM 解耦

修订标识为 `mailbox-drafts`，版本仍为 v2。发布目录为 `dist/wecom-entry-v2-mailbox-drafts/`，旧发布包保持原样。本次包含后端、业务插件 0.1.5、邮件 Skill、入口提示和工作区职责；仅更新 Skill 不够。

## 使用行为

- 普通邮件、会议总结和工作通知可直接生成主题、正文，不要求 CRM 销售身份或先登记客户。CRM 登记、更新仅在用户明确要求时另行处理。
- 单封新邮件允许暂缺收件人。完整预览标明“收件人待补充”，经用户确认后保存到本人邮箱草稿箱，之后可补充收件人并重新预览确认。邮件由用户手动发送。
- 真实邮件回复必须使用本人可访问的真实邮件及其发件人，不伪造回复线程。主动选择 CRM 关联模式时仍执行原有权限检查，失败不会自动改成无关联模式。
- 新名单批次不自动登记 CRM；已有历史关联批次保留其权限检查。XLSX 缺失项、重复项仍按公司名提示；名单缺邮箱的记录仍需补齐后参与批量生成。
- 有 CRM 身份及读取权限时，上传摘要可展示实际查到的已有客户或疑似名称重复，仅披露跟进销售姓名。没有 CRM 身份不阻止邮件工作，也不会伪称完成 CRM 查重。
- 查看本人邮箱不再依赖 CRM 客户可见性；不能访问其他人的邮箱。邮箱启用、草稿权限、签名、完整预览、一次性确认及人工发送要求继续生效。

不修改数据库结构，无需迁移数据库或重建 IDLE。企微原生客户端选择文件后能否与文字一起提交取决于客户端；本包实现的是收到文件后程序汇总、等待后续文字，不能改变客户端输入框行为。

## 解压及校验

上传到独立目录 `/root/utide-intel/entry-v2-mailbox-drafts/`，避免混用旧版 v2：

```bash
cd /root/utide-intel/entry-v2-mailbox-drafts
sha256sum -c utide-wecom-entry-20261022-v2.tar.gz.sha256
tar -xzf utide-wecom-entry-20261022-v2.tar.gz
cd utide-wecom-entry-20261022-v2
sha256sum -c SHA256SUMS
cat RELEASE.txt
```

要求看到 `revision=mailbox-drafts`。

## 更新后端

先记录实际测试 API 镜像及 Compose 配置：

```bash
docker inspect utide-mail-test-api-1 --format 'image={{.Config.Image}} id={{.Image}}'
docker inspect utide-mail-test-api-1 --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}'
docker inspect utide-mail-test-api-1 --format '{{index .Config.Labels "com.docker.compose.project.config_files"}}'
export UTIDE_API_BASE_ID=$(docker inspect utide-mail-test-api-1 --format '{{.Image}}')
docker tag "$UTIDE_API_BASE_ID" utide-mail-api:entry-v2-mailbox-base
docker build --pull=false --build-arg API_IMAGE=utide-mail-api:entry-v2-mailbox-base -f Dockerfile.api -t utide-mail-api:entry-v2-mailbox-drafts .
docker run --rm --network none --entrypoint python -e PYTHON_DOTENV_DISABLED=1 -e UTIDE_ALLOW_DB_TESTS=0 utide-mail-api:entry-v2-mailbox-drafts -m unittest tests.test_mail_standalone tests.test_mail_pilot tests.test_mail_batch tests.test_mail_batch_xlsx tests.test_mail_batch_preview
```

Dockerfile 以实际运行镜像为基底，只替换本轮文件，保留产品参考资料。设置 `UTIDE_ENTRY_API_IMAGE=utide-mail-api:entry-v2-mailbox-drafts`，沿用原 Compose 项目、工作目录、全部配置及环境，最后追加本包 `compose.api-image.override.yml`；核对 `config --services` 后仅运行 `up -d --no-deps api`。不要在解压目录直接启动完整 Compose。正式 API 必须单独检查当前容器及镜像，使用独立基底和输出标签，不能假设与测试相同。

## 更新业务插件、入口和工作区

先运行 `docker exec openclaw_20260312 openclaw plugins info utide-crm-tools` 确认实际来源。本包提供 `plugin/openclaw-plugin-utide-crm-tools-0.1.5.tgz`；按该实例的插件安装/更新流程部署此包，再确认版本 0.1.5。插件运行位置及信任记录由 OpenClaw 管理，不直接覆盖未知来源的 dist 文件。通道插件仍为官方企微插件 2026.7.2，不替换官方插件包。

入口使用当前已确认的路径预检：

```bash
export UTIDE_WECOM_PLUGIN='/root/openclaw-data/npm/projects/wecom-wecom-openclaw-plugin-18f843d908__openclaw-generation__g-7568b6c00499b705/node_modules/@wecom/wecom-openclaw-plugin'
python3 -m modules.wecom_entry.tools.patch_channel --plugin-dir "$UTIDE_WECOM_PLUGIN" --node-container openclaw_20260312
```

对以下两个宿主机工作区，分别执行职责和邮件 Skill 预检：

```bash
python3 -m modules.wecom_entry.tools.install_rules --workspace /root/openclaw-data/workspace/wecom-crm
python3 -m modules.wecom_entry.tools.install_mail_skills --workspace /root/openclaw-data/workspace/wecom-crm
python3 -m modules.wecom_entry.tools.install_rules --workspace /root/openclaw-data/workspace/wecom-crm-production
python3 -m modules.wecom_entry.tools.install_mail_skills --workspace /root/openclaw-data/workspace/wecom-crm-production
```

全部预检通过后，在上述五条安装命令末尾分别追加 `--apply --backup-root /root/utide-intel/plugin-backups` 应用。安装器只接受已核对旧版或同版内容；自定义文件会停止，需人工合并。只更新两个 SKILL.md，不覆盖产品参考资料。不要再运行旧 UI/名单补丁安装器。

全部更新后统一重启：

```bash
docker restart openclaw_20260312
docker exec openclaw_20260312 openclaw channels status --probe
```

## 验收与回退

测试无 CRM 身份用户：会议总结不提供邮箱，先预览、确认保存待补收件人草稿，之后补充收件人并重新确认；确认无 CRM 新记录。再测试真实未关联客户邮件回复、新名单生成、显式 CRM 关联权限拒绝、邮箱权限撤销、账号隔离及重复确认。普通草稿不能因缺销售身份被阻止，也不能自动登记客户。

本地离线测试不能代替真实 PG、邮箱 IMAP 和企微验收；空收件人草稿是否被邮箱服务接受需实际验证。若邮箱拒绝，应保留主题正文并明确说明未保存，不能报告成功。

回退恢复记录的原 API 镜像和 Compose 设置，仅重建 API；按本轮备份恢复业务插件、入口、职责及 Skill 后重启 Gateway。不删除已保存草稿、批次或数据库数据。
