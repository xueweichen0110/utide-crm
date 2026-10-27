"""Administrator rollout gate; binding and drafts do not enable historical imports."""
from pathlib import Path

READY = Path(__file__).resolve().parents[2]/'.private/mail_sync_future_v1.ready'


def require_ready():
    if not READY.is_file() or READY.read_text(encoding='ascii').strip()!='future-v1':
        raise ValueError('请管理员先初始化实时同步范围；历史回填尚未获准。')
