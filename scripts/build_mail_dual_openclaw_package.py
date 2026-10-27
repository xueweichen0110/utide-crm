"""Freeze the dual-account bridge adapter. No runtime configs or secrets."""
import hashlib
import json
from pathlib import Path
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[1]
VERSION=json.loads((ROOT/'utide-crm-tools/package.json').read_text())['version']
RELEASE='utide-mail-dual-openclaw-plugin-'+VERSION


def payload():
    files={}
    for name in ('scripts/patch_wecom_mail_batch.py','scripts/patch_wecom_ui.py',
                 'openclaw-handoff/channel-ui/utide-mail-batch.mjs',
                 'openclaw-handoff/channel-ui/utide-wecom-ui.mjs',
                 'utide-crm-tools/bridge-routing.mjs'):
        files[name]=(ROOT/name).read_bytes()
    plugin={}
    for name in ('package.json','openclaw.plugin.json','bridge-routing.mjs','bridge-routing.d.mts',
                 'dist/index.js','dist/index.d.ts','save-grant.mjs','save-grant.d.mts','README.md','DEPLOYMENT-NOTES.zh-CN.md'):
        plugin['package/'+name]=(ROOT/'utide-crm-tools'/name).read_bytes()
    for name in ('package.json','openclaw.plugin.json'):
        assert json.loads(plugin['package/'+name])['version']==VERSION
    assert b'resolveBridge' in plugin['package/dist/index.js']
    files[f'plugin/openclaw-plugin-utide-crm-tools-{VERSION}.tgz']=archive_bytes(plugin)
    files['README.md']=(ROOT/'docs/mail-dual-openclaw.md').read_bytes()
    files['RELEASE.json']=(json.dumps(dict(release=RELEASE,plugin_version=VERSION,
        supported_wecom='2026.7.2',activates_production=False,changes_database=False,
        server_acceptance=False),indent=2)+'\n').encode()
    files['SHA256SUMS']=''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n'
        for name,data in sorted(files.items())).encode()
    return files


def build():
    files=payload()
    content=archive_bytes({RELEASE+'/'+name:data for name,data in files.items()})
    output=ROOT/'dist'/(RELEASE+'.tar.gz')
    with output.open('xb') as stream: stream.write(content)
    digest=hashlib.sha256(content).hexdigest()
    with output.with_name(output.name+'.sha256').open('x',encoding='ascii') as stream:
        stream.write(f'{digest}  {output.name}\n')
    print(json.dumps(dict(path=str(output),files=len(files),sha256=digest),ensure_ascii=False))


if __name__=='__main__':build()
