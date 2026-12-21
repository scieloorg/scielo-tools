import io
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from PIL import Image
from wagtail.models import Collection

from body.exceptions import BodyDocxError, BodyImageError
from front.exceptions import FrontDocxError
from manuscript.forms import (
    BackStepForm,
    BodyStepForm,
    FrontStepForm,
    ManuscriptCreateForm,
    MultipleFileField,
    validate_docx_file,
)
from reference.exceptions import DocxReferencesError


def jpeg_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (2, 2), color=(0, 255, 0)).save(buffer, format="JPEG")
    return buffer.getvalue()


class ValidateDocxFileTests(TestCase):
    def test_empty_upload_is_returned(self):
        self.assertIsNone(validate_docx_file(None))

    def test_non_docx_raises(self):
        upload = SimpleUploadedFile("notes.txt", b"hello")
        with self.assertRaises(ValidationError):
            validate_docx_file(upload)

    def test_empty_docx_raises(self):
        upload = SimpleUploadedFile("empty.docx", b"")
        with self.assertRaises(ValidationError):
            validate_docx_file(upload)

    def test_docx_is_accepted(self):
        upload = SimpleUploadedFile("article.docx", b"PK")
        self.assertIs(validate_docx_file(upload), upload)


class ManuscriptCreateFormTests(TestCase):
    def test_save_wagtail_document_without_collection(self):
        form = ManuscriptCreateForm()
        upload = SimpleUploadedFile("source.docx", b"PK-docx")
        document = form.save_wagtail_document(upload)
        self.assertEqual(document.title, "source.docx")
        self.assertTrue(document.file)

    def test_save_wagtail_document_with_collection(self):
        form = ManuscriptCreateForm()
        collection = Collection.get_first_root_node().add_child(name="ms-docs")
        upload = SimpleUploadedFile("source.docx", b"PK-docx")
        document = form.save_wagtail_document(upload, collection=collection)
        self.assertEqual(document.collection_id, collection.pk)

    def test_clean_source_docx_rejects_empty_file(self):
        form = ManuscriptCreateForm(
            data={"title": "T", "article_type": "research-article", "language": "pt"},
            files={"source_docx": SimpleUploadedFile("empty.docx", b"")},
        )
        self.assertFalse(form.is_valid())
        self.assertIn("source_docx", form.errors)


