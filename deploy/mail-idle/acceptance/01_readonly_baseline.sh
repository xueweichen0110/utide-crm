#!/usr/bin/env bash
# 批次一：服务器只读基线采集。
# 只读：不重启容器、不改环境变量、不写数据库、不动共享网关。
# 凭证只输出 <set>/<unset>，不回显任何值。
set -euo pipefail

API_CONTAINER="${API_CONTAINER:-utide-mail-test-api-1}"
GATEWAY_CONTAINER="${GATEWAY_CONTAINER:-openclaw_20260312}"
DB_CONTAINER="${DB_CONTAINER:-utide-dev-postgres-1}"
PG_USER="${PG_USER:-utide_dev}"
OUT="${OUT:-/root/utide-intel/acceptance-evidence/01-baseline-$(date +%Y%m%d-%H%M%S)}"

die() { echo "STOP $*" >&2; exit 1; }
step() { echo; echo "== $* =="; }

docker inspect "$API_CONTAINER" >/dev/null 2>&1 || die "API 容器不存在：$API_CONTAINER"
mkdir -p "$OUT"
exec > >(tee "$OUT/00-baseline.log") 2>&1

echo "OUT=$OUT"
echo "范围：只读基线；不部署、不迁移、不重启、不更新插件。"

step "1. Docker 版本与 API 容器"
docker version --format 'server={{.Server.Version}}'
docker inspect -f 'name={{.Name}} image={{.Config.Image}} image_id={{.Image}} status={{.State.Status}} restarts={{.RestartCount}}' "$API_CONTAINER"
docker inspect -f 'project={{index .Config.Labels "com.docker.compose.project"}} service={{index .Config.Labels "com.docker.compose.service"}} config_files={{index .Config.Labels "com.docker.compose.project.config_files"}} workdir={{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$API_CONTAINER" || true
docker inspect -f '{{json .Mounts}}' "$API_CONTAINER" | tee "$OUT/10-mounts.json"
docker inspect -f '{{json .NetworkSettings.Networks}}' "$API_CONTAINER" | tee "$OUT/11-networks.json"
docker inspect "$API_CONTAINER" > "$OUT/12-container-inspect.json"

step "2. 同一 compose 项目的其它服务（监听器/调度器/网关）"
PROJECT=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$API_CONTAINER")
[ -n "$PROJECT" ] || die "无法从容器标签取得 compose 项目名；不要继续猜测服务范围"
docker ps -a --filter "label=com.docker.compose.project=$PROJECT" \
  --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Command}}' | tee "$OUT/20-project-containers.txt"
while IFS= read -r name; do
  echo "-- $name"
  docker exec "$name" sh -lc 'env | grep -E "^(DB_NAME|DB_HOST|DB_PORT|DB_USER|POSTGRES_DB|POSTGRES_USER|DATABASE_URL|UTIDE_DB)" | sed "s/=.*/=<set>/"' \
    || echo "   SKIP 无法读取环境（可能不是应用容器）"
done < <(docker ps --filter "label=com.docker.compose.project=$PROJECT" --format '{{.Names}}') \
  | tee "$OUT/21-service-db-env.txt"

step "2b. 各服务实际入口（监听器/调度器/空闲任务）"
for name in $(docker ps --filter "label=com.docker.compose.project=$PROJECT" --format '{{.Names}}'); do
  docker inspect -f 'name={{.Name}} image={{.Config.Image}} cmd={{json .Config.Cmd}}' "$name"
done | tee "$OUT/22-service-commands.txt"

step "2c. 实际 compose 文件与镜像固定方式（只列文件名与 image 行）"
CONFIG_FILES=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.config_files"}}' "$API_CONTAINER")
echo "$CONFIG_FILES" | tr ',' '\n' | tee "$OUT/23-compose-files.txt"
while IFS= read -r cfg; do
  [ -n "$cfg" ] || continue
  if [ ! -f "$cfg" ]; then
    echo "missing $cfg"
    continue
  fi
  case "$cfg" in
    *.json) grep -oE '"image"[[:space:]]*:[[:space:]]*"[^"]*"' "$cfg" | sort -u ;;
    *) grep -nE '^[[:space:]]*image:' "$cfg" ;;
  esac
done < <(echo "$CONFIG_FILES" | tr ',' '\n') | tee "$OUT/24-compose-images.txt"

step "3. /app 是镜像内容还是挂载"
docker exec "$API_CONTAINER" sh -lc 'grep -E " /app " /proc/mounts || echo "no /app mount (image content)"'
docker exec "$API_CONTAINER" sh -lc 'ls -la /app | head -40' | tee "$OUT/30-app-listing.txt"

step "4. 运行源码指纹"
for f in app/api.py app/mail/prospects.py app/mail/crm_projection.py app/mail/roster_import.py \
         app/mail/xlsx_reader.py app/document_files.py scheduler_service.py; do
  docker exec "$API_CONTAINER" sh -lc "if [ -f /app/$f ]; then sha256sum /app/$f; else echo 'absent $f'; fi"
