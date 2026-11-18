#!/usr/bin/env bash
# 只读核查：不切换镜像、不重启、不写库、不改配置、不导出客户数据、不打印凭证值。
# 用途：四文件守卫候选发布前，确认正式基线未变化。
# 用法：cd /root && bash 01_readonly_production.sh
#       UTIDE_PROD_API_CONTAINER=<实际容器名> bash 01_readonly_production.sh
set -euo pipefail

API="${UTIDE_PROD_API_CONTAINER:-utide-mail-production-api-1}"
OUT="${UTIDE_PROD_AUDIT_DIR:-/root/prod-baseline-$(date +%Y%m%d-%H%M%S)}"
mkdir -p "$OUT"

fail() { echo "STOP: $*" | tee -a "$OUT/00-meta.txt" >&2; exit 1; }

echo "audit_dir=$OUT" > "$OUT/00-meta.txt"
echo "api_container=$API" >> "$OUT/00-meta.txt"

docker inspect "$API" > /dev/null 2>&1 || fail "容器不存在：$API。请先 docker ps -a 查实际名称，不要猜。"

# 1. 身份与镜像完整 ID
docker inspect -f 'name={{.Name}} container_id={{.Id}} image={{.Config.Image}} image_id={{.Image}} status={{.State.Status}} restart={{.HostConfig.RestartPolicy.Name}} working_dir={{.Config.WorkingDir}}' "$API" | tee "$OUT/01-identity.txt"
docker inspect -f 'project={{index .Config.Labels "com.docker.compose.project"}} service={{index .Config.Labels "com.docker.compose.service"}} config_files={{index .Config.Labels "com.docker.compose.project.config_files"}} workdir={{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$API" | tee "$OUT/02-compose.txt"

IMG=$(docker inspect -f '{{.Config.Image}}' "$API")
docker image inspect "$IMG" --format 'id={{.Id}} tags={{.RepoTags}} digests={{.RepoDigests}} created={{.Created}}' | tee "$OUT/03-image.txt"

# 2. 挂载（判断 /app 是否来自宿主机）
docker inspect -f '{{range .Mounts}}{{println .Type "|" .Source " -> " .Destination " | rw=" .RW}}{{end}}' "$API" | tee "$OUT/04-mounts.txt"

# 3. 镜像外改动与源码指纹
#    扫描范围与 scripts/collect_runtime_baseline.py 的 SOURCE_DIRS 一致：
#    app scripts modules sql database tests，排除 __pycache__/.git/node_modules。
#    只扫 app+scripts 的 *.py 会得到 133，比基线少 56，属口径差异不是环境变化。
docker diff "$API" > "$OUT/10-docker-diff.txt" || fail "docker diff 失败"
grep -E '^[AC] /app/' "$OUT/10-docker-diff.txt" > "$OUT/11-app-diff.txt" || true
docker exec "$API" sh -c 'cd /app && for d in app scripts modules sql database tests; do [ -d "$d" ] && find "$d" -type f ! -path "*/__pycache__/*" ! -path "*/.git/*" ! -path "*/node_modules/*" -print0; done | xargs -0 -r sha256sum | sort -k2' > "$OUT/12-src-sha.txt" || fail "源码指纹采集失败"
echo "src_files=$(wc -l < "$OUT/12-src-sha.txt")" | tee "$OUT/13-src-count.txt"

