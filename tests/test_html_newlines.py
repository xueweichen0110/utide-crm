import unittest
from app.mail.draft_html import update_html

class HtmlNewlineTests(unittest.TestCase):
    def test_transport_newlines_do_not_block_same_layout_edit(self):
        source='<div>Original text</div><div><br></div><div>Manual A1</div>'
        result=update_html(source,'Original text\r\n\r\nManual A1','Third version\n\nManual A1')
        self.assertIn('Third version',result)
        self.assertIn('<div>Manual A1</div>',result)

    def test_actual_paragraph_removal_still_rejected(self):
        with self.assertRaises(ValueError):
            update_html('<p>Original</p><p>Manual A1</p>','Original\r\nManual A1','Replacement')
