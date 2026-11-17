# 邮箱联调统一包 r1 安装说明

适用：现有/root/utide-intel项目、开发PG已存在utide_test、本人nep已登记六项own权限、OpenClaw专属路由已验证。不是新服务器从零安装包，不更新正式业务库或市场情报服务。只上传utide-mail-pilot-20261017-r1.tar.gz一个文件。

## 1. 解压和核对

将归档上传/root/utide-intel，进入该目录执行：

```sh
tar -xzf utide-mail-pilot-20261017-r1.tar.gz
cd utide-mail-pilot-20261017-r1
sha256sum -c SHA256SUMS
cd ..
```

所有条目应OK，否则停止。解压只是放入暂存目录，尚未覆盖正在运行的代码。

## 2. 备份与覆盖后端

等正在进行的测试结束后执行。备份目录被排除在Docker构建上下文之外，仍需限制服务器访问权限。

```sh
cd /root/utide-intel
mkdir -p plugin-backups
chmod 700 plugin-backups
(umask 077; tar -czf "plugin-backups/mail-code-before-r1-$(date +%Y%m%d-%H%M%S).tgz" app scripts tests sql dev .dockerignore compose.mail-test.yml)
(umask 077; tar -czf "plugin-backups/openclaw-before-mail-r1-$(date +%Y%m%d-%H%M%S).tgz" -C /root/openclaw-data openclaw.json extensions/utide-crm-tools)
cp -a utide-mail-pilot-20261017-r1/backend/. /root/utide-intel/
```

任一备份报错先停止。包不含.env.mail-test、.private、dev/bridge.key、客户数据、node_modules或OpenClaw完整配置；不会覆盖这些内容。包含的dev/Dockerfile已保留ECR参数及服务器验证过的pip配置。包未更改现有开发Compose文件，避免影响18000服务。

本次覆盖后的app/mail/是唯一邮箱实现。检查新文件存在后，只删除下面六个过时文件（不存在可忽略）：

```sh
ls app/mail/{pilot,store,sync,accounts,setup,setup_api}.py
rm -f app/mail_pilot.py app/mail_store.py app/mail_sync.py app/mail_setup_api.py app/agent/mail_accounts.py app/agent/mail_setup.py
```

不删除任何目录、数据库或卷。不手工重复执行SQL迁移；SQL随包仅为完整交付和测试依赖，utide_test已有结构。

## 3. 合并本人身份映射

编辑服务器.env.mail-test，保留DB_PASSWORD及其他已有值，新增或修改唯一一行：

```dotenv
UTIDE_BRIDGE_ACTOR_MAP_JSON={"wo269EQQAAWyDtnrsl7DQvgXc89pZ4Iw":"nep"}
```

此条目基于本次本人测试及通道日志，不能复制为其他员工的映射。nep邮箱映射和试验名单保留。MAIL_SETUP_PUBLIC_URL在域名/HTTPS就绪前留空，不填假地址，不在聊天发送授权码。

## 4. 重建联调API并测试

```sh
docker build -f dev/Dockerfile --build-arg NODE_IMAGE=public.ecr.aws/docker/library/node:24.19.0-bookworm-slim --build-arg PYTHON_IMAGE=public.ecr.aws/docker/library/python:3.12-slim-bookworm -t utide-dev-api .
```

仅构建成功后执行：

```sh
docker compose -f compose.mail-test.yml config --quiet
docker compose -f compose.mail-test.yml up -d --no-build --pull never --wait api
curl --fail --show-error http://127.0.0.1:18001/health
docker compose -f compose.mail-test.yml exec api python -m unittest discover -s tests -p test_bridge_transport.py -v
docker compose -f compose.mail-test.yml exec api python -m unittest discover -s tests -p 'test_mail_pilot*.py' -v
```

预计5项传输测试、33项邮件/API模拟测试通过；PG类默认跳过。需要重跑数据库集成时，在独立utide_test执行：

```sh
docker compose -f compose.mail-test.yml exec -e UTIDE_ALLOW_DB_TESTS=1 api python -m unittest discover -s tests -p test_mail_pilot_postgres.py -v
```

该测试创建随机临时schema，模拟IMAP，不访问真实邮箱。单项失败即停止，不以health成功代替验收。默认UTIDE_TEST_API_IMAGE未设置时使用已核实的utide-dev-api；若服务器此前自定义过镜像名，须先使构建标签与Compose一致。

## 5. 安装唯一插件版本0.1.1

```sh
docker cp utide-mail-pilot-20261017-r1/plugin/openclaw-plugin-utide-crm-tools-0.1.1.tgz openclaw_20260312:/tmp/utide-crm-tools-0.1.1.tgz
docker exec openclaw_20260312 openclaw plugins install /tmp/utide-crm-tools-0.1.1.tgz --force --accept-capabilities
docker exec openclaw_20260312 openclaw plugins info utide-crm-tools
```

应显示0.1.1且enabled。若安装器拒绝，保留错误停止，不添加绕过策略参数。若显示Applied in Gateway，则不额外重启；不重写已验证路由和桥接密钥配置。此版本保持六工具及原鉴权，新增绑定命令说明和安全诊断标记。

## 6. 当前阶段验收

本人企微私聊先要求实际调用utide_agent_command，参数{"mail_action":{"action":"status"}}。应返回本人同步/草稿状态，初次可为空；不代表已验证邮箱在线。

再要求实际调用同一工具，参数{"message":"配置我的邮箱"}。若HTTPS未配置，应准确返回个人邮箱配置页面尚未开放，不应声称无绑定功能、不应要求在聊天提交授权码。出现错误先查看真实工具结果/API日志，而非接受模型猜测为根因。

域名、TLS与Nginx由工程师完成后，API和mail-setup使用相同HTTPS origin，启动mail profile；重新生成本人绑定链接，填写授权码和签名。确认IMAP目录实际名称后再同步或写草稿。同步动作只登记请求，首次手工执行docker compose -f compose.mail-test.yml exec api python -m scripts.run_mail_pilot --apply，每次每目录最多一批，按状态继续；未验收前不启动大范围周期任务。

## 7. 可清理的旧包

确认0.1.1安装且上述调用通过后，可删除旧0.1.0-diagnostics.tgz和0.1.0-mail-binding.tgz安装归档及对应/tmp副本；不是删除实际extensions目录。当前统一包、SHA256、至少一份更新前备份先保留。市场情报包不在本次清理范围，数据库卷和.private不能清理。

检查详情及限制见本包docs/mail-release-review.md。当前只适合继续隔离联调，真实IMAP、HTTPS、两人端到端、完整CRM归属和全局重复触达保护不能据本地测试宣布完成。
