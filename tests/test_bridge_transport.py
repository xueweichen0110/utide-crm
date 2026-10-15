"""Transport boundary tests: synthetic credentials, no database or network."""
import hashlib
import hmac
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from starlette.requests import Request

from app import access_control as acl


class BridgeTransportTests(unittest.IsolatedAsyncioTestCase):
    def request(self, host, *, signature_valid=True):
        body = b'{"message":"test"}'
        timestamp, nonce = str(int(time.time())), 'a' * 32
        target = '/api/agent/chat?q=%E4%B8%AD%E6%96%87'
        canonical = '\n'.join([timestamp, nonce, 'POST', target, 'SalesA', 'single',
                               hashlib.sha256(body).hexdigest()])
        signature = hmac.new(b'test-key', canonical.encode(), hashlib.sha256).hexdigest()
        headers = {'x-utide-actor': 'SalesA', 'x-utide-chat': 'single',
                   'x-utide-timestamp': timestamp, 'x-utide-nonce': nonce,
                   'x-utide-signature': signature if signature_valid else 'invalid',
                   'x-forwarded-for': '127.0.0.1'}
        async def receive():
            return {'type': 'http.request', 'body': body, 'more_body': False}
        return Request({'type': 'http', 'method': 'POST', 'scheme': 'http',
                        'path': '/api/agent/chat', 'query_string': target.split('?')[1].encode(),
                        'server': ('api', 8000), 'client': (host, 10000),
                        'headers': [(k.encode(), v.encode()) for k, v in headers.items()]}, receive)

    async def test_configured_docker_peer_still_requires_signature_and_identity(self):
        conn = MagicMock()
        with patch.dict(os.environ, {'UTIDE_TRUSTED_BRIDGE_NETWORKS': '172.30.74.0/24'}), \
             patch.object(acl, 'bridge_key', return_value=b'test-key'), \
             patch.object(acl, 'get_connection', return_value=conn), \
             patch.object(acl, 'load_principal', return_value='trusted-user') as principal:
            self.assertEqual(await acl.authenticate(self.request('172.30.74.5')), 'trusted-user')
            principal.assert_called_once_with('SalesA')
            with self.assertRaises(HTTPException) as caught:
                await acl.authenticate(self.request('172.30.74.5', signature_valid=False))
            self.assertEqual(caught.exception.status_code, 401)
            principal.assert_called_once()

    async def test_untrusted_peer_cannot_use_forwarded_for_or_valid_signature(self):
        for networks, host in [('', '172.30.74.5'), ('172.30.74.0/24', '172.30.75.5'),
                               ('0.0.0.0/0', '172.30.74.5'), ('typo', '127.0.0.1')]:
            with self.subTest(networks=networks, host=host), \
                 patch.dict(os.environ, {'UTIDE_TRUSTED_BRIDGE_NETWORKS': networks}), \
                 patch.object(acl, 'bridge_key', return_value=b'test-key'), \
                 patch.object(acl, 'load_principal', return_value='trusted-user'), \
                 patch.object(acl, 'get_connection') as database:
                with self.assertRaises(HTTPException) as caught:
                    await acl.authenticate(self.request(host))
                self.assertEqual(caught.exception.status_code, 401)
                database.assert_not_called()

    def test_key_path_is_configurable_and_empty_key_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            key = Path(directory) / 'bridge.key'
            legacy_key = Path(directory) / 'legacy.key'
            legacy_key.write_bytes(b'old-key')
            key.write_bytes(b' test-key\n')
            with patch.dict(os.environ, {'UTIDE_BRIDGE_KEY_PATH': str(key)}), \
                 patch.object(acl, 'KEY_PATH', legacy_key):
                self.assertEqual(acl.bridge_key(), b'test-key')
                key.write_bytes(b' \n')
                with self.assertRaises(ValueError):
                    acl.bridge_key()


if __name__ == '__main__':
    unittest.main()
