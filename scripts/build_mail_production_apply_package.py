"""Package exactly the 020 SQL proven in the 2026-10-21 rehearsal, with a production-only wrapper."""
import hashlib
from scripts.build_mail_rehearsal_package import payload as rehearsal_payload
from scripts.build_unified_mail_package import archive_bytes,ROOT

RELEASE='utide-mail-production-apply-20261021-v1'
REHEARSED='8ceaca830fa1f18c0100ea79cd2597e625e50552b1a9ba73ffdc5249c18236c5'


def payload():
    source=rehearsal_payload()
    ddl=source['sql/020_mail_production_upgrade.sql']
    if hashlib.sha256(ddl).hexdigest()!=REHEARSED:
        raise ValueError('020与服务器已通过的演练校验值不同，停止打包')
    wrapper=source['rehearsal-apply.sql'].decode()
    old="IF current_database() <> 'utide_mail_rehearsal' THEN"
    assert wrapper.count(old)==1
    wrapper=wrapper.replace(old,"IF current_database() <> 'utide_crm' THEN")
    wrapper=wrapper.replace('仅允许utide_mail_rehearsal，未改正式库','正式入口只允许utide_crm')
    wrapper=wrapper.replace("set_config('utide.mail_rehearsal','on',true)","set_config('utide.mail_rehearsal','off',true)")
    files={'production-apply.sql':wrapper.encode(),'sql/020_mail_production_upgrade.sql':ddl,
           'README.md':f'''# 已演练的020正式执行包

仅限utide_crm。020源SQL与演练库应用版本完全一致，SHA256为{REHEARSED}。
已在服务器副本验证原7表行数/最大ID保留和重复执行跳过。本包只调整包装入口的目标库守卫，源DDL不变。
不执行021、不删除Message-ID唯一约束、不新增人员或业务权限、不复制测试数据、不启动服务。

先暂停使用正式库的写入任务并保存其原运行状态，刷新正式库备份；nep测试API/监听和开发PG不停。
上传校验解压后，按当前对话给出的窗口命令执行production-apply.sql；不要在仍有未知写入任务时盲目运行。
单事务执行，锁等待2秒/每条语句60秒；错误自动回滚，禁止清库重试。原行数变化也拒绝提交。
相同版本可重复核验，不同版本摘要拒绝；脚本不会自动修改已发布版本。
表结构提交后不应启动旧版写入程序；后续先部署最小权限角色及QiGang独立服务，再逐项验收。
恢复原程序之前核对Message-ID可空等结构兼容性；不要通过DROP新表回退已产生的新业务数据。

注意：本包完成结构升级，不等于机器人上传、询盘草稿、专用DB权限及正式入口已经验收。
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
    print(output.name,'sha256',hashlib.sha256(data).hexdigest())
