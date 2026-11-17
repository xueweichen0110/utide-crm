"""Ten synthetic sales: resource and mailbox cross-access matrix, no external I/O."""
import json
import unittest
from unittest.mock import patch
from fastapi import HTTPException
from app.access_control import Principal
from app.mail.accounts import authorize_mail, mail_environment
from app.mail.pilot import pilot_users

class TenSalesTests(unittest.TestCase):
    def test_ten_sales_matrix_and_credentials(self):
        actors=[f'sales{i}' for i in range(10)]
        accounts={u:{'address':u+'@example.test','password_env':u.upper()+'_PASSWORD'} for u in actors}
        env={'UTIDE_MAIL_ACCOUNTS_JSON':json.dumps(accounts),'UTIDE_MAIL_MAX_USERS':'10','UTIDE_MAIL_PILOT_USERS':','.join(actors)}
        env.update({u.upper()+'_PASSWORD':'synthetic-'+u for u in actors})
        with patch.dict('os.environ',env,clear=True):
            self.assertEqual(pilot_users(),actors)
            for actor in reversed(actors):
                grants={('crm','read_own'),('crm','write_own'),('mail:'+actor+'@example.test','read_own'),('mail:'+actor+'@example.test','write_own')}
                p=Principal(actor,actor,actor,frozenset(grants))
                result=mail_environment(actor,env)
                self.assertEqual(result['WECOM_MAIL_APP_PASSWORD'],'synthetic-'+actor)
                for other in actors:
                    for action in ['read','write']:
                        if other==actor:
                            p.require('crm',action,other)
                            self.assertEqual(authorize_mail(other,action,p),actor+'@example.test')
                        else:
                            with self.assertRaises(HTTPException):p.require('crm',action,other)
                            with self.assertRaises((HTTPException,ValueError)):authorize_mail(other,action,p)
                    if other!=actor:self.assertNotIn('synthetic-'+other,result.values())
