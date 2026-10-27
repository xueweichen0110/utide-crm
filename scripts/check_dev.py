"""Explicit offline checks shared by local developers and the dev container."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    node = shutil.which('node')
    if node is None:
        raise SystemExit('Node is required; install the version in .node-version')
    env = dict(os.environ, PYTHON_DOTENV_DISABLED='1', UTIDE_ALLOW_DB_TESTS='0',
               OPENCLAW_STATE_DIR=str(ROOT / 'logs' / 'openclaw-test-state'),
               OPENCLAW_CONFIG_PATH=str(ROOT / 'logs' / 'openclaw-test-state' / 'openclaw.json'))
    commands = [
        [sys.executable, '-m', 'pip', 'check'],
        [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_bridge_transport.py', '-v'],
        [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_resource_permissions.py', '-v'],
        [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_mail_*.py', '-v'],
        [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_sales_lead*.py', '-v'],
        [sys.executable, '-m', 'scripts.test_mail_setup'],
        [sys.executable, '-m', 'scripts.test_market_intelligence_scheduler'],
        [node, 'scripts/test_signed_transport.mjs'],
        [node, 'scripts/test_notification_delivery.mjs'],
    ]
    for command in commands:
        subprocess.run(command, cwd=ROOT, env=env, check=True)
    plugin = ROOT / 'utide-crm-tools'
    for args in [
        ['node_modules/typescript/bin/tsc', '-p', 'tsconfig.json'],
        ['node_modules/vitest/vitest.mjs', 'run', '--config', 'vitest.config.ts'],
        ['node_modules/openclaw/openclaw.mjs', 'plugins', 'build', '--entry', './dist/index.js'],
        ['node_modules/openclaw/openclaw.mjs', 'plugins', 'validate', '--entry', './dist/index.js'],
    ]:
        subprocess.run([node, *args], cwd=plugin, env=env, check=True)


if __name__ == '__main__':
    main()
