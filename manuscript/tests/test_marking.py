from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from wagtail.documents.models import Document

from body.data_utils import get_body_xml
from front.tests.test_docx import make_docx_bytes
from manuscript.models import (
    IncorporationStatus,
    Manuscript,
    ManuscriptReference,
    ManuscriptRole,
)
from manuscript.services.marking import (
    MarkingError,
    align_publication_history,
    mark_body,
    mark_front,
    mark_references,
    save_front_marked,
    save_references_from_payload,
    save_references_marked_xml,
)
from manuscript.tests.helpers import attach_manuscript_figure
from reference.data_utils import build_ref_list

User = get_user_model()


class MarkingSnapshotTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="editor", password="secret")
        self.manuscript = Manuscript.objects.create(
            title="Snapshot test",
            creator=self.user,
        )

    def test_save_front_marked_updates_xml_snapshot(self):
        marked = {
            "titles": [{"kind": "main", "text": "Updated title", "language": "en"}],
        }
        save_front_marked(self.manuscript, marked, user=self.user)
        self.manuscript.refresh_from_db()
        self.assertEqual(
            self.manuscript.front_marked["titles"][0]["text"],
            "Updated title",
        )
        self.assertIn("Updated title", self.manuscript.front_marked_xml)

    def test_align_publication_history_copies_preview_pub_date_into_history(self):
        marked = {
            "history": [
                {"type": "received", "day": "18", "month": "06", "year": "2025"},
                {"type": "accepted", "day": "11", "month": "12", "year": "2025"},
            ],
            "pub_dates": [
                {"type": "pub", "day": "20", "month": "12", "year": "2025"},
            ],
        }
        aligned = align_publication_history(marked)
        self.assertEqual(
            [item["type"] for item in aligned["history"]],
            ["received", "accepted", "pub"],
        )
        self.assertEqual(aligned["history"][-1]["day"], "20")
        self.assertIs(align_publication_history(aligned), aligned)

    def test_align_publication_history_reads_pub_date_from_xml(self):
        marked = {
            "history": [
                {"type": "received", "day": "18", "month": "06", "year": "2025"},
            ],
        }
        xml = (
            "<front><article-meta>"
            '<pub-date date-type="pub" publication-format="electronic">'
            "<day>20</day><month>12</month><year>2025</year></pub-date>"
            '<history><date date-type="received">'
            "<day>18</day><month>06</month><year>2025</year></date></history>"
            "</article-meta></front>"
        )
        aligned = align_publication_history(marked, xml)
        self.assertEqual(aligned["history"][-1]["type"], "pub")
        self.assertEqual(aligned["history"][-1]["day"], "20")
        self.assertEqual(aligned["pub_dates"][0]["month"], "12")

    def test_save_front_marked_keeps_history_and_counts_in_xml(self):
        save_front_marked(
            self.manuscript,
            {
                "titles": [{"kind": "main", "text": "With extras", "language": "en"}],
                "history": [
                    {"type": "received", "day": "05", "month": "08", "year": "2025"},
                    {"type": "accepted", "day": "27", "month": "03", "year": "2026"},
                ],
                "counts": {
                    "fig_count": "5",
                    "table_count": "3",
                    "equation_count": "0",
                    "ref_count": "97",
                },
            },
            user=self.user,
        )
        self.manuscript.refresh_from_db()
        xml = self.manuscript.front_marked_xml
        self.assertIn("<history>", xml)
        self.assertIn('date-type="received"', xml)
        self.assertIn('date-type="accepted"', xml)
        self.assertIn("<counts>", xml)
        self.assertIn('<fig-count count="5"/>', xml)
        self.assertIn('<ref-count count="97"/>', xml)

    @patch("manuscript.services.marking.resolve_front_result")
    def test_mark_front_passes_stored_counts(self, mock_resolve):
        def fake_resolve(
            text, user=None, output_type="json", language=None, counts=None
        ):
            data = {"titles": [{"kind": "main", "text": "Hello", "language": "en"}]}
            if counts:
                data["counts"] = counts
            return {"data": data}

        mock_resolve.side_effect = fake_resolve
        self.manuscript.front_source_text = "Hello front"
        self.manuscript.front_counts = {"fig_count": "2", "ref_count": "10"}
        self.manuscript.save()
        mark_front(self.manuscript, user=self.user)
        self.assertEqual(
            mock_resolve.call_args.kwargs["counts"],
            {"fig_count": "2", "ref_count": "10"},
        )
        self.manuscript.refresh_from_db()
        self.assertIn('<fig-count count="2"/>', self.manuscript.front_marked_xml)
        self.assertIn('<ref-count count="10"/>', self.manuscript.front_marked_xml)

    @patch("manuscript.services.marking.resolve_front_result")
    def test_mark_front_loads_counts_from_source_document(self, mock_resolve):
        def fake_resolve(
            text, user=None, output_type="json", language=None, counts=None
        ):
            data = {"titles": [{"kind": "main", "text": "Hello", "language": "en"}]}
            if counts:
                data["counts"] = counts
            return {"data": data}

        mock_resolve.side_effect = fake_resolve
        upload = SimpleUploadedFile(
            "article.docx",
            make_docx_bytes(
                [
                    "Título de teste",
                    "Ana Silva",
                    "Introduction",
                    "Corpo do artigo",
                    "Figure 1. Map.",
                    "Figure 2. Chart.",
                    "Table 1. Data.",
                    "References",
                    "Smith J. A paper. 2020.",
                    "de Lima A. Another. 2021.",
                ]
            ),
            content_type=(
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            ),
        )
        document = Document(title="article.docx")
        document.file.save("article.docx", upload, save=True)
        self.manuscript.source_document = document
        self.manuscript.front_source_text = "Título de teste"
        self.manuscript.front_counts = {}
        self.manuscript.save()
        mark_front(self.manuscript, user=self.user)
        counts = mock_resolve.call_args.kwargs["counts"]
        self.assertEqual(counts["fig_count"], "2")
        self.assertEqual(counts["table_count"], "1")
        self.assertEqual(counts["ref_count"], "2")
        self.manuscript.refresh_from_db()
        self.assertEqual(self.manuscript.front_counts["fig_count"], "2")
        self.assertIn('<fig-count count="2"/>', self.manuscript.front_marked_xml)

    @patch("manuscript.services.marking.resolve_body_result")
    def test_mark_body_passes_stored_image_hrefs(self, mock_resolve):
        mock_resolve.return_value = {
            "data": {
                "sections": [
                    {
                        "title": "Intro",
                        "content": [
                            {
                                "type": "fig",
                                "id": "f1",
                                "label": "Figure 1",
                                "caption": "Map",
                                "href": "fig-1.jpg",
                            }
                        ],
                        "sections": [],
                    }
                ]
            }
        }
        self.manuscript.body_source_text = "See Figure 1."
        self.manuscript.save(update_fields=["body_source_text"])
        attach_manuscript_figure(
            self.manuscript,
            number=1,
            href="fig-1.jpg",
            original_name="fig-1.tif",
        )
        mark_body(self.manuscript, user=self.user)
        self.assertEqual(
            mock_resolve.call_args.kwargs["image_hrefs"],
            {"1": "fig-1.jpg"},
        )
        self.manuscript.refresh_from_db()
        self.assertIn("fig-1.jpg", self.manuscript.body_marked_xml)

    @patch("manuscript.services.marking.resolve_body_result")
    def test_mark_body_rereads_docx_subsections_and_drops_editorial(self, mock_resolve):
        from body.tests.test_docx import make_docx_bytes as body_docx_bytes
        from body.utils import NESTED_HEADING_MARK

        mock_resolve.return_value = {"data": {"sections": []}}
        upload = SimpleUploadedFile(
            "floram.docx",
            body_docx_bytes(
                [
                    "Introduction",
                    "Opening.",
                    "Material and Methods",
                    "Study area",
                    "The park is in Pará.",
                    "Final considerations",
                    "Done.",
                    "Correspondence to",
                    "Belém, PA",
                    "Data availability",
                    "All data are included within the article.",
                    "References",
                    "Smith 2020",
                ],
                heading_styles={
                    "Introduction": "PargrafodaLista",
                    "Material and Methods": "PargrafodaLista",
                    "Study area": "PargrafodaLista",
                    "Final considerations": "PargrafodaLista",
                    "Data availability": "PargrafodaLista",
                },
            ),
            content_type=(
                "application/vnd.openxmlformats-officedocument."
                "wordprocessingml.document"
            ),
        )
        document = Document(title="floram.docx")
        document.file.save("floram.docx", upload, save=True)
        self.manuscript.source_document = document
        self.manuscript.body_source_text = "stale"
        self.manuscript.save()
        mark_body(self.manuscript, user=self.user)
        text = mock_resolve.call_args.args[0]
        self.assertIn(f"{NESTED_HEADING_MARK}Study area", text)
        self.assertIn("Final considerations", text)
        self.assertIn("Data availability", text)
        self.assertNotIn("Correspondence to", text)
        self.assertNotIn("Belém, PA", text)

    @patch("manuscript.services.marking.resolve_references_result")
    def test_mark_references_uses_batch_resolve(self, mock_resolve):
        mock_resolve.return_value = [
            {
                "mixed_citation": "Smith J. Nature. 2024.",
                "data": {"reftype": "journal", "source": "Nature"},
            },
            {
                "mixed_citation": "Doe A. Book. 2023.",
                "data": {"reftype": "book", "source": "Book"},
            },
        ]
        self.manuscript.references_source_text = (
            "Smith J. Nature. 2024.\nDoe A. Book. 2023."
        )
        self.manuscript.save(update_fields=["references_source_text"])
        mark_references(self.manuscript, user=self.user)
        mock_resolve.assert_called_once()
        self.assertEqual(
            mock_resolve.call_args.args[0],
            ["Smith J. Nature. 2024.", "Doe A. Book. 2023."],
        )
        self.assertEqual(self.manuscript.references.count(), 2)
        first = self.manuscript.references.order_by("sort_order").first()
        self.assertEqual(first.mixed_citation, "Smith J. Nature. 2024.")
        self.assertIn("Nature", first.marked_xml)

    @patch("manuscript.services.marking.resolve_references_result")
    def test_mark_references_raises_when_batch_empty(self, mock_resolve):
        mock_resolve.return_value = []
        self.manuscript.references_source_text = "Smith J. Nature. 2024."
        self.manuscript.save(update_fields=["references_source_text"])
        with self.assertRaises(MarkingError):
            mark_references(self.manuscript, user=self.user)

    def test_save_references_from_payload(self):
        save_references_from_payload(
            self.manuscript,
            [
                {
                    "mixed_citation": "Author A. Article.",
                    "marked": {"reftype": "journal", "source": "Journal"},
                }
            ],
            user=self.user,
        )
        self.assertEqual(self.manuscript.references.count(), 1)
        ref = self.manuscript.references.first()
        self.assertEqual(ref.mixed_citation, "Author A. Article.")
        self.assertIn("Journal", ref.marked_xml)

    def test_save_references_marked_xml_updates_references(self):
        save_references_marked_xml(
            self.manuscript,
            build_ref_list(
                [
                    {
                        "mixed_citation": "Author B. Updated reference.",
                        "data": (
                            '<element-citation publication-type="journal">'
                            "<source>Updated Journal</source>"
                            "</element-citation>"
                        ),
                    }
                ]
            ),
            user=self.user,
        )
        self.assertEqual(self.manuscript.references.count(), 1)
        ref = self.manuscript.references.first()
        self.assertEqual(ref.mixed_citation, "Author B. Updated reference.")
        self.assertIn("Updated Journal", ref.marked_xml)


class TranslationMarkingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="editor", password="secret")
        self.original = Manuscript.objects.create(
            title="Original",
            creator=self.user,
            language="pt",
            assembled_xml="<article><front/><body/><back/></article>",
        )
        self.translation = Manuscript.objects.create(
            title="English",
            creator=self.user,
            role=ManuscriptRole.TRANSLATION,
            source_manuscript=self.original,
            language="en",
            incorporation_status=IncorporationStatus.DRAFT,
            subarticle_id="S1",
            body_marked_xml=get_body_xml(
                {
                    "sections": [
                        {
                            "title": "Intro",
                            "content": [{"type": "p", "text": "The body."}],
                            "sections": [],
                        }
                    ]
                }
            ),
        )
        ManuscriptReference.objects.create(
            manuscript=self.translation,
            mixed_citation="Author A. Article.",
            marked={"reftype": "journal", "source": "Journal", "date": "2024"},
            marked_xml=(
                '<element-citation publication-type="journal">'
                "<source>Journal</source><year>2024</year>"
                "</element-citation>"
            ),
            sort_order=0,
        )

    def test_save_front_marks_translation_and_does_not_incorporate(self):

        save_front_marked(
            self.translation,
            {
                "titles": [
                    {"kind": "main", "text": "English title", "language": "en"}
                ],
                "keywords": [{"language": "en", "keywords": ["science"]}],
            },
            user=self.user,
        )
        self.translation.refresh_from_db()
        self.original.refresh_from_db()
        self.assertIn("English title", self.translation.front_marked_xml)
        self.assertIn("<article", self.translation.assembled_xml)
        self.assertNotIn("<sub-article", self.translation.assembled_xml)
        self.assertEqual(
            self.translation.incorporation_status, IncorporationStatus.MARKED
        )
        self.assertNotIn("<sub-article", self.original.assembled_xml)
        self.assertIn("mixed-citation", self.translation.assembled_xml)
        self.assertIn('publication-type="journal"', self.translation.assembled_xml)
