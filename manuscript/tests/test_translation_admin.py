from pathlib import Path
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from front.tests.test_docx import make_docx_bytes
from manuscript.models import (
    IncorporationStatus,
    Manuscript,
    ManuscriptRole,
    ManuscriptStatus,
)
from manuscript.tests.helpers import sample_article_xml

DOCX_PARAGRAPHS = [
    "Título de teste",
    "Ana Silva",
    "Introduction",
    "Corpo do artigo",
    "References",
    "Smith J. A paper. 2020.",
]


def _docx(name="en.docx"):
    return SimpleUploadedFile(
        name,
        make_docx_bytes(DOCX_PARAGRAPHS),
        content_type=(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ),
    )


class TranslationAdminTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username="editor",
            email="editor@example.com",
            password="secret",
        )
        self.client.force_login(self.user)
        self.original = Manuscript.objects.create(
            title="Artigo original",
            creator=self.user,
            language="pt",
            status=ManuscriptStatus.VALIDATED,
            article_type="research-article",
            specific_use="sps-1.10",
            assembled_xml=sample_article_xml(language="pt", title="Titulo"),
        )
        self.page_url = reverse("manuscript_translations", args=[self.original.pk])
        self.tasks = [
            patch(
                "reference.tasks.mark_reference_texts_task.apply_async",
                return_value=MagicMock(id="back"),
            ),
            patch(
                "front.tasks.mark_front_text.apply_async",
                return_value=MagicMock(id="front"),
            ),
            patch(
                "body.tasks.mark_body_text.apply_async",
                return_value=MagicMock(id="body"),
            ),
            patch(
                "xml_manager.services.utils.validate_zip",
                return_value=([], []),
            ),
        ]
        for item in self.tasks:
            item.start()
            self.addCleanup(item.stop)

    def _translation(self, **kwargs):
        defaults = {
            "title": "Traducao escondida",
            "role": ManuscriptRole.TRANSLATION,
            "source_manuscript": self.original,
            "language": "en",
            "creator": self.user,
            "status": ManuscriptStatus.FRONT,
            "subarticle_id": "S1",
            "incorporation_status": IncorporationStatus.DRAFT,
            "article_type": self.original.article_type,
            "specific_use": self.original.specific_use,
        }
        defaults.update(kwargs)
        return Manuscript.objects.create(**defaults)

    def test_wizard_shows_translation_tab_and_add_button(self):
        translation = self._translation()
        response = self.client.get(
            reverse("manuscript_step_front", args=[self.original.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "English (en)")
        self.assertContains(
            response,
            reverse("manuscript_step_front", args=[translation.pk]),
        )
        self.assertContains(response, "manuscript-wizard__tab is-active")
        self.assertContains(response, "data-translation-add")
        self.assertContains(response, "drop-zone")
        self.assertContains(response, "manuscript/js/translations.js")
        self.assertContains(response, 'data-marking-part="validate"')
        self.assertContains(response, 'data-marking-part="package"')
        self.assertNotContains(response, 'data-marking-part="xml"')
        redirected = self.client.get(self.page_url)
        self.assertRedirects(
            redirected,
            reverse("manuscript_step_front", args=[self.original.pk]),
        )

    def test_add_button_hides_when_every_language_is_used(self):
        self._translation(language="en", subarticle_id="S1")
        self._translation(language="es", subarticle_id="S2", title="Traducao es")
        response = self.client.get(
            reverse("manuscript_step_front", args=[self.original.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Português (pt)")
        self.assertContains(response, "English (en)")
        self.assertContains(response, "Español (es)")
        self.assertNotContains(response, "data-translation-add")
        listed = self.client.get(reverse("wagtailsnippets_manuscript_manuscript:list"))
        self.assertContains(listed, ">EN</a>")
        self.assertContains(listed, ">ES</a>")
        self.assertNotContains(listed, "Traducao escondida")
        self.assertNotContains(listed, "Traducao es")

    def test_translation_hides_validate_and_package(self):
        translation = self._translation()
        front = reverse("manuscript_step_front", args=[translation.pk])
        response = self.client.get(front)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Português (pt)")
        self.assertContains(response, "Add translation to the original article")
        self.assertNotContains(response, "Remove language from the original article")
        html = response.content.decode()
        toolbar = html.split("manuscript-wizard__toolbar", 1)[1]
        toolbar = toolbar.split("manuscript-wizard__preview-title", 1)[0]
        self.assertIn("Add translation to the original article", toolbar)
        self.assertIn("Remove translation", toolbar)
        self.assertNotContains(response, 'data-marking-part="validate"')
        self.assertNotContains(response, 'data-marking-part="package"')
        self.assertContains(response, 'data-marking-part="xml"')
        self.assertContains(response, "Approve")
        blocked = self.client.get(
            reverse("manuscript_step_validate", args=[translation.pk])
        )
        self.assertRedirects(
            blocked,
            reverse("manuscript_step_back", args=[translation.pk]),
        )
        packaged = self.client.get(
            reverse("manuscript_step_package", args=[translation.pk])
        )
        self.assertRedirects(
            packaged,
            reverse("manuscript_step_back", args=[translation.pk]),
        )

    def test_translation_xml_step_shows_subarticle_in_the_marked_xml_editor(self):
        translation = self._translation(
            assembled_xml=sample_article_xml(
                language="en",
                title="English title",
                href="chart.jpg",
            ),
            id_suffix="01",
        )
        response = self.client.get(
            reverse("manuscript_step_xml", args=[translation.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "manuscript-xml-preview")
        self.assertContains(response, "readonly")
        self.assertContains(response, "sub-article")
        self.assertContains(response, "front-stub")
        self.assertContains(response, "English title")
        self.assertContains(response, "chart-en.jpg")
        self.assertContains(response, "article-type=&quot;translation&quot;")
        self.assertNotContains(response, "ref-list")
        self.assertNotContains(response, 'data-marking-part="validate"')
        original = self.client.get(
            reverse("manuscript_step_xml", args=[self.original.pk])
        )
        self.assertRedirects(
            original,
            reverse("manuscript_step_validate", args=[self.original.pk]),
        )

    def test_translation_xml_step_waits_until_the_article_is_complete(self):
        translation = self._translation()
        response = self.client.get(
            reverse("manuscript_step_xml", args=[translation.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "The translation XML appears when front, body and back are marked.",
        )
        self.assertNotContains(response, "manuscript-xml-preview")

    def test_approve_back_of_translation_stays_on_back(self):
        translation = self._translation(status=ManuscriptStatus.BACK)
        response = self.client.post(
            reverse("manuscript_step_back", args=[translation.pk]),
            {"action": "approve"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'data-marking-part="validate"')
        self.assertNotContains(response, "Approve and validate")
        self.assertContains(response, ">Approve<")

    def test_ajax_creates_translation(self):
        response = self.client.post(
            self.page_url,
            {"language": "en", "file": _docx()},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 201, response.content)
        payload = response.json()
        self.assertTrue(payload["success"])
        self.assertEqual(payload["language"], "en")
        translation = self.original.translations.get()
        self.assertEqual(
            payload["step_url"],
            reverse("manuscript_step_front", args=[translation.pk]),
        )
        self.assertEqual(translation.role, ManuscriptRole.TRANSLATION)
        self.assertEqual(translation.language, "en")
        self.assertEqual(translation.subarticle_id, "S1")
        self.assertEqual(translation.updated_by, self.user)

    def test_ajax_rejects_same_unknown_and_duplicate_language(self):
        created = self.client.post(
            self.page_url,
            {"language": "en", "file": _docx("en.docx")},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(created.status_code, 201, created.content)
        before = self.original.assembled_xml
        duplicate = self.client.post(
            self.page_url,
            {"language": "en", "file": _docx("again.docx")},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        same = self.client.post(
            self.page_url,
            {"language": "pt", "file": _docx("pt.docx")},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        unknown = self.client.post(
            self.page_url,
            {"language": "fr", "file": _docx("fr.docx")},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        for response in (duplicate, same, unknown):
            self.assertEqual(response.status_code, 400, response.content)
            self.assertTrue(response.json()["error_message"])
        self.assertEqual(self.original.translations.count(), 1)
        self.original.refresh_from_db()
        self.assertEqual(self.original.assembled_xml, before)

    def test_upload_script_writes_the_error_on_the_queue_row(self):
        source = Path("manuscript/static/manuscript/js/translations.js").read_text(
            encoding="utf-8"
        )
        self.assertIn("data-queue-error", source)
        self.assertIn("error_message", source)
        self.assertIn("item.error.textContent = message", source)

    def test_incorporate_and_withdraw(self):
        translation = self._translation(
            assembled_xml=sample_article_xml(
                language="en",
                title="English title",
                doi="10.1590/en",
            ),
            incorporation_status=IncorporationStatus.MARKED,
        )
        front_url = reverse("manuscript_step_front", args=[translation.pk])
        page = self.client.get(front_url)
        self.assertContains(page, "Add translation to the original article")
        incorporate_url = reverse(
            "manuscript_translation_incorporate",
            args=[self.original.pk, translation.pk],
        )
        incorporated = self.client.post(incorporate_url, {"step": "front"})
        self.assertRedirects(incorporated, front_url)
        self.original.refresh_from_db()
        translation.refresh_from_db()
        self.assertEqual(self.original.status, ManuscriptStatus.VALIDATED)
        self.assertEqual(
            translation.incorporation_status, IncorporationStatus.INCORPORATED
        )
        self.assertIn("<sub-article", self.original.assembled_xml)
        incorporated_page = self.client.get(front_url)
        self.assertContains(
            incorporated_page, "Remove language from the original article"
        )
        self.assertNotContains(
            incorporated_page,
            "Add translation to the original article",
        )
        withdraw_url = reverse(
            "manuscript_translation_withdraw",
            args=[self.original.pk, translation.pk],
        )
        withdrawn = self.client.post(withdraw_url, {"step": "front"})
        self.assertRedirects(withdrawn, front_url)
        self.original.refresh_from_db()
        translation.refresh_from_db()
        self.assertEqual(
            translation.incorporation_status, IncorporationStatus.WITHDRAWN
        )
        self.assertNotIn("<sub-article", self.original.assembled_xml)
        self.assertIn("<article", translation.assembled_xml)

    def test_incorporate_incomplete_does_not_write(self):
        translation = self._translation()
        before = self.original.assembled_xml
        response = self.client.post(
            reverse(
                "manuscript_translation_incorporate",
                args=[self.original.pk, translation.pk],
            ),
            {"step": "front"},
        )
        self.assertRedirects(
            response,
            reverse("manuscript_step_front", args=[translation.pk]),
        )
        self.original.refresh_from_db()
        translation.refresh_from_db()
        self.assertEqual(self.original.assembled_xml, before)
        self.assertEqual(translation.incorporation_status, IncorporationStatus.DRAFT)
        self.assertTrue(translation.incorporate_requested)

    def test_remove_translation_returns_to_the_original(self):
        translation = self._translation()
        before = self.original.assembled_xml
        front_url = reverse("manuscript_step_front", args=[translation.pk])
        self.assertContains(self.client.get(front_url), "Remove translation")
        removed = self.client.post(
            reverse(
                "manuscript_translation_remove",
                args=[self.original.pk, translation.pk],
            ),
            {"step": "body"},
        )
        self.assertRedirects(
            removed,
            reverse("manuscript_step_body", args=[self.original.pk]),
        )
        self.original.refresh_from_db()
        self.assertFalse(Manuscript.objects.filter(pk=translation.pk).exists())
        self.assertEqual(self.original.assembled_xml, before)
        page = self.client.get(reverse("manuscript_step_body", args=[self.original.pk]))
        self.assertNotContains(page, front_url)

    def test_remove_incorporated_translation_drops_the_subarticle(self):
        translation = self._translation(
            assembled_xml=sample_article_xml(
                language="en",
                title="English title",
                doi="10.1590/en",
            ),
            incorporation_status=IncorporationStatus.MARKED,
        )
        self.client.post(
            reverse(
                "manuscript_translation_incorporate",
                args=[self.original.pk, translation.pk],
            ),
            {"step": "front"},
        )
        removed = self.client.post(
            reverse(
                "manuscript_translation_remove",
                args=[self.original.pk, translation.pk],
            ),
            {"step": "front"},
        )
        self.assertRedirects(
            removed,
            reverse("manuscript_step_front", args=[self.original.pk]),
        )
        self.original.refresh_from_db()
        self.assertFalse(Manuscript.objects.filter(pk=translation.pk).exists())
        self.assertNotIn("<sub-article", self.original.assembled_xml)

    def test_list_shows_language_code_and_hides_translation_title(self):
        self._translation()
        response = self.client.get(
            reverse("wagtailsnippets_manuscript_manuscript:list")
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.original.title)
        translation = self.original.translations.get()
        self.assertContains(
            response,
            reverse("manuscript_step_front", args=[translation.pk]),
        )
        self.assertContains(response, ">EN</a>")
        self.assertNotContains(response, "Traducao escondida")

    def test_owner_opens_translation_marking_and_breadcrumb_returns(self):
        owner = get_user_model().objects.create_user(
            username="owner",
            email="owner@example.com",
            password="secret",
        )
        permissions = Permission.objects.filter(
            codename__in=[
                "access_admin",
                "add_manuscript",
                "change_manuscript",
                "delete_manuscript",
                "view_manuscript",
            ]
        )
        owner.user_permissions.add(*permissions)
        self.original.creator = owner
        self.original.save(update_fields=["creator"])
        translation = self._translation(creator=owner)
        other = get_user_model().objects.create_user(
            username="other",
            email="other@example.com",
            password="secret",
        )
        other.user_permissions.add(*permissions)
        self.client.force_login(other)
        hidden = self.client.get(self.page_url, follow=True)
        self.assertEqual(hidden.status_code, 404)
        blocked = self.client.get(
            reverse("manuscript_step_front", args=[translation.pk]),
            follow=True,
        )
        self.assertEqual(blocked.status_code, 404)
        blocked_remove = self.client.post(
            reverse(
                "manuscript_translation_remove",
                args=[self.original.pk, translation.pk],
            ),
            {"step": "front"},
            follow=True,
        )
        self.assertEqual(blocked_remove.status_code, 404)
        self.assertTrue(Manuscript.objects.filter(pk=translation.pk).exists())
        self.client.force_login(owner)
        opened = self.client.get(
            reverse("manuscript_step_front", args=[translation.pk])
        )
        self.assertEqual(opened.status_code, 200)
        self.assertContains(opened, "Português (pt)")
        self.assertContains(opened, "Add translation to the original article")
        self.assertContains(opened, "Remove translation")
        self.assertNotContains(opened, 'data-marking-part="validate"')


class TranslationQueueScriptTests(TestCase):
    def test_filename_suffix_is_a_language_hint(self):
        source = Path("manuscript/static/manuscript/js/translations.js").read_text(
            encoding="utf-8"
        )
        self.assertIn("function languageFromName(name, codes)", source)
        self.assertIn("(?:^|[-_.])(pt|en|es)$", source)
