"""Append the scoped sales rules, preserving an existing workspace AGENTS.md."""
import argparse
from datetime import datetime,timezone
from pathlib import Path
import shutil
import hashlib

V1_RULES_SHA256='939b3c570bf109a9867a2888110430ce4360d2ddecd3277d0a9d7b446311908b'
V2_WEATHER_RULES_SHA256='726bac47bfa3de588d05cd8cc0ac521e87673ca32eca1cf1ecedd0f5b6ac4fce'
V2_SUMMARY_RULES_SHA256='0c8b2224650421e2f2b30ead8b3519db511c48d1d147b5f23c8214dda974af8b'
V2_FUZZY_RULES_SHA256='c2ef142779ee6eb225c37ebf408841fc009cf2922e2ed0f1b40c4f46ae525bed'
REVIEWED_SERVER_RULES_SHA256='9a01fec050a0658ec84762f7b20511fec5de1b8a25c9f1feb829bd4909c9c41e'
EXPANDED_V5_RULES_SHA256='ba56a20ea713e13b22672bea426c1eeb723c85a689e3940e1c61f2d405907876'

def build_rules(existing,fragment):
    """Replace only a verified scope section; preserve all surrounding workspace rules."""
    fixture=Path(__file__).resolve().parents[1]/'tests/fixtures/rules-v4.md'
    if fixture.exists():
        old=fixture.read_bytes().rstrip(b'\r\n')
        if existing.count(old)==1:
            return existing.replace(old,fragment.rstrip(b'\r\n'),1)
    for version in (1,2):
        opening=f'<!-- UTIDE_SALES_SCOPE_V{version} -->'.encode()
        closing=f'<!-- /UTIDE_SALES_SCOPE_V{version} -->'.encode()
        if opening not in existing and closing not in existing: continue
        if existing.count(opening)!=1 or existing.count(closing)!=1:
            raise ValueError('职责规则标记不完整或重复，未修改。')
        other=f'UTIDE_SALES_SCOPE_V{3-version}'.encode()
        if other in existing: raise ValueError('职责规则存在多个版本，未修改。')
        start=existing.index(opening)
        end=existing.index(closing)+len(closing)
        if end<=start: raise ValueError('职责规则标记顺序不正确，未修改。')
        section=existing[start:end]
        expected=fragment.rstrip(b'\r\n')
        if section==expected: return existing
        reviewed_server = hashlib.sha256(section.replace(b'\r\n',b'\n')).hexdigest() in {REVIEWED_SERVER_RULES_SHA256,EXPANDED_V5_RULES_SHA256}
        if not reviewed_server and hashlib.sha256(section).hexdigest() not in {V1_RULES_SHA256,V2_WEATHER_RULES_SHA256,V2_SUMMARY_RULES_SHA256,V2_FUZZY_RULES_SHA256,"578a45bbf1d2dfab36d1dd00a563a2e2318828e26021f6304acf9810297b0b96","a444e55f054c6df0e2113694487948abd790ba86425f1b9201dc990d794d68f9"}:
            raise ValueError('已有职责规则经过定制或版本未知，请人工核对，未修改。')
        return existing[:start]+expected+existing[end:]
    return existing+b'\n\n'+fragment

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--workspace',required=True)
    p.add_argument('--apply',action='store_true')
    p.add_argument('--backup-root')
    a=p.parse_args()
    target=Path(a.workspace).resolve()/'AGENTS.md'
    existing=target.read_bytes()
    fragment=(Path(__file__).resolve().parents[1]/'runtime/AGENTS.fragment.md').read_bytes()
    updated=build_rules(existing,fragment)
    if updated==existing: print('同版职责规则已存在，未修改。');return
    if not a.apply: print('职责规则可追加或升级；仅检查，未修改：'+str(target));return
    if not a.backup_root: p.error('应用前必须指定 --backup-root。')
    backup=Path(a.backup_root)/('wecom-entry-rules-before-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f'))
    backup.mkdir(parents=True,exist_ok=False)
    shutil.copy2(target,backup/'AGENTS.md')
    target.write_bytes(updated)
    print('已保留原文件其他内容并追加或升级职责规则。备份：'+str(backup))

if __name__=='__main__': main()
