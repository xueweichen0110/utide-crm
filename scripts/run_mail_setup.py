"""Dedicated setup listener. Put only this listener behind HTTPS."""
from dotenv import load_dotenv
load_dotenv()
from app.agent.mail_setup import base_url, bridge_key

if __name__ == '__main__':
    base_url()  # Fail closed until an HTTPS origin is configured.
    bridge_key()
    import uvicorn
    uvicorn.run('app.mail_setup_api:app', host='127.0.0.1', port=8011,
                access_log=False, proxy_headers=False)