# 4. 六个正式运行热修 + 四个待替换文件（替换前应等于 guard before）
cat > "$OUT/14-expected.tsv" <<'EXPECTED'
app/api.py	37237ddaab18a1c7e53d961a398148fd32c4a6c398173b6e77b24daed1cad5cd	hotfix
app/crm/activity_update.py	82d9f5ef7484df4bd3b390136243a17e951edb6994cdf7dc558ea7802ecb09dd	hotfix
app/crm/batch.py	45ed19e7e6f4781846053dbb00ed87210b08d30cb2cd6be42a50894ecb20bf4b	hotfix
app/crm/identity_review.py	a44c1a39ac0ee1c46b1035afab9bbfd863730633d8c76f4fe4eca935fbb4cc3e	hotfix
app/crm/operations.py	b359a544b22ba3ea21d93422cf13292bdfe23eb12d393b4ef409130e81d9f46c	hotfix
app/leads/store.py	87a1857d3bdf58677c1b3851b3cb516f4fcee3c8143787c9800588e06b5785bc	hotfix
app/mail/pilot.py	42657ea19c8641e7836b4ba4cdf34d03d2b88180a38b0cc4ced4640f43063a91	guard_before
app/mail/store.py	5ab696c6831b6b343313910f21fd78d57dc8bc70c3e305407051e5df6e78e759	guard_before
app/mail/batch.py	42b5962beaa90ee706f6427df0075025eb1ed657f2ed4bcf9124628efcea992c	guard_before
app/document_files.py	fe43b229e43961b325bf5cb2ce7f1732aebfd178e1bc9459154d7f121c747363	guard_before
EXPECTED

: > "$OUT/15-fingerprint-check.txt"
bad=0
while IFS=$'\t' read -r path want kind; do
  got=$(awk -v p="$path" '$2==p {print $1}' "$OUT/12-src-sha.txt" | head -1)
  if [ -z "$got" ]; then
    echo "MISSING  $kind  $path" >> "$OUT/15-fingerprint-check.txt"; bad=1
  elif [ "$got" = "$want" ]; then
    echo "OK       $kind  $path" >> "$OUT/15-fingerprint-check.txt"
  else
    echo "CHANGED  $kind  $path  got=$got want=$want" >> "$OUT/15-fingerprint-check.txt"; bad=1
  fi
done < "$OUT/14-expected.tsv"
cat "$OUT/15-fingerprint-check.txt"

# 5. 同项目容器与进程（镜像无 ps，用 /proc 读 cmdline）
PROJ=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$API")
if [ -n "$PROJ" ]; then
  docker ps -a --filter "label=com.docker.compose.project=$PROJ" \
    --format '{{.Names}}|{{.Image}}|{{.Status}}|{{.Label "com.docker.compose.service"}}' | sort | tee "$OUT/20-project-containers.txt"
else
  docker ps -a --format '{{.Names}}|{{.Image}}|{{.Status}}|{{.Label "com.docker.compose.project"}}' | sort | tee "$OUT/20-project-containers.txt"
fi
docker exec "$API" sh -c 'for p in /proc/[0-9]*; do printf "%s " "${p#/proc/}"; tr "\0" " " < "$p/cmdline" 2>/dev/null; echo; done' > "$OUT/21-api-processes.txt" 2>&1 || true
cat "$OUT/21-api-processes.txt"

# 6. 配置存在性（只判有无，不输出值）
docker exec "$API" sh -c 'for k in UTIDE_MAIL_SEND_ENABLED UTIDE_MAIL_CRM_SYNC_ENABLED UTIDE_MAIL_WORKBENCH_SYNC_ENABLED UTIDE_MAIL_CRM_LAYOUT UTIDE_MAIL_CRM_USERS UTIDE_MAIL_CRM_DOC_ID UTIDE_MAIL_CRM_SHEET_ID UTIDE_MAIL_CRM_EXTRA_FIELD_IDS_JSON UTIDE_MAIL_PROSPECT_SOURCE_ALIASES_JSON WECOM_CORP_ID WECOM_SMARTSHEET_CORP_SECRET DB_HOST DB_NAME DB_USER; do if [ -n "$(printenv "$k" 2>/dev/null)" ]; then echo "$k=<set>"; else echo "$k=unset"; fi; done' | tee "$OUT/30-config-presence.txt"
docker exec "$API" sh -c 'echo DB_NAME=$(printenv DB_NAME); echo UTIDE_MAIL_SEND_ENABLED=$(printenv UTIDE_MAIL_SEND_ENABLED); echo UTIDE_MAIL_CRM_SYNC_ENABLED=$(printenv UTIDE_MAIL_CRM_SYNC_ENABLED)' | tee "$OUT/31-config-values.txt"

