"""Switch only the verified mail API via its existing production env and managed chain."""
import argparse
import copy
import datetime
import hashlib
import json
from pathlib import Path
import re
import runpy
import subprocess
import time

BASE = 'sha256:bf63caaf01233759fc055968e093759c4cafb154ea305978aa018af798255ed9'
TAG = 'utide-mail-production-api:alignment-20261118-r3'
ROOT = Path('/root/utide-intel')
DIRECTORY = ROOT / '.private/mail-tools-v2-production'
ENV = ROOT / '.env.mail-production'


def replace_image(text, image):
    assert re.fullmatch(r'sha256:[a-f0-9]{64}', image), 'Invalid image ID'
    pattern = r'^[ \t]*(?:export[ \t]+)?UTIDE_PRODUCTION_API_IMAGE[ \t]*=.*$'
    assert len(re.findall(pattern, text, re.MULTILINE)) == 1, 'Image variable must occur exactly once'
    return re.sub(pattern, lambda _: 'UTIDE_PRODUCTION_API_IMAGE=' + image,
                  text, flags=re.MULTILINE)


def assert_only_api_image(before, after, image):
    expected = copy.deepcopy(before)
    expected['services']['api']['image'] = image
    env = expected['services']['api'].get('environment', {})
    if 'UTIDE_PRODUCTION_API_IMAGE' in env:
        env['UTIDE_PRODUCTION_API_IMAGE'] = image
    assert after == expected, 'Unexpected configuration change beyond API image'


def inspect(name, image=False):
    args = ['docker', 'image', 'inspect'] if image else ['docker', 'inspect']
    result = subprocess.run([*args, name], capture_output=True, text=True, check=False)
    assert result.returncode == 0, 'Docker inspect failed; details suppressed'
    return json.loads(result.stdout)[0]


def queued_check():
    code = '''from app.db import get_connection
with get_connection() as c:
 c.execute('BEGIN READ ONLY')
 assert c.execute('SELECT current_database()').fetchone()[0]=='utide_crm'
 assert c.execute("SELECT count(*) FROM mail_send_batches WHERE state='queued' AND grant_key IS NOT NULL AND deadline>NOW()").fetchone()[0]==0,'Pending approved SMTP queue'
 c.rollback()
'''
    result = subprocess.run(['docker', 'exec', '-i', '-w', '/app',
                             'utide-mail-production-api-1', 'python', '-'],
                            input=code, text=True, capture_output=True)
    assert result.returncode == 0, 'Queue check failed; do not restart API'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    assert not (args.apply and args.check), 'Choose --check or --apply'
    info = inspect('utide-mail-production-api-1')
    assert info['Image'] == BASE, 'Production base changed; stop rather than repeat'
    image = inspect(TAG, image=True)['Id']
    assert re.fullmatch(r'sha256:[a-f0-9]{64}', image) and image != BASE
    labels = info['Config']['Labels']
    module = runpy.run_path(str(DIRECTORY / 'mail-stack-v5.py'))
    locations = module['paths'](str(ROOT), 'production')
    before, command, process_env = module['load_config'](locations, 'production')
    selected = [command[i+1] for i, value in enumerate(command) if value == '-f']
    expected_files = [str(DIRECTORY / name) for name in (
        'compose.managed.json', 'compose.v5-r1.images.json',
        'compose.crm-sync-env.json', 'compose.r13-api-image.json')]
    assert selected == expected_files == labels['com.docker.compose.project.config_files'].split(',')
    assert Path(locations['env']) == ENV
    assert before['services']['api']['environment'].get('DB_NAME') == 'utide_crm'
    assert str(before['services']['api']['environment'].get('UTIDE_MAIL_SEND_ENABLED')) == '1'
    original = ENV.read_bytes()
    proposed = replace_image(original.decode('utf-8'), image).encode('utf-8')
    queued_check()
    print('Preflight OK: base, immutable candidate ID, four-file chain, SMTP queue empty')
    print('CANDIDATE=' + image)
    if not args.apply:
        print('Check only; no files or services changed')
        return
    assert ENV.read_bytes() == original and inspect('utide-mail-production-api-1')['Image'] == BASE
    backup = Path('/root/utide-mail-backups') / ('alignment-api-' + datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    backup.mkdir(mode=0o700)
    for name, content in ((ENV.name, original), ('images.json', json.dumps({'previous': BASE, 'candidate': image}).encode())):
        with (backup / name).open('xb') as stream:
            stream.write(content)
        (backup / name).chmod(0o600)
    idle = inspect('utide-mail-production-mail-idle-1')
    print('BACKUP=' + str(backup), flush=True)
    temporary = ENV.with_name(ENV.name + '.alignment.tmp')
    assert not temporary.exists(), 'Temporary config already exists'
    with temporary.open('xb') as stream:
        stream.write(proposed)
    temporary.chmod(ENV.stat().st_mode & 0o777)
    temporary.replace(ENV)
    try:
        after, final_command, final_env = module['load_config'](locations, 'production')
        assert_only_api_image(before, after, image)
    except Exception:
        ENV.write_bytes(original)
        raise
    result = subprocess.run(final_command + ['up', '-d', '--no-deps', '--no-build', '--pull', 'never', 'api'],
                            cwd=DIRECTORY, env=final_env, capture_output=True, text=True)
    assert result.returncode == 0, 'API recreate failed; retain backup, inspect state; do not blindly retry'
    deadline = time.monotonic() + 90
    while True:
        actual = inspect('utide-mail-production-api-1')
        if actual['State'].get('Health', {}).get('Status') == 'healthy':
            break
        assert time.monotonic() < deadline, 'API unhealthy; no automatic rollback or resend'
        time.sleep(2)
    assert actual['Image'] == image
    idle_after = inspect('utide-mail-production-mail-idle-1')
    assert (idle_after['Id'], idle_after['State']['StartedAt']) == (idle['Id'], idle['State']['StartedAt'])
    print('API_HEALTH=healthy IMAGE=' + image)
    print('Listener unchanged; no send tool or sync worker invoked')


if __name__ == '__main__':
    main()
