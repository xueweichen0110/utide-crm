import json
from app.db import get_connection

if __name__ == '__main__':
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT wecom_userid FROM agent_users WHERE role='admin' AND is_active IS TRUE")
            print(json.dumps([row[0] for row in cur.fetchall()]))
