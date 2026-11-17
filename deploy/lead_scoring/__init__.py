"""Current ICP grading only; no V4 API, secrets or automatic outreach."""
from .icp import grade
from .icp_context import evaluate
from .extraction_guard import apply_guard
from .next_step import recommend

def score(payload):
    raw,tasks=apply_guard(payload['raw'],payload['documents'])
    result=evaluate(raw,payload['documents'],payload.get('contexts',[]))
    result['review_tasks'].extend(tasks)
    result['needs_arbitration']=result['needs_arbitration'] or bool(tasks)
    return dict(decision=result,validated_raw=raw,next_step=recommend(raw,payload['documents'],result))
