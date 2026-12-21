import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from manuscript.models import (
    Manuscript,
    ManuscriptPublication,
    ManuscriptRole,
    ManuscriptStatus,
)
from manuscript.publishers.base import PublishError
from manuscript.services.assembly import AssemblyError
from manuscript.services.marking import MarkingError
from manuscript.tests.helpers import attach_manuscript_figure, sample_article_xml


class ViewCoverageTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.owner = user_model.objects.create_user(
            username="owner",
            email="owner@example.com",
            password="secret",
        )
        self.other = user_model.objects.create_user(
            username="other",
            email="other@example.com",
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
        self.owner.user_permissions.add(*permissions)
        self.other.user_permissions.add(*permissions)
        self.manuscript = Manuscript.objects.create(
            title="Owned",
            creator=self.owner,
            status=ManuscriptStatus.FRONT,
            language="pt",
            assembled_xml=sample_article_xml(),
        )
        self.client.force_login(self.owner)

    def test_api_publish_success_and_missing_xml(self):
        url = reverse("manuscript_api_publish", args=[self.manuscript.pk])
        response = self.client.post(url)
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["status"], "pending")
        self.assertEqual(ManuscriptPublication.objects.count(), 1)
        empty = Manuscript.objects.create(title="Empty", creator=self.owner)
        missing = self.client.post(reverse("manuscript_api_publish", args=[empty.pk]))
        self.assertEqual(missing.status_code, 400)
        self.assertIn("error", missing.json())

    def test_api_publish_returns_publisher_error(self):
        url = reverse("manuscript_api_publish", args=[self.manuscript.pk])
        with patch(
            "manuscript.views.get_publisher",
        ) as mock_get:
            mock_get.return_value.publish.side_effect = PublishError("nope")
            response = self.client.post(url)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "nope")

    def test_other_user_cannot_open_or_publish(self):
        self.client.force_login(self.other)
        for name in (
            "manuscript_step_front",
            "manuscript_step_body",
            "manuscript_step_back",
            "manuscript_step_validate",
            "manuscript_step_package",
            "manuscript_api_marking_status",
        ):
            response = self.client.get(
                reverse(name, args=[self.manuscript.pk]),
                follow=True,
            )
            self.assertEqual(response.status_code, 404)
        publish = self.client.post(
            reverse("manuscript_api_publish", args=[self.manuscript.pk]),
            follow=True,
        )
        self.assertEqual(publish.status_code, 404)
        translations = self.client.post(
            reverse("manuscript_translations", args=[self.manuscript.pk]),
            {"language": "en"},
            follow=True,
        )
        self.assertEqual(translations.status_code, 404)

    def test_translations_missing_file_and_invalid_docx(self):
        url = reverse("manuscript_translations", args=[self.manuscript.pk])
        ajax_missing = self.client.post(
            url,
            {"language": "en"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(ajax_missing.status_code, 400)
        self.assertFalse(ajax_missing.json()["success"])
        html_missing = self.client.post(url, {"language": "en"})
        self.assertRedirects(
            html_missing,
            reverse("manuscript_step_front", args=[self.manuscript.pk]),
        )
        invalid = SimpleUploadedFile("notes.txt", b"not-docx")
        ajax_invalid = self.client.post(
            url,
            {"language": "en", "file": invalid},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(ajax_invalid.status_code, 400)
        html_invalid = self.client.post(
            url,
            {
                "language": "en",
                "file": SimpleUploadedFile("notes.txt", b"not-docx"),
            },
        )
        self.assertRedirects(
            html_invalid,
            reverse("manuscript_step_front", args=[self.manuscript.pk]),
        )

    def test_translations_non_ajax_success_redirects(self):
        from front.tests.test_docx import make_docx_bytes

        upload = SimpleUploadedFile(
            "en.docx",
            make_docx_bytes(
                [
                    "Title",
                    "Ana Silva",
                    "Introduction",
                    "Body text",
                    "References",
                    "Smith J. A paper. 2020.",
                ]
            ),
        )
        with (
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
        ):
            response = self.client.post(
                reverse("manuscript_translations", args=[self.manuscript.pk]),
                {"language": "en", "file": upload},
            )
        translation = self.manuscript.translations.get()
        self.assertRedirects(
            response,
            reverse("manuscript_step_front", args=[translation.pk]),
        )

    def test_api_save_endpoints_reject_invalid_json_and_marking_error(self):
        for name in (
            "manuscript_api_save_front",
            "manuscript_api_save_body",
            "manuscript_api_save_back",
        ):
            url = reverse(name, args=[self.manuscript.pk])
            bad = self.client.post(
                url,
                data="not-json",
                content_type="application/json",
            )
            self.assertEqual(bad.status_code, 400)
        with patch(
            "manuscript.views.save_front_marked",
            side_effect=MarkingError("front bad"),
        ):
            response = self.client.post(
                reverse("manuscript_api_save_front", args=[self.manuscript.pk]),
                data=json.dumps({"marked": {}}),
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 400)
        with patch(
            "manuscript.views.save_body_marked",
            side_effect=MarkingError("body bad"),
        ):
            response = self.client.post(
                reverse("manuscript_api_save_body", args=[self.manuscript.pk]),
                data=json.dumps({"marked": {}}),
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 400)
        with patch(
            "manuscript.views.save_references_from_payload",
            side_effect=MarkingError("back bad"),
        ):
            response = self.client.post(
                reverse("manuscript_api_save_back", args=[self.manuscript.pk]),
                data=json.dumps({"references": []}),
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 400)

    def test_preview_part_unknown_and_empty(self):
        unknown = self.client.get(
            reverse("manuscript_preview_part", args=[self.manuscript.pk, "nope"]),
            follow=True,
        )
        self.assertEqual(unknown.status_code, 404)
        empty = Manuscript.objects.create(
            title="No markup",
            creator=self.owner,
            status=ManuscriptStatus.FRONT,
        )
        response = self.client.get(
            reverse("manuscript_preview_part", args=[empty.pk, "front"]),
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "empty")

    def test_preview_pdf_oserror_shows_not_ready(self):
        from django.core.files.base import ContentFile
        from wagtail.documents.models import Document

        document = Document(title="article.pdf")
        document.file.save("article.pdf", ContentFile(b"%PDF"), save=True)
        self.manuscript.generated_pdf = document
        self.manuscript.save(update_fields=["generated_pdf"])
        with patch.object(document.file, "open", side_effect=OSError("gone")):
            with patch(
                "manuscript.views._manuscript_or_404",
                return_value=self.manuscript,
            ):
                response = self.client.get(
                    reverse("manuscript_preview_pdf", args=[self.manuscript.pk])
                )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "PDF is not ready.")

    def test_bulk_upload_without_files(self):
        url = reverse("manuscript_bulk_upload")
        ajax = self.client.post(url, {}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(ajax.status_code, 400)
        html = self.client.post(url, {})
        self.assertRedirects(html, url)

    def test_step_actions_cover_error_branches(self):
        front = reverse("manuscript_step_front", args=[self.manuscript.pk])
        self.client.post(
            front,
            {"action": "save_marked_xml", "front_marked_xml": "<front>"},
        )
        self.manuscript.status = ManuscriptStatus.DRAFT
        self.manuscript.save(update_fields=["status"])
        approve = self.client.post(front, {"action": "approve"})
        self.assertEqual(approve.status_code, 302)
        body = reverse("manuscript_step_body", args=[self.manuscript.pk])
        self.client.post(
            body,
            {"action": "save_marked_xml", "body_marked_xml": "<body>"},
        )
        self.client.post(body, {"action": "approve"})
        self.client.post(body, {"action": "back"})
        back = reverse("manuscript_step_back", args=[self.manuscript.pk])
        self.client.post(
            back,
            {"action": "save_marked_xml", "references_marked_xml": "<nope/>"},
        )
        self.client.post(back, {"action": "approve"})
        self.client.post(back, {"action": "back"})
        validate = reverse("manuscript_step_validate", args=[self.manuscript.pk])
        self.client.post(validate, {"action": "confirm"})
        with patch(
            "manuscript.views.run_manuscript_validation",
            side_effect=RuntimeError("validate failed"),
        ):
            self.client.post(validate, {"action": "validate"})
        package = reverse("manuscript_step_package", args=[self.manuscript.pk])
        with patch(
            "manuscript.views.build_sps_zip",
            side_effect=AssemblyError("zip failed"),
        ):
            self.client.post(package, {"action": "build"})

    def test_figure_api_error_and_non_ajax_paths(self):
        add_url = reverse("manuscript_api_add_figure", args=[self.manuscript.pk])
        empty = self.client.post(add_url, {})
        self.assertEqual(empty.status_code, 400)
        figure = attach_manuscript_figure(self.manuscript, number=1, href="fig-1.jpg")
        update_url = reverse(
            "manuscript_api_update_figure",
            args=[self.manuscript.pk, figure.pk],
        )
        ajax_bad = self.client.post(
            update_url,
            data="not-json",
            content_type="application/json",
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(ajax_bad.status_code, 400)
        html_bad = self.client.post(update_url, {"href": "not-a-figure"})
        self.assertRedirects(
            html_bad,
            reverse("manuscript_step_body", args=[self.manuscript.pk]),
        )
        html_ok = self.client.post(update_url, {"href": "fig-2.jpg"})
        self.assertRedirects(
            html_ok,
            reverse("manuscript_step_body", args=[self.manuscript.pk]),
        )
        figure.refresh_from_db()
        delete_url = reverse(
            "manuscript_api_delete_figure",
            args=[self.manuscript.pk, figure.pk],
        )
        deleted = self.client.post(delete_url, {})
        self.assertRedirects(
            deleted,
            reverse("manuscript_step_body", args=[self.manuscript.pk]),
        )

    def test_remark_reference_error(self):
        from manuscript.models import ManuscriptReference

        ref = ManuscriptReference.objects.create(
            manuscript=self.manuscript,
            mixed_citation="",
            sort_order=0,
        )
        response = self.client.post(
            reverse(
                "manuscript_api_remark_reference",
                args=[self.manuscript.pk, ref.pk],
            )
        )
        self.assertEqual(response.status_code, 400)

    def test_translation_incorporate_without_xml_and_withdraw_error(self):
        translation = Manuscript.objects.create(
            title="EN",
            creator=self.owner,
            role=ManuscriptRole.TRANSLATION,
            source_manuscript=self.manuscript,
            language="en",
            subarticle_id="S1",
        )
        requested = self.client.post(
            reverse(
                "manuscript_translation_incorporate",
                args=[self.manuscript.pk, translation.pk],
            ),
            {"step": "front"},
        )
        self.assertRedirects(
            requested,
            reverse("manuscript_step_front", args=[translation.pk]),
        )
        with patch(
            "manuscript.views.withdraw_translation",
            side_effect=AssemblyError("cannot withdraw"),
        ):
            withdrawn = self.client.post(
                reverse(
                    "manuscript_translation_withdraw",
                    args=[self.manuscript.pk, translation.pk],
                ),
                {"step": "xml"},
            )
        self.assertRedirects(
            withdrawn,
            reverse("manuscript_step_xml", args=[translation.pk]),
        )

    @override_settings(SCIELO_PREVIEW_BASE_URL="https://preview.example.org")
    def test_package_step_enables_publisher_when_preview_base_set(self):
        response = self.client.get(
            reverse("manuscript_step_package", args=[self.manuscript.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["publisher_enabled"])
