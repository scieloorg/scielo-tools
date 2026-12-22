from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase
from django.urls import reverse
from django.utils.translation import override
from lxml import html as lhtml
from wagtail.documents.models import Document

from body.data_utils import get_body_xml
from body.images import attach_figure_hrefs
from front.data_utils import get_front_xml
from manuscript.models import (
    Manuscript,
    ManuscriptReference,
    ManuscriptRole,
    ManuscriptStatus,
)
from manuscript.preview import (
    ManuscriptPreviewError,
    apply_figure_urls,
    figure_urls_for_manuscript,
    preview_article_xml,
    render_article_preview,
    render_article_preview_packtools,
    render_body_preview,
    render_front_preview,
)
from manuscript.services.assembly import assemble_manuscript_xml
from manuscript.services.marking import save_front_marked
from manuscript.tests.helpers import attach_manuscript_figure

User = get_user_model()


class PreviewTests(TestCase):
    def test_render_front_preview_contains_title(self):
        xml = get_front_xml(
            {
                "titles": [{"kind": "main", "text": "Preview title", "language": "en"}],
            }
        )
        html = render_front_preview(xml)
        self.assertIn("Preview title", html)
        self.assertIn("article-title", html)

    def test_render_front_preview_uses_xml_labels_not_ui_translation(self):
        xml = get_front_xml(
            {
                "titles": [{"kind": "main", "text": "Preview title", "language": "en"}],
                "abstracts": [
                    {"kind": "main", "title": "Abstract", "text": "English abstract."},
                    {
                        "kind": "translated",
                        "language": "pt",
                        "title": "Resumo",
                        "text": "Resumo em português.",
                    },
                ],
                "keywords": [
                    {
                        "language": "en",
                        "title": "Keywords",
                        "keywords": ["Forest birds"],
                    },
                    {
                        "language": "pt",
                        "title": "Palavras-chave",
                        "keywords": ["Aves florestais"],
                    },
                ],
            }
        )
        with override("pt-br"):
            html = render_front_preview(xml)
        self.assertIn("articleSectionTitle'>Abstract</h2>", html)
        self.assertIn("articleSectionTitle'>Resumo</h2>", html)
        self.assertEqual(html.count("articleSectionTitle'>Resumo</h2>"), 1)
        self.assertIn("<strong>Keywords</strong>", html)
        self.assertIn("<strong>Palavras-chave</strong>", html)
        abstract_pos = html.find("articleSectionTitle'>Abstract</h2>")
        keywords_pos = html.find("<strong>Keywords</strong>")
        resumo_pos = html.find("articleSectionTitle'>Resumo</h2>")
        palavras_pos = html.find("<strong>Palavras-chave</strong>")
        self.assertLess(abstract_pos, keywords_pos)
        self.assertLess(keywords_pos, resumo_pos)
        self.assertLess(resumo_pos, palavras_pos)

    def test_render_front_preview_pairs_keywords_by_language_not_xml_order(self):
        xml = get_front_xml(
            {
                "titles": [{"kind": "main", "text": "Preview title", "language": "en"}],
                "abstracts": [
                    {"kind": "main", "title": "Abstract", "text": "English abstract."},
                    {
                        "kind": "translated",
                        "language": "pt",
                        "title": "Resumo",
                        "text": "Resumo em português.",
                    },
                ],
                "keywords": [
                    {
                        "language": "pt",
                        "title": "Palavras-chave",
                        "keywords": ["Aves florestais"],
                    },
                    {
                        "language": "en",
                        "title": "Keywords",
                        "keywords": ["Forest birds"],
                    },
                ],
            }
        )
        html = render_front_preview(xml)
        abstract_pos = html.find("articleSectionTitle'>Abstract</h2>")
        keywords_pos = html.find("<strong>Keywords</strong>")
        resumo_pos = html.find("articleSectionTitle'>Resumo</h2>")
        palavras_pos = html.find("<strong>Palavras-chave</strong>")
        self.assertLess(abstract_pos, keywords_pos)
        self.assertLess(keywords_pos, resumo_pos)
        self.assertLess(resumo_pos, palavras_pos)
        english_block = html[abstract_pos:resumo_pos]
        self.assertIn("Forest birds", english_block)
        self.assertNotIn("Aves florestais", english_block)
        portuguese_block = html[resumo_pos:]
        self.assertIn("Aves florestais", portuguese_block)
        self.assertNotIn("Forest birds", portuguese_block)

    def test_render_front_preview_contains_history_and_counts(self):
        xml = get_front_xml(
            {
                "titles": [{"kind": "main", "text": "Preview title", "language": "en"}],
                "history": [
                    {"type": "received", "day": "05", "month": "08", "year": "2025"},
                    {"type": "accepted", "day": "27", "month": "03", "year": "2026"},
                ],
                "counts": {
                    "fig_count": "5",
                    "table_count": "3",
                    "ref_count": "97",
                },
            }
        )
        html = render_front_preview(xml)
        self.assertIn("articleTimeline", html)
        self.assertIn("articleSectionTitle'>History</h2>", html)
        self.assertIn("articleSectionTitle'>Counts</h2>", html)
        self.assertIn("<strong>Received</strong>", html)
        self.assertIn("05 August 2025", html)
        self.assertIn("<strong>Accepted</strong>", html)
        self.assertIn("27 March 2026", html)
        self.assertIn("<strong>Figures</strong>", html)
        self.assertIn("<strong>Tables</strong>", html)
        self.assertIn("<strong>References</strong>", html)
        self.assertIn(">5</li>", html)
        self.assertIn(">3</li>", html)
        self.assertIn(">97</li>", html)
        self.assertNotIn("fig-count", html)
        self.assertNotIn("received:", html)
        self.assertNotIn("05/08/2025", html)

    def test_render_front_preview_localizes_history_months(self):
        xml = get_front_xml(
            {
                "titles": [{"kind": "main", "text": "Preview title", "language": "en"}],
                "history": [
                    {"type": "received", "day": "05", "month": "08", "year": "2025"},
                    {"type": "rev-recd", "day": "10", "month": "09", "year": "2025"},
                    {"type": "accepted", "day": "27", "month": "03", "year": "2026"},
                ],
                "counts": {
                    "fig_count": "5",
                    "table_count": "3",
                    "equation_count": "0",
                    "ref_count": "97",
                },
            }
        )
        with override("pt-br"):
            html = render_front_preview(xml)
        self.assertIn("articleTimeline", html)
        self.assertIn("05 Agosto 2025", html)
        self.assertIn("10 Setembro 2025", html)
        self.assertIn("27 Março 2026", html)
        self.assertNotIn(">0</li>", html)
        self.assertNotIn("fig-count", html)
        self.assertNotIn("equation-count", html)

    def test_render_body_preview_contains_tables_in_document_order(self):
        xml = get_body_xml(
            {
                "sections": [
                    {
                        "title": "Methods",
                        "content": [
                            {"type": "p", "text": "Before table."},
                            {
                                "type": "table-wrap",
                                "id": "t1",
                                "label": "Table 1",
                                "caption": "Sample data",
                                "headers": ["A", "B"],
                                "rows": [["1", "2"]],
                                "footnotes": ["Note about A."],
                            },
                            {"type": "p", "text": "After table."},
                            {
                                "type": "fig",
                                "label": "Figure 1",
                                "caption": "A chart.",
                            },
                        ],
                        "sections": [],
                    }
                ]
            }
        )
        html = render_body_preview(xml)
        self.assertIn("Table 1", html)
        self.assertIn("Sample data", html)
        self.assertIn("<th>A</th>", html)
        self.assertIn("<th>B</th>", html)
        self.assertIn("<td>1</td>", html)
        self.assertIn("<td>2</td>", html)
        self.assertIn("table-hover", html)
        self.assertIn("Note about A.", html)
        self.assertIn("Figure 1", html)
        self.assertLess(html.find("Before table."), html.find("Table 1"))
        self.assertLess(html.find("Table 1"), html.find("After table."))
        self.assertLess(html.find("After table."), html.find("Figure 1"))

    def test_render_body_preview_shows_figure_image_when_url_provided(self):
        marked = {
            "sections": [
                {
                    "title": "Results",
                    "content": [
                        {
                            "type": "fig",
                            "id": "f1",
                            "label": "Figure 1",
                            "caption": "Sample chart.",
                        }
                    ],
                    "sections": [],
                }
            ]
        }
        attach_figure_hrefs(marked, {"1": "fig-1.jpg"})
        xml = get_body_xml(marked)
        html = render_body_preview(
            xml,
            figure_urls={"fig-1.jpg": "/media/manuscript/figures/2026/09/fig-1.jpg"},
        )
        self.assertIn('class="graphic"', html)
        self.assertIn('src="/media/manuscript/figures/2026/09/fig-1.jpg"', html)
        self.assertIn("Figure 1", html)
        self.assertIn("Sample chart.", html)

    def test_render_body_preview_omits_image_without_matching_url(self):
        marked = {
            "sections": [
                {
                    "title": "Results",
                    "content": [
                        {
                            "type": "fig",
                            "id": "f1",
                            "label": "Figure 1",
                            "caption": "Sample chart.",
                        }
                    ],
                    "sections": [],
                }
            ]
        }
        attach_figure_hrefs(marked, {"1": "fig-1.jpg"})
        xml = get_body_xml(marked)
        html = render_body_preview(xml)
        self.assertNotIn("<img", html)
        self.assertIn("Figure 1", html)

    def test_preview_part_body_shows_uploaded_figure_image(self):
        user = User.objects.create_superuser(
            username="bodyfig", email="bodyfig@example.com", password="secret"
        )
        marked = {
            "sections": [
                {
                    "title": "Results",
                    "content": [
                        {
                            "type": "fig",
                            "id": "f1",
                            "label": "Figure 1",
                            "caption": "Preview figure.",
                        }
                    ],
                    "sections": [],
                }
            ]
        }
        attach_figure_hrefs(marked, {"1": "fig-1.jpg"})
        manuscript = Manuscript.objects.create(
            title="Body figure preview",
            status=ManuscriptStatus.BODY,
            creator=user,
            body_marked_xml=get_body_xml(marked),
        )
        figure = attach_manuscript_figure(
            manuscript,
            number=1,
            href="fig-1.jpg",
            original_name="fig-1.jpg",
        )
        self.client.force_login(user)
        response = self.client.get(
            reverse("manuscript_preview_part", args=[manuscript.pk, "body"])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, figure.image.file.url)
        self.assertContains(response, "Preview figure.")
        self.assertContains(response, 'class="thumbImg"')
        content = response.content.decode()
        self.assertIn('data-bs-target="#ModalFigf1"', content)
        self.assertIn("[data-bs-toggle='modal']", content)
        self.assertIn("[data-bs-dismiss='modal']", content)
        document = lhtml.fromstring(content)
        modal = document.get_element_by_id("ModalFigf1")
        modal_srcs = [img.get("src") for img in modal.findall(".//img")]
        self.assertIn(figure.image.file.url, modal_srcs)
        self.assertIsNotNone(modal.find(".//button[@data-bs-dismiss='modal']"))

    def test_preview_part_article_shows_uploaded_figure_image(self):
        user = User.objects.create_superuser(
            username="articlepreviewfig",
            email="articlepreviewfig@example.com",
            password="secret",
        )
        marked = {
            "sections": [
                {
                    "title": "Results",
                    "content": [
                        {
                            "type": "fig",
                            "id": "f1",
                            "label": "Figure 1",
                            "caption": "Article preview figure.",
                        }
                    ],
                    "sections": [],
                }
            ]
        }
        attach_figure_hrefs(marked, {"1": "fig-1.jpg"})
        manuscript = self._assembled_manuscript(user)
        manuscript.body_marked_xml = get_body_xml(marked)
        manuscript.save(update_fields=["body_marked_xml"])
        figure = attach_manuscript_figure(
            manuscript,
            number=1,
            href="fig-1.jpg",
            original_name="chart.tif",
        )
        assemble_manuscript_xml(manuscript)
        self.client.force_login(user)
        response = self.client.get(
            reverse("manuscript_preview_part", args=[manuscript.pk, "article"])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, figure.image.file.url)
        self.assertContains(response, "Article preview figure.")
        self.assertContains(response, 'class="thumbImg"')
        content = response.content.decode()
        self.assertIn('data-bs-target="#ModalFigf1"', content)
        document = lhtml.fromstring(content)
        modal = document.get_element_by_id("ModalFigf1")
        modal_srcs = [img.get("src") for img in modal.findall(".//img")]
        self.assertIn(figure.image.file.url, modal_srcs)

    def test_render_article_preview_shows_figure_image(self):
        user = User.objects.create_superuser(
            username="articlefig", email="articlefig@example.com", password="secret"
        )
        manuscript = self._assembled_manuscript(user)
        marked = {
            "sections": [
                {
                    "title": "Intro",
                    "content": [
                        {
                            "type": "fig",
                            "id": "f1",
                            "label": "Figure 1",
                            "caption": "Article figure.",
                        }
                    ],
                    "sections": [],
                }
            ]
        }
        attach_figure_hrefs(marked, {"1": "fig-1.jpg"})
        manuscript.body_marked_xml = get_body_xml(marked)
        manuscript.save(update_fields=["body_marked_xml"])
        figure = attach_manuscript_figure(
            manuscript,
            number=1,
            href="fig-1.jpg",
            original_name="fig-1.jpg",
        )
        assemble_manuscript_xml(manuscript)
        manuscript.refresh_from_db()
        html = render_article_preview(
            manuscript.assembled_xml,
            figure_urls=figure_urls_for_manuscript(manuscript),
        )
        self.assertIn(figure.image.file.url, html)
        self.assertIn("Article figure.", html)

    def test_preview_part_renders_design_system_frame(self):
        user = User.objects.create_superuser(
            username="editor", email="editor@example.com", password="secret"
        )
        manuscript = Manuscript.objects.create(
            title="Preview article",
            status=ManuscriptStatus.FRONT,
            creator=user,
            front_marked_xml=get_front_xml(
                {
                    "titles": [
                        {"kind": "main", "text": "Preview title", "language": "en"}
                    ],
                }
            ),
        )
        self.client.force_login(user)
        response = self.client.get(
            reverse("manuscript_preview_part", args=[manuscript.pk, "front"])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "vendor/scielo-ds/css/bootstrap.css")
        self.assertContains(response, "vendor/scielo-ds/css/article.css")
        self.assertContains(response, "manuscript/css/preview.css")
        self.assertContains(response, 'document.querySelector(".articleMenu")')
        self.assertContains(response, "article-title")
        self.assertContains(response, "Preview title")

    def _assembled_manuscript(self, user):
        manuscript = Manuscript.objects.create(
            title="Packtools preview",
            status=ManuscriptStatus.ASSEMBLED,
            creator=user,
            language="en",
            front_marked_xml=get_front_xml(
                {
                    "titles": [
                        {"kind": "main", "text": "Packtools title", "language": "en"}
                    ],
                }
            ),
            body_marked_xml=get_body_xml(
                {
                    "sections": [
                        {
                            "title": "Intro",
                            "content": [{"type": "p", "text": "Packtools paragraph."}],
                            "sections": [],
                        }
                    ]
                }
            ),
        )
        ManuscriptReference.objects.create(
            manuscript=manuscript,
            mixed_citation="Author A. Article.",
            marked={"reftype": "journal", "source": "Journal", "date": "2024"},
            marked_xml=(
                '<element-citation publication-type="journal">'
                "<source>Journal</source><year>2024</year>"
                "</element-citation>"
            ),
            sort_order=0,
        )
        assemble_manuscript_xml(manuscript)
        manuscript.refresh_from_db()
        return manuscript

    def test_render_article_preview_packtools_contains_article_content(self):
        user = User.objects.create_superuser(
            username="packtools", email="packtools@example.com", password="secret"
        )
        manuscript = self._assembled_manuscript(user)
        html = render_article_preview_packtools(
            manuscript.assembled_xml,
            language=manuscript.language,
        )
        self.assertIn("Packtools title", html)
        self.assertIn("Packtools paragraph.", html)
        self.assertIn("article-title", html)
        self.assertIn('class="articleMenu list-group mt-4"', html)
        self.assertIn('class="list-group-item active selected"', html)
        self.assertIn(">Text</a>", html)
        self.assertIn(">References</a>", html)
        self.assertIn('name="articleSection0"', html)

    def test_preview_part_succeeds_when_manuscript_language_differs_from_xml_lang(self):
        user = User.objects.create_superuser(
            username="langmismatch",
            email="langmismatch@example.com",
            password="secret",
        )
        manuscript = Manuscript.objects.create(
            title="floram-2024-0058",
            status=ManuscriptStatus.FRONT,
            creator=user,
            language="pt",
            front_marked_xml=get_front_xml(
                {
                    "titles": [
                        {
                            "kind": "main",
                            "text": "Morphophysiological and Biochemical Responses",
                            "language": "en",
                        },
                        {
                            "kind": "translated",
                            "text": "Respostas morfofisiológicas e bioquímicas",
                            "language": "pt",
                        },
                    ],
                    "keywords": [
                        {
                            "language": "en",
                            "title": "Keywords",
                            "keywords": ["Glyphosate"],
                        },
                        {
                            "language": "pt",
                            "title": "Palavras-chave",
                            "keywords": ["Glifosato"],
                        },
                    ],
                }
            ),
        )
        self.client.force_login(user)
        response = self.client.get(
            reverse("manuscript_preview_part", args=[manuscript.pk, "front"])
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "packtools generation failed")
        self.assertContains(response, "Morphophysiological and Biochemical Responses")

    def test_render_article_preview_packtools_raises_on_empty_xml(self):
        with self.assertRaises(ManuscriptPreviewError):
            render_article_preview_packtools("", language="en")

    @patch("manuscript.preview.HTMLGenerator.parse")
    def test_preview_part_shows_error_when_packtools_fails(self, mock_parse):
        user = User.objects.create_superuser(
            username="fallback", email="fallback@example.com", password="secret"
        )
        manuscript = self._assembled_manuscript(user)
        mock_parse.side_effect = RuntimeError("packtools unavailable")
        self.client.force_login(user)
        url = reverse("manuscript_preview_part", args=[manuscript.pk, "article"])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "packtools generation failed")
        self.assertNotContains(response, "Packtools title")

    def test_preview_part_uses_packtools_without_query_param(self):
        user = User.objects.create_superuser(
            username="manual", email="manual@example.com", password="secret"
        )
        manuscript = self._assembled_manuscript(user)
        self.client.force_login(user)
        url = reverse("manuscript_preview_part", args=[manuscript.pk, "article"])
        with patch(
            "manuscript.views.render_article_preview_packtools",
            return_value="Packtools title",
        ) as mock_packtools:
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        mock_packtools.assert_called_once()
        self.assertContains(response, "Packtools title")

    def test_validate_step_preview_iframe_uses_packtools_renderer(self):
        user = User.objects.create_superuser(
            username="validate", email="validate@example.com", password="secret"
        )
        manuscript = self._assembled_manuscript(user)
        self.client.force_login(user)
        response = self.client.get(
            reverse("manuscript_step_validate", args=[manuscript.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "renderer=packtools")
        self.assertContains(
            response,
            reverse("manuscript_preview_part", args=[manuscript.pk, "article"]),
        )

    def test_article_preview_reflects_front_edit(self):
        user = User.objects.create_superuser(
            username="reassemble",
            email="reassemble@example.com",
            password="secret",
        )
        manuscript = self._assembled_manuscript(user)
        save_front_marked(
            manuscript,
            {
                "titles": [
                    {"kind": "main", "text": "Edited preview title", "language": "en"}
                ]
            },
            user=user,
        )
        self.client.force_login(user)
        response = self.client.get(
            reverse("manuscript_preview_part", args=[manuscript.pk, "article"])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Edited preview title")
        self.assertNotContains(response, "Packtools title")

    def test_package_step_preview_iframe_uses_packtools_renderer(self):
        user = User.objects.create_superuser(
            username="package", email="package@example.com", password="secret"
        )
        manuscript = self._assembled_manuscript(user)
        manuscript.status = ManuscriptStatus.READY
        manuscript.save(update_fields=["status"])
        self.client.force_login(user)
        response = self.client.get(
            reverse("manuscript_step_package", args=[manuscript.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "renderer=packtools")
        self.assertContains(
            response,
            reverse("manuscript_preview_part", args=[manuscript.pk, "article"]),
        )

    def test_wizard_steps_render_expandable_preview_modal(self):
        user = User.objects.create_superuser(
            username="previewmodal",
            email="previewmodal@example.com",
            password="secret",
        )
        manuscript = self._assembled_manuscript(user)
        manuscript.status = ManuscriptStatus.READY
        manuscript.save(update_fields=["status"])
        self.client.force_login(user)

        step_expectations = (
            ("manuscript_step_front", "front"),
            ("manuscript_step_body", "body"),
            ("manuscript_step_back", "back"),
            ("manuscript_step_validate", "article"),
            ("manuscript_step_package", "article"),
        )
        for url_name, part in step_expectations:
            response = self.client.get(reverse(url_name, args=[manuscript.pk]))
            self.assertEqual(response.status_code, 200)
            preview_url = reverse("manuscript_preview_part", args=[manuscript.pk, part])
            self.assertContains(response, "data-preview-expand-open")
            self.assertContains(response, 'id="manuscript-preview-modal"')
            self.assertContains(response, 'id="manuscript-preview-modal-frame"')
            self.assertContains(response, "data-preview-expand-close")
            self.assertContains(response, 'id="manuscript-wizard-layout"')
            self.assertContains(response, "data-preview-collapse")
            self.assertContains(response, "data-preview-rail")
            self.assertContains(response, "manuscript-wizard-preview-collapsed")
            self.assertContains(response, 'aria-controls="manuscript-preview-panel"')
            self.assertContains(response, f'src="{preview_url}"')

    def test_wizard_js_toggles_preview_collapse(self):
        source = Path("manuscript/static/manuscript/js/wizard.js").read_text(
            encoding="utf-8"
        )
        self.assertIn("function bindManuscriptPreviewCollapse()", source)
        self.assertIn("manuscript-wizard-preview-collapsed", source)
        self.assertIn("is-preview-collapsed", source)
        self.assertIn("bindManuscriptPreviewCollapse();", source)
        self.assertIn("function setManuscriptPreviewMode(", source)
        self.assertIn("function bindManuscriptPreviewMode()", source)
        self.assertIn("bindManuscriptPreviewMode();", source)

    def _attach_pdf(self, manuscript, payload):
        document = Document(title="article.pdf")
        document.file.save("article.pdf", ContentFile(payload), save=True)
        manuscript.generated_pdf = document
        manuscript.save(update_fields=["generated_pdf", "updated"])
        return document

    def test_preview_pdf_is_missing_until_the_file_exists(self):
        user = User.objects.create_superuser(
            username="pdfmissing",
            email="pdfmissing@example.com",
            password="secret",
        )
        manuscript = self._assembled_manuscript(user)
        self.client.force_login(user)
        response = self.client.get(
            reverse("manuscript_preview_pdf", args=[manuscript.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "PDF is not ready.")
        self.assertNotIn("application/pdf", response["Content-Type"])

    def test_preview_pdf_serves_the_generated_file_inline(self):
        user = User.objects.create_superuser(
            username="pdfready",
            email="pdfready@example.com",
            password="secret",
        )
        manuscript = self._assembled_manuscript(user)
        payload = b"%PDF-1.4 preview"
        self._attach_pdf(manuscript, payload)
        self.client.force_login(user)
        response = self.client.get(
            reverse("manuscript_preview_pdf", args=[manuscript.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response["Content-Disposition"].startswith("inline"))
        self.assertIn(
            Path(manuscript.generated_pdf.file.name).name,
            response["Content-Disposition"],
        )
        self.assertEqual(response["X-Frame-Options"], "SAMEORIGIN")
        self.assertEqual(b"".join(response.streaming_content), payload)

    def test_wizard_hides_pdf_preview_until_the_file_exists(self):
        user = User.objects.create_superuser(
            username="pdfhidden",
            email="pdfhidden@example.com",
            password="secret",
        )
        manuscript = self._assembled_manuscript(user)
        self.client.force_login(user)
        response = self.client.get(
            reverse("manuscript_step_front", args=[manuscript.pk])
        )
        mode = lhtml.fromstring(response.content).xpath("//*[@data-preview-mode]")[0]
        self.assertEqual(mode.get("data-preview-pdf-ready"), "0")
        self.assertEqual(mode.get("hidden"), "")
        self.assertIn(
            reverse("manuscript_preview_pdf", args=[manuscript.pk]),
            response.content.decode(),
        )

    def test_wizard_offers_pdf_preview_when_the_file_exists(self):
        user = User.objects.create_superuser(
            username="pdfshown",
            email="pdfshown@example.com",
            password="secret",
        )
        manuscript = self._assembled_manuscript(user)
        self._attach_pdf(manuscript, b"%PDF-1.4 shown")
        self.client.force_login(user)
        response = self.client.get(
            reverse("manuscript_step_validate", args=[manuscript.pk])
        )
        mode = lhtml.fromstring(response.content).xpath("//*[@data-preview-mode]")[0]
        self.assertEqual(mode.get("data-preview-pdf-ready"), "1")
        self.assertIsNone(mode.get("hidden"))
        html_preview = reverse(
            "manuscript_preview_part", args=[manuscript.pk, "article"]
        )
        self.assertContains(response, f'src="{html_preview}"')
        self.assertContains(
            response,
            reverse("manuscript_preview_pdf", args=[manuscript.pk]),
        )

    def test_translation_preview_offers_its_own_pdf(self):
        user = User.objects.create_superuser(
            username="pdftrans",
            email="pdftrans@example.com",
            password="secret",
        )
        original = self._assembled_manuscript(user)
        translation = Manuscript.objects.create(
            title="Translated article",
            status=ManuscriptStatus.FRONT,
            creator=user,
            language="es",
            role=ManuscriptRole.TRANSLATION,
            source_manuscript=original,
            subarticle_id="S1",
            article_type=original.article_type,
            specific_use=original.specific_use,
        )
        payload = b"%PDF-1.4 translation"
        self._attach_pdf(translation, payload)
        self.client.force_login(user)
        page = self.client.get(reverse("manuscript_step_front", args=[translation.pk]))
        mode = lhtml.fromstring(page.content).xpath("//*[@data-preview-mode]")[0]
        self.assertEqual(mode.get("data-preview-pdf-ready"), "1")
        self.assertIsNone(mode.get("hidden"))
        pdf_url = reverse("manuscript_preview_pdf", args=[translation.pk])
        self.assertContains(page, pdf_url)
        response = self.client.get(pdf_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), payload)


class PreviewBranchTests(TestCase):
    def test_front_preview_empty_invalid_and_fallback(self):
        empty = render_front_preview("")
        self.assertIn("No front markup yet.", empty)
        invalid = render_front_preview("<front>")
        self.assertIn("Invalid front XML.", invalid)
        fallback = render_front_preview("<front><journal-meta/></front>")
        self.assertIn("<pre>", fallback)

    def test_front_preview_remaining_keywords_and_unlabeled_abstract(self):
        xml = (
            "<front><article-meta>"
            "<abstract><p>No title abstract.</p></abstract>"
            "<trans-abstract xml:lang='es'><p>Resumen.</p></trans-abstract>"
            "<kwd-group xml:lang='pt'><title>Palavras-chave</title>"
            "<kwd>solo</kwd></kwd-group>"
            "<kwd-group><kwd></kwd></kwd-group>"
            "<history>"
            "<date date-type='custom'><year>2024</year></date>"
            "<date date-type='received'></date>"
            "</history>"
            "<counts><fig-count/><table-count count='2'/></counts>"
            "</article-meta></front>"
        )
        html = render_front_preview(xml)
        self.assertIn("Abstract", html)
        self.assertIn("Abstract (es)", html)
        self.assertIn("Palavras-chave", html)
        self.assertIn("solo", html)
        self.assertIn("custom", html)
        self.assertIn("Tables", html)

    def test_body_preview_empty_invalid_fallback_and_formulas(self):
        self.assertIn("No body markup yet.", render_body_preview(""))
        self.assertIn("Invalid body XML.", render_body_preview("<body>"))
        self.assertIn("<pre>", render_body_preview("<body><p>Loose</p></body>"))
        xml = (
            "<body><sec><title>Math</title>"
            "<p>Eq <inline-formula>"
            "<mml:math xmlns:mml='http://www.w3.org/1998/Math/MathML'>"
            "<mml:mi>x</mml:mi></mml:math></inline-formula> end.</p>"
            "<disp-formula><label>(1)</label>"
            "<mml:math xmlns:mml='http://www.w3.org/1998/Math/MathML'>"
            "<mml:mi>y</mml:mi></mml:math></disp-formula>"
            "<disp-formula><label>(2)</label>plain</disp-formula>"
            "<fig-group><fig id='f2'><label>Figure 2</label>"
            "<caption><p>Alt caption</p></caption>"
            "<graphic xmlns:xlink='http://www.w3.org/1999/xlink' "
            "xlink:href='fig-2.jpg'><alt-text>Chart alt</alt-text></graphic>"
            "</fig></fig-group>"
            "<fig id='f3'><label>Figure 3</label></fig>"
            "<table-wrap><label>Table 2</label><caption><p>Bare</p></caption>"
            "<table><tr><th>H</th></tr><tr><td>C</td></tr></table>"
            "<attrib>Source note</attrib></table-wrap>"
            "<table-wrap><label>Table 3</label>"
            "<table><thead><tr><td>A</td></tr></thead>"
            "<tbody><tr><th>B</th></tr></tbody></table></table-wrap>"
            "</sec></body>"
        )
        html = render_body_preview(
            xml,
            figure_urls={"fig-2.jpg": "/media/fig-2.jpg"},
        )
        self.assertIn("formula-container", html)
        self.assertIn("Chart alt", html)
        self.assertIn("/media/fig-2.jpg", html)
        self.assertIn("Figure 3", html)
        self.assertIn("Source note", html)
        self.assertIn("<td>H</td>", html)
        self.assertIn("<td>C</td>", html)
        self.assertIn("<th>A</th>", html)
        self.assertIn("<td>B</td>", html)

    def test_article_preview_empty_and_invalid(self):
        self.assertIn("No assembled XML yet.", render_article_preview(""))
        self.assertIn("Invalid article XML.", render_article_preview("<article>"))
        html = render_article_preview(
            "<article><front><article-meta>"
            "<title-group><article-title>T</article-title></title-group>"
            "</article-meta></front>"
            "<body><sec><p>B</p></sec></body>"
            "<back><ref-list><ref><mixed-citation>Cite</mixed-citation>"
            "</ref></ref-list></back></article>"
        )
        self.assertIn("T", html)
        self.assertIn("Cite", html)

    def test_packtools_invalid_xml_and_missing_article_body(self):
        with self.assertRaises(ManuscriptPreviewError):
            render_article_preview_packtools("<article>", language="en")
        with patch(
            "manuscript.preview.HTMLGenerator.parse",
        ) as mock_parse:
            generator = mock_parse.return_value
            generator.languages = ["pt"]
            generator.language = "pt"
            generator.generate.return_value = lhtml.fromstring(
                "<html><body><p>no article</p></body></html>"
            )
            with self.assertRaises(ManuscriptPreviewError):
                render_article_preview_packtools(
                    "<article xml:lang='en'><front/><body/><back/></article>",
                    language="zz",
                )

    def test_preview_article_xml_errors_and_language_fallback(self):
        user = User.objects.create_user(username="xmlprev", password="secret")
        manuscript = Manuscript.objects.create(
            title="Preview xml",
            creator=user,
            language="",
            assembled_xml="",
        )
        with self.assertRaises(ManuscriptPreviewError):
            preview_article_xml(manuscript, "front")
        manuscript.front_marked_xml = "<front>"
        manuscript.save(update_fields=["front_marked_xml"])
        with patch(
            "xml_manager.assembly.generate_xml_sps",
            side_effect=ValueError("bad"),
        ):
            with self.assertRaises(ManuscriptPreviewError):
                preview_article_xml(manuscript, "front")
        manuscript.assembled_xml = "<article xml:lang='pt'><front/></article>"
        manuscript.save(update_fields=["assembled_xml"])
        self.assertEqual(
            preview_article_xml(manuscript, "article"),
            manuscript.assembled_xml,
        )

    def test_apply_figure_urls_thumb_and_invalid_xml(self):
        html = (
            "<div id='f1'><a data-bs-target='#ModalFigf1'>"
            "<span class='thumbOff'></span></a></div>"
            "<div id='ModalFigf1'><img src='old.jpg'/>"
            "<a class='link-newWindow' href='old.jpg'>open</a></div>"
        )
        xml = (
            "<article xmlns:xlink='http://www.w3.org/1999/xlink'>"
            "<body><fig id='f1'><graphic xlink:href='chart.tif'/></fig></body>"
            "</article>"
        )
        updated = apply_figure_urls(
            html,
            {"fig-1.jpg": "/media/fig-1.jpg"},
            xml_text=xml,
        )
        self.assertIn("/media/fig-1.jpg", updated)
        self.assertIn("thumbImg", updated)
        unchanged = apply_figure_urls(
            html + " thumbOff",
            {"fig-1.jpg": "/media/fig-1.jpg"},
            xml_text="<article>",
        )
        self.assertIn("thumbOff", unchanged)
        skipped = apply_figure_urls("plain", {}, xml_text=xml)
        self.assertEqual(str(skipped), "plain")

    def test_figure_urls_skip_missing_image(self):
        user = User.objects.create_user(username="figurls", password="secret")
        manuscript = Manuscript.objects.create(title="Figs", creator=user)
        figure = attach_manuscript_figure(manuscript, number=1, href="fig-1.jpg")
        urls = figure_urls_for_manuscript(manuscript)
        self.assertIn("fig-1.jpg", urls)
        figure.href = ""
        figure.save(update_fields=["href"])
        self.assertEqual(figure_urls_for_manuscript(manuscript), {})
