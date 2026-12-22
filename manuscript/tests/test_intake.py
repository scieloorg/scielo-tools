from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from front.tests.test_docx import make_docx_bytes
from manuscript.models import Manuscript, ManuscriptRole
from manuscript.services.intake import (
    ManuscriptIntakeError,
    extract_all_from_docx,
    mark_article,
    mark_docx_into_manuscript,
    mark_original_docx,
    mark_translation_docx,
)

DOCX_PARAGRAPHS = [
    "Título de teste",
    "Ana Silva",
    "Introduction",
    "Corpo do artigo",
    "References",
    "Smith J. A paper. 2020.",
]


def _docx(name="article.docx"):
    return SimpleUploadedFile(name, make_docx_bytes(DOCX_PARAGRAPHS))


class IntakeTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="editor", password="secret"
        )
        self.tasks = [
            patch(
                "reference.tasks.mark_reference_texts_task.apply_async",
                return_value=type("R", (), {"id": "back"})(),
            ),
            patch(
                "front.tasks.mark_front_text.apply_async",
                return_value=type("R", (), {"id": "front"})(),
            ),
            patch(
                "body.tasks.mark_body_text.apply_async",
                return_value=type("R", (), {"id": "body"})(),
            ),
        ]
        for item in self.tasks:
            item.start()
            self.addCleanup(item.stop)

    def test_extract_all_from_empty_docx_raises(self):
        upload = SimpleUploadedFile("empty.docx", b"not-a-docx")
        with self.assertRaises(ManuscriptIntakeError):
            extract_all_from_docx(upload)

    def test_mark_original_rejects_unknown_language(self):
        with self.assertRaises(ManuscriptIntakeError):
            mark_original_docx("xx", _docx())

    def test_mark_article_rejects_same_or_unknown_language(self):
        with self.assertRaises(ManuscriptIntakeError):
            mark_article(_docx("pt.docx"), "pt", _docx("en.docx"), "pt")
        with self.assertRaises(ManuscriptIntakeError):
            mark_article(_docx("pt.docx"), "pt", _docx("fr.docx"), "fr")

    def test_mark_translation_missing_original_and_duplicate(self):
        with self.assertRaises(ManuscriptIntakeError):
            mark_translation_docx(999999, "en", _docx())
        original = mark_original_docx("pt", _docx("orig.docx"))
        mark_translation_docx(original, "en", _docx("en.docx"))
        with self.assertRaises(ManuscriptIntakeError):
            mark_translation_docx(original.pk, "en", _docx("en2.docx"))

    def test_mark_docx_into_manuscript_creates_and_reuses(self):
        manuscript = Manuscript(
            title="Created",
            creator=self.user,
            role=ManuscriptRole.ORIGINAL,
            language="pt",
        )
        stored, extracted, created = mark_docx_into_manuscript(
            manuscript,
            _docx("created.docx"),
            user=self.user,
        )
        self.assertTrue(created)
        self.assertTrue(extracted["front_text"])
        reused, _extracted, created_again = mark_docx_into_manuscript(
            Manuscript(
                title="Created again",
                creator=self.user,
                role=ManuscriptRole.ORIGINAL,
                language="pt",
            ),
            _docx("created.docx"),
            user=self.user,
            sync_metadata=False,
        )
        self.assertFalse(created_again)
        self.assertEqual(reused.pk, stored.pk)

    def test_mark_article_creates_original_and_translation(self):
        original, translation = mark_article(
            _docx("orig.docx"),
            "pt",
            _docx("en.docx"),
            "en",
            incorporate=True,
        )
        self.assertEqual(original.language, "pt")
        self.assertEqual(translation.language, "en")
        self.assertTrue(translation.incorporate_requested)
        self.assertEqual(translation.source_manuscript_id, original.pk)
