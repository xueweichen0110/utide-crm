from copy import deepcopy
import unittest
from scripts.manage_mail_stack import render,shared_environment,escape_dollars


class SharedMailSettingsTests(unittest.TestCase):
    def setUp(self):
        self.settings={'max_users':10,'setup_mode':'admin','users':['a'],
                       'accounts':{'a':{'address':'a@example.test','password_env':'A_PASSWORD'}}}
        self.base={'name':'utide-mail-production','services':{
            'api':{'image':'api:new','environment':{'DB_NAME':'utide_crm','DB_PASSWORD':'literal$p'},'ports':['127.0.0.1:18002:8000']},
            'mail-idle':{'image':'idle:new','environment':{'DB_NAME':'utide_crm'}}}}

    def test_both_services_derive_from_one_settings_source(self):
        output=render(self.base,self.settings)
        for name in ('api','mail-idle'):
            self.assertEqual(output['services'][name]['environment']['UTIDE_MAIL_PILOT_USERS'],'a')
        self.assertNotIn('UTIDE_MAIL_PILOT_USERS',self.base['services']['api']['environment'])
        self.assertEqual(output['services']['api']['ports'],self.base['services']['api']['ports'])
        self.assertNotIn('DB_PASSWORD',output['services']['mail-idle']['environment'])
        self.settings['users'].append('b')
        self.settings['accounts']['b']={'address':'b@example.test','password_env':'B_PASSWORD'}
        output=render(self.base,self.settings)
        self.assertTrue(all(output['services'][n]['environment']['UTIDE_MAIL_PILOT_USERS']=='a,b' for n in ('api','mail-idle')))

    def test_duplicates_unknown_users_password_values_and_overcapacity_rejected(self):
        variants=[]
        for key,value in [('users',['a','a']),('users',['unknown']),('max_users',0)]:
            s=deepcopy(self.settings);s[key]=value;variants.append(s)
        s=deepcopy(self.settings);s['accounts']['a']['password']='never-store';variants.append(s)
        for s in variants:
            with self.assertRaises(ValueError): shared_environment(s)

    def test_resolved_password_dollars_are_not_reinterpreted_by_compose(self):
        output=escape_dollars(render(self.base,self.settings))
        self.assertEqual(output['services']['api']['environment']['DB_PASSWORD'],'literal$$p')

    def test_test_environment_keeps_its_own_database_and_rejects_mixed_database(self):
        self.base['name']='utide-mail-test'
        for service in ('api','mail-idle'): self.base['services'][service]['environment']['DB_NAME']='utide_test'
        result=render(self.base,self.settings)
        self.assertEqual(result['name'],'utide-mail-test')
        self.base['services']['mail-idle']['environment']['DB_NAME']='utide_crm'
        with self.assertRaises(ValueError): render(self.base,self.settings)


if __name__=='__main__': unittest.main()
