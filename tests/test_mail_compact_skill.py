"""Routing/content invariants, not a substitute for live model acceptance."""
from pathlib import Path
import tarfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
SKILL='openclaw-handoff/workspace/wecom-crm/skills/utide-first-contact-email/'


class CompactMailSkillTests(unittest.TestCase):
    def test_ordinary_mail_entry_is_less_than_one_third_of_previous(self):
        with tarfile.open(ROOT/'dist/utide-mail-acceptance-fix-20261024-v3-r1.tar.gz') as archive:
            before=archive.extractfile('utide-mail-acceptance-fix-20261024-v3-r1/'+SKILL+'SKILL.md').read().decode()
        after=(ROOT/SKILL/'SKILL.md').read_text(encoding='utf-8')
        self.assertLess(len(after),len(before)/3)
        self.assertIn('普通工作邮件',after)
        self.assertIn('仅销售开发信',after)
        self.assertNotIn('card_type',after)
        self.assertNotIn('references/products.md',after)

    def test_compact_entry_keeps_write_and_merge_protection(self):
        text=(ROOT/SKILL/'SKILL.md').read_text(encoding='utf-8')
        for invariant in ('edit_id','draft_created','outcome_unknown','draft_ambiguous',
                          'draft_merge_conflict','revision','draft_read','confirmation_token',
                          '只展示','不发送','不新建替代稿'):
            self.assertIn(invariant,text)

    def test_sales_reference_keeps_products_batch_research_and_source_contracts(self):
        text=(ROOT/SKILL/'references/sales-workflow.md').read_text(encoding='utf-8')
        for invariant in ('company.md','products.md','Amycretin','≥95.0%',
                          'mail_batch_action','research_action','card_type','2次搜索'):
            self.assertIn(invariant,text)
        self.assertNotIn('references/products.md',text)
