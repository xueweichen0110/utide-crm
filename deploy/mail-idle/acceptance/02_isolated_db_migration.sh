#!/usr/bin/env bash
# 批次二：在独立验证库执行 031→034、重复执行与 034 归档回滚。
# 约束：
#   - 只在新库执行；不连接、不修改 utide_test / utide_crm。
#   - 依赖结构从源库以 --schema-only 只读导出，不复制真实业务数据。
#   - 不用占位表代替真实依赖；依赖无法还原时停止并报告。
#   - 不自动 DROP 验证库；清理另列明确范围。
set -euo pipefail

DB_CONTAINER="${DB_CONTAINER:-utide-dev-postgres-1}"
PG_USER="${PG_USER:-utide_dev}"
SOURCE_DB="${SOURCE_DB:-utide_test}"
NEW_DB="${NEW_DB:-utide_roster_accept_20261117}"
PKG="${PKG:-/root/utide-intel/release-r4/utide-mail-workbench-source-20261117-r4}"
ALLOW_EXISTING_DB="${ALLOW_EXISTING_DB:-NO}"
OUT="${OUT:-/root/utide-intel/acceptance-evidence/02-isolated-$(date +%Y%m%d-%H%M%S)}"
FAILED=0

die() { echo "STOP $*" >&2; exit 1; }
step() { echo; echo "== $* =="; }

docker inspect "$DB_CONTAINER" >/dev/null 2>&1 || die "数据库容器不存在：$DB_CONTAINER"
# 兼容两种写法：PKG 指向 payload 目录，或指向包含 payload/ 的包根目录。
if [ ! -d "$PKG/sql" ] && [ -d "$PKG/payload/sql" ]; then
  PKG="$PKG/payload"
fi
[ -d "$PKG/sql" ] || die "找不到迁移目录：$PKG/sql；先核对发布包路径"
mkdir -p "$OUT"
exec > >(tee "$OUT/00-isolated.log") 2>&1
echo "OUT=$OUT"
echo "NEW_DB=$NEW_DB  SOURCE_DB=$SOURCE_DB（只读）  PKG=$PKG"

psql_src() { docker exec -i "$DB_CONTAINER" psql -U "$PG_USER" -d "$SOURCE_DB" -v ON_ERROR_STOP=1 "$@"; }
psql_sys() { docker exec -i "$DB_CONTAINER" psql -U "$PG_USER" -d postgres -v ON_ERROR_STOP=1 "$@"; }
psql_new() { docker exec -i "$DB_CONTAINER" psql -U "$PG_USER" -d "$NEW_DB" -v ON_ERROR_STOP=1 "$@"; }

step "1. 实例、角色与迁移真实依赖（只读）"
psql_sys -c 'select version();' -c 'select current_user, current_database();'
for table in agent_users customer_email_interactions; do
  schema=$(psql_src -tAc "select n.nspname from pg_class c join pg_namespace n on n.oid=c.relnamespace where c.oid=to_regclass('$table')")
  [ -n "$schema" ] || die "源库 $SOURCE_DB 缺少 $table；031 依赖该表，不能用占位表掩盖"
  echo "$table schema=$schema"
  [ "$schema" = "public" ] || die "$table 位于 schema=$schema；本脚本只按 public 导出，请先确认 schema 策略，不要用 search_path 掩盖"
done

step "2. 建立/确认独立验证库"
exists=$(psql_sys -tAc "select 1 from pg_database where datname='$NEW_DB'")
if [ "$exists" = "1" ]; then
  [ "$ALLOW_EXISTING_DB" = "YES" ] || die "验证库已存在：$NEW_DB。本次不删除；确认它是空验收库后设置 ALLOW_EXISTING_DB=YES"
  objects=$(psql_new -tAc "select count(*) from information_schema.tables where table_schema='public'")
  [ "$objects" = "0" ] || die "验证库 $NEW_DB 的 public 已有 $objects 个对象，可能不是空库；停止"
  echo "复用已存在的空验证库：$NEW_DB"
else
  can_create=$(psql_sys -tAc "select rolcreatedb from pg_roles where rolname=current_user")
  [ "$can_create" = "t" ] || die "当前角色无 CREATEDB；不要改用 $SOURCE_DB 冒充独立库。请由 DBA 创建空库 $NEW_DB 后设置 ALLOW_EXISTING_DB=YES 重跑"
  psql_sys -c "CREATE DATABASE \"$NEW_DB\""
  echo "已创建验证库：$NEW_DB"
fi
psql_new -c 'select current_database(), current_schema();'

