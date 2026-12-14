import hashlib
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from front.tests.test_docx import make_docx_bytes
from manuscript.models import Manuscript, ManuscriptStatus
from manuscript.services.intake import ManuscriptIntakeError, mark_translation_docx
from manuscript.tests.helpers import sample_article_xml

DOCX_PARAGRAPHS = [
    "Título de teste",
    "Ana Silva",
    "Introduction",
    "Corpo do artigo",
    "References",
    "Smith J. A paper. 2020.",
]


def _docx_bytes():
    return make_docx_bytes(DOCX_PARAGRAPHS)


class TranslationApiTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.owner = user_model.objects.create_user(
            username="owner", password="secret"
        )
        self.other = user_model.objects.create_user(
            username="other", password="secret"
        )
        self.original = Manuscript.objects.create(
            title="Original",
            creator=self.owner,
            language="pt",
            status=ManuscriptStatus.VALIDATED,
            article_type="research-article",
            specific_use="sps-1.10",
            assembled_xml=sample_article_xml(language="pt", title="Titulo"),
        )
        self.client = APIClient()
        token = RefreshToken.for_user(self.owner)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token.access_token}")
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

    def _upload(self, language="en", name="en.docx"):
        return self.client.post(
            f"/api/v1/manuscripts/{self.original.pk}/translations/",
            {
                "language": language,
                "file": SimpleUploadedFile(
                    name,
                    _docx_bytes(),
                    content_type=(
                        "application/vnd.openxmlformats-officedocument."
                        "wordprocessingml.document"
                    ),
                ),
            },
            format="multipart",
        )

    def test_create_lists_and_hides_other_users(self):
        response = self._upload()
        self.assertEqual(response.status_code, 201, response.content)
        payload = response.json()
        self.assertEqual(payload["language"], "en")
        self.assertEqual(payload["subarticle_id"], "S1")
        self.assertEqual(payload["incorporation_status"], "draft")
        self.assertIn("marking_status", payload)
        translation = self.original.translations.get()
        self.assertEqual(translation.article_type, "research-article")
        self.assertEqual(translation.specific_use, "sps-1.10")
        self.assertEqual(translation.role, "translation")
        self.original.refresh_from_db()
        self.assertNotIn("sub-article", self.original.assembled_xml)
        listed = self.client.get(
            f"/api/v1/manuscripts/{self.original.pk}/translations/"
        )
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()[0]["id"], translation.pk)
        detail = self.client.get(
            f"/api/v1/manuscripts/{self.original.pk}/translations/{translation.pk}/"
        )
        self.assertEqual(detail.status_code, 200)
        self.assertIn("overall", detail.json()["marking_status"])
        other = APIClient()
        other.force_authenticate(self.other)
        hidden = other.get(
            f"/api/v1/manuscripts/{self.original.pk}/translations/",
            follow=True,
        )
        self.assertEqual(hidden.status_code, 404)

    def test_duplicate_and_same_language_are_rejected(self):
        self.assertEqual(self._upload().status_code, 201)
        before = self.original.assembled_xml
        again = self._upload()
        self.assertEqual(again.status_code, 400)
        same = self._upload(language="pt")
        self.assertEqual(same.status_code, 400)
        unknown = self._upload(language="fr")
        self.assertEqual(unknown.status_code, 400)
        self.assertEqual(self.original.translations.count(), 1)
        self.original.refresh_from_db()
        self.assertEqual(self.original.assembled_xml, before)

    def test_incorporate_withdraw_and_xml(self):
        created = self._upload()
        translation = self.original.translations.get()
        translation.assembled_xml = sample_article_xml(
            language="en",
            title="English title",
            doi="10.1590/en",
        )
        translation.incorporation_status = "marked"
        translation.save(update_fields=["assembled_xml", "incorporation_status"])
        missing = self.client.post(
            f"/api/v1/manuscripts/{self.original.pk}/translations/"
            f"{translation.pk}/incorporate/"
        )
        self.assertEqual(missing.status_code, 200, missing.content)
        self.original.refresh_from_db()
        self.assertEqual(self.original.status, ManuscriptStatus.VALIDATED)
        self.assertIn("<sub-article", self.original.assembled_xml)
        canonical = self.client.get(f"/api/v1/manuscripts/{self.original.pk}/xml/")
        self.assertEqual(canonical.status_code, 200)
        self.assertIn(b"<sub-article", canonical.content)
        autonomous = self.client.get(
            f"/api/v1/manuscripts/{self.original.pk}/translations/"
            f"{translation.pk}/xml/"
        )
        self.assertIn(b"<article", autonomous.content)
        self.assertIn(b"<ref-list>", autonomous.content)
        self.assertNotIn(b"<sub-article", autonomous.content)
        withdrawn = self.client.post(
            f"/api/v1/manuscripts/{self.original.pk}/translations/"
            f"{translation.pk}/withdraw/"
        )
        self.assertEqual(withdrawn.status_code, 200, withdrawn.content)
        self.assertEqual(withdrawn.json()["incorporation_status"], "withdrawn")
        self.original.refresh_from_db()
        translation.refresh_from_db()
        self.assertNotIn("<sub-article", self.original.assembled_xml)
        self.assertIn("<article", translation.assembled_xml)
        self.assertEqual(created.status_code, 201)

    def test_mark_reports_running_marking(self):
        from manuscript.services.marking import MarkingError

        self._upload()
        translation = self.original.translations.get()
        with patch(
            "manuscript.api.v1.views.enqueue_manuscript_marking",
            side_effect=MarkingError("Front marking is already running"),
        ):
            response = self.client.post(
                f"/api/v1/manuscripts/{self.original.pk}/translations/"
                f"{translation.pk}/mark/"
            )
        self.assertEqual(response.status_code, 400)
        self.original.refresh_from_db()
        self.assertNotIn("sub-article", self.original.assembled_xml)

    def test_incorporate_rejects_incomplete_translation_without_writing(self):
        self._upload()
        translation = self.original.translations.get()
        before = self.original.assembled_xml
        response = self.client.post(
            f"/api/v1/manuscripts/{self.original.pk}/translations/"
            f"{translation.pk}/incorporate/"
        )
        self.assertEqual(response.status_code, 400)
        self.original.refresh_from_db()
        self.assertEqual(self.original.assembled_xml, before)

    def test_same_hash_does_not_reopen_the_original(self):
        payload = _docx_bytes()
        self.original.source_sha256 = hashlib.sha256(payload).hexdigest()
        self.original.front_marked_xml = "<front>keep</front>"
        self.original.save(update_fields=["source_sha256", "front_marked_xml"])
        upload = SimpleUploadedFile("en.docx", payload)
        with self.assertRaises(ManuscriptIntakeError):
            mark_translation_docx(self.original, "en", upload)
        self.original.refresh_from_db()
        self.assertEqual(self.original.front_marked_xml, "<front>keep</front>")
        self.assertFalse(self.original.translations.exists())


