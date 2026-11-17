# 销售线索邮件版：测试验收指南

2026-10-20。适用于本轮新增独立销售线索代码。**这是待服务器数据库验收的测试版本，不是正式环境发布包。** 当前正式utide_crm不执行任何命令；nep原测试服务继续使用旧镜像，直到下述隔离测试通过。

交付调整：用户已要求与并行开发的XLSX批量邮件合并，只出一个统一测试包。本文件保留线索部分的验收要求；最终镜像/插件版本、019批次迁移及上传入口以合并后的统一指南为准，现在不单独打包或部署本部分。

## 为什么需要数据库结构升级

本文代码中的“迁移”指现有数据库的结构升级：增加线索/联系人/转客户记录、批量审核记录，以及邮件与新线索的关联字段。保留现有客户和邮件数据，让新代码能保存和读取新业务事实；不是整库搬迁。测试库先升级验收，正式库上线时再单独安排升级，不把整个测试库复制成正式库。版本记录用于识别已经执行的升级，避免每次启动重复建表；数据库连接本身不会自动运行这些升级。

## 本轮更新

- 新增leads、lead_contacts、lead_conversions：分别保存公司线索、线索联系人及受控转客户映射/确认状态。
- 邮件正文仍在customer_email_interactions，新加business_lead_id；旧lead_id继续指AI筛选结果。outreach_email_events增量兼容业务线索，mail_pilot_messages仍为视图。
- 企微现有命令工具增加线索查询、查重/登记、转客户预览与一次性确认；没有新增第七个工具。插件源码版本0.1.2，需与后端及Skill v1.3配套。
- 未重复的首次触达自动登记本人线索，冲突暂停并隐藏其他销售详情。公司名相同本身不足以自动合并，资料不足要核对。
- 线索可审核草稿、人工发送及自动同步；转客户保留历史。转化后已有发送事实不能重当首封，原筛选池禁联继续阻止触达/转化。
- 等待阶段按实际工具动作展示查重、线索查询、转化预览、草稿预览/保存。SDK的onToolResult不是可信后端状态信封，不用它推断成功；成功/冲突由后端结果及后续自然语言说明。

详细来源说明保留在线索；现有customers.source限100字符，转化时写sales_lead:编号，完整来源从原线索追溯，不截断原资料。联系人邮箱按既有CRM的255字符列限制校验，不在转化时才失败。

## 本地与服务器验证的区别

本地已准备并执行模拟身份、模拟邮箱和事务协作者的单元/API/UI/插件测试。真实PostgreSQL集成包含重复登记、收发/转化连续性、当前归属、并发登记、约束失败回滚、校验值变更拒绝等场景；本机Docker引擎未启动，集成测试保护性跳过，不能据此宣称迁移已验收。

先进行下面的隔离schema测试；它不会给utide_test.public直接建线索表，不会连接真实IMAP或发送邮件。测试会在目标utide_test创建随机sales_lead_test_/mail_test_ schema，结束后删除自己的schema；不要对utide_crm开启测试。

## 先构建独立测试镜像

将本轮代码更新到服务器项目副本或备份后的/root/utide-intel。保持.env.mail-test、.private、原Compose及原镜像不变；不复制或覆盖OpenClaw完整配置，不直接替换正在运行的容器内文件。统一包解压只会创建独立目录；backend是增量代码，不是独立可构建的完整仓库，应先核对清单再合并到原项目。

在包含完整requirements和package-lock的项目根目录构建新标签，不覆盖原utide-dev-api标签：

```sh
cd /root/utide-intel
COMPOSE_BAKE=false DOCKER_BUILDKIT=0 docker build \
  -f dev/Dockerfile \
  --build-arg NODE_IMAGE=public.ecr.aws/docker/library/node:24.19.0-bookworm-slim \
  --build-arg PYTHON_IMAGE=public.ecr.aws/docker/library/python:3.12-slim-bookworm \
  -t utide-mail-leads:20261020-v1 .
```

