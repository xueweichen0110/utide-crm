# Docker 镜像开发与部署入门指南

<!-- docs-consolidated-20261026 -->
## 合并补充：通用Compose与邮箱发布的边界

本节吸收旧docker和server-deployment说明。文中的历次镜像、IP、角色名是版本示例，不是当前服务器已核实配置。

已有PG采用DB_HOST/PORT/NAME/USER/PASSWORD连接，不因启动API自动创建或重建业务库。POSTGRES_*常用于数据库容器初始化，不能代替应用DB_*。根通用Compose、外部库覆盖、隔离开发栈和邮箱managed Compose有不同用途，不将旧-f组合拼到当前发布中。

改配置先核对对应环境最终来源：shell、env_file、Compose插值和service.environment可能存在优先级。当前邮箱固定管理入口使用本环境env及两份managed/images文件，详见[邮箱运维](mail-operations-v5.md)。配置更新需重建相应容器；restart只重启原配置。

OpenClaw与API在共享的用户自定义Docker网络中通过服务别名通信。不同容器的localhost不互通，网段或容器IP改变后重新核对可信来源，不放开0.0.0.0/0。桥接密钥只读挂载，测试正式各自独立；不要使用开发假密钥。

旧通用scheduler、独立wecom-bot与当前OpenClaw入口不能无核对地全部启动：同机器人避免重复接收，同一同步任务避免重复调度。run_dev.py不天然等于隔离测试，可能触发真实业务任务。

部署记录至少包含：源码/包指纹、镜像标签及实际ID、插件/渠道/Skill版本、env及Compose路径、DB/卷/网络、验收结果和回滚材料。HTTP健康与容器Up不能代替真实权限、邮件和搜索验收。


更新日期：2026-10-26。结合 Utide 邮箱项目，面向第一次接触 Docker 的开发和运维人员。

本文是教学和操作清单，不会自动执行命令。除特别说明外，命令在 **Linux 服务器的 SSH 终端**执行；本地 Windows 项目目录为 `D:\铭肽-PRO`，不要直接在 PowerShell 粘贴使用反斜杠续行的 Bash 命令。

本项目依据：[双环境发布固定流程](双环境邮件发布固定流程.md)、[开发源码与目录说明](development-source-layout-20261024.md)、[v3 草稿合并发布说明](live-draft-merge-20261024-v3.md)。历史文档中的旧版本属于当时记录；实际运行版本以服务器检查结果为准。

> **版本说明：** 第 4–8 节的 `v3` 名称和命令是历史示例，不是当前版本。当前 v5-r4 测试部署的命令和状态见第 16 节。服务器部署前先确认该节的基础镜像、数据库和 Compose 路径与实际环境一致。

## 1. 先把五件事分清楚

| 名称 | 简单理解 | 本项目的例子 |
| --- | --- | --- |
| 源码 | 人实际修改的程序文件 | `app/mail/pilot.py` |
| 镜像 Image | 把程序和运行依赖装好的模板 | `utide-mail-api:20261024-acceptance-v3-production` |
| 容器 Container | 使用镜像启动出来的运行实例 | `utide-mail-production-api-1` |
| 配置 | 告诉程序连接什么库、使用什么账号和端口 | `.env.mail-production`、Compose 文件 |
| 持久化数据 | 更换程序后仍要保留的内容 | PostgreSQL 数据、邮箱凭据、运行卷 |

可以用这条线理解开发与部署：

```text
在本地修改源码 → 测试 → 打包发布 → 构建镜像 → 测试镜像
                                                ↓
                            配置 + 数据卷 + 镜像 → 运行容器
```

**镜像不是正在运行的程序；容器才是。** 同一个镜像可以启动多个容器，也可以有多个标签指向同一个镜像内容。