done | tee "$OUT/31-source-sha.txt"
docker exec "$API_CONTAINER" python -c 'import sys;print(sys.version)' | tee "$OUT/32-python.txt"

step "4b. 宿主机源码指纹（判断与运行镜像是否一致，决定构建基线）"
HOST_SRC="${HOST_SRC:-/root/utide-intel}"
for f in app/api.py app/mail/prospects.py app/mail/roster_import.py app/mail/xlsx_reader.py scheduler_service.py; do
  if [ -f "$HOST_SRC/$f" ]; then sha256sum "$HOST_SRC/$f"; else echo "absent host $f"; fi
done | tee "$OUT/33-host-source-sha.txt"

step "5. 关键配置是否设置（只显示 presence）"
docker exec "$API_CONTAINER" env | cut -d= -f1 | sort > "$OUT/40-env-keys.txt"
for key in UTIDE_MAIL_CRM_LAYOUT UTIDE_MAIL_CRM_USERS UTIDE_MAIL_CRM_EXTRA_FIELD_IDS_JSON \
           UTIDE_MAIL_CRM_SYNC_ENABLED UTIDE_MAIL_WORKBENCH_SYNC_ENABLED \
           UTIDE_MAIL_CRM_DOC_ID UTIDE_MAIL_CRM_SHEET_ID; do
  if grep -qx "$key" "$OUT/40-env-keys.txt"; then echo "$key=<set>"; else echo "$key=<unset>"; fi
done | tee "$OUT/41-config-presence.txt"

step "6. API 实际连接的库（隐去口令类字段）"
docker exec "$API_CONTAINER" python -c "from app.db import DB_CONFIG as c; print({k: v for k, v in c.items() if not any(t in k.lower() for t in ('pass', 'secret', 'key', 'token'))})" \
  | tee "$OUT/42-db-config.txt" || echo "SKIP 读取 DB_CONFIG 失败，需人工核对"

step "7. 数据库实例与库清单（只读）"
if docker inspect "$DB_CONTAINER" >/dev/null 2>&1; then
  docker inspect -f 'name={{.Name}} image={{.Config.Image}} image_id={{.Image}} status={{.State.Status}}' "$DB_CONTAINER"
  docker exec "$DB_CONTAINER" psql -U "$PG_USER" -d postgres -tAc \
    "select datname from pg_database where not datistemplate order by 1" | tee "$OUT/70-databases.txt"
else
  echo "SKIP 数据库容器不存在：$DB_CONTAINER" | tee "$OUT/70-databases.txt"
fi

step "8. 插件实际版本与文件指纹（只读，不更新）"
if docker inspect "$GATEWAY_CONTAINER" >/dev/null 2>&1; then
  docker exec "$GATEWAY_CONTAINER" openclaw plugins info utide-crm-tools | tee "$OUT/50-plugin-info.txt"
  docker exec "$GATEWAY_CONTAINER" sh -lc 'grep -m1 "\"version\"" /root/.openclaw/extensions/utide-crm-tools/package.json; sha256sum /root/.openclaw/extensions/utide-crm-tools/dist/index.js' \
    | tee "$OUT/51-plugin-sha.txt"
else
  echo "SKIP 网关容器不存在：$GATEWAY_CONTAINER" | tee "$OUT/51-plugin-sha.txt"
fi

step "9. 智能表格实际字段（field_id / field_title / field_type）"
if docker exec "$API_CONTAINER" python -c "
import json, os
from app.wecom_client import list_smartsheet_fields
fields = list_smartsheet_fields(
    corp_id=os.environ['WECOM_CORP_ID'],
    corp_secret=os.environ['WECOM_SMARTSHEET_CORP_SECRET'],
    doc_id=os.environ['UTIDE_MAIL_CRM_DOC_ID'],
    sheet_id=os.environ['UTIDE_MAIL_CRM_SHEET_ID'])
print(json.dumps([{k: f.get(k) for k in ('field_id', 'field_title', 'field_type')} for f in fields],
                 ensure_ascii=False, indent=1))
" > "$OUT/60-smartsheet-fields.json"; then
  echo "字段清单已写入 $OUT/60-smartsheet-fields.json"
else
  echo "SKIP 字段清单读取失败：核对 WECOM_CORP_ID / WECOM_SMARTSHEET_CORP_SECRET / UTIDE_MAIL_CRM_DOC_ID / UTIDE_MAIL_CRM_SHEET_ID 是否在容器内设置" \
    | tee "$OUT/60-smartsheet-fields.json"
fi

step "完成"
echo "证据目录：$OUT"
echo "请回传：00-baseline.log、10-mounts.json、20-project-containers.txt、21-service-db-env.txt、"
echo "        31-source-sha.txt、41-config-presence.txt、42-db-config.txt、70-databases.txt、"
echo "        50/51 插件证据、60-smartsheet-fields.json。"
echo "注意：以上均为只读证据；本脚本未改变任何运行状态。"
