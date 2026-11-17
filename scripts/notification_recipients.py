import json

from app.db import get_connection


def _pilot_userids():
    from app.mail.accounts import MAIL_ACCOUNTS
    try:
        from app.mail.accounts import account_configs
        return list(account_configs().keys())
    except Exception:
        return [str(k) for k in MAIL_ACCOUNTS.keys()]


if __name__ == '__main__':
    pilot = _pilot_userids()
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                '''
                SELECT wecom_userid FROM (
                    SELECT u.wecom_userid FROM agent_users u
                    WHERE u.role = 'admin' AND u.is_active IS TRUE
                      AND EXISTS (
                          SELECT 1 FROM user_resource_permissions p
                          WHERE p.wecom_userid = u.wecom_userid AND p.resource = 'ai_crm'
                            AND p.scope IN ('read_all', 'admin'))
                    UNION
                    SELECT u.wecom_userid FROM agent_users u
                    WHERE u.is_active IS TRUE AND u.wecom_userid = ANY(%s)
                ) t ORDER BY wecom_userid
                ''',
                (pilot,),
            )
            userids = [row[0] for row in cur.fetchall()]
    print(json.dumps(userids))