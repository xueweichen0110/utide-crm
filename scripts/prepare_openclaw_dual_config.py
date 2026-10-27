"""Prepare (never activate) the reviewed shared-OpenClaw production bot config.

Run on the server with Python 3. Credentials are entered through the terminal,
not arguments/environment, and written only to protected candidate files.
"""
import argparse
import copy
from datetime import datetime, timezone
import getpass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import secrets
import sys
import warnings

TEST_AGENT = 'wecom-crm'
PROD_AGENT = 'wecom-crm-production'
TEST_ORIGIN = 'http://utide-mail-test-api:8000'
PROD_ORIGIN = 'http://utide-mail-production-api:8000'
TEST_KEY = '/root/.openclaw/utide-mail-test/bridge.key'
PROD_KEY = '/root/.openclaw/secrets/utide-mail-production-bridge.key'
STATE = PurePosixPath('/root/.openclaw')
CREDENTIAL_FIELDS = ('botId', 'secret', 'agent', 'token', 'encodingAESKey', 'receiveId',
                     'aibotid', 'botIds', 'corpId', 'corpSecret', 'agentId')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def make_candidate(config, bot_id, bot_secret):
    require(isinstance(bot_id, str) and 1 <= len(bot_id) <= 512
            and bot_id == bot_id.strip() and not any(c in bot_id for c in '\r\n\x00'),
            '正式机器人 BotID 格式无效。')
    require(isinstance(bot_secret, str) and 1 <= len(bot_secret) <= 4096
            and bot_secret == bot_secret.strip() and not any(c in bot_secret for c in '\r\n\x00'),
            '正式机器人 Secret 格式无效。')
    result = copy.deepcopy(config)
    entries = result.get('agents', {}).get('entries')
    require(isinstance(entries, dict) and isinstance(entries.get('main'), dict)
            and isinstance(entries.get(TEST_AGENT), dict), '需要已核实的 main/wecom-crm entries 配置。')
    require(PROD_AGENT not in entries, '正式 Agent 已存在，停止以免覆盖。')
    require(not result['agents'].get('list'), '同时存在旧 Agent list，需先人工核对。')
    require(result.get('session', {}).get('dmScope') == 'per-channel-peer', '当前会话隔离设置与已核实配置不同。')
    require(entries[TEST_AGENT].get('workspace') == '/root/.openclaw/workspace/wecom-crm'
            and entries[TEST_AGENT].get('agentDir') == '/root/.openclaw/agents/wecom-crm/agent',
            '测试 Agent 目录与已核实配置不同。')
    channel = result.get('channels', {}).get('wecom')
    require(isinstance(channel, dict) and not channel.get('accounts'), '当前不是已核实的单账号配置，停止合并。')
    require(channel.get('enabled') is not False, '当前企微渠道未启用。')
    require(channel.get('botId') and channel.get('secret'), '现有测试机器人凭据缺失。')
    require(not channel.get('dynamicAgents', {}).get('enabled'), '动态 Agent 已开启，需先核对路由。')
    require(bot_id != channel['botId'], '正式 BotID 与测试 BotID 相同，不能同时连接。')
    require(bot_secret != channel['secret'], '正式 Secret 与测试 Secret 相同，请核对输入。')
    plugin = result.get('plugins', {}).get('entries', {}).get('utide-crm-tools', {})
    require(plugin.get('enabled') is not False, 'CRM 插件未启用。')
    bridge = plugin.get('config', {})
    require('accountRoutes' not in bridge and bridge.get('apiOrigin') == TEST_ORIGIN
            and bridge.get('bridgeKeyPath') == TEST_KEY, '测试插件连接配置已变化，停止合并。')
    bindings = result.get('bindings')
    require(isinstance(bindings, list), '缺少已核实的渠道绑定。')
    for binding in bindings:
        match = binding.get('match', {})
        if match.get('channel') == 'wecom':
            require(match.get('accountId') == 'default', '发现额外或无账号限定的企微绑定，停止合并。')
    require(any(b.get('agentId') == TEST_AGENT and b.get('match', {}).get('channel') == 'wecom'
                and b.get('match', {}).get('peer') for b in bindings), '测试个人会话绑定缺失。')
    require(any(b.get('agentId') == 'main' and b.get('match') == {'channel':'wecom','accountId':'default'}
                for b in bindings), '默认测试机器人绑定与已核实配置不同。')

    # Preserve every existing test-account field, but never inherit its credentials into production.
    test_account = copy.deepcopy(channel)
    test_account.pop('accounts', None)
    test_account.pop('defaultAccount', None)
    for field in CREDENTIAL_FIELDS:
        channel.pop(field, None)
    channel['defaultAccount'] = 'default'
    channel['accounts'] = {
        'default': test_account,
        'production': {
            'name':'Utide 正式机器人', 'enabled':True, 'connectionMode':'websocket',
            'botId':bot_id, 'secret':bot_secret,
            # Native per-account pairing happens before downloads, agent dispatch or CRM access.
            'dmPolicy':'pairing', 'allowFrom':[], 'groupPolicy':'disabled', 'groupAllowFrom':[],
        },
    }
    copied_fields = ('model', 'models', 'params', 'modelPolicy', 'thinkingDefault',
                     'reasoningDefault', 'verboseDefault', 'toolProgressDetail',
                     'contextLimits', 'contextInjection', 'tools', 'skills', 'sandbox')
    formal = {field:copy.deepcopy(entries[TEST_AGENT][field]) for field in copied_fields
              if field in entries[TEST_AGENT]}
    formal.update(name='Utide 正式 CRM', workspace='/root/.openclaw/workspace/wecom-crm-production',
                  agentDir='/root/.openclaw/agents/wecom-crm-production/agent')
    entries[PROD_AGENT] = formal
    bindings.append({'agentId':PROD_AGENT, 'match':{'channel':'wecom','accountId':'production'}})
    bridge['accountRoutes'] = {
        'default': {'agentId':TEST_AGENT,'apiOrigin':TEST_ORIGIN,'bridgeKeyPath':TEST_KEY},
        'production': {'agentId':PROD_AGENT,'apiOrigin':PROD_ORIGIN,'bridgeKeyPath':PROD_KEY},
    }
    return result


