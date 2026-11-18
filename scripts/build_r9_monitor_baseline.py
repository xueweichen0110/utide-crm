"""Review-specific small patch, leaving the original r9 archive immutable."""
import hashlib,json
from pathlib import Path
from scripts.build_mail_html_browserless_release import archive_files
from scripts.build_unified_mail_package import archive_bytes
ROOT=Path(__file__).resolve().parents[1]
NAME='utide-r9-monitor-baseline-20261102-r1'
BEFORE='e77aab73f42761a18e347d1654e0eb0f6e798d71a2e5e972b6f73b1b23ab1117'
AFTER='ca251c0237e2bd2660784f0044750bb10ce0708f6b2e9ed954a85d160c795f82'

def payload():
    old=archive_files(ROOT/'outputs/utide-unified-20261031-r9.tar.gz')
    before=old['monitor-baselines.json'];parsed=json.loads(before)
    parsed['accepted']=sorted(set(parsed['accepted'])|{BEFORE,AFTER})
    after=json.dumps(parsed,indent=2).encode()
    sums=''.join((hashlib.sha256(after).hexdigest() if name=='monitor-baselines.json' else digest)+'  '+name+'\n' for digest,name in (line.split('  ',1) for line in old['SHA256SUMS'].decode().splitlines())).encode()
    files={'apply.py':(ROOT/'scripts/apply_r9_monitor_baseline.py').read_bytes(),
           'monitor-baselines.json':after,'release-SHA256SUMS':sums,'original-release-SHA256SUMS':old['SHA256SUMS']}
    entries={}
    for name,data,source in [('monitor-baselines.json',after,'monitor-baselines.json'),('SHA256SUMS',sums,'release-SHA256SUMS')]:
        entries[name]={'accepted':[hashlib.sha256(old[name]).hexdigest(),hashlib.sha256(data).hexdigest()],'after':hashlib.sha256(data).hexdigest(),'source':source}
    files['PATCH.json']=json.dumps({'release':'utide-unified-20261031-r9','files':entries,'review_archive_sha256':'f13f6ae4c1e326e1f3b8ae378e8d1e338c9f653745c2961acf1f5a0ba4811f5a','reviewed_change':'one existing onPartialReply progress callback; preserved','server_monitor_before':BEFORE,'server_monitor_after':AFTER},indent=2).encode()
    files['README.md']=b"Reviewed r9 monitor baseline metadata patch. Preview/apply with apply.py --release-dir /root/utide-releases/utide-unified-20261031-r9. Apply requires --apply --backup-root /root/utide-mail-backups. This does not modify the live channel or restart services. Re-run r9 SHA256SUMS and scripts.install_unified_channel preview afterward. Original r9 tar.gz stays unchanged."
    files['SHA256SUMS']=''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n' for name,data in sorted(files.items())).encode()
    return files
if __name__=='__main__':
    files=payload();output=ROOT/'outputs'/(NAME+'.tar.gz')
    with output.open('xb') as stream:stream.write(archive_bytes({NAME+'/'+name:data for name,data in files.items()}))
    digest=hashlib.sha256(output.read_bytes()).hexdigest();Path(str(output)+'.sha256').write_text(digest+'  '+output.name+'\n',encoding='ascii')
    print(str(output));print(digest)
