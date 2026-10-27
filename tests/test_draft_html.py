import unittest


class DraftHtmlTests(unittest.TestCase):
    def render(self,source,old,new):
        from app.mail.draft_html import update_html
        return update_html(source,old,new)

    def test_replaces_body_but_keeps_signature_styles_and_link_bytes(self):
        source='<div style="font:12px Arial">Hello,</div><div>Old business.</div><div style="color:blue">Nep<br><a href="https://utidebio.com">UtideBio.com</a></div>'
        result=self.render(source,'Hello,\nOld business.\nNep\nUtideBio.com','Hello,\nNew business.\nNep\nUtideBio.com')
        self.assertEqual(result,source.replace('Old','New'))

    def test_entities_and_text_across_inline_tags_preserve_tags(self):
        source='<p>We <b>manufacture</b> A &amp; B.</p><p>Nep</p>'
        result=self.render(source,'We manufacture A & B.\nNep','We supply A & B.\nNep')
        self.assertEqual(result,'<p>We <b>supply</b> A &amp; B.</p><p>Nep</p>')

    def test_changed_html_is_escaped_and_never_interpreted_as_markup(self):
        result=self.render('<p>Old text.</p>','Old text.','New <script> text.')
        self.assertIn('&lt;script&gt;',result)
        self.assertNotIn('<script>',result)

    def test_insertion_and_deletion_preserve_unchanged_paragraphs(self):
        result=self.render('<p>We make peptides.</p><p>Nep</p>','We make peptides.\nNep','We supply quality peptides.\nNep')
        self.assertIn('<p>Nep</p>',result)
        self.assertIn('supply quality',result)

    def test_mismatched_plain_or_edited_link_or_script_are_refused(self):
        for source,old,new in [('<p>Different</p>','Old','New'),
            ('<p><a href="https://old.test">old.test</a></p>','old.test','new.test'),
            ('<script>alert(1)</script><p>Old</p>','Old','New')]:
            with self.subTest(source=source):
                with self.assertRaises(ValueError):self.render(source,old,new)

    def test_no_change_preserves_all_html_bytes(self):
        source='<html><head><style>p {color:blue}</style></head><body><p>Old</p></body></html>'
        self.assertEqual(self.render(source,'Old','Old'),source)

    def test_unmappable_whitespace_changes_are_refused_instead_of_ignored(self):
        for current,proposed in [('Hello team.\nPlease review.','Hello team.\n\nPlease review.'),
            ('Hello team.\nPlease review.','Hello team. Please review.'),
            ('Hello team.\nPlease review.','Hello team.\n  Please check.'),
            ('Hello old.\nReview please.','Hello new. Review\nplease.')]:
            with self.subTest(proposed=proposed):
                with self.assertRaises(ValueError):self.render('<pre>'+current+'</pre>',current,proposed)
