import io
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.http import Http404
from django.test import RequestFactory, TestCase
from django.urls import reverse
from PIL import Image
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken
from wagtail.documents.models import Document

from manuscript.i18n import get_manuscript_js_i18n
from manuscript.journeys import journey_by_slug, sample_path
from manuscript.models import (
    ArticleType,
    Manuscript,
    ManuscriptFigureFile,
    ManuscriptRole,
    ManuscriptStatus,
    get_or_create_manuscript_collection,
)
from manuscript.preview import ManuscriptPreviewError
from manuscript.services.assembly import (
    AssemblyError,
    generate_manuscript_html_document,
    sps_package_stem,
    translation_subarticle_xml,
)
from manuscript.services.figures import (
    delete_manuscript_figure,
    rename_manuscript_figure,
    save_manuscript_image_assets,
    sync_manuscript_figure_hrefs,
)
from manuscript.services.marking import (
    MarkingError,
    align_publication_history,
    append_source_references,
    mark_body,
    mark_front,
    mark_references,
    mark_single_reference,
    merge_front_history_from_source,
    save_body_marked,
    save_front_marked,
    save_references_marked_xml,
)
from manuscript.services.validation import (
    ValidationError,
    confirm_validation_review,
    parse_validation_exceptions,
    validation_summary,
)
from manuscript.signals import delete_unused_manuscript_image
from manuscript.tests.helpers import attach_manuscript_figure, sample_article_xml
from manuscript.wagtail_hooks import (
    CatalogCodeColumn,
    ManuscriptCreatorColumn,
    ManuscriptSourceDocumentColumn,
    ManuscriptTranslationsColumn,
)
from xml_manager.models import SPSPackageValidation, SPSPackageValidationStatus


def jpeg_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (2, 2), color=(10, 20, 30)).save(buffer, format="JPEG")
    return buffer.getvalue()


class MarkingErrorBranchTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="editor", password="secret"
        )
        self.manuscript = Manuscript.objects.create(
            title="Marking",
            creator=self.user,
        )

    def test_mark_front_body_references_require_source(self):
        with self.assertRaises(MarkingError):
            mark_front(self.manuscript, user=self.user)
        with self.assertRaises(MarkingError):
            mark_body(self.manuscript, user=self.user)
        with self.assertRaises(MarkingError):
            mark_references(self.manuscript, user=self.user)
        self.manuscript.references_source_text = "..."
        self.manuscript.save(update_fields=["references_source_text"])
        with patch(
            "manuscript.services.marking.parse_reference_list",
            return_value=[],
        ):
            with self.assertRaises(MarkingError):
                mark_references(self.manuscript, user=self.user)

    def test_save_marked_rejects_non_dict(self):
        with self.assertRaises(MarkingError):
            save_front_marked(self.manuscript, ["bad"], user=self.user)
        with self.assertRaises(MarkingError):
            save_body_marked(self.manuscript, "bad", user=self.user)

    def test_save_references_marked_xml_rejects_invalid(self):
        with self.assertRaises(MarkingError):
            save_references_marked_xml(self.manuscript, "<ref-list>", user=self.user)
        with self.assertRaises(MarkingError):
            save_references_marked_xml(self.manuscript, "<back/>", user=self.user)

    def test_align_and_merge_history_noop_paths(self):
        self.assertEqual(align_publication_history("bad"), {})
        aligned = align_publication_history(
            {"history": "nope", "dates": [{"type": "received", "year": "2024"}]},
            xml_text="<front>",
        )
        self.assertEqual(aligned["history"][0]["year"], "2024")
        self.assertEqual(
            merge_front_history_from_source(self.manuscript, user=self.user),
            self.manuscript,
        )
        self.manuscript.front_marked = {"titles": []}
        self.manuscript.save(update_fields=["front_marked"])
        self.assertEqual(
            merge_front_history_from_source(self.manuscript).pk,
            self.manuscript.pk,
        )
        self.assertEqual(
            append_source_references(self.manuscript).pk,
            self.manuscript.pk,
        )

    def test_mark_single_reference_missing_and_empty(self):
        from manuscript.models import ManuscriptReference

        ref = ManuscriptReference.objects.create(
            manuscript=self.manuscript,
            mixed_citation="",
            sort_order=0,
        )
        with self.assertRaises(MarkingError):
            mark_single_reference(self.manuscript, ref.pk, user=self.user)
        with patch(
            "manuscript.services.marking.resolve_reference_result",
            return_value=None,
        ):
            ref.mixed_citation = "Smith J. 2024."
            ref.save(update_fields=["mixed_citation"])
            with self.assertRaises(MarkingError):
                mark_single_reference(self.manuscript, ref.pk, user=self.user)

    def test_docx_upload_oserror_falls_back_to_source_text(self):
        document = Document(title="source.docx")
        document.file.save("source.docx", ContentFile(b"PK"), save=True)
        self.manuscript.source_document = document
        self.manuscript.front_source_text = "Front from field"
        self.manuscript.save(update_fields=["source_document", "front_source_text"])
        with (
            patch.object(document.file, "open", side_effect=OSError("gone")),
            patch(
                "manuscript.services.marking.resolve_front_result",
                return_value={"data": {"titles": []}},
            ),
        ):
            mark_front(self.manuscript, user=self.user)
        self.manuscript.refresh_from_db()
        self.assertEqual(self.manuscript.front_marked, {"titles": []})


class AssemblyHelperTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="editor", password="secret"
        )
        self.manuscript = Manuscript.objects.create(
            title="Assembly",
            creator=self.user,
            language="pt",
        )

    def test_sps_package_stem_invalid_and_missing_fields(self):
        with self.assertRaises(AssemblyError):
            sps_package_stem("<article>")
        self.assertEqual(
            sps_package_stem("<article>", fallback_stem="fallback"),
            "fallback",
        )
        with self.assertRaises(AssemblyError):
            sps_package_stem("<article/>")
        xml = (
            "<article><front><journal-meta>"
            "<issn pub-type='epub'>1234-5678</issn>"
            "<journal-id journal-id-type='publisher-id'>abc</journal-id>"
            "</journal-meta><article-meta><volume>1</volume></article-meta>"
            "</front></article>"
        )
        with self.assertRaises(AssemblyError):
            sps_package_stem(xml)
        self.assertEqual(sps_package_stem(xml, fallback_stem="fb"), "fb")
        no_doi = (
            "<article><front><journal-meta>"
            "<issn>1234-5678</issn>"
            "<journal-title>Journal of Tests</journal-title>"
            "</journal-meta><article-meta/></front></article>"
        )
        with self.assertRaises(AssemblyError):
            sps_package_stem(no_doi)

    def test_translation_subarticle_xml_incomplete_paths(self):
        translation = Manuscript.objects.create(
            title="EN",
            creator=self.user,
            role=ManuscriptRole.TRANSLATION,
            source_manuscript=self.manuscript,
            language="en",
            assembled_xml="<article>",
        )
        self.assertEqual(translation_subarticle_xml(translation), "")
        translation.assembled_xml = "<article><front/></article>"
        translation.save(update_fields=["assembled_xml"])
        self.assertEqual(translation_subarticle_xml(translation), "")
        translation.assembled_xml = sample_article_xml(language="en", title="EN")
        translation.save(update_fields=["assembled_xml"])
        xml = translation_subarticle_xml(translation)
        self.assertIn("sub-article", xml)

    def test_generate_html_falls_back_when_packtools_fails(self):
        self.manuscript.front_marked_xml = (
            "<front><article-meta><title-group>"
            "<article-title>HTML title</article-title>"
            "</title-group></article-meta></front>"
        )
        self.manuscript.body_marked_xml = "<body><sec><p>Body</p></sec></body>"
        self.manuscript.assembled_xml = sample_article_xml(title="HTML title")
        self.manuscript.save(
            update_fields=["front_marked_xml", "body_marked_xml", "assembled_xml"]
        )
        with patch(
            "manuscript.preview.render_article_preview_packtools",
            side_effect=ManuscriptPreviewError("fail"),
        ):
            document = generate_manuscript_html_document(self.manuscript)
        self.assertTrue(document.file)
        self.manuscript.refresh_from_db()
        self.assertEqual(self.manuscript.generated_html_id, document.pk)


class FigureServiceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="editor", password="secret"
        )
        self.manuscript = Manuscript.objects.create(
            title="Figures",
            creator=self.user,
            body_marked={
                "sections": [
                    {
                        "title": "Results",
                        "content": [{"type": "fig", "id": "f1", "label": "Figure 1"}],
                        "sections": [],
                    }
                ]
            },
        )

    def test_save_rename_delete_and_empty_assets(self):
        self.assertEqual(save_manuscript_image_assets(self.manuscript, {}), [])
        saved = save_manuscript_image_assets(
            self.manuscript,
            {
                1: {
                    "href": "fig-1.jpg",
                    "original_name": "chart.jpg",
                    "bytes": jpeg_bytes(),
                }
            },
        )
        self.assertEqual(len(saved), 1)
        figure = saved[0]
        renamed = rename_manuscript_figure(self.manuscript, figure, "fig-2")
        self.assertEqual(renamed.number, 2)
        other = attach_manuscript_figure(self.manuscript, number=3, href="fig-3.jpg")
        swapped = rename_manuscript_figure(self.manuscript, renamed, "fig-3")
        self.assertEqual(swapped.number, 3)
        other.refresh_from_db()
        self.assertEqual(other.number, 2)
        delete_manuscript_figure(self.manuscript, swapped)
        self.assertFalse(ManuscriptFigureFile.objects.filter(pk=swapped.pk).exists())
        sync_manuscript_figure_hrefs(self.manuscript)

    def test_collection_fallback_from_source_document(self):
        collection = get_or_create_manuscript_collection("src-col")
        document = Document(title="pkg.docx", collection=collection)
        document.file.save("pkg.docx", ContentFile(b"PK"), save=True)
        self.manuscript.source_document = document
        self.manuscript.save(update_fields=["source_document"])
        saved = save_manuscript_image_assets(
            self.manuscript,
            {
                1: {
                    "href": "fig-1.jpg",
                    "original_name": "a.jpg",
                    "bytes": jpeg_bytes(),
                }
            },
        )
        self.assertEqual(saved[0].image.collection_id, collection.pk)

    def test_delete_unused_image_noop_paths(self):
        delete_unused_manuscript_image(None)
        delete_unused_manuscript_image(999999)
        figure = attach_manuscript_figure(self.manuscript, number=1)
        delete_unused_manuscript_image(figure.image_id)
        self.assertTrue(ManuscriptFigureFile.objects.filter(pk=figure.pk).exists())


class ValidationConfirmTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="editor", password="secret"
        )
        self.manuscript = Manuscript.objects.create(
            title="Validate",
            creator=self.user,
            status=ManuscriptStatus.ASSEMBLED,
        )

    def test_confirm_validation_review_errors_and_success(self):
        with self.assertRaises(ValidationError):
            confirm_validation_review(self.manuscript, user=self.user)
        package = Document(title="pkg.zip")
        package.file.save("pkg.zip", ContentFile(b"zip"), save=True)
        validation = SPSPackageValidation.objects.create(
            package_document=package,
            status=SPSPackageValidationStatus.PENDING,
        )
        self.manuscript.validation = validation
        self.manuscript.save(update_fields=["validation"])
        with self.assertRaises(ValidationError):
            confirm_validation_review(self.manuscript, user=self.user)
        validation.status = SPSPackageValidationStatus.DONE
        validation.save(update_fields=["status"])
        confirm_validation_review(self.manuscript, user=self.user)
        self.manuscript.refresh_from_db()
        self.assertEqual(self.manuscript.status, ManuscriptStatus.VALIDATED)

    def test_validation_summary_and_exceptions(self):
        summary = validation_summary(self.manuscript)
        self.assertIsNone(summary["status"])
        self.assertEqual(parse_validation_exceptions(None), [])
        bad = Document(title="exc.json")
        bad.file.save("exc.json", ContentFile(b"not-json"), save=True)
        self.assertEqual(parse_validation_exceptions(bad), [])
        listed = Document(title="list.json")
        listed.file.save("list.json", ContentFile(b'[{"id": 1}]'), save=True)
        self.assertEqual(parse_validation_exceptions(listed), [{"id": 1}])
        mapped = Document(title="map.json")
        mapped.file.save("map.json", ContentFile(b'{"id": 1}'), save=True)
        self.assertEqual(parse_validation_exceptions(mapped), [])


class ApiAndJourneyCoverageTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.owner = user_model.objects.create_user(username="owner", password="secret")
        self.original = Manuscript.objects.create(
            title="Original",
            creator=self.owner,
            language="pt",
            assembled_xml=sample_article_xml(),
        )
        self.client = APIClient()
        token = RefreshToken.for_user(self.owner)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token.access_token}")

    def test_canonical_xml_and_invalid_create(self):
        xml = self.client.get(f"/api/v1/manuscripts/{self.original.pk}/xml/")
        self.assertEqual(xml.status_code, 200)
        self.assertIn(b"<article", xml.content)
        bad = self.client.post(
            f"/api/v1/manuscripts/{self.original.pk}/translations/",
            {"language": "en"},
            format="multipart",
        )
        self.assertEqual(bad.status_code, 400)

    def test_mark_incorporate_withdraw_errors(self):
        translation = Manuscript.objects.create(
            title="EN",
            creator=self.owner,
            role=ManuscriptRole.TRANSLATION,
            source_manuscript=self.original,
            language="en",
            subarticle_id="S1",
        )
        marked = self.client.post(
            f"/api/v1/manuscripts/{self.original.pk}/translations/{translation.pk}/mark/"
        )
        self.assertEqual(marked.status_code, 200)
        incorporated = self.client.post(
            f"/api/v1/manuscripts/{self.original.pk}/translations/"
            f"{translation.pk}/incorporate/"
        )
        self.assertEqual(incorporated.status_code, 400)
        withdrawn = self.client.post(
            f"/api/v1/manuscripts/{self.original.pk}/translations/"
            f"{translation.pk}/withdraw/"
        )
        self.assertIn(withdrawn.status_code, (200, 400))

    def test_journey_helpers_and_sample_types(self):
        with self.assertRaises(Http404):
            journey_by_slug("missing")
        with self.assertRaises(Http404):
            sample_path("not-a-sample.docx")
        admin = get_user_model().objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="secret",
        )
        self.client.force_login(admin)
        missing = self.client.get(
            reverse("manuscript_journey_detail", args=["missing"]),
            follow=True,
        )
        self.assertEqual(missing.status_code, 404)
        txt = self.client.get(
            reverse(
                "manuscript_journey_sample",
                kwargs={"name": "ric-9999-0001-manual-front.txt"},
            )
        )
        self.assertEqual(txt.status_code, 200)
        self.assertIn("text/plain", txt["Content-Type"])
        png = self.client.get(
            reverse(
                "manuscript_journey_sample",
                kwargs={"name": "imagens/ric-9999-0001-without-erro-gf01.png"},
            )
        )
        self.assertEqual(png.status_code, 200)
        self.assertEqual(png["Content-Type"], "image/png")
        zip_sample = self.client.get(
            reverse(
                "manuscript_journey_sample",
                kwargs={"name": "ric-9999-0001-without-erro-sps.zip"},
            )
        )
        self.assertEqual(zip_sample.status_code, 200)


class WagtailHookColumnTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="editor",
            password="secret",
            first_name="Ana",
            last_name="Silva",
        )
        self.manuscript = Manuscript.objects.create(
            title="Hook",
            creator=self.user,
            article_type="unknown-type",
            language="zz",
        )

    def test_columns_cover_empty_and_unknown_values(self):
        creator = ManuscriptCreatorColumn("creator", label="Creator")
        self.assertEqual(creator.get_value(self.manuscript), "Ana Silva")
        empty = Manuscript.objects.create(title="No creator")
        self.assertEqual(creator.get_value(empty), "-")
        catalog = CatalogCodeColumn(
            "article_type",
            ArticleType,
            label="Type",
        )
        self.assertEqual(catalog.get_value(self.manuscript), "unknown-type")
        blank = Manuscript.objects.create(title="Blank", article_type="")
        self.assertEqual(catalog.get_value(blank), "-")
        translations = ManuscriptTranslationsColumn("translations", label="T")
        self.assertEqual(translations.get_value(self.manuscript), "")
        Manuscript.objects.create(
            title="EN",
            role=ManuscriptRole.TRANSLATION,
            source_manuscript=self.manuscript,
            language="en",
            subarticle_id="S1",
        )
        html = translations.get_value(self.manuscript)
        self.assertIn("EN", html)
        source = ManuscriptSourceDocumentColumn("source_document", label="DOCX")
        self.assertEqual(source.get_value(self.manuscript), "-")
        document = Document(title="source.docx")
        document.file.save("source.docx", ContentFile(b"PK"), save=True)
        self.manuscript.source_document = document
        self.manuscript.save(update_fields=["source_document"])
        rendered = source.get_value(self.manuscript)
        self.assertIn("source.docx", rendered)

    def test_js_i18n_and_create_form_intake_error(self):
        payload = get_manuscript_js_i18n()
        self.assertTrue(payload)
        admin = get_user_model().objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="secret",
        )
        factory = RequestFactory()
        request = factory.get("/")
        request.user = admin
        from manuscript.wagtail_hooks import (
            ManuscriptsSummaryItem,
            manuscript_listing_buttons,
        )

        item = ManuscriptsSummaryItem(request)
        self.assertTrue(item.is_shown())
        context = item.get_context_data({})
        self.assertIn("total_manuscripts", context)
        buttons = list(manuscript_listing_buttons(self.manuscript, admin))
        self.assertTrue(buttons)
        self.assertEqual(list(manuscript_listing_buttons(object(), admin)), [])
