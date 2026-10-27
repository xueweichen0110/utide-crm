import copy
import json
from pathlib import Path
import tempfile
import unittest
from scripts.prepare_openclaw_dual_config import make_candidate, prepare


def fixture():
    return {
        'agents':{'ownership':'explicit','defaults':{'model':'provider/model'},'entries':{
            'main':{'workspace':'/root/.openclaw/workspace'},
            'wecom-crm':{'workspace':'/root/.openclaw/workspace/wecom-crm',
                         'agentDir':'/root/.openclaw/agents/wecom-crm/agent',
                         'model':'provider/model','tools':{'profile':'full'},'identity':{'name':'Test user'}},
        }},
        'channels':{'wecom':{'botId':'test-bot','secret':'test-secret','dmPolicy':'open',
                             'allowFrom':['*'],'agent':{'corpSecret':'test-agent-secret'}}},
        'plugins':{'entries':{'utide-crm-tools':{'enabled':True,'config':{
            'apiOrigin':'http://utide-mail-test-api:8000',
            'bridgeKeyPath':'/root/.openclaw/utide-mail-test/bridge.key'}}}},
        'bindings':[{'agentId':'wecom-crm','match':{'channel':'wecom','accountId':'default','peer':{'kind':'direct','id':'verified-test-id'}}},
                    {'agentId':'main','match':{'channel':'wecom','accountId':'default'}}],
        'session':{'dmScope':'per-channel-peer'},'other':{'setting':'preserved'},
    }


class CandidateTests(unittest.TestCase):
    def test_preparation_saves_only_candidate_and_refuses_stale_source_or_shared_keys(self):
        with tempfile.TemporaryDirectory() as folder:
            state=Path(folder)/'state';project=Path(folder)/'project'
            for relative in ('workspace/wecom-crm-production/skills/utide-first-contact-email',
                             'workspace/wecom-crm-production/skills/utide-inquiry-reply',
                             'agents/wecom-crm-production/agent','utide-mail-test','secrets'):
                (state/relative).mkdir(parents=True,exist_ok=True)
            for skill in ('utide-first-contact-email','utide-inquiry-reply'):
                (state/'workspace/wecom-crm-production/skills'/skill/'SKILL.md').write_text('reviewed skill')
            (project/'.private/mail-production').mkdir(parents=True)
            test_key=state/'utide-mail-test/bridge.key';prod_key=state/'secrets/utide-mail-production-bridge.key'
            test_key.write_text('a'*64);prod_key.write_text('b'*64)
            (project/'.private/mail-production/bridge.key').write_text('b'*64)
            config=fixture();original=json.dumps(config).encode()
            (state/'openclaw.json').write_bytes(original)
            metadata=prepare(state,project,config,original,'formal-bot','formal-secret')
            self.assertFalse(metadata['activated'])
            self.assertNotIn('formal-secret',json.dumps(metadata))
            candidate=Path(metadata['candidate_host_path'])
            self.assertEqual((state/'openclaw.json').read_bytes(),original)
            self.assertEqual(json.loads(candidate.read_text(encoding='utf-8'))['channels']['wecom']['accounts']['production']['secret'],'formal-secret')
            self.assertEqual((candidate.parent/'original.json').read_bytes(),original)
            snapshot=set((state/'utide-mail-production/candidates').iterdir())
            (state/'openclaw.json').write_bytes(original+b'\n')
            with self.assertRaises(ValueError):prepare(state,project,config,original,'formal-bot','formal-secret')
            self.assertEqual(set((state/'utide-mail-production/candidates').iterdir()),snapshot)
            (state/'openclaw.json').write_bytes(original)
            test_key.write_text('b'*64)
            with self.assertRaises(ValueError):prepare(state,project,config,original,'formal-bot','formal-secret')

    def test_existing_agents_bindings_and_test_account_are_preserved(self):
        original=fixture();saved=copy.deepcopy(original)
        result=make_candidate(original,'formal-bot','formal-secret')
        self.assertEqual(original,saved)
        for name,entry in original['agents']['entries'].items():
            self.assertEqual(result['agents']['entries'][name],entry)
        self.assertEqual(result['bindings'][:-1],original['bindings'])
        self.assertEqual(result['other'],original['other'])
        wecom=result['channels']['wecom']
        self.assertEqual(wecom['accounts']['default'],original['channels']['wecom'])
        for field in ('botId','secret','agent'): self.assertNotIn(field,wecom)
        formal=wecom['accounts']['production']
        self.assertEqual(formal['dmPolicy'],'pairing')
        self.assertEqual(formal['groupPolicy'],'disabled')
        self.assertEqual(formal['allowFrom'],[])
        self.assertNotIn('agent',formal)
        self.assertNotIn('identity',result['agents']['entries']['wecom-crm-production'])
        self.assertEqual(result['agents']['entries']['wecom-crm-production']['model'],'provider/model')
        routes=result['plugins']['entries']['utide-crm-tools']['config']['accountRoutes']
        self.assertEqual(routes['default']['apiOrigin'],'http://utide-mail-test-api:8000')
        self.assertEqual(routes['production']['agentId'],'wecom-crm-production')
        self.assertEqual(set(result['agents']['entries']),{'main','wecom-crm','wecom-crm-production'})

    def test_unreviewed_existing_or_ambiguous_state_is_refused(self):
        changes=[lambda c:c['channels']['wecom'].update(accounts={'other':{}}),
                 lambda c:c['channels']['wecom'].update(dynamicAgents={'enabled':True}),
                 lambda c:c['agents']['entries'].update({'wecom-crm-production':{}}),
                 lambda c:c['plugins']['entries']['utide-crm-tools']['config'].update(accountRoutes={}),
                 lambda c:c['session'].update(dmScope='main'),
                 lambda c:c['bindings'].append({'agentId':'main','match':{'channel':'wecom'}})]
        for change in changes:
            with self.subTest(change=change):
                config=fixture();change(config)
                with self.assertRaises(ValueError):make_candidate(config,'formal-bot','formal-secret')
        with self.assertRaises(ValueError):make_candidate(fixture(),'test-bot','formal-secret')
        with self.assertRaises(ValueError):make_candidate(fixture(),'formal-bot','test-secret')


if __name__=='__main__':unittest.main()
