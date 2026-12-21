from django.test import SimpleTestCase

from core.document_sections import back_matter_lines


class BackMatterLinesTests(SimpleTestCase):
    def test_skips_blank_lines_before_boundary(self):
        lines = [
            "Conflict of interest: none declared.",
            "",
            "References",
        ]
        move, copy = back_matter_lines(lines, 2)
        self.assertEqual(move, [0])
        self.assertEqual(copy, [])
