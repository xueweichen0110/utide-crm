"""Preview or install backed-up management wrappers; never restart or modify service config."""
import argparse
from datetime import datetime,timezone
import os
from pathlib import Path
import shlex
import shutil
import sys

try:
    from scripts import mail_operations as ops
except ImportError:
    import mail_operations as ops


def preflight(root,environment):
    ops.load_config(ops.paths(root,environment),environment)


def install(root,environments,apply,backup_root):
    root=Path(root).resolve()
    source=Path(__file__).with_name('mail_operations.py').read_bytes()
    plan={}
    for environment in environments:
        preflight(root,environment)
        directory=ops.paths(root,environment)['directory']
        runner=directory/'mail-stack-v5.py'
        wrapper=directory/'mail-stack.sh'
        command=['python3',str(runner),'--environment',environment,'--project-root',str(root)]
        text='#!/bin/sh\n# UTIDE_MANAGED_MAIL_V5\nset -eu\nexec '+shlex.join(command)+' "$@"\n'
        for path,data,mode in ((runner,source,0o600),(wrapper,text.encode(),0o700)):
            if path.is_symlink() or not path.resolve().is_relative_to(root):raise ValueError('Unsafe management path')
            if not path.exists() or path.read_bytes()!=data:plan[path]=(data,mode)
    if not plan:print('Management entry already up to date; no changes.');return
    if not apply:print('Both selected environment configurations validated; preview only.');return
    if not backup_root:raise ValueError('Backup directory required')
    backup=Path(backup_root)/('mail-operations-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    backup.mkdir(parents=True,mode=0o700)
    for path in plan:
        if path.exists():
            dest=backup/path.relative_to(root);dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(path,dest);os.chmod(dest,0o600)
    for path,(data,mode) in plan.items():
        path.write_bytes(data);os.chmod(path,mode)
    print('Management entry installed; no containers or configurations changed. Backup: '+str(backup))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-root',default='/root/utide-intel')
    parser.add_argument('--environment',choices=['test','production','both'],default='both')
    parser.add_argument('--apply',action='store_true');parser.add_argument('--backup-root')
    args=parser.parse_args()
    try:
        environments=['test','production'] if args.environment=='both' else [args.environment]
        install(args.project_root,environments,args.apply,args.backup_root)
        return 0
    except (ValueError,OSError,KeyError,TypeError,ops.subprocess.SubprocessError):
        print('Installation stopped; inspect configuration and paths. Secrets suppressed.');return 1


if __name__=='__main__':raise SystemExit(main())
