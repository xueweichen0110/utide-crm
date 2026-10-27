# 共同开发环境

服务器已经启动开发容器后的日常操作（检查状态、上传更新、重建API、邮件/权限PG测试、日志、停止与恢复），见[邮箱服务器测试指南：已部署开发环境](mail-server-test-guide.md#已部署开发环境日常使用与更新)。当前已确认基础服务Healthy，但服务器镜像缺少新版邮件文件，需按该节补齐并重建后验收；此开发栈未运行OpenClaw Gateway或接入真实邮箱。

两位开发者各自克隆同一仓库、运行独立开发栈，通过 Git 分支和评审合并代码。开发数据只使用合成客户；服务器现网与企微智能表格保留原状。

## 版本与交付边界

| 项目 | 约定 |
|---|---|
| Python | 3.12；依赖在 requirements.txt / requirements-dev.txt |
| Node | 24.19.0，见 .node-version |
| OpenClaw SDK | 2026.9.5，由插件 package-lock.json 固定 |
| PostgreSQL | 16；开发数据库名 utide_dev |
| 默认进程 | API、PostgreSQL；不启动 bot、scheduler、邮箱配置服务 |
| 检查入口 | python scripts/check_dev.py |

Docker 的 Python/PostgreSQL 镜像使用版本系列标签，尚未固定 digest；首次两机验证后记录共同采用的镜像 digest。现网中文 OpenClaw 镜像的加载结果独立验收。本地测试不需要运行 OpenClaw Gateway 或真实企微账号。

## 首次启动（推荐 Docker Compose）

安装 Git 和支持 Linux 容器的 Docker / Docker Compose，进入仓库根目录。Windows 使用 Docker Desktop 的 Linux 容器模式。无需复制生产 .env。

先运行`docker version`确认服务端可连接；Windows仅安装命令还不够，需启动Docker Desktop并等待引擎就绪。dev/bridge.key被Git忽略，首次克隆/上传后由开发者创建开发专用值；已有文件不要覆盖。在Linux服务器项目目录执行：

Ubuntu服务器若docker可用而`docker compose version`报unknown command，说明Compose插件尚未就绪。用户当前Docker版本为Ubuntu发行包29.1.3；优先使用同源Ubuntu的docker-compose-v2包，不重装Docker或盲目混用官方CE仓库。执行apt-get update、apt-get install docker-compose-v2，查看安装计划；若涉及升级/卸载现有Docker或containerd，先交维护者确认，不使用自动确认掩盖依赖变更。安装后先检查docker compose version，再继续配置校验。Ubuntu包说明：https://packages.ubuntu.com/noble/docker-compose-v2。

```sh
if [ ! -e dev/bridge.key ]; then
  (umask 077; printf '%s\n' 'utide-development-only-bridge-key' > dev/bridge.key)
fi
```

Windows PowerShell对应命令：

```powershell
if (!(Test-Path dev/bridge.key)) {
    Set-Content -LiteralPath dev/bridge.key -Value 'utide-development-only-bridge-key' -Encoding ascii
}
```

这只是公开的开发测试值，不得用于连接真实OpenClaw或生产API。若dev/bridge.key已被误建为目录，先由维护者核对修复，不直接递归清理。首次构建需要拉取镜像和依赖，受服务器网络条件影响。

```sh
docker compose -f compose.dev.yml config --quiet
docker compose -f compose.dev.yml up -d --build --wait
docker compose -f compose.dev.yml exec api python scripts/check_dev.py
docker compose -f compose.dev.yml exec -e UTIDE_ALLOW_DB_TESTS=1 api python -m unittest discover -s tests -p test_access_api_postgres.py -v

docker compose -f compose.dev.yml exec -e UTIDE_ALLOW_DB_TESTS=1 api python -m unittest discover -s tests -p test_mail_pilot_postgres.py -v
```

API 健康地址为 http://127.0.0.1:18000/health，数据库宿主机端口为 15432。普通浏览器请求受保护的 /api 接口会因未签名被拒绝，这是预期行为。数据库用户名、密码和桥接密钥均为仓库中的公开开发测试值，不得用于生产。

若dev运行在服务器上，127.0.0.1指服务器，不是个人电脑；服务器终端可用curl http://127.0.0.1:18000/health，远程浏览器访问需SSH隧道，不必将开发端口开放到公网。此环境不提供销售聊天网页、不启动邮箱绑定页或真实OpenClaw；它用于开发和数据库自动化测试。真实企微/测试邮箱联调使用 [服务器测试指南](mail-server-test-guide.md) 的单独配置，不把dev网络接入现网或复制生产密钥。

`dev/init.sql` 在空开发数据卷首次初始化时执行，建立客户查询、联系人、销售录入、权限与邮箱试验所需的表和模拟数据。`dev-sales-a` 和 `dev-sales-b` 分别拥有 Synthetic Alpha 和 Synthetic Beta；邮件互动表由dev/customer_email_interactions.sql按用户DDL建立，016扩展它并增加两张表及一个兼容视图，默认不开启真实邮箱。完整筛选、情报及现网结构仍须核对，这些dev文件不是生产迁移。邮箱联调见 [邮箱试验说明](mail-pilot.md)。

集成测试在独立临时 schema 中写入合成数据，完成后删除该 schema；须显式允许执行且数据库名以 `_dev` 或 `_test` 结尾。不要把环境变量改成生产连接。开发容器设置 `PYTHON_DOTENV_DISABLED=1`，不读取仓库 .env。

## 日常修改与排错

### Docker Hub不通、ECR可达时

用户已在服务器成功拉取public.ecr.aws/docker/library/node:24.19.0-bookworm-slim，回传digest为sha256:a9f5f7c91a432850b2a8a7797adf5eadb6c733ceed61167806cee7ea7fbc29df。该证据仅证明这一个镜像/标签的拉取成功，Python/Postgres及完整构建仍待验证。

dev/Dockerfile现支持NODE_IMAGE/PYTHON_IMAGE构建参数，默认仍为原Docker Hub地址；可选compose.dev.ecr.yml将开发所需镜像切到Docker发布在ECR Public的官方镜像。上传对应版本的compose.dev.yml、compose.dev.ecr.yml和dev/Dockerfile，保留服务器私有配置。然后在服务器依次执行：

```sh
cd /root/utide-intel
docker pull public.ecr.aws/docker/library/python:3.12-slim-bookworm
docker pull public.ecr.aws/docker/library/postgres:16
docker compose -f compose.dev.yml -f compose.dev.ecr.yml config --quiet
docker compose -f compose.dev.yml -f compose.dev.ecr.yml build api
docker compose -f compose.dev.yml -f compose.dev.ecr.yml up -d --no-build --pull never --wait
docker compose -f compose.dev.yml -f compose.dev.ecr.yml ps
```

任一步报错先停止并核对该步，不继续执行后面的启动。先单独构建API、预拉PG，再用--no-build --pull never启动，可避免对开发API镜像名误发起远端拉取。构建内pip/npm仍需可达，不代表所有依赖问题已解决。合并配置已静态校验，不代表实际build/up已通过。后续重建同样带上两个-f文件，否则会回到默认Docker Hub来源。

ECR为本次构建选择，不修改全局镜像源/DNS、不重启或替换现有pg_container。官方来源参考：https://www.docker.com/press-release/docker-official-images-available-amazon-elastic-container-registry/。

### Docker Hub超时时的离线镜像路径

用户服务器已出现registry-1.docker.io:443连接超时；curl同样超时，hosts未见docker.io固定映射。已观察到两次DNS结果不同，尚未证明解析正确或错误；不能直接断言DNS污染。补装Buildx不能解决仓库网络超时。交给维护者核查DNS/出口/可信代理或企业镜像仓库，不盲目换陌生公共镜像源，也不为排查直接重启正在运行现有业务的Docker。

可先在能正常拉镜像的开发机完成整套dev镜像构建，再导入服务器，无需服务器拉取基础镜像或构建依赖。API已固定开发专用镜像名utide-crm-dev:local。源代码、镜像及宿主机挂载的SQL应为同一版本。

先在目标服务器运行uname -m：x86_64对应linux/amd64，aarch64对应linux/arm64。下面仅以目标为linux/amd64举例，其他架构必须替换，不能直接从Apple Silicon导出本机arm64镜像给x86服务器。

在能联网的开发机构建（仓库根目录）：

```sh
docker build --platform linux/amd64 -f dev/Dockerfile -t utide-crm-dev:local .
docker pull --platform linux/amd64 postgres:16
docker image save -o utide-dev-images.tar utide-crm-dev:local postgres:16
```

这里应构建完整API镜像，包含Python/Node依赖；只导入node/python基础镜像，服务器后续仍可能在pip/npm阶段联网失败。构建机也需满足Docker Buildx等构建要求；构建后先执行开发测试。多架构镜像存储应由维护者核对归档包含的目标架构。

将镜像归档及匹配版本代码上传至服务器，校验传输完整性，准备开发专用dev/bridge.key后执行：

```sh
cd /root/utide-intel
docker image load -i utide-dev-images.tar
docker compose -f compose.dev.yml config --quiet
docker compose -f compose.dev.yml up -d --no-build --pull never --wait
docker compose -f compose.dev.yml ps
```

该启动方式不构建、不拉镜像；若缺镜像会直接失败，不回退到网络。它不导入数据库数据卷、不升级现有pg_container镜像运行实例，不改变现有OpenClaw/Nginx网络。API和PG仍使用独立dev数据卷及本机端口；宿主机SQL/目录挂载、磁盘空间和子网仍须满足开发环境要求。Docker save/load参考：https://docs.docker.com/reference/cli/docker/image/save/。

容器采用构建时的源码快照。改代码后重建 API，再运行检查：

```sh
docker compose -f compose.dev.yml up -d --build --wait api
docker compose -f compose.dev.yml exec api python scripts/check_dev.py
docker compose -f compose.dev.yml logs --tail 80 api postgres
docker compose -f compose.dev.yml down
```

`down` 保留开发数据卷。修改初始化 SQL 不会自动更新已有数据卷；需要重建数据时先确认只涉及 `utide-dev` 开发卷，再决定清理。不要将本开发文件与生产 docker-compose.yml 合并使用。

同一电脑同时运行两个副本时，分别指定 Compose `-p` 项目名，并设置不同的 `UTIDE_DEV_API_PORT`、`UTIDE_DEV_DB_PORT`、`UTIDE_DEV_SUBNET`；所有后续命令沿用该项目名。不同电脑可直接使用默认值。默认子网 172.30.75.0/24，如与本机 VPN 冲突则选用空闲私网段。

## Windows 原生离线检查

尚未安装 Docker 时，可先执行以下 PowerShell 命令。Python 3.12 和 Node 24.19.0 需已安装并加入 PATH。

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
npm ci --ignore-scripts
npm --prefix utide-crm-tools ci --ignore-scripts
.venv/Scripts/python.exe scripts/check_dev.py
```

检查脚本禁用 .env 读取，运行模拟测试、TypeScript 编译和插件元数据构建/校验，不调用真实数据库或邮箱。它不会代替 PostgreSQL 集成测试。已有 `run_dev.py` 会启动调度任务，不作为新工程师的默认启动入口。

## 两人协作约定

1. 每项需求开独立分支（如 `codex/bridge-config`）；使用同一 Git 远程仓库和锁文件。
2. 提交前运行统一检查；涉及 SQL、API 数据读写时，追加开发库集成测试。
3. PR 写清业务行为变化、验证结果及迁移影响。由另一人评审后合并；不要直接修改服务器容器内源码。
4. .env、.private、邮箱授权和真实客户导出不进入 Git；开发配置只含占位符或明确的合成测试值。
5. 联调环境通过后再准备部署包。部署记录包含 Git commit、插件版本、镜像 digest 和配置变更；真实数据同步方向确认前，不执行表格导入或覆盖。

## 当前验证状态（2026-10-16）

Windows原生离线检查已执行，最近29项邮箱/API测试和21项插件测试通过，详见邮箱交接记录。Docker命令现已安装，但本机引擎未运行；开发Compose静态校验通过，镜像构建、SQL初始化、容器健康检查与PostgreSQL集成仍待Docker开发机实际运行，不能算已通过。服务器Docker运行状态由用户回传，不能代替本仓库新开发栈启动验收。
