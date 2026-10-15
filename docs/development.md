# 共同开发环境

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

```sh
docker compose -f compose.dev.yml config --quiet
docker compose -f compose.dev.yml up -d --build --wait
docker compose -f compose.dev.yml exec api python scripts/check_dev.py
docker compose -f compose.dev.yml exec -e UTIDE_ALLOW_DB_TESTS=1 api python -m unittest discover -s tests -p test_access_api_postgres.py -v
```

API 健康地址为 http://127.0.0.1:18000/health，数据库宿主机端口为 15432。普通浏览器请求受保护的 /api 接口会因未签名被拒绝，这是预期行为。数据库用户名、密码和桥接密钥均为仓库中的公开开发测试值，不得用于生产。

`dev/init.sql` 在空开发数据卷首次初始化时执行，建立当前客户查询、联系人、销售录入与权限测试所需的表和模拟数据。`dev-sales-a` 和 `dev-sales-b` 分别拥有 Synthetic Alpha 和 Synthetic Beta。AI 客户池仅提供查询与归属测试用的最小结构；完整筛选、情报和邮件业务所需结构尚待与真实数据库核对。这个文件不是生产迁移。

集成测试在独立临时 schema 中写入合成数据，完成后删除该 schema；须显式允许执行且数据库名以 `_dev` 或 `_test` 结尾。不要把环境变量改成生产连接。开发容器设置 `PYTHON_DOTENV_DISABLED=1`，不读取仓库 .env。

## 日常修改与排错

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

## 当前验证状态（2026-10-15）

Windows 原生依赖安装和离线测试已执行，详细结果见 [对齐记录](openclaw-alignment-audit.md)。当前机器没有 Docker 命令，开发镜像构建、SQL 初始化、Compose 健康检查与 PostgreSQL 集成测试仍待在 Docker 开发机执行。