def exclusive_write(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(data)


def prepare(state_root, api_project, config, original, bot_id, bot_secret):
    state_root = Path(state_root).resolve()
    api_project = Path(api_project).resolve()
    def state_path(runtime):
        relative = PurePosixPath(runtime).relative_to(STATE)
        path = state_root.joinpath(*relative.parts).resolve()
        require(path.is_relative_to(state_root), '运行路径不在 OpenClaw 数据目录内。')
        return path
    require((state_root/'openclaw.json').read_bytes() == original, '输入期间运行配置已变化，请重新准备。')
    require(json.loads(original) == config, '配置快照不一致。')
    for directory in ('workspace/wecom-crm-production', 'agents/wecom-crm-production/agent'):
        require((state_root/directory).is_dir(), '正式工作区或 Agent 目录尚未准备。')
    for skill in ('utide-first-contact-email', 'utide-inquiry-reply'):
        require((state_root/'workspace/wecom-crm-production/skills'/skill/'SKILL.md').is_file(),
                '正式工作区的邮件 Skill 缺失。')
    old_key, new_key = state_path(TEST_KEY).read_bytes().strip(), state_path(PROD_KEY).read_bytes().strip()
    api_key = (api_project/'.private/mail-production/bridge.key').read_bytes().strip()
    require(len(old_key) >= 32 and len(new_key) >= 32, '桥接密钥长度不足。')
    require(not secrets.compare_digest(old_key, new_key), '正式与测试桥接密钥不能相同。')
    require(secrets.compare_digest(new_key, api_key), '正式 OpenClaw 密钥与正式 API 不一致。')
    candidate = make_candidate(config, bot_id, bot_secret)
    data = (json.dumps(candidate, ensure_ascii=False, indent=2)+'\n').encode()
    root = state_root/'utide-mail-production/candidates'
    require(root.resolve().is_relative_to(state_root), '候选目录不在 OpenClaw 数据目录内。')
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    folder = root/(datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')+'-'+secrets.token_hex(4))
    folder.mkdir(mode=0o700)
    # A final compare prevents overwriting edits made while credentials were entered.
    require((state_root/'openclaw.json').read_bytes() == original, '运行配置已变化，请重新准备。')
    exclusive_write(folder/'original.json', original)
    exclusive_write(folder/'openclaw.json', data)
    metadata = dict(source_sha256=hashlib.sha256(original).hexdigest(),
                    candidate_sha256=hashlib.sha256(data).hexdigest(),
                    production_policy='pairing', activated=False)
    exclusive_write(folder/'manifest.json', (json.dumps(metadata, indent=2)+'\n').encode())
    return dict(status='candidate_prepared',
                candidate_host_path=str(folder/'openclaw.json'),
                candidate_container_path=str(STATE/PurePosixPath((folder/'openclaw.json').relative_to(state_root).as_posix())),
                production_policy='pairing', activated=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state-root', default='/root/openclaw-data')
    parser.add_argument('--api-project', default='/root/utide-intel')
    args = parser.parse_args()
    if not sys.stdin.isatty():
        print('请在交互终端运行，凭据不得通过管道或聊天提供。')
        return 1
    try:
        os.umask(0o077)
        original = (Path(args.state_root)/'openclaw.json').read_bytes()
        config = json.loads(original)
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            bot_id = getpass.getpass('正式机器人 BotID（隐藏输入）：').strip()
            secret = getpass.getpass('正式机器人 Secret（隐藏输入）：')
            repeated = getpass.getpass('再次输入正式机器人 Secret：')
        require(secrets.compare_digest(secret, repeated), '两次 Secret 不一致，未生成候选。')
        result = prepare(args.state_root, args.api_project, config, original, bot_id, secret)
        print(json.dumps(result, ensure_ascii=False))
        print('仅生成受保护候选，未替换运行配置、未重启、未发送消息。不要回传候选配置全文。')
        return 0
    except (EOFError, KeyboardInterrupt):
        print('\n已取消，运行配置未修改。')
    except getpass.GetPassWarning:
        print('终端不能隐藏输入，已停止。')
    except ValueError as exc:
        # Only fixed validation messages; never print parsed config or credential values.
        if isinstance(exc, json.JSONDecodeError):
            print('运行配置不是有效 JSON，已停止。')
        else:
            print(str(exc))
    except Exception as exc:
        print('候选准备失败：'+type(exc).__name__+'；运行配置未修改。')
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
