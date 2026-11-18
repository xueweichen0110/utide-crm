"""Preview-first r12 card transport on known channel fingerprints."""
from pathlib import Path
import scripts.install_shared_crm_channel as base
from scripts.patch_crm_review_cards import patch_monitor
ROOT=Path(__file__).resolve().parents[1]
original_build_plan=base.build_plan

def build_plan(plugin):
    base.ROOT=ROOT
    changes=original_build_plan(plugin)
    target=Path(plugin)/'dist/src/monitor.js'
    source=changes.get('dist/src/monitor.js',target.read_bytes())
    updated=patch_monitor(source.decode('utf-8')).encode()
    if updated!=target.read_bytes():changes['dist/src/monitor.js']=updated
    return changes

if __name__=='__main__':
    base.build_plan=build_plan
    base.main()
