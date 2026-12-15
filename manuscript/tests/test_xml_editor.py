from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.finders import find
from django.test import TestCase
from django.urls import reverse

from manuscript.models import Manuscript, ManuscriptStatus


class XmlEditorAssetsTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_superuser(
            username="editor", email="editor@example.com", password="secret"
        )
        self.client.force_login(user)
        self.manuscript = Manuscript.objects.create(
            title="bn-2025-1834",
            status=ManuscriptStatus.FRONT,
            creator=user,
        )

    def test_wizard_loads_codemirror_xml_editor(self):
        response = self.client.get(
            reverse("manuscript_step_front", args=[self.manuscript.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "manuscript/js/vendor/codemirror-xml.js")
        self.assertContains(response, "manuscript/js/xml-editor.js")
        content = response.content.decode()
        vendor_at = content.index("manuscript/js/vendor/codemirror-xml.js")
        editor_at = content.index("manuscript/js/xml-editor.js")
        self.assertLess(vendor_at, editor_at)
        self.assertIsNotNone(find("manuscript/js/vendor/codemirror-xml.js"))
        self.assertIsNotNone(find("manuscript/js/xml-editor.js"))

    def test_xml_editor_keeps_textarea_and_mounts_when_visible(self):
        source = Path("manuscript/static/manuscript/js/xml-editor.js").read_text(
            encoding="utf-8"
        )
        self.assertIn("textarea.manuscript-xml-preview", source)
        self.assertIn("manuscript-xml-preview--mounted", source)
        self.assertIn("EditorState.readOnly.of(readonly)", source)
        self.assertIn('addEventListener("submit"', source)
        self.assertIn("requestMeasure", source)
        self.assertIn('closest("[hidden]")', source)
        self.assertIn("data-manuscript-source-tab", source)
        self.assertIn("publication-type", source)
        self.assertIn("part-title", source)
        self.assertNotIn("chapter-title", source)
        bundle = Path(
            "manuscript/static/manuscript/js/vendor/codemirror-xml.js"
        ).read_text(encoding="utf-8")
        self.assertIn("ScieloCodeMirror", bundle)
        self.assertIn("MIT License", bundle)
