"""Build, preflight, or apply the API+channel release; never sends or starts sync."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time


KIT = Path(__file__).resolve().parent
GATEWAY = 'openclaw_20260312'
REMOTE = '/tmp/utide-mail-alignment-20261118-r1'


def run(*args):
    subprocess.run([str(arg) for arg in args], check=True)


def verify():
    for line in (KIT / 'SHA256SUMS').read_text().splitlines():
        expected, relative = line.split('  ', 1)
        path = (KIT / relative).resolve()
        assert path.is_relative_to(KIT.resolve()), 'Invalid package path'
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, 'Checksum failed: ' + relative


def stage_channel():
    # mkdir + docker cp directory contents; no live installation in this step.
    run('docker', 'exec', GATEWAY, 'mkdir', '-p', REMOTE)
    run('docker', 'cp', str(KIT / 'channel') + '/.', GATEWAY + ':' + REMOTE)


def channel(mode):
    run('docker', 'exec', GATEWAY, 'node', REMOTE + '/install.mjs', mode)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['build', 'check', 'apply'])
    args = parser.parse_args()
    verify()
    if args.mode == 'build':
        run(sys.executable, KIT / 'api/build.py')
        return
    stage_channel()
    channel('--check')
    run(sys.executable, KIT / 'deploy_api.py', '--check')
    if args.mode == 'check':
        print('All preflights passed; no live configuration or source changed')
        return

    # API is backward-compatible with the old channel. Finish API first; do not
    # restart the shared Gateway unless the API is verified healthy.
    run(sys.executable, KIT / 'deploy_api.py', '--apply')
    channel('--apply')
    run('docker', 'exec', GATEWAY, 'openclaw', 'config', 'validate')
    print('Restarting shared Gateway once (test and production channels)', flush=True)
    run('docker', 'restart', '--time', '60', GATEWAY)
    deadline = time.monotonic() + 120
    while True:
        result = subprocess.run(['docker','inspect',GATEWAY], capture_output=True, text=True, check=True)
        state = json.loads(result.stdout)[0]['State']
        if state.get('Status') == 'running' and state.get('Health', {}).get('Status') == 'healthy':
            break
        assert time.monotonic() < deadline, 'Gateway not healthy; inspect before retrying'
        time.sleep(2)
    channel('--check')
    print('API and channel installed; Gateway healthy')
    print('No mailbox send invoked; no sync worker started; business acceptance pending')


if __name__ == '__main__':
    main()