class StepFormExtractTests(TestCase):
    def test_front_extract_requires_text_or_docx(self):
        form = FrontStepForm(data={"source_text": ""})
        self.assertTrue(form.is_valid())
        with self.assertRaises(ValidationError):
            form.extract_text()

    def test_front_extract_returns_source_text(self):
        form = FrontStepForm(data={"source_text": "  Title  "})
        self.assertTrue(form.is_valid())
        text, counts = form.extract_text()
        self.assertEqual(text, "Title")
        self.assertIsNone(counts)

    def test_front_extract_docx_error_becomes_validation_error(self):
        form = FrontStepForm(
            data={},
            files={"docx_file": SimpleUploadedFile("front.docx", b"PK")},
        )
        self.assertTrue(form.is_valid())
        with patch(
            "manuscript.forms.front_from_docx_upload",
            side_effect=FrontDocxError("bad front"),
        ):
            with self.assertRaises(ValidationError):
                form.extract_text()

    def test_front_extract_docx_success(self):
        form = FrontStepForm(
            data={},
            files={"docx_file": SimpleUploadedFile("front.docx", b"PK")},
        )
        self.assertTrue(form.is_valid())
        with patch(
            "manuscript.forms.front_from_docx_upload",
            return_value=("Front text", {"fig_count": "1"}),
        ):
            text, counts = form.extract_text()
        self.assertEqual(text, "Front text")
        self.assertEqual(counts, {"fig_count": "1"})

    def test_body_extract_requires_text_or_docx(self):
        form = BodyStepForm(data={"source_text": ""})
        self.assertTrue(form.is_valid())
        with self.assertRaises(ValidationError):
            form.extract_text()

    def test_body_extract_docx_error_becomes_validation_error(self):
        form = BodyStepForm(
            data={},
            files={"docx_file": SimpleUploadedFile("body.docx", b"PK")},
        )
        self.assertTrue(form.is_valid())
        with patch(
            "manuscript.forms.body_from_docx_upload",
            side_effect=BodyDocxError("bad body"),
        ):
            with self.assertRaises(ValidationError):
                form.extract_text()

    def test_body_extract_docx_success(self):
        form = BodyStepForm(
            data={},
            files={"docx_file": SimpleUploadedFile("body.docx", b"PK")},
        )
        self.assertTrue(form.is_valid())
        with patch(
            "manuscript.forms.body_from_docx_upload",
            return_value=("Body text", [{"id": "t1"}], [{"id": "f1"}]),
        ):
            text, tables, figures = form.extract_text()
        self.assertEqual(text, "Body text")
        self.assertEqual(tables, [{"id": "t1"}])
        self.assertEqual(figures, [{"id": "f1"}])

    def test_back_extract_requires_text_or_docx(self):
        form = BackStepForm(data={"source_text": ""})
        self.assertTrue(form.is_valid())
        with self.assertRaises(ValidationError):
            form.extract_text()

    def test_back_extract_docx_error_becomes_validation_error(self):
        form = BackStepForm(
            data={},
            files={"docx_file": SimpleUploadedFile("back.docx", b"PK")},
        )
        self.assertTrue(form.is_valid())
        with patch(
            "manuscript.forms.references_from_docx_upload",
            side_effect=DocxReferencesError("bad refs"),
        ):
            with self.assertRaises(ValidationError):
                form.extract_text()

    def test_back_extract_docx_success(self):
        form = BackStepForm(
            data={},
            files={"docx_file": SimpleUploadedFile("back.docx", b"PK")},
        )
        self.assertTrue(form.is_valid())
        with patch(
            "manuscript.forms.references_from_docx_upload",
            return_value="Smith J. 2024.",
        ):
            self.assertEqual(form.extract_text(), "Smith J. 2024.")

    def test_step_form_rejects_empty_docx(self):
        form = FrontStepForm(
            data={},
            files={"docx_file": SimpleUploadedFile("empty.docx", b"")},
        )
        self.assertFalse(form.is_valid())
        self.assertIn("docx_file", form.errors)


class BodyImageFormTests(TestCase):
    def test_images_zip_rejects_non_zip(self):
        form = BodyStepForm(
            data={"source_text": "Body"},
            files={"images_zip": SimpleUploadedFile("images.txt", b"nope")},
        )
        self.assertFalse(form.is_valid())
        self.assertIn("images_zip", form.errors)

    def test_images_zip_rejects_empty_zip(self):
        form = BodyStepForm(
            data={"source_text": "Body"},
            files={"images_zip": SimpleUploadedFile("images.zip", b"")},
        )
        self.assertFalse(form.is_valid())
        self.assertIn("images_zip", form.errors)

    def test_body_image_error_becomes_validation_error(self):
        form = BodyStepForm(
            data={"source_text": "Body"},
            files={"images": SimpleUploadedFile("fig-1.jpg", jpeg_bytes())},
        )
        with patch(
            "manuscript.forms.collect_image_assets",
            side_effect=BodyImageError("bad image"),
        ):
            self.assertFalse(form.is_valid())
        self.assertTrue(form.non_field_errors())

    def test_multiple_file_field_accepts_single_file_and_empty(self):
        field = MultipleFileField(required=False)
        self.assertEqual(field.clean(None), [])
        upload = SimpleUploadedFile("fig-1.jpg", jpeg_bytes())
        cleaned = field.clean(upload)
        self.assertEqual(len(cleaned), 1)
        self.assertEqual(cleaned[0].name, "fig-1.jpg")
        listed = field.clean([upload])
        self.assertEqual(len(listed), 1)
