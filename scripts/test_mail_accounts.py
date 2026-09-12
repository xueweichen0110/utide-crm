import json
from decimal import Decimal
from app.agent.mail_accounts import mail_environment
from app.agent.outreach import summary
from app.agent.service import LocalAgentService
from scripts.test_local_agent import FakeRepository

env = {'WECOM_MAIL_USERNAME': 'owner@example.com', 'WECOM_MAIL_APP_PASSWORD': 'owner-secret'}
for user in ('QiGang', 'WangRenYou', 'Linwork'):
    try:
        mail_environment(user, env)
        raise AssertionError('must not fall back')
    except ValueError:
        pass
env['WECOM_MAIL_QIGANG_APP_PASSWORD'] = 'private-secret'
profile = mail_environment('QiGang', env)
assert profile['WECOM_MAIL_USERNAME'] == 'qigang@utidebio.com'
assert profile['WECOM_MAIL_APP_PASSWORD'] == 'private-secret'
assert env['WECOM_MAIL_APP_PASSWORD'] == 'owner-secret'
assert profile['WECOM_MAIL_SIGNATURE_DIR'].endswith('/QiGang')

class Cursor:
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def execute(self, *args): pass
    def fetchone(self): return {'attempts': Decimal('41'), 'sent_without_known_bounce': 37, 'replied': 1}
class Conn:
    def cursor(self, **kwargs): return Cursor()
stats = summary(Conn())
assert stats['attempts'] == 41 and type(stats['attempts']) is int
json.dumps(stats)
calls = []
agent = LocalAgentService(FakeRepository(), lambda args, timeout: (calls.append(args) or {'ok': True, 'output': 'ok'}))
pending = agent.handle('监控邮箱回复', actor_userid='QiGang')
agent.handle('', pending['confirmation_token'], actor_userid='QiGang')
assert calls == [['scripts/run_user_mail.py', '--user', 'QiGang', '--action', 'monitor']]
print('Decimal JSON, independent mailbox routing and no-fallback tests passed.')
