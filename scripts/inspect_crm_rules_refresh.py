"""Read-only refresh preflight for OpenClaw; never open session SQLite or secrets."""
import argparse,hashlib,json
from pathlib import Path

def inspect(runtime,workspace,config,agent):
    runtime=Path(runtime);workspace=Path(workspace)
    cfg=json.loads(Path(config).read_text(encoding='utf-8'))
    entries=cfg.get('agents',{}).get('entries',cfg.get('agents',{}).get('list',[]))
    if isinstance(entries,dict):selected=entries.get(agent,{})
    else:selected=next((x for x in entries if x.get('id')==agent),{})
    result={'runtime_version':json.loads((runtime/'package.json').read_text())['version'],
            'agent':agent,'workspace_exists':workspace.is_dir(),
            'skills_watch':cfg.get('skills',{}).get('load',{}).get('watch',True),
            'context_injection':selected.get('contextInjection',cfg.get('agents',{}).get('defaults',{}).get('contextInjection','always')),
            'native_sources':{},'published_version':None}
    for pattern,marker in [('bootstrap-cache-*.mjs','refreshing each turn'),('refresh-state-*.mjs','shouldRefreshSnapshotForVersion'),('session-snapshot-*.mjs','existingSnapshot'),('refresh-*.mjs','watchEnabled')]:
        for file in (runtime/'dist').glob(pattern):
            content=file.read_bytes()
            if marker.encode() in content:result['native_sources'][file.name]=hashlib.sha256(content).hexdigest()
    release=workspace/'CRM_RULES_RELEASE.json'
    if release.is_file():
        manifest=json.loads(release.read_text(encoding='utf-8'))
        result['published_version']=manifest.get('version')
        result['release_files_match']=set(manifest.get('files',{}))=={'AGENTS.md','skills/utide-lead-customer-management/SKILL.md'} and all((workspace/name).is_file() and hashlib.sha256((workspace/name).read_bytes()).hexdigest()==digest for name,digest in manifest.get('files',{}).items() if name in ('AGENTS.md','skills/utide-lead-customer-management/SKILL.md'))
    result['runtime_adoption']='unverified: inspect two existing sessions next-turn trajectory; published hashes are not adoption proof'
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('runtime','workspace','config','agent'):parser.add_argument('--'+name,required=True)
    args=parser.parse_args();print(json.dumps(inspect(args.runtime,args.workspace,args.config,args.agent),ensure_ascii=False,indent=2))
if __name__=='__main__':main()
