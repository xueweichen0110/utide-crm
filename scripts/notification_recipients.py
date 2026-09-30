import json
from app.db import get_connection

if __name__ == '__main__':
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT wecom_userid FROM agent_users u WHERE role='admin' AND is_active IS TRUE AND EXISTS (SELECT 1 FROM user_resource_permissions p WHERE p.wecom_userid=u.wecom_userid AND p.resource='ai_crm' AND p.scope IN ('read_all','admin'))")
            print(json.dumps([row[0] for row in cur.fetchall()]))
