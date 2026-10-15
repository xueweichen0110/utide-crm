import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from app.agent import mail_setup as setup


class Mailbox:
    def __init__(self, host, port, timeout):
        assert host == 'imap.exmail.qq.com' and port == 993
    def login(self, username, password):
        assert username == 'qigang@utidebio.com'
        assert password == 'test-only-secret'
    def logout(self): pass


with TemporaryDirectory() as d, patch.object(setup, 'PRIVATE', Path(d) / 'store'), \
     patch.object(setup, 'authorized', lambda actor: None), \
     patch.dict(os.environ, {'MAIL_SETUP_PUBLIC_URL': 'https://setup.example.com'}), \
     patch.object(setup.imaplib, 'IMAP4_SSL', Mailbox):
    first = setup.issue('QiGang').split('#')[1]
    second = setup.issue('QiGang').split('#')[1]
    try:
        setup.token_actor(first)
        raise AssertionError('old invitation should be invalid')
    except ValueError: pass
    assert setup.token_actor(second) == 'QiGang'
    setup.save_account(second, 'test-only-secret', '<script>alert(1)</script>\nQi Gang')
    saved = setup.saved_account('QiGang')
    assert saved['password'] == 'test-only-secret'
    assert b'test-only-secret' not in (Path(d) / 'store/QiGang.enc').read_bytes()
    if os.name != 'nt':  # Windows uses ACLs, not POSIX permission bits.
        assert (Path(d) / 'store/QiGang.enc').stat().st_mode & 0o777 == 0o600
    assert '<script>' not in setup.signature_pair('QiGang')[1]
    try:
        setup.token_actor(second)
        raise AssertionError('used invitation should be invalid')
    except ValueError: pass
    token = setup.issue('QiGang').split('#')[1]
    with setup.db() as c: c.execute('UPDATE invitations SET expires=0')
    try:
        setup.token_actor(token)
        raise AssertionError('expired invitation should be invalid')
    except ValueError: pass
    with patch.dict(os.environ, {'MAIL_SETUP_PUBLIC_URL': 'http://127.0.0.1:8011'}):
        try:
            setup.issue('QiGang')
            raise AssertionError('insecure origin should be rejected')
        except ValueError: pass
print('Mail setup expiry, one-use, encryption, signature escaping and HTTPS gate tests passed.')
