"""Apply the unified CRM source plan; preview by default, no restart or DB operations."""
from pathlib import Path
import scripts.apply_shared_crm_backend as base
from scripts.crm_function_patch import plan as function_plan
ROOT=Path(__file__).resolve().parents[1]
original_plan=base.plan

def plan(root):
    base.ROOT=ROOT
    full=original_plan(root)
    partial=function_plan(root,ROOT/'backend-function-patches.json')
    if set(full)&set(partial):raise ValueError('Overlapping source patches')
    return {**full,**partial}

if __name__=='__main__':
    base.plan=plan
    base.main()