class TranslationCommandTests(TestCase):
    def setUp(self):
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
        ]
        for item in self.tasks:
            item.start()
            self.addCleanup(item.stop)

    def test_ingest_translation_command_does_not_incorporate(self):
        original = Manuscript.objects.create(
            title="Original",
            language="pt",
            assembled_xml=sample_article_xml(language="pt"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ean-2025-0195-en.docx"
            path.write_bytes(_docx_bytes())
            call_command(
                "mark_translation",
                original.pk,
                "--language",
                "en",
                "--docx",
                str(path),
            )
        original.refresh_from_db()
        translation = original.translations.get()
        self.assertEqual(translation.language, "en")
        self.assertEqual(translation.subarticle_id, "S1")
        self.assertFalse(translation.incorporate_requested)
        self.assertNotIn("sub-article", original.assembled_xml)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "again.docx"
            path.write_bytes(_docx_bytes())
            with self.assertRaises(CommandError):
                call_command(
                    "mark_translation",
                    original.pk,
                    "--language",
                    "en",
                    "--docx",
                    str(path),
                )

    def test_ingest_original_and_translation_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            original_path = Path(tmp) / "ean-2025-0195-pt.docx"
            translation_path = Path(tmp) / "ean-2025-0195-en.docx"
            original_path.write_bytes(_docx_bytes())
            translation_path.write_bytes(
                make_docx_bytes(
                    [
                        "English title",
                        "Ana Silva",
                        "Introduction",
                        "Translated body",
                        "References",
                        "Smith J. A paper. 2020.",
                    ]
                )
            )
            call_command(
                "mark_article",
                "--language",
                "pt",
                "--docx",
                str(original_path),
                "--translation-language",
                "en",
                "--translation-docx",
                str(translation_path),
            )
        original = Manuscript.objects.get(role="original")
        translation = original.translations.get()
        self.assertEqual(original.language, "pt")
        self.assertEqual(translation.language, "en")
        self.assertEqual(translation.subarticle_id, "S1")
        self.assertNotIn("sub-article", original.assembled_xml or "")
