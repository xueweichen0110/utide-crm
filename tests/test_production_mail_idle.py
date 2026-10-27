import unittest
import json
from copy import deepcopy
from scripts.prepare_production_mail_idle import compose_for
from scripts.prepare_production_mail_idle import management_script


class ProductionIdleConfigTests(unittest.TestCase):
    def test_named_fallback_credential_is_preserved_without_other_provider_keys(self):
        self.info['Config']['Env'] += [
            'UTIDE_MAIL_ACCOUNTS_JSON='+json.dumps({'a':{'address':'a@example.test','password_env':'SALES_PASSWORD'}}),
            'SALES_PASSWORD=synthetic$fallback']
        env=compose_for(self.info,'idle:reviewed')['services']['mail-idle']['environment']
        self.assertEqual(env['SALES_PASSWORD'],'synthetic$fallback')
        self.assertNotIn('MODEL_API_KEY',env)

    def setUp(self):
        self.info={'Config':{'Env':['DB_NAME=utide_crm','DB_PASSWORD=synthetic',
            'UTIDE_MAIL_SETUP_MODE=admin','UTIDE_MAIL_MAX_USERS=10',
            'UTIDE_MAIL_PILOT_USERS=one,two,three','MODEL_API_KEY=not-copied']},
            'Mounts':[{'Destination':'/app/.private','Type':'volume','Name':'prod_private','RW':True}],
            'NetworkSettings':{'Networks':{'prod-net':{'Aliases':['api-alias']}}}}

    def test_listener_reuses_production_storage_without_api_alias_or_model_key(self):
        c=compose_for(self.info,'idle:reviewed');s=c['services']['mail-idle']
        self.assertEqual(s['environment']['UTIDE_MAIL_PILOT_USERS'],'one,two,three')
        self.assertNotIn('MODEL_API_KEY',s['environment'])
        self.assertNotIn('ports',s)
        self.assertNotIn('aliases',str(c))
        self.assertEqual(c['volumes']['production_private'],{'external':True,'name':'prod_private'})
        self.assertEqual(s['command'],['python','-m','scripts.run_mail_idle','--apply'])

    def test_wrong_database_missing_admin_or_private_storage_rejected(self):
        wrong=deepcopy(self.info);wrong['Config']['Env'][0]='DB_NAME=utide_test'
        missing=deepcopy(self.info);missing['Mounts']=[]
        old=deepcopy(self.info);old['Config']['Env']=old['Config']['Env'][:2]
        for info in [wrong,missing,old]:
            with self.assertRaises(ValueError): compose_for(info,'idle:reviewed')

    def test_api_image_override_does_not_copy_or_remove_api_settings(self):
        c=compose_for(self.info,'idle:new','api:new')
        self.assertEqual(c['services']['api'],{'image':'api:new'})
        self.assertEqual(c['services']['mail-idle']['image'],'idle:new')

    def test_manager_keeps_existing_project_files_and_adds_listener_last(self):
        self.info['Config'].update(Image='api:reviewed',Labels={
            'com.docker.compose.project':'utide-mail-production',
            'com.docker.compose.service':'api',
            'com.docker.compose.project.working_dir':'/srv/utide',
            'com.docker.compose.project.config_files':'/srv/utide/base.yml,/srv/utide/admin.json'})
        script=management_script(self.info,'/srv/utide/idle.json','/srv/utide/.env.mail-production')
        self.assertIn('-p utide-mail-production',script)
        self.assertIn('--env-file /srv/utide/.env.mail-production',script)
        self.assertIn('-f /srv/utide/base.yml -f /srv/utide/admin.json -f /srv/utide/idle.json',script)
        self.assertIn('UTIDE_PRODUCTION_API_IMAGE=api:reviewed',script)
        self.assertIn('"$@"',script)
        self.info['Config']['Labels']['com.docker.compose.project']='utide-mail-test'
        with self.assertRaises(ValueError): management_script(self.info,'/srv/idle.json','/srv/.env')


if __name__=='__main__': unittest.main()