# 7. 数据库与迁移对象（psycopg3 连接级 read_only；单条无权限只记录不中断）
docker exec -i "$API" python - <<'PY' > "$OUT/40-db-readonly.txt" 2>&1 || fail "数据库只读查询失败，见 $OUT/40-db-readonly.txt"
from app.db import get_connection

objs = ['mail_followups', 'mail_prospects', 'mail_prospect_contacts', 'mail_prospect_links',
        'mail_prospect_advice', 'mail_prospect_sources', 'mail_import_batches',
        'mail_import_rows', 'mail_pilot_actions', 'mail_batches', 'mail_batch_items']


def safe(fn, label):
    try:
        return fn()
    except Exception as exc:
        print('%s_error %s: %s' % (label, type(exc).__name__, exc))
        return None


conn = get_connection()
try:
    conn.read_only = True
    print('database', conn.execute('SELECT current_database(), current_user').fetchone())
    print('server_version', conn.execute('SELECT current_setting(%s)', ('server_version',)).fetchone())
    for n in objs:
        print('object', n, conn.execute('SELECT to_regclass(%s)', ('public.' + n,)).fetchone()[0])
    for n in ['mail_pilot_actions', 'mail_batches', 'mail_batch_items', 'mail_followups']:
        if conn.execute('SELECT to_regclass(%s)', ('public.' + n,)).fetchone()[0] is None:
            print('skip_columns', n)
            continue
        cols = safe(lambda n=n: conn.execute("""SELECT column_name,data_type,is_nullable,column_default
                                                 FROM information_schema.columns
                                                 WHERE table_schema='public' AND table_name=%s
                                                 ORDER BY ordinal_position""", (n,)).fetchall(), 'columns_' + n)
        print('columns', n, cols)
        cons = safe(lambda n=n: conn.execute("""SELECT conname,contype,pg_get_constraintdef(oid)
                                                 FROM pg_constraint WHERE conrelid=to_regclass(%s)
                                                 ORDER BY conname""", ('public.' + n,)).fetchall(), 'constraints_' + n)
        print('constraints', n, cons)
    print('versions_rows', safe(lambda: conn.execute('SELECT * FROM utide_mail_schema_versions ORDER BY 1').fetchall(), 'versions'))
finally:
    conn.rollback()
    conn.close()
PY
cat "$OUT/40-db-readonly.txt"

# 8. 候选替换前调用点兼容（只读 grep，不执行）
{
  echo '--- identity_verified in api.py ---'
  docker exec "$API" sh -c 'grep -n "identity_verified" /app/app/api.py || true'
  echo '--- pilot calls in api.py ---'
  docker exec "$API" sh -c 'grep -nE "pilot\.(confirm|save_reviewed)\(" /app/app/api.py || true'
  echo '--- document parse calls in api.py ---'
  docker exec "$API" sh -c 'grep -nE "\.parse\(" /app/app/api.py || true'
  echo '--- other importers of the 4 files ---'
  docker exec "$API" sh -c 'grep -rln "app.mail.pilot\|app.mail.batch\|app.mail.store\|app.document_files" /app/app /app/scripts 2>/dev/null || true'
} | tee "$OUT/50-callsites.txt"

# 9. 证据自带校验
( cd "$OUT" && sha256sum ./*.txt ./*.tsv > SHA256SUMS )
echo "evidence_sha256sums=$OUT/SHA256SUMS" | tee -a "$OUT/00-meta.txt"

if [ "$bad" -ne 0 ]; then
  echo "RESULT=FINGERPRINT_MISMATCH 详见 $OUT/15-fingerprint-check.txt" | tee -a "$OUT/00-meta.txt"
  exit 2
fi
echo "RESULT=FINGERPRINT_OK" | tee -a "$OUT/00-meta.txt"
echo "回传：$OUT 下的 01、02、03、04、11、12、13、15、20、21、30、31、40、50 与 SHA256SUMS"
