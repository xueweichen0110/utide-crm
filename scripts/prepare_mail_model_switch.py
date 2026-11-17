"""Build a model-routing image while preserving verified runtime source patches.

Preparation only: never edits deployment configuration or restarts services.
"""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import subprocess

BASE = 'utide-mail-production-api:r13-1-20261104-092049'
CONTAINER = 'utide-mail-production-api-1'
RUNNER = '/app/app/screening/lead_screening_runner.py'
PATCHES = {
    '/app/app/api.py', '/app/app/leads/store.py',
    '/app/app/crm/activity_update.py', '/app/app/crm/operations.py',
    '/app/app/crm/batch.py', '/app/app/crm/identity_review.py',
}
OLD = '''def get_client():
    if not KIMI_API_KEY:
        raise RuntimeError("KIMI_API_KEY is not configured.")
    kwargs = {"api_key": KIMI_API_KEY}
    if KIMI_BASE_URL:
        kwargs["base_url"] = KIMI_BASE_URL
    return OpenAI(**kwargs)
'''
NEW = '''def get_client():
    name = os.getenv("LEAD_SCREENING_MODEL", "").strip().lower()
    if not name:
        raise RuntimeError("LEAD_SCREENING_MODEL is not configured.")
    provider = "DEEPSEEK" if name.startswith("deepseek") else "KIMI"
    api_key = os.getenv(f"{provider}_API_KEY")
    if not api_key:
        raise RuntimeError(f"{provider}_API_KEY is not configured.")
    base_url = os.getenv(f"{provider}_BASE_URL")
    if not base_url:
        raise RuntimeError(f"{provider}_BASE_URL is not configured.")
    return OpenAI(api_key=api_key, base_url=base_url)
'''


def patch_source(source):
    tree = ast.parse(source)
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'get_client']
    if len(functions) != 1 or ast.dump(functions[0]) != ast.dump(ast.parse(OLD).body[0]):
        raise ValueError('get_client differs from the verified server baseline; stopped without overwrite.')
    node = functions[0]
    lines = source.splitlines(keepends=True)
    result = ''.join(lines[:node.lineno - 1]) + NEW + ''.join(lines[node.end_lineno:])
    compile(result, RUNNER, 'exec')
    return result


def runtime_patches(diff):
    changed = set()
    for line in diff.splitlines():
        action, path = line.split(' ', 1)
        if path.startswith('/app/') and path.endswith('.py'):
            if action == 'D' or path not in PATCHES:
                raise ValueError('Unreviewed runtime source change: ' + path)
            changed.add(path)
    if changed != PATCHES:
        raise ValueError('Runtime patches differ from the six verified files; recheck docker diff.')
    return changed