镜像内容构建后不会被容器里的普通写入直接改变。容器有自己的可写层，重启同一个容器通常保留这一层；删除并重新创建容器时，这一层里的修改不会自动带过去。要长期保留的数据，应放到正确挂载的卷、宿主机目录或独立数据库中。[Docker 官方说明：镜像](https://docs.docker.com/get-started/docker-concepts/the-basics/what-is-an-image/)、[持久化数据](https://docs.docker.com/get-started/docker-concepts/running-containers/persisting-container-data/)。

## 2. Docker 与 Git 各管什么

| 工具或产物 | 解决的问题 | 不能代替什么 |
| --- | --- | --- |
| Git | 记录源码修改、比较版本、定位哪次改动引入问题 | 不负责让服务运行起来 |
| 发布包 | 固定本次交付的源码、插件、Skill、安装器和校验信息 | 不等于已启动服务 |
| Docker 镜像 | 固定程序及运行环境，便于部署与复现 | 不能代替源码仓库或数据库备份 |
| Compose | 描述服务如何启动、接哪个网络、挂哪些卷、用哪个配置 | 不等于所有业务验收已通过 |
| 备份 | 在故障时恢复配置、数据库或其他数据 | 不能保证旧程序兼容新数据库结构 |

正确的修改方向是：**修改源码，再生成新产物并部署。** 临时进入容器改代码只能用于已授权的应急处理，之后必须把修改回写源码并重新构建；否则下一次重建容器，修复可能消失。

不把容器反向拷贝出来的一堆文件当作唯一开发仓库，也不把真实 env、密钥、数据库和客户附件放入源码发布包。

## 3. 看懂一个镜像名称

以这个名称为例：

```text
utide-mail-api:20261024-acceptance-v3-production
└─ 镜像仓库名 ─┘ └──────── 标签 tag ───────────┘
```

标签内部的含义由团队约定，Docker 不会自动理解日期或环境：

| 片段 | 本项目的约定 |
| --- | --- |
| `utide-mail-api` | 邮件 API 程序 |
| `20261024` | 版本标记中的日期 |
| `acceptance` | 这轮属于验收修复 |
| `v3` | 本轮程序版本 |
| `production` | 供正式环境选择的标签 |

**标签可以重新指向其他镜像内容，所以名称相同不一定代表内容永远相同。** 发布后不要重复使用同一个标签打包不同代码；保留镜像 ID、源码版本和发布清单，必要时使用仓库 digest 固定内容。`latest` 也只是标签，不是可靠的上线版本记录。

测试与正式的标签不同，不会自动形成数据隔离。隔离依靠各自的数据库、账号权限、env、网络和持久化卷。

## 4. 发布包版本与镜像版本为什么不同

本次使用：

```text
发布包：utide-mail-acceptance-fix-20261024-v3-r1.tar.gz
解压目录：/root/utide-releases/utide-mail-acceptance-fix-20261024-v3-r1
镜像版本参数：20261024-acceptance-v3
插件版本：0.1.8
```

它们分别描述不同对象：`v3-r1` 是交付包修订，`acceptance-v3` 是本次镜像标签的公共部分，`0.1.8` 是业务插件版本。它们通过发布清单建立对应关系，不要求文字完全一样。

部署脚本参数的意思：

```bash
python3 /root/deploy_mail_release.py \
  --release-dir /root/utide-releases/utide-mail-acceptance-fix-20261024-v3-r1 \
  --image-version 20261024-acceptance-v3 \
  --apply
```

| 参数 | 含义 |
| --- | --- |
| 脚本路径 | 执行我们整理好的部署流程 |
| `--release-dir` | 从哪个目录读取插件、Skill、安装器和清单 |
| `--image-version` | 选择已经构建好的哪一组镜像 |
| `--apply` | 真正更新；不加它只做预检 |

`--image-version` 不会自动构建或重命名镜像。本次内部准备脚本只接受已支持的版本；将来采用新版本名称时，要同步构建标签、准备脚本允许值及发布清单。不能只改命令里的字符串。

## 5. 本项目到底部署哪些内容

两环境各有两项邮箱服务：

| 环境 | 服务 | 容器名称 | v3 目标镜像 |
| --- | --- | --- | --- |
| 测试 | API：草稿、调查等业务接口 | `utide-mail-test-api-1` | `utide-mail-api:20261024-acceptance-v3-test` |
| 测试 | idle：监听新增收发邮件 | `utide-mail-test-mail-idle-1` | `utide-mail-idle:20261024-acceptance-v3-test` |
| 正式 | API：草稿、调查等业务接口 | `utide-mail-production-api-1` | `utide-mail-api:20261024-acceptance-v3-production` |
| 正式 | idle：监听新增收发邮件 | `utide-mail-production-mail-idle-1` | `utide-mail-idle:20261024-acceptance-v3-production` |

**状态记录：用户已回传两环境 v3 容器程序测试成功；截至本文编写，尚未回传 v3 的整套服务切换结果。** 目标镜像不代表已经在运行。

配置分开保留：

| 项目 | 测试 | 正式 |
| --- | --- | --- |
| 数据库名称 | `utide_test` | `utide_crm` |
| API 本机端口 | `18001` | `18002` |
| env | `/root/utide-intel/.env.mail-test` | `/root/utide-intel/.env.mail-production` |
| Compose 目录 | `/root/utide-intel/.private/mail-tools-v2-test-r2` | `/root/utide-intel/.private/mail-tools-v2-production` |

每个 Compose 目录使用 `compose.managed.json` 加 `compose.v5-r1.images.json`。后一个文件名保留了历史版本字样，但内容可指向新镜像；不能仅凭文件名判断当前运行版本。

另外还有 **共享 OpenClaw 网关、业务插件、企微渠道补丁和两份工作区 Skill**。它们不是四个邮箱镜像里的全部内容。只升级邮箱镜像，未必完成整套功能升级；共享网关重启会短暂影响两个机器人。

当前尚未形成稳定版本，按已确认策略，同一批修复同步应用到测试与正式，同时保留数据隔离。这不意味着跳过测试和回滚准备。

## 6. 一个完整开发周期

### 第一步：确认这次改什么

先读 PRD 和技术设计，写清楚触发条件、预期结果、不能破坏的规则及验收样例。例如：“邮箱补写邮件头后，正文未变，仍应允许更新原草稿。”

### 第二步：修改本地源码并测试

在开发仓库中修改，先用合成数据或隔离测试环境验证。代码检查、接口测试和真实邮箱验收是不同层级，不能相互代替。使用 Git 记录修改；本机未提交代码不应在发布时被忽略。

### 第三步：确定发布内容

生成新的发布包和 SHA256，列出源码版本、插件版本、镜像标签、是否需要升级 Skill/渠道、是否迁移数据库、回滚版本。冻结后的发布包不直接覆盖重打；有修改应使用新的修订名。

### 第四步：构建镜像

Docker 按 Dockerfile 的步骤把源码和依赖装成镜像。构建成功只说明镜像做出来了，**不会自动替换正在运行的服务**。

本次 `Dockerfile.backend` 是经过基线指纹检查的增量构建：继承已核对的 v1 或 v2 镜像，再应用指定文件修复。它不是任意源码目录都能使用的完整构建入口；不要把项目根目录直接当成这个补丁包的构建目录。

### 第五步：运行新镜像的测试

先启动一次性测试容器，运行程序回归。测试容器可与业务服务并存，不必先停业务容器。

### 第六步：预检、备份、切换

预检文件和配置，确认新镜像存在；暂停机器人任务，备份，再用固定脚本同步升级两环境及共享部分。

### 第七步：上线后验收与记录

检查真实运行版本、健康状态、邮箱连接及业务操作。记录结果，再决定恢复使用。出现故障时保留证据，按发布说明回滚；不要盲目重复全部命令。

## 7. 本次构建命令怎么读

以下是本次测试 API 的实际示例，需要在已校验的 v3-r1 发布目录执行。已经成功构建并测试过就不必为了阅读本文再次构建。

```bash
docker build --pull=false -f Dockerfile.backend \
  --build-arg BASE_IMAGE=utide-mail-api:20261024-acceptance-v1-test \
  -t utide-mail-api:20261024-acceptance-v3-test .
```

| 内容 | 作用 |
| --- | --- |
| `docker build` | 构建镜像 |
| `--pull=false` | 不主动更新基础镜像；不代表构建过程必然离线 |
| `-f Dockerfile.backend` | 使用这份构建说明 |
| `--build-arg BASE_IMAGE=...` | 指定该 Dockerfile 声明使用的基础镜像 |
| `-t ...` | 给新镜像指定名称和标签 |
| 最后的 `.` | 当前目录是构建上下文，Docker 可以从这里读取需要复制的文件 |

构建上下文应只包含必要的发布文件。`.dockerignore` 用于排除不用传入的内容；密钥、真实 env 和客户数据不能靠“事后删除一层”来保密，因为它们可能已进入镜像历史层。

API 与 idle 需要使用各自的基础镜像，测试与正式也要按发布说明对应构建，不能随意混用。

查看镜像：

```bash
docker image ls --filter 'reference=utide-mail-*'
docker image inspect --format '{{.Id}}' \
  utide-mail-api:20261024-acceptance-v3-test
```

不要为了排查而回传完整 `docker inspect` 输出，它可能含环境变量和密钥；优先使用 `--format` 只取必要字段。

## 8. 为什么先运行一个测试容器

本次程序测试示例：

```bash
docker run --rm --network none --workdir /opt/utide-v5 \
  -e PYTHONPATH=/app --entrypoint python \
  utide-mail-api:20261024-acceptance-v3-test \
  run_runtime_tests.py
```

| 内容 | 作用 |
| --- | --- |
| `docker run` | 启动一个新的容器 |
| `--rm` | 容器退出后删除这个一次性容器，不删除镜像 |
| `--network none` | 不给该容器连接外部网络，防止这轮离线测试访问真实邮箱或数据库 |
| `--workdir` | 在容器内哪个目录执行 |
| `-e PYTHONPATH=/app` | 本次测试需要的非秘密环境变量 |
| `--entrypoint python` | 这次运行 Python 测试，而不是镜像默认的业务启动命令 |
| 最后一行 | 执行测试入口文件 |

这不是正式 API 的启动命令。正式业务需要完整的 env、挂载和网络配置，由 Compose 管理。

两边都要测试，`skipped=2` 要注明跳过的是数据库集成测试。本轮离线测试通过，不代表真实邮箱、实际数据库权限和企微展示都已验收。

## 9. 使用固定入口部署与日常管理

当前统一部署脚本是单独交付的 `/root/deploy_mail_release.py`，需先上传；它不会因为发布包已解压就自动出现。新发布仍要核对内部安装器是否支持该版本。

只做预检：

```bash
python3 /root/deploy_mail_release.py \
  --release-dir /root/utide-releases/utide-mail-acceptance-fix-20261024-v3-r1 \
  --image-version 20261024-acceptance-v3
```

预检成功、已测试且暂停两机器人任务后，按 [发布操作文档](双环境邮件发布固定流程.md) 使用 `--apply`。

日常查看状态：

```bash
/root/utide-intel/.private/mail-tools-v2-test-r2/mail-stack.sh status
/root/utide-intel/.private/mail-tools-v2-production/mail-stack.sh status
```

查看正式监听日志：

```bash
/root/utide-intel/.private/mail-tools-v2-production/mail-stack.sh \
  logs --service mail-idle --tail 40
```

修改 env 或镜像选择后，需要通过管理入口 `up` 重新创建相应服务；单纯 `restart` 通常继续使用原容器的配置，不会重新读取 env 文件。[Docker 官方说明：Compose up 会在配置或镜像变化时重新创建容器，并保留挂载卷](https://docs.docker.com/reference/cli/docker/compose/up/)。

不要在其他目录直接运行一条不带项目配置的 `docker compose up`，否则可能读取错误的 Compose、创建另一个项目或使用旧配置。

## 10. 如何确认到底运行了哪个版本

列出运行中的容器：

```bash
docker ps --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}'
```

只查看指定服务：

```bash
docker inspect --format \
'{{.Name}} image={{.Config.Image}} status={{.State.Status}} restarting={{.State.Restarting}} health={{if .State.Health}}{{.State.Health.Status}}{{end}}' \
  utide-mail-test-api-1 \
  utide-mail-test-mail-idle-1 \
  utide-mail-production-api-1 \
  utide-mail-production-mail-idle-1
```

| 状态 | 能说明什么 | 还不能说明什么 |
| --- | --- | --- |
| `running` | 容器主进程在运行 | 每个接口或邮箱都可用 |
| `healthy` | 已配置的健康检查通过 | 所有业务流程成功 |
| `health=` 空 | 没有这项健康检查信息，本项目 idle 未配置健康检查 | 不能直接判定服务故障或成功连接邮箱 |
| `listening` 日志 | 某人员的某邮箱目录已进入监听 | 其他人员和其他目录也成功 |
| `sync status=ok` | 该次同步成功 | 从未漏信、历史已全部导入 |

检查业务插件与渠道：

```bash
docker exec openclaw_20260312 openclaw plugins info utide-crm-tools
docker exec openclaw_20260312 openclaw channels status --json
```

镜像标签只能说明邮箱后端版本，不能据此判断插件和 Skill 已更新。

## 11. 数据为什么能保留，以及什么不算备份

更新程序一般是“用新镜像重新创建容器，并接回原配置和存储”。因此，**数据能保留的前提是持久化路径正确，重新创建时仍挂载正确的存储，且没有执行删除或破坏性迁移**。

本项目邮箱表用于记录本人草稿编号、保存状态、同步邮件、批次和操作结果；与 CRM 解耦后仍有用。邮件本身在邮箱服务里，数据库还有对应业务记录，不能只备份其中一个就声称完整可恢复。

| 备份对象 | 应保留的内容 |
| --- | --- |
| 源码 | Git 版本、必要的未提交改动、构建与依赖说明 |
| 发布产物 | 发布包、校验文件、插件归档、镜像标识 |
| 配置 | 两份 env、Compose、OpenClaw 配置，按秘密文件保护 |
| 数据库 | 使用数据库支持的一致性备份方式，并验证恢复 |
| 其他持久化文件 | 邮箱绑定凭据、运行卷和必要状态，按对应服务要求备份 |

部署脚本生成的配置/文件备份 **不等于完整数据库备份**。不要直接复制正在写入的数据库文件冒充一致性备份。

## 12. 镜像如何搬到另一台服务器

当前项目采用“上传源码发布包，在服务器构建”的方式。也可以导出已经构建的镜像：

```bash
# 在有这两个镜像的机器导出：
docker image save -o utide-mail-v3-test-images.tar \
  utide-mail-api:20261024-acceptance-v3-test \
  utide-mail-idle:20261024-acceptance-v3-test

# 将文件传到另一台兼容的机器后导入：
docker image load -i utide-mail-v3-test-images.tar
```

`save` 导出镜像层和标签，`load` 导入镜像；**不会导出数据库、运行卷或宿主机 env，也不会自动启动容器**。导入后仍需部署配置。目标机器的 CPU 架构和镜像平台也要兼容。[Docker 官方说明：保存与加载镜像](https://docs.docker.com/reference/cli/docker/image/save/)。

之后可以使用镜像仓库集中分发；这是后续选项，不代表当前已经部署了仓库或自动流水线。

## 13. 出问题时怎样回滚

回滚前先明确：失败的是构建、程序测试、插件安装、容器启动、邮箱连接，还是业务操作。前两项失败通常尚未切换现网，不需要急着回滚运行服务。

已经切换时：

1. 暂停受影响任务，保留错误、版本和实际写入结果。
2. 查找本次备份及原镜像标签，不猜“上一版应该是什么”。
3. 按发布说明恢复镜像覆盖和配套配置；涉及共享插件、渠道和 Skill 的变更要一起考虑兼容性。
4. 通过原固定管理入口 `up`，需要时重启共享网关。
5. 重新检查健康、监听和真实业务，再恢复使用。

这轮 v3 增加了新工具参数，因此不能只把后端切回旧版，却让新插件继续调用旧版不支持的接口。插件回滚应使用原归档走 OpenClaw 安装命令，保持注册记录与文件一致。

程序回滚不会自动撤销已经写入的草稿或数据库记录。遇到草稿写入结果不明，先核对邮箱，不靠重复保存“试一下”。如果未来涉及数据库结构迁移，还必须另外评估旧程序是否兼容；镜像回滚不是万能恢复。

## 14. 开发、部署与交接清单

### 开发前

- [ ] 已核对 PRD、技术设计与当前实现。
- [ ] 明确本次范围、验收条件和不改动的内容。
- [ ] 在源码仓库修改，未把真实密钥或客户数据写入代码。
- [ ] 已确认测试数据、测试库与正式环境隔离。

### 构建与测试

- [ ] 发布包、源码记录、镜像版本、插件版本有对应清单。
- [ ] 发布包和内部文件校验通过。
- [ ] 使用已核对的基础镜像，没有覆盖旧发布标签。
- [ ] 构建上下文不含真实 env、凭据和客户附件。
- [ ] API/idle、测试/正式四个目标镜像均已准备好。
- [ ] 两环境容器程序测试通过，跳过项有说明。

### 实际部署前

- [ ] 确认这次需要升级哪些镜像、插件、渠道和 Skill。
- [ ] 预检通过，未绕过未知指纹或版本校验。
- [ ] 已暂停两个机器人的进行中任务。
- [ ] 已备份配置及必要数据，明确回滚版本与恢复步骤。
- [ ] 明确是否有数据库迁移；没有需求就不运行历史迁移脚本。

### 部署后

- [ ] 四个容器的实际镜像与目标一致，测试/正式配置仍隔离。
- [ ] API 和共享网关健康，容器没有循环重启。
- [ ] 插件版本正确，两个企微账号运行正常。
- [ ] 按人核对监听与同步日志。
- [ ] 验证新建草稿、续改、人工修改合并、冲突选择及只展示不保存。
- [ ] 记录成功、失败和未验证项，未把“已启动”当作“业务全通过”。

### 交接记录模板

```text
发布时间：
负责人：
需求/问题：
源码版本或快照：
发布包及 SHA256：
目标镜像标签与镜像 ID：
插件/渠道/Skill 版本：
测试结果和跳过项：
配置备份位置：
数据库备份及迁移说明：
实际切换结果：
真实业务验收结果：
回滚版本与步骤：
仍待解决的问题：
```

## 15. 最容易犯的几个错误

| 做法 | 问题 | 正确处理 |
| --- | --- | --- |
| 改完本地代码就认为服务器更新了 | 运行容器不会自动读取任意本地修改 | 构建、测试、部署，再检查实际版本 |
| 新镜像构建成功就认为已上线 | 构建不会自动切换容器 | 按 Compose/部署脚本切换 |
| 只改 `image-version` 字符串 | 可能没有对应镜像，内部校验也不接受 | 同步构建标签和发布清单 |
| 改 env 后只 `restart` | 原容器可能继续使用旧环境 | 用固定入口 `up` 重建相应服务 |
| 手动复制源码进容器后不回写 | 下次重建丢失修复，也无法追溯 | 回写源码，发布新版本 |
| 更新镜像就认为插件和 Skill 也更新了 | 它们有独立部署位置 | 按发布清单核对全部组件 |
| 标签带 `test` 就认为数据库一定是测试库 | 标签不是访问控制 | 核对实际 DB 配置、权限和挂载 |
| 为腾空间直接清理全部镜像或卷 | 可能丢回滚版本或真实数据 | 先列清单，确认引用和备份，再单独处理 |

不要将 `docker system prune -a --volumes` 或 `docker compose down -v` 放入日常发布流程。清理空间与部署是两件事，需要独立核对影响范围。

## 16. 当前示例：v5-r4 测试环境发布

本节记录 2026-10-26 这次海外名单调查更新。它覆盖旧 v3 示例，仅指导本次测试后端镜像；插件、企微渠道补丁和 Skill 是否需要同步，仍要按发布清单单独核对。

### 16.1 先理解：源码、补丁和镜像

- 本地项目 `D:\铭肽-PRO` 是开发源码的维护位置。正常开发从本地源码修改、测试，再生成发布包；不需要把服务器容器里的整个 `/app` 搬出来覆盖本地项目。
- 服务器镜像里确实有一份完整的后端程序快照，但它不是完整开发仓库：通常没有 Git 历史、所有项目文档和构建环境。若服务器曾做过临时手改，只核对相关文件并把确认后的修改合并回本地源码。
- 本次发布包是一个**有明确文件清单的增量补丁**。构建时先读取基础镜像 `/app` 里的程序，再由 `apply_backend.py` 校验文件指纹，然后替换清单中的旧文件；清单中路径原本不存在的新文件会创建。它不会把整个本地项目自动同步到服务器，也不会自动更新清单外的代码。
- 如果基础文件指纹不认识，构建会停止。先核对差异并重新生成兼容的发布包；不能手改指纹或跳过检查。
- 镜像是程序模板，容器是正在运行的实例。构建新镜像不会自动更换运行容器；Compose `up` 才会按配置重新创建服务。

### 16.2 上传并验证发布包

把下面两个文件从本地 `dist` 上传到服务器 `/root`：

```text
utide-mail-release-20261026-v5-r4.tar.gz
utide-mail-release-20261026-v5-r4.tar.gz.sha256
```

在服务器 SSH 终端执行。校验失败就停止，不要解压：

```bash
set -euo pipefail
cd /root
sha256sum -c utide-mail-release-20261026-v5-r4.tar.gz.sha256
mkdir -p /root/utide-releases
test ! -e /root/utide-releases/utide-mail-release-20261026-v5-r4
tar -xzf utide-mail-release-20261026-v5-r4.tar.gz -C /root/utide-releases
cd /root/utide-releases/utide-mail-release-20261026-v5-r4
sha256sum -c SHA256SUMS
```

`sha256sum` 用来确认上传文件没有损坏或被替换；`SHA256SUMS` 再检查包里的每个文件。两个检查都通过，才继续。

### 16.3 以当前测试镜像构建并离线回归

这次测试环境已有基础镜像：

```text
API：utide-mail-api:20261026-usage-compact-r1-test
监听：utide-mail-idle:20261026-usage-compact-r1-test
```

先按实际运行容器核对基础镜像名：

```bash
docker inspect --format '{{.Name}} image={{.Config.Image}} imageID={{.Image}}' \
  utide-mail-test-api-1 utide-mail-test-mail-idle-1
```

本次发布在测试基础镜像上各构建一个新镜像。`-t` 给新镜像命名；最后的 `.` 表示从当前已校验的发布目录读取文件。

```bash
cd /root/utide-releases/utide-mail-release-20261026-v5-r4

docker build --pull=false -f Dockerfile.backend \
  --build-arg BASE_IMAGE=utide-mail-api:20261026-usage-compact-r1-test \
  -t utide-mail-api:20261026-v5-r4-test .

docker build --pull=false -f Dockerfile.backend \
  --build-arg BASE_IMAGE=utide-mail-idle:20261026-usage-compact-r1-test \
  -t utide-mail-idle:20261026-v5-r4-test .
```

构建日志里的 `Step 2/4` 应与相应基础镜像 ID 对得上；出现 `Base differs` 时停止。`--pull=false` 表示不主动拉取基础镜像，但不代表所有构建过程一定断网。

然后用一次性容器运行程序测试，不启动 API、不连数据库或邮箱：

```bash
docker run --rm --network none \
  --workdir /opt/utide-v5 \
  -e PYTHONPATH=/app \
  --entrypoint python \
  utide-mail-api:20261026-v5-r4-test \
  run_runtime_tests.py
```

成功标准是 `success: true`、`failures: 0`、`errors: 0`。`skipped=2` 表示有两项未运行；要看真实 PostgreSQL 或邮箱，仍需单独联调。离线回归通过不代表服务已经切换。

### 16.4 数据库迁移：它做什么、为什么要备份

数据库和 Docker 镜像是两样东西：镜像装程序，数据库保存运行数据。这次 `023_mail_research_jobs` 迁移为调查进度增加两张表，让程序能记录批次和公司行的状态。它不负责上传或复制代码，不会把测试数据搬到正式库，也不应删除旧业务记录。

迁移分三步理解：

1. **备份**：给目标数据库留一份可恢复的快照。
2. **预览**：不写入，只确认数据库和迁移版本。
3. **应用**：明确加上 `--apply` 后才真正创建所需表。完成后再预览应显示 `already_applied`。

测试数据库在 `utide-dev-postgres-1`，不要误用没有 `utide_test` 的 `pg_container`。本次测试备份及迁移已完成：备份文件 `/root/utide_test-before-research-20261026.dump`，迁移状态 `already_applied`。旧 API 镜像里没有这次新增的迁移脚本，所以当时从已校验的发布目录把迁移脚本和 SQL 文件复制到 API 容器的 `/tmp`，再运行它；这只是临时放置迁移工具，不是修改正在运行的程序。下次操作可按以下完整步骤：

以下命令从 v5-r4 发布目录执行。预览后先看输出；若是 `already_applied`，跳过 `--apply`，不要整段不看结果直接粘贴执行。

```bash
cd /root/utide-releases/utide-mail-release-20261026-v5-r4

# 测试库备份。先确认文件生成且非空。
docker exec utide-dev-postgres-1 sh -c \
  'exec pg_dump -Fc -U "${POSTGRES_USER:-utide_dev}" -d utide_test' \
  > /root/utide_test-before-research-YYYYMMDD.dump
test -s /root/utide_test-before-research-YYYYMMDD.dump

# 把发布包中的迁移工具临时复制进测试 API 容器。
docker exec utide-mail-test-api-1 mkdir -p \
  /tmp/utide-mail-research-migration/scripts \
  /tmp/utide-mail-research-migration/sql
docker cp scripts/migrate_mail_research.py \
  utide-mail-test-api-1:/tmp/utide-mail-research-migration/scripts/
docker cp sql/023_mail_research_jobs.sql \
  utide-mail-test-api-1:/tmp/utide-mail-research-migration/sql/

# 先预览；应显示 database=utide_test、state=preview。
docker exec -e PYTHONPATH=/app -w /tmp/utide-mail-research-migration \
  utide-mail-test-api-1 python scripts/migrate_mail_research.py --database utide_test

# 仅在预览正确、备份文件存在后应用。
docker exec -e PYTHONPATH=/app -w /tmp/utide-mail-research-migration \
  utide-mail-test-api-1 python scripts/migrate_mail_research.py --database utide_test --apply

# 再预览一次；应显示 state=already_applied。
docker exec -e PYTHONPATH=/app -w /tmp/utide-mail-research-migration \
  utide-mail-test-api-1 python scripts/migrate_mail_research.py --database utide_test
```

正式库要单独对 `utide_crm` 备份、预览和应用，不能拿测试库备份代替。生产 PostgreSQL 容器是 `pg_container`，执行前再次核实数据库名和用户名：

```bash
cd /root/utide-releases/utide-mail-release-20261026-v5-r4

docker exec pg_container sh -c \
  'exec pg_dump -Fc -U "${POSTGRES_USER:-postgres}" -d utide_crm' \
  > /root/utide_crm-before-research-YYYYMMDD.dump
test -s /root/utide_crm-before-research-YYYYMMDD.dump

docker exec utide-mail-production-api-1 mkdir -p \
  /tmp/utide-mail-research-migration/scripts \
  /tmp/utide-mail-research-migration/sql
docker cp scripts/migrate_mail_research.py \
  utide-mail-production-api-1:/tmp/utide-mail-research-migration/scripts/
docker cp sql/023_mail_research_jobs.sql \
  utide-mail-production-api-1:/tmp/utide-mail-research-migration/sql/
docker exec -e PYTHONPATH=/app -w /tmp/utide-mail-research-migration \
  utide-mail-production-api-1 python scripts/migrate_mail_research.py --database utide_crm
docker exec -e PYTHONPATH=/app -w /tmp/utide-mail-research-migration \
  utide-mail-production-api-1 python scripts/migrate_mail_research.py --database utide_crm --apply
docker exec -e PYTHONPATH=/app -w /tmp/utide-mail-research-migration \
  utide-mail-production-api-1 python scripts/migrate_mail_research.py --database utide_crm
```

如果已经显示 `already_applied`，就不需要再执行 `--apply`。回滚程序镜像时保留新增表，不要为了回滚代码而删表。

### 16.4.1 正式业务账号受限时：使用管理员迁移

2026-10-26 实际核对：正式 API 连接 `utide_crm` 的 `utide_mail_app`；public 的 CREATE=false，版本表归 postgres 所有且应用账号无 SELECT/INSERT，父表也未授予 REFERENCES。这符合 `mail-production-rollout.md` 的受限业务账号设计。因此，上方通过正式 API 账号运行迁移的命令不适用于该部署，不再反复执行或给业务账号补全库 DDL 权限。

为本次已冻结 v5-r4 提供 [管理员执行脚本](../dist/utide-mail-research-023-production-admin.sql) 与 [文件校验和](../dist/utide-mail-research-023-production-admin.sql.sha256)。它不是新应用版本，不需要重建已通过回归的镜像。脚本仅允许 postgres 在 utide_crm 执行；保持原 023 SQL 及规范化文本校验值 `e48f9b28de18d363125e6a8a60d508fd56ca92ef7bfa4551d11f0524c4d8b2bd`，使用同一迁移锁、版本记录和单事务；不同校验值、未登记同名对象或缺少前置表时停止。

默认只做目录/版本预检并 ROLLBACK，不建表或授权。显式 apply=true 才应用原迁移并授予 `utide_mail_app` 两张新表的 SELECT/INSERT/UPDATE/DELETE；DELETE 用于已确认的调查结果保留期清理，不扩展为客户删除权限。不改业务账号角色、schema CREATE、版本表权限或其他业务表授权，也不启动定时清理。

本地已核对嵌入 SQL 与冻结包内容逐字相同、校验值一致、psql 分支平衡及写入范围；尚未在真实 PostgreSQL 执行。上传这两个文件到现有 v5-r4 发布目录，不覆盖旧发布包，然后在服务器预检：

```bash
cd /root/utide-releases/utide-mail-release-20261026-v5-r4
sha256sum -c utide-mail-research-023-production-admin.sql.sha256
docker exec -i pg_container psql -X -U postgres -d utide_crm \
  -v ON_ERROR_STOP=1 -v apply=false \
  < utide-mail-research-023-production-admin.sql
```

只有 PREVIEW_OK 且已完成本节的正式库备份/归档可读性检查后，执行：

```bash
docker exec -i pg_container psql -X -U postgres -d utide_crm \
  -v ON_ERROR_STOP=1 -v apply=true \
  < utide-mail-research-023-production-admin.sql
```

成功标准：COMMIT；版本为 023_mail_research_jobs 且校验值一致；两张新表所有者 postgres，应用账号四项读写权限均为 t。若版本已登记且校验一致则不重复建表，只核对/补齐两张新表的运行授权。此后不再用应用账号运行需要读取版本表的迁移 CLI；管理员脚本预检用于迁移验证，应用账号只检查两张新表的实际运行权限。

预检或应用失败均停止，不切换正式容器；ON_ERROR_STOP 导致连接退出时，未提交事务回滚。脚本不会回滚已经存在的成功迁移，不删除表、历史邮件或 CRM 数据。备份文件和原镜像选择配置留作回滚依据。

### 16.5 备份测试配置并切换镜像

本项目已安装的 `mail-stack.sh` 使用两份受管 Compose 配置；不要用旧的 `compose.runtime.json`，它可能切回旧运行配置。临时 Compose override 可以把容器启动到新镜像，但不会更新管理入口使用的镜像选择文件；之后运行 `mail-stack.sh up` 可能又切回旧镜像。因此部署后要用 `mail-stack.sh status` 核对 `image_matches`，并让受管配置也指向新镜像。新镜像先构建和测试，确认没有进行中的测试任务，再更改测试镜像选择文件。env、数据库、邮箱配置和数据卷不需要改动。

先看当前配置和状态：

```bash
/root/utide-intel/.private/mail-tools-v2-test-r2/mail-stack.sh check
/root/utide-intel/.private/mail-tools-v2-test-r2/mail-stack.sh status
```

备份并更新测试镜像选择文件。脚本只接受测试 API 与 mail-idle 的镜像仓库名，并要求旧标签以 `-test` 结尾；配置结构或标签不符合时会停止。备份名已存在时也会停止，避免覆盖旧备份。

```bash
set -euo pipefail
IMAGE_FILE=/root/utide-intel/.private/mail-tools-v2-test-r2/compose.v5-r1.images.json
BACKUP="/root/utide-mail-backups/compose-test-images-before-v5-r4-$(date +%Y%m%d-%H%M%S).json"
test -f "$IMAGE_FILE"
test ! -e "$BACKUP"
docker image inspect utide-mail-api:20261026-v5-r4-test >/dev/null
docker image inspect utide-mail-idle:20261026-v5-r4-test >/dev/null
cp -p "$IMAGE_FILE" "$BACKUP"

python3 - "$IMAGE_FILE" <<'PY'
import json, os, pathlib, sys
p = pathlib.Path(sys.argv[1])
data = json.loads(p.read_text())
targets = {
    "api": "utide-mail-api:20261026-v5-r4-test",
    "mail-idle": "utide-mail-idle:20261026-v5-r4-test",
}
for service, target in targets.items():
    actual = data["services"][service]["image"]
    expected_repo = "utide-mail-api" if service == "api" else "utide-mail-idle"
    if actual == target:
        print(f"{service}: 已选择 {target}")
        continue
    repo, sep, tag = actual.partition(":")
    if repo != expected_repo or not sep or not tag.endswith("-test"):
        raise SystemExit(f"停止：{service} 的当前镜像值无法确认是测试镜像：{actual}；未修改配置")
    print(f"{service}: {actual} -> {target}")
    data["services"][service]["image"] = target
tmp = p.with_name(p.name + ".v5-r4.tmp")
if tmp.exists():
    raise SystemExit("停止：临时文件已存在，请先检查")
tmp.write_text(json.dumps(data, indent=2) + "\n")
os.replace(tmp, p)
print("测试镜像选择已更新")
PY
printf 'Compose 镜像配置备份：%s\n' "$BACKUP"
```

记录的备份路径由命令打印。然后由固定管理入口重建测试 API 和监听容器。此操作会短暂重启测试邮箱服务；先确认没有进行中的测试任务：

```bash
/root/utide-intel/.private/mail-tools-v2-test-r2/mail-stack.sh check
/root/utide-intel/.private/mail-tools-v2-test-r2/mail-stack.sh up
/root/utide-intel/.private/mail-tools-v2-test-r2/mail-stack.sh status
/root/utide-intel/.private/mail-tools-v2-test-r2/mail-stack.sh logs --service mail-idle --tail 20
curl --retry 10 --retry-delay 2 --retry-connrefused --max-time 10 \
  --fail --show-error http://127.0.0.1:18001/health
```

核对实际容器镜像为 `20261026-v5-r4-test`、测试数据库仍为 `utide_test`、API 健康、监听日志正常，再做企微测试。切换命令不会部署正式环境。

如果需要回滚，恢复上述镜像选择备份，再运行 `mail-stack.sh up`：

```bash
cp -p /root/utide-mail-backups/compose-test-images-before-v5-r4-20261026.json \
  /root/utide-intel/.private/mail-tools-v2-test-r2/compose.v5-r1.images.json
/root/utide-intel/.private/mail-tools-v2-test-r2/mail-stack.sh up
/root/utide-intel/.private/mail-tools-v2-test-r2/mail-stack.sh status
```

这只回滚程序版本，不撤销数据库迁移、已保存的邮件或已产生的调查记录。测试验收通过后，正式环境也要独立备份、检查 `utide_crm` 迁移状态，再选择同版本正式镜像；不要复制测试数据库或邮箱凭据。

### 16.6 本次进度记录

- 测试库迁移：已备份并应用，复查返回 `already_applied`。
- 测试 API 与 mail-idle 新镜像：均已构建；基础镜像指纹预检通过。
- API 镜像离线回归：167 项通过，0 失败、0 错误，2 项跳过。
- 测试服务切换：已完成。API、mail-idle 容器均运行 `20261026-v5-r4-test` 镜像。
- 固定管理入口已对齐：用户回报 `check` 有效；执行 `mail-stack.sh up` 后，`status` 显示 API 与 mail-idle 均 `image_matches=true`，数据库均匹配 `utide_test`，API 的 IQS/Kimi 环境变量均为 true、API 为 `healthy`。mail-idle 没有配置 healthcheck，邮箱连接仍以 `listening` 和 `sync status=ok` 日志核实。测试业务验收现可开始。
- 共享组件检查：用户回报 CRM 插件为 `0.1.8`，`utide-company-research` 与 `utide-first-contact-email` 均为 Ready；企微 `default` 和 `production` 账号都 running，`statusIssues` 为空。
- 测试 API：状态 `healthy`，`/health` 返回 `{"status":"ok","service":"utide-crm-api"}`。
- 测试 mail-idle：启动 1 个用户；`nep` 的 INBOX 与 Sent Messages 显示 `listening`，同步显示 `status=ok`。它没有配置 Docker healthcheck，所以 `health=` 空白是正常现象；还要看邮箱监听日志。
- 正式更新进度（2026-10-26 用户回传）：管理入口 `check` 有效，API 与监听均连接 `utide_crm`，`image_matches=true`、`database_matches=true`，API healthy；原运行版本为 `20261026-usage-compact-r1-production`。
- 正式 API 镜像 `utide-mail-api:20261026-v5-r4-production` 已构建，短 ID `f7c97bd85071`；正式监听镜像 `utide-mail-idle:20261026-v5-r4-production` 已构建，短 ID `83880e557a44`。正式新镜像离线回归 167 项，0 失败、0 错误、2 项数据库集成跳过。构建成功不表示运行容器已切换。
- 用户确认测试环境没有问题，并明确授权将同一 v5-r4 发布部署正式。此为用户业务验收结论，不扩写为所有边界样例都有逐项证据；共享 CRM 插件、调查/邮件 Skill 和企微通道状态已有核对记录。
- 正式研究表迁移及限定授权已完成（2026-10-26 用户回传）：管理员预检 PREVIEW_OK/ROLLBACK，应用返回 COMMIT，版本 023_mail_research_jobs、校验值 e48f9b28de18d363125e6a8a60d508fd56ca92ef7bfa4551d11f0524c4d8b2bd；两张新表所有者 postgres，utide_mail_app 的 SELECT/INSERT/UPDATE/DELETE 均为 t。正式备份路径/检查输出未在本段单独回传，不补写已验证的备份事实。
- 正式容器切换已回传（2026-10-26）：`docker ps` 显示正式 API 与监听均运行 `20261026-v5-r4-production`，API healthy；测试两容器仍运行 `20261026-v5-r4-test`，测试 API healthy。据此确认两环境运行镜像标签已对齐到 v5-r4。切换后的受管配置 `image_matches`/`database_matches`、正式逐用户监听日志及正式机器人真实业务验收尚未回传，不能据进程运行宣称全部业务验收完成。
- 正式迁移预览阻塞（2026-10-26 用户回传）：通过 API 容器连接后，读取 `utide_mail_schema_versions` 返回 `InsufficientPrivilege`。失败发生在迁移 DDL 之前，本次未应用研究表迁移，正式容器尚未切换。下一步只读核对实际数据库角色、版本表所有者、schema CREATE 和父表 REFERENCES 权限，确认后使用具备相应权限的迁移身份；不得跳过版本校验或直接给业务账号全库管理权限。备份完成情况仍以服务器文件及检查输出为准。
- 权限定位已回传：应用角色 utide_mail_app、schema public、CREATE=false；版本表及三张父表所有者 postgres，应用账号无版本表读写及父表 REFERENCES。已使用 16.4.1 管理员路径完成迁移和两张新表限定授权；未扩大业务账号 DDL 或版本表权限。后续服务切换已由上述容器输出确认，剩余验收按实际证据回填。

### 16.7 项目里已经整理好的运维代码

这些脚本是可复用的操作工具，但每个都有明确范围，不是“对任何版本都能自动部署”的万能命令：

| 代码 | 用通俗的话说 | 使用边界 |
| --- | --- | --- |
| `scripts/build_mail_release_v5.py` | 从本地维护源码收集本次发布文件、生成校验清单和 Docker 构建文件 | 开发/打包工具；服务器上的冻结发布包不应随便重打覆盖 |
| 发布包里的 `apply_backend.py` | 检查基础镜像文件版本，再把清单内的新旧文件放到镜像 `/app` | 构建期间运行；未知版本会停下，不负责切换容器 |
| 发布包里的 `run_runtime_tests.py` | 在新镜像里运行选定的邮件业务回归 | 一次性离线检查；通过不表示服务已上线 |
| `scripts/migrate_mail_research.py` | 给指定数据库增加本次研究进度所需结构 | 需先备份；默认预览，只有加 `--apply` 才写数据库 |
| 服务器的 `mail-stack.sh` | 用已保存的 env 和两份 Compose 配置查看、启动或重启邮箱服务 | `up` 使用镜像选择配置，不负责构建镜像或升级插件 |
| `scripts/deploy_mail_release.py` | 按核对过的流程备份并发布两套环境及共享组件 | 当前脚本调用的版本选择器只支持 acceptance-v1/v2/v3；**尚不支持 v5-r4，不要用它发布本次包** |

简单记法：发布包负责“带哪些文件”，Dockerfile 负责“怎么做成镜像”，迁移脚本负责“数据库需要什么结构”，Compose/`mail-stack.sh` 负责“用哪个镜像启动哪些容器”。它们各做一段，顺序配合。

### 16.8 切换后的正确顺序

**发布门槛：先测试验收，再部署正式。** 2026-10-26 用户已确认测试没有问题并授权正式部署；正式预检与两张镜像构建、167 项离线回归已通过。下一步按下述正式库备份/迁移、镜像选择更新、容器切换及验收继续，部署状态见 16.6。下列测试验收步骤保留作为发布要求，不要求重复已经明确回传的用户确认。

1. **先核对共享组件版本。** 本包包含 CRM 插件 `0.1.8`；渠道补丁与两套工作区 Skill 也有单独安装内容。镜像切换不会更新它们。查询服务器实际状态：

   ```bash
   docker exec openclaw_20260312 openclaw plugins info utide-crm-tools
   docker exec openclaw_20260312 openclaw skills info utide-company-research --agent wecom-crm
   docker exec openclaw_20260312 openclaw channels status --json
   ```

   插件若不是 `0.1.8`，或 Skill/渠道补丁没有与发布包对齐，先按包内安装器预检和备份说明处理。插件和渠道由测试、正式机器人共用，更新会影响两边，不要在没有备份或兼容安排时直接改。

2. **用测试机器人做小范围真实验收。** 先发一个新的 2–5 家名单和明确要求，检查：名单公司与上传文件一致；调查状态能完成；每家公司最多 2 次搜索/4 页抓取；没有把旧会话公司混进来；无关结果标为待补充；调查阶段没有生成邮件、保存草稿或写 CRM。之后再单独要求生成正文，确认正文依据调查证据；只有明确要求保存时才检查测试邮箱草稿箱，并确认没有发送邮件。真实邮箱验收可能会在本人测试邮箱创建草稿，请勿使用不适合测试的收件人。

3. **记录验收证据。** 保存测试批次 ID、公司数、搜索/抓取预算结果、草稿箱核对结果和失败提示；不要把完整客户邮件、密钥或授权码贴入交接文档。任何公司串批、越预算、未经要求保存、草稿对象不唯一或写入结果不明，都先停下修复，不继续正式部署。

4. **测试通过后再准备正式环境。** 先只读核对正式容器当前镜像 ID、正式 Compose 配置和数据库名，不能用测试镜像作为正式基础镜像：

   ```bash
   docker inspect --format '{{.Name}} image={{.Config.Image}} imageID={{.Image}}' \
     utide-mail-production-api-1 utide-mail-production-mail-idle-1
   /root/utide-intel/.private/mail-tools-v2-production/mail-stack.sh check
   /root/utide-intel/.private/mail-tools-v2-production/mail-stack.sh status
   ```

   以查到的正式基础镜像为 `BASE_IMAGE`，按 16.3 同样方式构建 `20261026-v5-r4-production` 的 API 和 mail-idle 镜像，并运行同一套离线回归。基础镜像指纹不通过就停止，回本地重新整理兼容发布包。

5. **正式数据库独立备份和迁移。** 当前实际应用账号无迁移权限，应按 16.4.1 使用管理员路径，不能再直接使用应用账号的迁移 CLI。2026-10-26 已回传管理员 COMMIT、版本和两张新表限定授权成功，不重复迁移。其他部署若尚未迁移，先备份、管理员预检，再按显式 apply=true 应用；已有版本必须校验一致。不得把测试 dump 恢复到正式库。

6. **最后切换正式容器。** 先确认没有进行中的邮件/批次任务，备份正式镜像选择配置，再让正式配置指向两张 `20261026-v5-r4-production` 镜像，用正式 `mail-stack.sh check` 和 `up` 重建服务。切换后核对正式数据库仍为 `utide_crm`、API healthy、正式监听账号与文件夹显示 `listening`/同步 `status=ok`。正式镜像配置必须单独更新；不要把测试配置文件复制过去。

当前 `scripts/deploy_mail_release.py` 的版本选择器还不支持 v5-r4，因此不要用它做本次发布。测试或正式切换若要回滚，只恢复对应环境的镜像选择配置备份并运行该环境的 `mail-stack.sh up`；数据库新表保留，邮件草稿和调查记录不自动撤销。

### 16.9 正式迁移完成后的镜像切换

适用前提：用户已确认测试通过并授权正式部署；正式两张 v5-r4-production 镜像已构建，167 项回归通过；正式 023 迁移及新表运行授权已 COMMIT（见 16.6）。这是使用已有镜像切换容器，不修改 Dockerfile，不重新构建，不重复迁移或重装共享插件。

切换会短暂重启正式 API 与监听，先让正在执行的正式邮件/调查任务结束。以下只接受已记录的 usage-compact-r1-production 或目标 v5-r4-production 镜像，其他版本拒绝覆盖；仅更新正式镜像选择文件的两项 image，保留其余内容并备份旧配置。

```bash
(
set -eu
umask 077
IMAGE_FILE=/root/utide-intel/.private/mail-tools-v2-production/compose.v5-r1.images.json
BACKUP="/root/utide-mail-backups/compose-production-images-before-v5-r4-$(date +%Y%m%d-%H%M%S).json"
test -f "$IMAGE_FILE"
mkdir -p /root/utide-mail-backups
chmod 700 /root/utide-mail-backups
test ! -e "$BACKUP"
docker image inspect utide-mail-api:20261026-v5-r4-production >/dev/null
docker image inspect utide-mail-idle:20261026-v5-r4-production >/dev/null
cp -p "$IMAGE_FILE" "$BACKUP"
chmod 600 "$BACKUP"

python3 - "$IMAGE_FILE" <<'PY'
import json, os, pathlib, sys
p = pathlib.Path(sys.argv[1])
data = json.loads(p.read_text())
for service, kind in (("api", "api"), ("mail-idle", "idle")):
    target = f"utide-mail-{kind}:20261026-v5-r4-production"
    old = f"utide-mail-{kind}:20261026-usage-compact-r1-production"
    actual = data["services"][service]["image"]
    if actual not in (old, target):
        raise SystemExit(f"停止：{service} 当前镜像不是已核对的正式版本；配置未修改")
    data["services"][service]["image"] = target
tmp = p.with_name(p.name + ".v5-r4.tmp")
with tmp.open("x", encoding="utf-8") as f:
    f.write(json.dumps(data, indent=2) + "\n")
os.replace(tmp, p)
print("正式镜像选择已更新")
PY
printf '配置备份：%s\n' "$BACKUP"
)
```

记录打印的备份路径。上一步成功后，使用正式管理入口检查并切换；check 失败时不会执行 up：

```bash
(
set -e
/root/utide-intel/.private/mail-tools-v2-production/mail-stack.sh check
/root/utide-intel/.private/mail-tools-v2-production/mail-stack.sh up
)
```

然后核对：

```bash
/root/utide-intel/.private/mail-tools-v2-production/mail-stack.sh status
/root/utide-intel/.private/mail-tools-v2-production/mail-stack.sh logs --service mail-idle --tail 30
curl --retry 10 --retry-delay 2 --retry-connrefused --max-time 10 \
  --fail --show-error http://127.0.0.1:18002/health
```

两服务镜像均应为 v5-r4-production，image_matches/database_matches=true，数据库仍为 utide_crm；API healthy，监听按实际开通账号核对 listening/sync status=ok。若 API 刚启动为 starting，稍后重查 status，不重复执行迁移或 up。health 及进程状态不能代替正式机器人小样本调查/草稿验收；未验证不报告为完成。

回滚时只将本节打印的镜像选择备份恢复到正式 compose.v5-r1.images.json，再执行正式 mail-stack.sh check 和 up；保留新增调查表与已产生的邮件/调查记录。备份使用实际路径，不复制测试配置或凭据。

## 17. HTML 草稿 + Browserless 合并发布

测试和正式环境当前运行 `20261026-html-draft-r1`。旧的 v5-r5 发布说明以 v5-r4 为基线，不能直接用它切换当前环境；其中的邮件 Skill 也比 HTML 草稿更新前的版本旧。

当前合并发布包从 HTML 草稿镜像叠加 Browserless 搜索/抓取模块，不覆盖 HTML 草稿代码。先只构建和切换测试，真实验收通过后再用同一发布包更新正式。完整构建、预检、配置、切换和回滚命令见 [HTML 草稿与 Browserless 合并发布说明](mail-html-browserless-deployment-20261026.md)。

Browserless 仅在静态抓取内容不足时补抓同一页面，仍受每家公司 4 页预算约束。该增量不需要数据库迁移或重启 OpenClaw 网关。令牌只配置在服务器 API 环境，不发给 `mail-idle`，Browserless 不映射公网端口。
