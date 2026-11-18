"""Build a new, allowlisted delta; never overwrite historical releases."""
import hashlib
import json
from pathlib import Path
from scripts.build_mail_html_browserless_release import archive_files,apply_script
from scripts.build_unified_mail_package import archive_bytes

ROOT=Path(__file__).resolve().parents[1]
NAME='utide-mail-conversation-20261031-r1'
def normal(data):return data.replace(b'\r\r\n',b'\n').replace(b'\r\n',b'\n')
def digest(data):return hashlib.sha256(normal(data)).hexdigest()

def payload():
    baselines=[]
    for name in ('utide-mail-sending-20261030-r1.tar.gz','utide-mail-smtp-plain-20261030-r2.tar.gz',
                 'utide-mail-draft-presence-20261030-r3.tar.gz','utide-mail-release-20261026-v5-r4.tar.gz'):
        target=ROOT/'dist'/name
        if hashlib.sha256(target.read_bytes()).hexdigest()!=Path(str(target)+'.sha256').read_text().split()[0]:raise ValueError('Baseline checksum mismatch')
        baselines.append(archive_files(target))
    files={};manifest={}
    for name in ('app/mail/batch.py','app/mail/sending.py','app/mail/sending_batch.py','app/mail/quality.py'):
        data=normal((ROOT/name).read_bytes());files[name]=data
        accepted=sorted({digest(b[name]) for b in baselines if name in b})
        if not accepted and name!='app/mail/quality.py':raise ValueError('Known backend baseline missing: '+name)
        manifest[name]={'before':accepted[0] if accepted else None,'after':digest(data),'accepted':accepted}
    files['backend-manifest.json']=json.dumps(manifest,indent=2).encode()
    files['apply_backend.py']=apply_script()
    files['Dockerfile.backend']=b'ARG BASE_IMAGE\nFROM ${BASE_IMAGE}\nCOPY . /opt/utide-mail-conversation/\nRUN python /opt/utide-mail-conversation/apply_backend.py --root /app --image-build\n'
    # Retain the frozen release's synthetic test dependencies, refresh changed tests.
    files.update({n:d for n,d in baselines[0].items() if n.startswith('tests/')})
    for name in ('test_mail_batch','test_mail_auto_save','test_mail_sending','test_mail_sending_batch'):
        source='tests/'+name+'.py';files[source]=normal((ROOT/source).read_bytes())
    for name in ('scripts/install_mail_conversation.py','scripts/install_mail_conversation_workspace.py',
                 'scripts/patch_wecom_ui.py','modules/wecom_entry/tools/patch_channel.py',
                 'modules/wecom_entry/runtime/entry.mjs','modules/wecom_entry/runtime/conversation-channel.mjs',
                 'modules/wecom_entry/runtime/save-grant.mjs','modules/wecom_entry/runtime/save-intent.mjs',
                 'modules/wecom_entry/runtime/AGENTS.fragment.md','utide-crm-tools/conversation.mjs',
                 'utide-crm-tools/save-grant.mjs','tests/test_conversation.mjs','tests/test_conversation_patch.py',
                 'tests/fixtures/conversation-dispatch.mjs','modules/wecom_entry/tests/test_patch.py'):
        files[name]=normal((ROOT/name).read_bytes())
    files['scripts/__init__.py']=b''
    workspace={}
    pairs={'AGENTS.md':'modules/wecom_entry/runtime/AGENTS.fragment.md',
        'skills/utide-first-contact-email/references/sales-workflow.md':
        'openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/references/sales-workflow.md'}
    for target,source in pairs.items():
        data=normal((ROOT/source).read_bytes());files[source]=data
        accepted=set()
        for baseline in baselines:
            for name in (source,'AGENTS.fragment.md' if target=='AGENTS.md' else source):
                if name in baseline:accepted.add(hashlib.sha256(normal(baseline[name]).strip()).hexdigest())
        # Accept the exact pre-change local managed rules (only the two new rules removed).
        if target=='AGENTS.md':
            prefixes=tuple(value.encode() for value in ('- 企微交互只用','- 邮件生成统一由'))
            old=b'\n'.join(line for line in data.split(b'\n') if not line.startswith(prefixes))
            accepted.add(hashlib.sha256(old.strip()).hexdigest())
        else:
            accepted.add('7c564ce406f4ad843a294d1b2aacd9dd84bbb1f686b65d757ea344ab637cf5ad')
        workspace[target]={'source':source,'after':hashlib.sha256(data.strip()).hexdigest(),'accepted':sorted(accepted)}
    files['workspace-manifest.json']=json.dumps(workspace,indent=2).encode()
    plugin=ROOT/'utide-crm-tools';meta=json.loads((plugin/'package.json').read_text(encoding='utf-8'))
    if meta['version']!='0.1.11' or b'question_action' not in (plugin/'dist/index.js').read_bytes():raise ValueError('Compile plugin 0.1.11 first')
    members={}
    for name in ['package.json',*meta['files']]:
        path=plugin/name
        for item in (path.rglob('*') if path.is_dir() else [path]):
            if item.is_file():members['package/'+item.relative_to(plugin).as_posix()]=item.read_bytes()
    files['utide-crm-tools-0.1.11.tgz']=archive_bytes(members)
    files['README.md']=normal((ROOT/'docs/mail-conversation-deploy-20261031.md').read_bytes())
    files['DESIGN.md']=normal((ROOT/'docs/mail-conversation-scope-20261031.md').read_bytes())
    files['SHA256SUMS']=''.join(hashlib.sha256(d).hexdigest()+'  '+n+'\n' for n,d in sorted(files.items())).encode()
    return files

if __name__=='__main__':
    files=payload();out=ROOT/'outputs'/(NAME+'.tar.gz');out.parent.mkdir(parents=True,exist_ok=True)
    with out.open('xb') as stream:stream.write(archive_bytes({NAME+'/'+n:d for n,d in files.items()}))
    Path(str(out)+'.sha256').write_text(hashlib.sha256(out.read_bytes()).hexdigest()+'  '+out.name+'\n',encoding='ascii')
    print(out)
