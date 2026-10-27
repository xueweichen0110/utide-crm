"""Build a psql-only, exact-target rehearsal package; never contains production credentials."""
import hashlib
from pathlib import Path
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[1]
RELEASE='utide-mail-rehearsal-20261021-v1'
VERSION='020_mail_production_upgrade'


def payload():
    ddl=(ROOT/'sql/020_mail_production_upgrade.sql').read_text(encoding='utf-8')
    digest=hashlib.sha256(ddl.encode()).hexdigest()
    before=r'''\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path = public, pg_catalog;
SET LOCAL lock_timeout = '2s';
SET LOCAL statement_timeout = '60s';
DO $$ BEGIN
 IF current_database() <> 'utide_mail_rehearsal' THEN
   RAISE EXCEPTION '仅允许utide_mail_rehearsal，未改正式库';
 END IF;
END $$;
SELECT pg_advisory_xact_lock(hashtext('utide:mail-schema'));
SELECT set_config('utide.mail_rehearsal','on',true);
CREATE TEMP TABLE mail_upgrade_baseline(name text PRIMARY KEY, rows bigint, max_id bigint) ON COMMIT DROP;
DO $$ DECLARE n text; r bigint; h bigint; BEGIN
 FOREACH n IN ARRAY ARRAY['agent_users','customers','contacts','customer_candidates','lead_screening_results','customer_email_interactions','outreach_email_events'] LOOP
   IF n='agent_users' THEN
     EXECUTE format('SELECT count(*), NULL::bigint FROM %I',n) INTO r,h;
   ELSE
     EXECUTE format('SELECT count(*), max(id) FROM %I',n) INTO r,h;
   END IF;
   INSERT INTO mail_upgrade_baseline VALUES(n,r,h);
 END LOOP;
END $$;
CREATE TABLE IF NOT EXISTS utide_mail_schema_versions(
 version text PRIMARY KEY, checksum text NOT NULL, applied_at timestamptz NOT NULL DEFAULT now());
'''
    before+=f"""DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM utide_mail_schema_versions WHERE version='{VERSION}' AND checksum<>'{digest}') THEN
   RAISE EXCEPTION '迁移校验值不同，已停止';
 END IF;
END $$;
SELECT EXISTS(SELECT 1 FROM utide_mail_schema_versions WHERE version='{VERSION}') AS already_applied
\\gset
\\if :already_applied
\\echo '020 already applied; verifying'
\\else
"""
    after=f"\nINSERT INTO utide_mail_schema_versions(version,checksum) VALUES('{VERSION}','{digest}');\n\\endif\n"
    after+=r'''DO $$ DECLARE b record; n bigint; h bigint; t text; BEGIN
 FOR b IN SELECT * FROM mail_upgrade_baseline LOOP
   IF b.name='agent_users' THEN
     EXECUTE format('SELECT count(*), NULL::bigint FROM %I',b.name) INTO n,h;
   ELSE
     EXECUTE format('SELECT count(*), max(id) FROM %I',b.name) INTO n,h;
   END IF;
   IF n IS DISTINCT FROM b.rows OR h IS DISTINCT FROM b.max_id THEN
     RAISE EXCEPTION '原表行数或最大ID变化: %',b.name;
   END IF;
 END LOOP;
 FOREACH t IN ARRAY ARRAY['user_resource_permissions','access_request_nonces','resource_access_audit','mail_pilot_sync','mail_pilot_actions','leads','lead_contacts','lead_conversions','mail_batches','mail_batch_items'] LOOP
   IF to_regclass('public.'||t) IS NULL THEN RAISE EXCEPTION '缺少升级对象: %',t; END IF;
 END LOOP;
 IF NOT EXISTS(SELECT 1 FROM pg_class WHERE oid=to_regclass('public.mail_pilot_messages') AND relkind='v') THEN
   RAISE EXCEPTION '邮件视图未建立';
 END IF;
 IF NOT EXISTS(SELECT 1 FROM pg_constraint WHERE conrelid='public.customer_email_interactions'::regclass AND conname='customer_email_interactions_message_id_key') THEN
   RAISE EXCEPTION '原全局Message-ID约束未保留';
 END IF;
END $$;
SELECT name AS preserved_table, rows AS preserved_rows, max_id FROM mail_upgrade_baseline ORDER BY name;
SELECT current_database() AS database, version, checksum FROM utide_mail_schema_versions WHERE version='020_mail_production_upgrade';
COMMIT;
'''
    files={'rehearsal-apply.sql':(before+ddl+after).encode(),
           'sql/020_mail_production_upgrade.sql':ddl.encode(),
           'README.md':f'''# 正式升级的副本演练包

本包只允许utide_mail_rehearsal，不能用于utide_crm或utide_test。
020源SQL校验值：{digest}。不运行021，不删除原Message-ID唯一约束。
保留旧表数据，不插入账号/权限/邮箱凭据，不启动后台任务。
每次事务内核对原表行数和最大ID、关键对象及原邮件约束，错误回滚全部DDL。
相同校验值可重复验证，不同值拒绝；版本表也在事务内建立。

上传到/root并解压：

```sh
cd /root
sha256sum -c {RELEASE}.tar.gz.sha256
tar -xzf {RELEASE}.tar.gz -C /root/utide-releases
cd /root/utide-releases/{RELEASE}
sha256sum -c SHA256SUMS
docker exec -i pg_container sh -c 'exec psql -X -P pager=off -U "${{POSTGRES_USER:-postgres}}" -d utide_mail_rehearsal -v ON_ERROR_STOP=1' < rehearsal-apply.sql
```

回传完整输出，预期COMMIT且目标库为utide_mail_rehearsal。
本包已做本地目标守卫和内容检查，真实PG演练尚待执行；不能算正式已升级。
不需要停止测试服务或正式业务服务；只对已隔离且没有应用连接的副本执行。
演练成功也不要直接对正式库运行此文件。正式执行入口、最小权限账号、业务权限、入口路由、真实附件/草稿仍需后续安排。
'''.encode()}
    files['SHA256SUMS']=''.join(f'{hashlib.sha256(v).hexdigest()}  {k}\n' for k,v in sorted(files.items())).encode()
    return files


if __name__=='__main__':
    files=payload()
    output=ROOT/'dist'/(RELEASE+'.tar.gz')
    data=archive_bytes({RELEASE+'/'+k:v for k,v in files.items()})
    with output.open('xb') as f: f.write(data)
    with output.with_name(output.name+'.sha256').open('x',encoding='ascii') as f:
        f.write(f'{hashlib.sha256(data).hexdigest()}  {output.name}\n')
    print(output.name,len(files),'files; sha256',hashlib.sha256(data).hexdigest())
