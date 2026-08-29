#!/bin/zsh

cd /Users/xueweichen/utide-crm-poc || exit 1

/Users/xueweichen/utide-crm-poc/.venv/bin/python \
  /Users/xueweichen/utide-crm-poc/run_sync.py \
  >> /Users/xueweichen/utide-crm-poc/logs/sync.log 2>&1
