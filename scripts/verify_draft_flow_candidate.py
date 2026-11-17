"""在隔离候选 API 上验证草稿预览 -> 确认保存 -> 重复确认不重复保存。

仅用于验收，属于测试文件，不进入生产 payload。
只打印状态与定位信息，不打印令牌、正文或凭证。
"""
import argparse
import hashlib
import hmac
import json
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request


def sign(key, timestamp, nonce, method, target, actor, chat, raw):
    canonical = '\n'.join([timestamp, nonce, method, target, actor, chat,
                           hashlib.sha256(raw).hexdigest()])
    return hmac.new(key, canonical.encode(), hashlib.sha256).hexdigest()


def call(base, path, key, actor, payload):
    raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode()
    timestamp = str(int(time.time()))
    nonce = secrets.token_hex(16)
    target = path
    headers = {
        'content-type': 'application/json',
        'x-utide-actor': actor,
        'x-utide-timestamp': timestamp,
        'x-utide-nonce': nonce,
        'x-utide-chat': 'single',
        'x-utide-signature': sign(key, timestamp, nonce, 'POST', target, actor, 'single', raw),
    }
    request = urllib.request.Request(base + path, data=raw, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read().decode())
    except urllib.error.HTTPError as error:
        body = error.read().decode()
        try:
            return error.code, json.loads(body)
        except ValueError:
            return error.code, {'detail': body[:200]}


def build_draft(target, kind=None, target_id=None):
    action = {'action': 'draft', 'to': target,
              'subject': '候选隔离验证草稿',
              'body': '这是隔离环境验收生成的草稿，用于验证保存链路，不会发送。'}
    if kind and target_id:
        action['target_kind'] = kind
        action['target_id'] = int(target_id)
    return {'message': '', 'chat_type': 'single', 'mail_action': action}


def confirm(base, path, key, actor, token):
    return call(base, path, key, actor,
                {'message': '', 'chat_type': 'single', 'confirmation_token': token})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base', default='http://127.0.0.1:8000')
    parser.add_argument('--key-file', required=True)
    parser.add_argument('--actor', required=True)
    parser.add_argument('--to', required=True)
    parser.add_argument('--mode', choices=['full', 'preview', 'confirm', 'concurrent', 'cancel'], default='full')
    parser.add_argument('--token-file', default='')
    parser.add_argument('--action-id', default='')
    parser.add_argument('--target-kind', default='')
    parser.add_argument('--target-id', default='')
    parser.add_argument('--count', type=int, default=2)
    args = parser.parse_args()
    with open(args.key_file, 'rb') as handle:
        key = handle.read().strip()
    path = '/api/agent/chat'

    if args.mode == 'cancel':
        status, result = call(args.base, path, key, args.actor,
                              {'message': '', 'chat_type': 'single',
                               'mail_action': {'action': 'cancel', 'edit_id': args.action_id}})
        print('cancel', status, result.get('type'), (result.get('message') or '')[:200])
        return 0 if status == 200 else 1

    if args.mode == 'confirm':
        if not args.token_file:
            print('FAIL confirm 模式需要 --token-file')
            return 1
        with open(args.token_file) as handle:
            token = handle.read().strip()
        status, result = confirm(args.base, path, key, args.actor, token)
        print('confirm', status, result.get('type'), result.get('state') or '-',
              'draft_id=%s' % (result.get('draft_id') or '-'))
        if status != 200 or result.get('type') == 'error':
            print('OK 确认被拒绝:', result.get('message') or result.get('detail'))
            return 0
        return 0

    status, preview = call(args.base, path, key, args.actor,
                           build_draft(args.to, args.target_kind, args.target_id))
    token = preview.get('confirmation_token') or ''
    print('preview', status, preview.get('type'), 'token_shaped=%s' % token.startswith('mp.'))
    if status != 200 or preview.get('type') != 'confirmation' or not token.startswith('mp.'):
        print('preview_detail', (preview.get('message') or preview.get('detail') or '')[:200])
        print('FAIL 预览未返回确认令牌: %s %s' % (status, preview.get('type')))
        return 1

    if args.mode == 'preview':
        if not args.token_file:
            print('FAIL preview 模式需要 --token-file')
            return 1
        with open(args.token_file, 'w') as handle:
            handle.write(token)
        import os
        os.chmod(args.token_file, 0o600)
        print('OK 预览令牌已写入', args.token_file)
        return 0

    if args.mode == 'concurrent':
        results = []
        lock = threading.Lock()
        barrier = threading.Barrier(args.count)

        def worker():
            barrier.wait()
            outcome = confirm(args.base, path, key, args.actor, token)
            with lock:
                results.append(outcome)

        threads = [threading.Thread(target=worker) for _ in range(args.count)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        ids, created = set(), 0
        for status, result in results:
            draft_id = result.get('draft_id') or ''
            print('confirm', status, result.get('type'), result.get('state') or '-',
                  'draft_id=%s' % (draft_id or '-'))
            if result.get('state') == 'draft_created' or result.get('type') == 'draft_created':
                created += 1
            if draft_id:
                ids.add(draft_id)
        if created != 1:
            print('FAIL 并发确认产生了 %d 次草稿创建，期望 1' % created)
            return 1
        if len(ids) != 1:
            print('FAIL 并发确认返回了不同草稿: %d' % len(ids))
            return 1
        print('OK 并发确认仅产生 1 次草稿创建，其余为幂等或执行中')
        return 0

    saved_id = ''
    status, saved = confirm(args.base, path, key, args.actor, token)
    saved_id = saved.get('draft_id') or ''
    print('save', status, saved.get('type'), saved.get('state'), 'draft_id=%s' % (saved_id or '-'))
    if status != 200 or saved.get('type') == 'error':
        print('FAIL 确认保存失败: %s %s' % (status, saved.get('message') or saved.get('detail')))
        return 1

    status2, again = confirm(args.base, path, key, args.actor, token)
    repeat_id = again.get('draft_id') or ''
    print('repeat', status2, again.get('type'), again.get('state') or '-',
          'same_draft=%s' % (repeat_id == saved_id))
    if status2 == 200 and again.get('type') != 'error' and repeat_id != saved_id:
        print('FAIL 重复确认返回了不同草稿，可能重复写入')
        return 1
    print('OK 草稿预览、单次确认保存、重复确认幂等均符合预期')
    return 0


if __name__ == '__main__':
    sys.exit(main())
