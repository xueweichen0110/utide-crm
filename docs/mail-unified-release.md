# 线索与XLSX批量邮件统一交付包

版本：utide-mail-leads-batch-20261020-v1。插件0.1.3，邮件Skill v1.4。

这是可在服务器构建的完整邮件候选源码包，包含线索、XLSX批次、审核草稿、插件源码与安装tgz、测试迁移、填写模板及正式切换方案。不是Docker镜像离线包；首次构建需要访问依赖源。未包含密钥、真实名单、真实邮件或服务器配置。未执行真实PG及正式部署，**不能解压后直接切utide_crm**。

## 上传和解压（不影响原服务）

将外层tar.gz与同名.sha256拖拽上传到服务器`/root/`，再执行：

```sh
cd /root
sha256sum -c utide-mail-leads-batch-20261020-v1.tar.gz.sha256
mkdir -p /root/utide-releases
tar -xzf utide-mail-leads-batch-20261020-v1.tar.gz -C /root/utide-releases
cd /root/utide-releases/utide-mail-leads-batch-20261020-v1
sha256sum -c SHA256SUMS
```

如果目标版本目录已存在，先核对，不覆盖已有部署或配置。解压和校验不会运行迁移、连接邮箱或重启机器人。

## 构建候选镜像（不替换正在运行的容器）

在解压根目录执行：

```sh
COMPOSE_BAKE=false DOCKER_BUILDKIT=0 docker build \
  -f dev/Dockerfile \
  --build-arg NODE_IMAGE=public.ecr.aws/docker/library/node:24.19.0-bookworm-slim \
  --build-arg PYTHON_IMAGE=public.ecr.aws/docker/library/python:3.12-slim-bookworm \
  -t utide-mail-leads-batch:20261020-v1 .
```

若依赖源不可达，保留错误处理，不改用旧镜像冒充本次版本。不要覆盖原utide-dev-api标签。

## 第一轮只跑隔离测试

构建后回到原服务器目录，复用其既有测试Compose、环境和网络，但每条命令显式选择新候选镜像，不更新原服务：

```sh
cd /root/utide-intel
UTIDE_TEST_API_IMAGE=utide-mail-leads-batch:20261020-v1 \
docker compose -f compose.mail-test.yml run --rm --no-deps --pull never \
  -e UTIDE_ALLOW_DB_TESTS=1 api \
  python -m unittest discover -s tests -p test_sales_leads_postgres.py -v

UTIDE_TEST_API_IMAGE=utide-mail-leads-batch:20261020-v1 \
docker compose -f compose.mail-test.yml run --rm --no-deps --pull never \
  -e UTIDE_ALLOW_DB_TESTS=1 api \
  python -m unittest discover -s tests -p test_mail_batch_postgres.py -v
```

这些测试仅接受_test/_dev库，在随机schema验收合成数据并清理自己的schema，不连接真实IMAP。必须看到真实执行通过，不能把SKIP算通过。把这两段结果保留或回传；此时不必重配邮箱、不切机器人、不启动正式服务。

## 通过后再升级测试服务

按`docs/sales-leads-test-guide.md`备份、暂停对应写入/监听并先预检/应用018，再按`docs/mail-batch-deploy.md`执行019。两份指南旧示例镜像统一替换为`utide-mail-leads-batch:20261020-v1`。测试环境改动需与API、监听镜像、插件0.1.3、Skill v1.4及通道补丁配套；不在旧API运行时直接更改结构。

包根目录是独立源码副本，保留原`.env.mail-test`、私有卷、密钥和原Compose。若需在原目录执行包内新迁移脚本，先依照完整文件清单备份并合并对应源码，不能仅拷贝一个脚本而保留其旧依赖；更简单的是继续用候选镜像的`python -m scripts...`显式执行命令。

插件安装文件在`plugin/`；邮件Skill和通道helper/补丁脚本在`openclaw-handoff/`和`scripts/`。插件包不能单独装到旧后端。通道补丁先预检已安装版本、备份，再应用，不关闭信任或完整性校验。nep原服务在上述隔离测试期间继续运行；之后测试升级按窗口安排。

## 正式部署

完整路线见`docs/mail-production-rollout.md`：正式库备份和副本演练 → 正式版本化迁移 → 专用数据库账号与QiGang本人资源授权 → 独立正式服务/私有卷/桥接密钥 → QiGang终端绑定邮箱 → 受控切换企微 → 2行名单真实草稿验收。

正式候选编排为`compose.mail-production.yml`，配置参考`.env.mail-production.example`；只启动API、不启动同步/监听/旧scheduler，端口18002仅服务器回环。**正式迁移尚未交付，本包018/019只支持测试库，不能删除保护直接运行正式库。**当前插件只有一个后端地址，若nep和QiGang要同时使用独立聊天环境，需要先安排受控路由/独立网关，不能只改一条apiOrigin。

## 回退与验收记录

保留旧固定镜像ID、配置、插件及通道补丁备份。回退先停止新任务/入口，再恢复旧版本及路由；保留批次/草稿操作记录，不删表、不清卷、不自动删除邮箱草稿。结果不明先按操作ID核对邮箱，不能盲目重复APPEND。

本机已通过模拟/API/插件/UI测试，真实数据库类受保护跳过。包内`RELEASE.json`记录版本与实际验证范围，`SHA256SUMS`记录每个文件的校验值。后续以服务器真实验收记录决定能否切换正式环境。