step "3. 只读导出依赖结构闭包（不含数据）并导入验证库"
TABLES=$(docker exec "$DB_CONTAINER" psql -U "$PG_USER" -d "$SOURCE_DB" -tAc "
WITH RECURSIVE closure(oid) AS (
  SELECT oid FROM (VALUES ('public.agent_users'::regclass::oid),
                          ('public.customer_email_interactions'::regclass::oid)) v(oid)
  UNION
  SELECT c.confrelid FROM pg_constraint c JOIN closure cl ON c.conrelid=cl.oid WHERE c.contype='f'
)
SELECT string_agg(oid::regclass::text,' ' ORDER BY oid::regclass::text) FROM closure;")
[ -n "$TABLES" ] || die "无法计算依赖闭包；不要用占位表继续"
echo "依赖闭包（$SOURCE_DB，仅结构）：$TABLES"
echo "$TABLES" | tr ' ' '\n' > "$OUT/30-deps-tables.txt"
args=()
for t in $TABLES; do args+=(-t "$t"); done
docker exec "$DB_CONTAINER" pg_dump -U "$PG_USER" -d "$SOURCE_DB" --schema-only --no-owner --no-privileges \
  "${args[@]}" > "$OUT/30-deps-schema.sql"
echo "-- 结构中的外部依赖（供人工核对） --"
grep -nE 'REFERENCES|CREATE TYPE|CREATE DOMAIN|CREATE EXTENSION|TRIGGER' "$OUT/30-deps-schema.sql" || echo "未见额外依赖"
if ! psql_new < "$OUT/30-deps-schema.sql" > "$OUT/31-deps-restore.log" 2>&1; then
  echo "-- 还原失败，真实依赖如下 --"
  grep -nE 'REFERENCES|CREATE TYPE|CREATE DOMAIN|CREATE EXTENSION|TRIGGER' "$OUT/30-deps-schema.sql" || true
  tail -20 "$OUT/31-deps-restore.log" || true
  die "真实依赖结构无法在独立库还原；先报告依赖，不要用占位表或 search_path 继续（日志：$OUT/31-deps-restore.log）"
fi
echo "依赖结构已导入：$TABLES"

step "4. 执行 027 → 031 → 032"
FOLLOWUPS_SQL="${MAIL_FOLLOWUPS_SQL:-$PKG/sql/027_mail_followups.sql}"
if [ -f "$FOLLOWUPS_SQL" ]; then
  psql_new < "$FOLLOWUPS_SQL"
  echo "已执行 027：$FOLLOWUPS_SQL（031 的 mail_followups 主键重建分支会被真实覆盖）"
else
  echo "NOTE 未找到 027_mail_followups.sql（包内不含）；031 的 mail_followups 主键重建分支不会被覆盖。"
  echo "     目标库存在 mail_followups 时必须补测该分支或明确接受缺口；不要用占位表冒充。"
fi
psql_new < "$PKG/sql/031_mail_prospects.sql"
psql_new < "$PKG/sql/032_mail_prospect_advice.sql"

step "5. 合成身份与旧对象（只写验证库）"
psql_new <<'SQL'
DO $$
DECLARE
  c RECORD;
  cols TEXT[] := '{}';
  vals TEXT[] := '{}';
  pick TEXT;
  label TEXT;
BEGIN
  IF EXISTS (SELECT 1 FROM agent_users WHERE wecom_userid = 'acceptance-bot') THEN
    RETURN;
  END IF;
  FOR c IN
    SELECT column_name, udt_name, is_nullable, column_default, is_identity, is_generated
    FROM information_schema.columns
    WHERE table_schema = current_schema() AND table_name = 'agent_users'
    ORDER BY ordinal_position
  LOOP
    IF c.column_name = 'wecom_userid' THEN
      cols := array_append(cols, quote_ident(c.column_name));
      vals := array_append(vals, quote_literal('acceptance-bot'));
      CONTINUE;
    END IF;
    CONTINUE WHEN c.is_generated = 'ALWAYS';
    IF c.is_identity = 'YES' OR c.column_default IS NOT NULL THEN
      cols := array_append(cols, quote_ident(c.column_name));
      vals := array_append(vals, 'DEFAULT');
      CONTINUE;
    END IF;
    IF c.is_nullable = 'YES' THEN
      cols := array_append(cols, quote_ident(c.column_name));
      vals := array_append(vals, 'NULL');
      CONTINUE;
    END IF;
    label := NULL;
    SELECT e.enumlabel INTO label
    FROM pg_type t JOIN pg_enum e ON e.enumtypid = t.oid
    WHERE t.typname = c.udt_name
    ORDER BY e.enumsortorder
    LIMIT 1;
    pick := CASE
      WHEN label IS NOT NULL THEN quote_literal(label)
      WHEN c.udt_name IN ('text', 'varchar', 'bpchar', 'name') THEN quote_literal('acceptance')
      WHEN c.udt_name IN ('timestamptz', 'timestamp', 'date') THEN 'now()'
      WHEN c.udt_name = 'bool' THEN 'false'
      WHEN c.udt_name IN ('int2', 'int4', 'int8', 'numeric', 'float4', 'float8') THEN '0'
      WHEN c.udt_name IN ('json', 'jsonb') THEN quote_literal('{}') || '::' || c.udt_name
      WHEN c.udt_name = 'uuid' THEN 'gen_random_uuid()'
      ELSE NULL
    END;
    IF pick IS NULL THEN
      RAISE EXCEPTION '合成身份失败：agent_users.% 类型 % 且无默认值，请人工提供合成值',
        c.column_name, c.udt_name;
    END IF;
    cols := array_append(cols, quote_ident(c.column_name));
    vals := array_append(vals, pick);
  END LOOP;
  EXECUTE format('INSERT INTO agent_users (%s) VALUES (%s)',
                 array_to_string(cols, ','), array_to_string(vals, ','));
END $$;

INSERT INTO mail_prospects
  (prospect_code, company_name, company_key, created_by, source_id, source_ref, processing_status)
VALUES ('MP-LEGACY-0001', 'Legacy Acceptance Co', 'legacyacceptanceco', 'acceptance-bot',
        'FDA', 'legacy', '待触达')
ON CONFLICT (company_key) DO NOTHING;

INSERT INTO mail_prospect_contacts (prospect_id, contact_name, email)
SELECT id, 'Legacy Contact', 'legacy@example.test'
FROM mail_prospects WHERE prospect_code = 'MP-LEGACY-0001'
ON CONFLICT DO NOTHING;
SQL

step "6. 执行 033 → 034 preflight → 034 → verify"
psql_new < "$PKG/sql/033_mail_prospect_sources.sql"
psql_new < "$PKG/deploy/mail-idle/preflight-034-mail-import-rosters.sql"
psql_new < "$PKG/sql/034_mail_import_rosters.sql"
psql_new < "$PKG/deploy/mail-idle/verify-034-mail-import-rosters.sql"

expect() {
  local label=$1 sql=$2 want=$3 got
  got=$(psql_new -tAc "$sql")
  if [ "$got" = "$want" ]; then
    echo "OK   $label = $got"
  else
    echo "FAIL $label = $got（期望 $want）"
    FAILED=1
  fi
}
expect "旧对象保留" "select count(*) from mail_prospects where prospect_code='MP-LEGACY-0001'" 1
expect "FDA 回填来源" "select count(*) from mail_prospect_sources s join mail_prospects p on p.id=s.prospect_id where p.prospect_code='MP-LEGACY-0001' and s.source_id='fda'" 1
expect "extended_data 列" "select count(*) from information_schema.columns where table_schema=current_schema() and table_name='mail_prospects' and column_name='extended_data'" 1
expect "导入批次表" "select count(*) from information_schema.tables where table_schema=current_schema() and table_name='mail_import_batches'" 1
expect "逐行结果表" "select count(*) from information_schema.tables where table_schema=current_schema() and table_name='mail_import_rows'" 1
expect "预览约束含 import_roster" "select count(*) from pg_constraint where conrelid=to_regclass('mail_prospect_previews') and pg_get_constraintdef(oid) like '%import_roster%'" 1
[ "$FAILED" -eq 0 ] || die "首次迁移后检查未通过；停止，不继续重复执行或回滚"

step "7. 重复执行（幂等）"
before_sources=$(psql_new -tAc 'select count(*) from mail_prospect_sources')
before_prospects=$(psql_new -tAc 'select count(*) from mail_prospects')
for f in 031_mail_prospects 032_mail_prospect_advice 033_mail_prospect_sources 034_mail_import_rosters; do
  echo "-- $f"
  psql_new < "$PKG/sql/$f.sql"
done
psql_new < "$PKG/deploy/mail-idle/verify-034-mail-import-rosters.sql"
after_sources=$(psql_new -tAc 'select count(*) from mail_prospect_sources')
after_prospects=$(psql_new -tAc 'select count(*) from mail_prospects')
[ "$before_sources" = "$after_sources" ] || die "重复执行后来源数变化：$before_sources → $after_sources"
[ "$before_prospects" = "$after_prospects" ] || die "重复执行后对象数变化：$before_prospects → $after_prospects"
echo "OK   重复执行无新增：sources=$after_sources prospects=$after_prospects"

step "8. 034 归档回滚（保留批次、逐行结果与扩展资料）"
psql_new -v confirm_import_archive=YES \
  < "$PKG/deploy/mail-idle/rollback-034-mail-import-rosters.sql"
expect "批次归档表" "select count(*) from information_schema.tables where table_schema=current_schema() and table_name='mail_import_batches_archived_20261117'" 1
expect "逐行归档表" "select count(*) from information_schema.tables where table_schema=current_schema() and table_name='mail_import_rows_archived_20261117'" 1
expect "旧对象仍在" "select count(*) from mail_prospects where prospect_code='MP-LEGACY-0001'" 1
expect "旧来源仍在" "select count(*) from mail_prospect_sources s join mail_prospects p on p.id=s.prospect_id where p.prospect_code='MP-LEGACY-0001'" 1
expect "extended_data 仍在" "select count(*) from information_schema.columns where table_schema=current_schema() and table_name='mail_prospects' and column_name='extended_data'" 1
[ "$FAILED" -eq 0 ] || die "归档回滚后检查未通过"

step "完成"
echo "证据目录：$OUT"
echo "验证库：$NEW_DB（未删除；清理需另行明确授权）"
echo "回传：00-isolated.log、30-deps-schema.sql 中的依赖清单、31-deps-restore.log（若有）、"
echo "      首次迁移与重复执行的 OK/FAIL 行、归档回滚后的查询结果。"
echo "说明：本脚本只写 $NEW_DB；$SOURCE_DB 仅执行只读查询与 pg_dump --schema-only。"
