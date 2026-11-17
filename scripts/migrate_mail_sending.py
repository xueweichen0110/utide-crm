"""Explicit preview/apply migration for SMTP submission records; never sends mail."""
import argparse,hashlib,json
from pathlib import Path
from app.db import get_connection
ROOT=Path(__file__).resolve().parents[1]
VERSION='025_mail_send_actions'
def migrate(conn,database,apply=False,version=VERSION):
    if version not in ('025_mail_send_actions','026_mail_send_batches'):raise ValueError('未知迁移版本')
    table='mail_send_actions' if version==VERSION else 'mail_send_batches'
    actual=conn.execute('SELECT current_database()').fetchone()[0]
    if actual!=database or actual not in {'utide_test','utide_dev','utide_crm'}:raise ValueError('数据库与显式目标不匹配')
    text=(ROOT/('sql/'+version+'.sql')).read_text(encoding='utf-8');digest=hashlib.sha256(text.encode()).hexdigest()
    if apply:conn.execute("SELECT pg_advisory_xact_lock(hashtext('utide:mail-schema'))")
    for name in ('mail_pilot_actions','utide_mail_schema_versions'):
        if not conn.execute('SELECT to_regclass(%s)',(name,)).fetchone()[0]:raise ValueError('缺少既有邮箱对象')
    row=conn.execute('SELECT checksum FROM utide_mail_schema_versions WHERE version=%s',(version,)).fetchone()
    if row:
        if row[0]!=digest:raise ValueError('迁移校验值不同，未修改')
        return {'database':actual,'state':'already_applied','version':version}
    if conn.execute('SELECT to_regclass(%s)',(table,)).fetchone()[0]:raise ValueError('发现未登记的同名表，停止')
    if not apply:return {'database':actual,'state':'preview','version':version}
    conn.execute(text)
    conn.execute('INSERT INTO utide_mail_schema_versions(version,checksum) VALUES(%s,%s)',(version,digest))
    return {'database':actual,'state':'applied','version':version}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--database',required=True);p.add_argument('--version',choices=('025_mail_send_actions','026_mail_send_batches'),default=VERSION);p.add_argument('--apply',action='store_true');a=p.parse_args()
    with get_connection() as conn:
        result=migrate(conn,a.database,a.apply,a.version)
        if not a.apply:conn.rollback()
    print(json.dumps(result,ensure_ascii=False))