此时旧API/监听仍运行原镜像。构建成功只表示镜像生成，不代表新迁移已通过。

## 运行两个隔离数据库测试

使用现有compose.mail-test.yml的网络与数据库参数，只对本条命令指定新API镜像，不启动或替换已有服务：

```sh
UTIDE_TEST_API_IMAGE=utide-mail-leads:20261020-v1 \
docker compose -f compose.mail-test.yml run --rm --no-deps --pull never \
  -e UTIDE_ALLOW_DB_TESTS=1 api \
  python -m unittest discover -s tests -p test_sales_leads_postgres.py -v

UTIDE_TEST_API_IMAGE=utide-mail-leads:20261020-v1 \
docker compose -f compose.mail-test.yml run --rm --no-deps --pull never \
  -e UTIDE_ALLOW_DB_TESTS=1 api \
  python -m unittest discover -s tests -p test_mail_pilot_postgres.py -v
```

必须实际运行测试并显示OK；Skip不是通过。报错时保留错误，不删除public业务表、不把连接改为正式库、不反复更换授权码。先把两项输出回传核对，再进行后续升级。

## 隔离测试通过后的切换顺序

以下是下一阶段清单，**不要跳过隔离测试直接执行实际迁移**：

1. 备份utide_test数据库、项目改动文件、当前镜像引用和企微插件/Skill；记录现有同步断点与草稿状态。
2. 暂停mail-idle并暂停新的草稿/线索操作，等待已有操作结束。升级前保留旧API/worker镜像的明确标签；不能只记latest。
3. 用新镜像先预览实际测试库升级：python -m scripts.migrate_sales_leads --database utide_test。只有前置对象齐全、没有未登记同名表才继续。
4. 显式加--apply执行实际测试库版本迁移。只支持_test/_dev，校验数据库名/迁移摘要与事务锁；不会自动迁移正式库，不自动授予员工权限。
5. 指定新API标签重建API实例，并基于同一API标签重建mail-idle镜像。旧API镜像与新监听混用不能作为验收；确认新版worker后再启动监听。
6. 安装配套CRM插件0.1.2，更新Skill v1.3；保留原apiOrigin、桥接密钥与路由。已部署V1展示补丁仅在helper哈希匹配已发布版本时更新helper，不覆盖此前流式定制；未知差异拒绝并人工核对。
7. 逐项验收下述流程，确认无误后记录服务器版本。正式环境独立配置/入口路由和正式版本迁移仍另行准备。

新迁移保留旧表/历史，回退先停新写入，核对新增业务数据并按备份/差异恢复；不能直接删新表宣称无损回滚。冻结包不重新打包，不混装旧SQL、插件与新版Skill。

## 业务验收清单

| 操作 | 应有结果 |
|---|---|
| 仅查询/试写正文 | 不自动登记线索 |
| 发起未重复企业首次触达 | 查重后登记本人线索及联系人，暂不创建客户 |
| 同一信息再次发起 | 复用原记录，不重复创建 |
| 同名但主体不明/他人名下/禁联 | 暂停，不返回他人邮件或客户详情 |
| 审核草稿、修改并人工发送 | 草稿进入本人邮箱；PG同步实际发送正文 |
| 模拟客户回信 | 无需销售询问，由IDLE同步到本人邮件记录 |
| 销售确认明确需求/意向 | 先展示转化预览，本人确认后建立客户和联系人映射 |
| 重复确认/内容变化/撤权 | 不重复建客户；变化或撤权时拒绝旧确认 |
| 转化后继续回复 | 原邮件可追溯；按客户目标回复，不当作首次触达 |
| 更换客户负责人 | 原销售不能因旧线索残留继续访问；新销售不自动读取旧邮箱 |

仍待后续：CRM产品/客户/联系人/活动/线索的真实源配置与受控双向同步、正式与开发入口隔离、完整第二人真实验收、通用线索销售活动、周报及自动发送。
