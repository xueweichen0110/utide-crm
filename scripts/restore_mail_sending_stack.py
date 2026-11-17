"""Restore one recorded stack backup; refuse unknown files or later manual changes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from scripts.mail_operations import paths

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--environment',required=True,choices=('test','production'))
    p.add_argument('--backup',required=True);p.add_argument('--project-root',default='/root/utide-intel');a=p.parse_args()
    folder=Path(a.backup).resolve();receipt=json.loads((folder/'receipt.json').read_text());loc=paths(a.project_root,a.environment)
    if set(receipt)!={'env','managed','images'}:raise ValueError('Unknown backup scope')
    plan={}
    digest=lambda value:hashlib.sha256(value).hexdigest()
    for key,entry in receipt.items():
        target=loc[key]
        if target.is_symlink() or target.resolve()!=Path(entry['path']).resolve():raise ValueError('Wrong environment or unsafe path')
        before=(folder/key).read_bytes()
        if digest(before)!=entry['before']:raise ValueError('Backup checksum mismatch')
        if digest(target.read_bytes()) not in (entry['before'],entry['after']):raise ValueError('Later manual changes detected; unchanged')
        plan[target]=before
    for target,data in plan.items():
        temp=target.with_name(target.name+'.smtp-restore.tmp')
        with temp.open('xb') as stream:stream.write(data)
        os.chmod(temp,0o600);temp.replace(target)
    print('Recorded stack restored; containers not restarted. Run the selected mail stack up.')

if __name__=='__main__':main()
