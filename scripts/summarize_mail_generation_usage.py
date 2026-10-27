"""Summarize backend usage from Docker logs; no model/network/database calls."""
import argparse
from collections import Counter
import json
import sys


def summarize(lines, batch_id=None):
    groups={};seen=set()
    for line in lines:
        try:event=json.loads(line[line.index('{'):])
        except (ValueError,TypeError):continue
        if not isinstance(event,dict) or event.get('event')!='mail_generation_usage':continue
        if batch_id is not None and event.get('batch_id')!=batch_id:continue
        attempt=event.get('attempt_id')
        if not isinstance(attempt,str) or not attempt or attempt in seen:continue
        seen.add(attempt)
        key=(event.get('actor_tag'),event.get('batch_id'),event.get('model') or event.get('requested_model'))
        group=groups.setdefault(key,dict(actor_tag=key[0],batch_id=key[1],model=key[2],
            attempts=0,outcomes=Counter(),missing_usage_attempts=0,usage=Counter(),counter_samples=Counter()))
        group['attempts']+=1
        group['outcomes'][event.get('outcome','unknown')]+=1
        usage=event.get('usage')
        if not isinstance(usage,dict) or not usage:group['missing_usage_attempts']+=1;continue
        for name,value in usage.items():
            if type(value) is int and value>=0:
                group['usage'][name]+=value
                group['counter_samples'][name]+=1
    return {'scope':'backend_generation_only','groups':list(groups.values()),
        'note':'Provider counters overlap; do not add cache/reasoning counters to totals. Missing usage is unknown, not zero. Log retention limits completeness.'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--batch-id')
    args=parser.parse_args()
    print(json.dumps(summarize(sys.stdin,args.batch_id),ensure_ascii=False,indent=2))


if __name__=='__main__':main()