def run(*command, input=None):
    result = subprocess.run(command, input=input, text=True, capture_output=True)
    if result.returncode:
        # Do not print Docker inspect/config output or exception contents containing environment values.
        raise RuntimeError('Command failed: ' + ' '.join(command[:3]) + '; no deployment changes made.')
    return result.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--image', default='utide-mail-production-api:model-switch-20261107-r1')
    args = parser.parse_args()
    if not args.image.startswith('utide-mail-production-api:model-switch-'):
        raise ValueError('Use a dedicated production model-switch image tag.')
    info = json.loads(run('docker', 'inspect', CONTAINER))[0]
    if info['Config']['Image'] != BASE or not info['State']['Running']:
        raise ValueError('Running production baseline changed; stopped.')
    base = json.loads(run('docker', 'image', 'inspect', BASE))[0]
    if base['Id'] != info['Image']:
        raise ValueError('Base image tag no longer matches the running container.')
    existing = subprocess.run(['docker', 'image', 'inspect', args.image], capture_output=True)
    if existing.returncode == 0:
        raise ValueError('Target image already exists; choose a new --image tag instead of overwriting it.')
    runtime_patches(run('docker', 'diff', CONTAINER))
    root = Path(args.output_dir).resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    os.chmod(root, 0o700)
    context = root / 'context'
    before = root / 'before'
    fingerprints = {}
    for path in sorted(PATCHES | {RUNNER}):
        relative = Path(path.removeprefix('/app/'))
        backup = before / relative
        backup.parent.mkdir(parents=True, exist_ok=True)
        run('docker', 'cp', CONTAINER + ':' + path, str(backup))
        data = backup.read_bytes()
        fingerprints[path] = hashlib.sha256(data).hexdigest()
        target = context / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if path == RUNNER:
            data = patch_source(data.decode('utf-8')).encode('utf-8')
        target.write_bytes(data)
    expected = {str('/app/' + p.relative_to(context).as_posix()): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in context.rglob('*.py')}
    runtime_patches(run('docker', 'diff', CONTAINER))
    unchanged = ('from pathlib import Path\nimport hashlib\nexpected=' + repr(fingerprints) +
        '\nfor path, checksum in expected.items():\n'
        '    assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == checksum, "Source changed during export"\n')
    run('docker', 'exec', '-i', CONTAINER, 'python', '-', input=unchanged)
    (context / 'Dockerfile').write_text('ARG BASE_IMAGE\nFROM ${BASE_IMAGE}\nCOPY app/ /app/app/\n'
        'RUN python -m py_compile /app/app/screening/lead_screening_runner.py\n', encoding='utf-8')
    run('docker', 'build', '--pull=false', '--network=none', '--build-arg', 'BASE_IMAGE=' + BASE,
        '-t', args.image, str(context))
    # Read files and execute only the extracted factory with mocks; no database, SDK or model call.
    probe = '''import ast, hashlib, os
from pathlib import Path
from unittest.mock import MagicMock, patch
expected = EXPECTED
for path, checksum in expected.items():
    assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == checksum, path
source = Path(RUNNER).read_text()
node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == 'get_client')
factory = MagicMock()
scope = {'os': os, 'OpenAI': factory}
exec(compile(ast.Module(body=[node], type_ignores=[]), RUNNER, 'exec'), scope)
for model, provider in [('kimi-k3', 'KIMI'), ('deepseek-chat', 'DEEPSEEK'), ('DeepSeek-reasoner', 'DEEPSEEK')]:
    with patch.dict(os.environ, {'LEAD_SCREENING_MODEL': model, provider+'_API_KEY': 'fake-key', provider+'_BASE_URL': 'https://test.invalid/v1'}, clear=True):
        scope['get_client']()
        factory.assert_called_with(api_key='fake-key', base_url='https://test.invalid/v1')
print('IMAGE_FILES_AND_MODEL_ROUTING_OK; no model or database calls')
'''.replace('EXPECTED', repr(expected)).replace('RUNNER', repr(RUNNER))
    print(run('docker', 'run', '--rm', '-i', '--network', 'none', '--entrypoint', 'python', args.image, '-', input=probe).strip())
    receipt = {'container': CONTAINER, 'base_image': BASE, 'base_image_id': info['Image'],
               'new_image': args.image, 'before': fingerprints, 'after': expected}
    (root / 'receipt.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
    environment = dict(value.split('=', 1) for value in info['Config'].get('Env', []) if '=' in value)
    provider = 'DEEPSEEK' if environment.get('LEAD_SCREENING_MODEL', '').strip().lower().startswith('deepseek') else 'KIMI'
    print(json.dumps({'prepared_image': args.image, 'preserved_runtime_files': len(PATCHES),
        'receipt': str(root / 'receipt.json'), 'selected_provider': provider,
        'configuration_present': {key: bool(environment.get(key)) for key in
            ('LEAD_SCREENING_MODEL', 'KIMI_API_KEY', 'KIMI_BASE_URL', 'DEEPSEEK_API_KEY', 'DEEPSEEK_BASE_URL')},
        'running_container_changed': False}))


if __name__ == '__main__':
    main()
