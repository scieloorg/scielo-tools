import io
import os
import tempfile
import zipfile
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from docx import Document as DocxDocument
from lxml import etree
from PIL import Image
from wagtail.documents.models import Document

from body.data_utils import get_body_xml
from front.data_utils import get_front_xml
from manuscript.models import (
    IncorporationStatus,
    Manuscript,
    ManuscriptReference,
    ManuscriptRole,
    ManuscriptStatus,
)
from manuscript.services.assembly import (
    AssemblyError,
    assemble_manuscript_xml,
    build_sps_zip,
    generate_manuscript_pdf_document,
    generate_packtools_pdf,
    incorporate_translation,
    refresh_assembled_xml,
)
from manuscript.services.figures import save_manuscript_image_assets
from manuscript.services.marking import (
    save_body_marked,
    save_front_marked,
    save_references_from_payload,
)
from manuscript.tests.helpers import attach_manuscript_figure, sample_article_xml

User = get_user_model()

SPS_STEM = "0124-4567-scie-10-03-365"


def _article_xml_with_graphic(href):
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<article article-type="research-article" xml:lang="en"
    xmlns:xlink="http://www.w3.org/1999/xlink">
  <front>
    <journal-meta>
      <journal-title-group>
        <journal-title>Test Journal</journal-title>
      </journal-title-group>
    </journal-meta>
    <article-meta>
      <article-id pub-id-type="doi">10.1590/test</article-id>
      <article-categories>
        <subj-group subj-group-type="heading">
          <subject>Article</subject>
        </subj-group>
      </article-categories>
      <title-group>
        <article-title>Figure article</article-title>
      </title-group>
    </article-meta>
  </front>
  <body>
    <sec>
      <title>Results</title>
      <fig id="f1">
        <label>Figure 1</label>
        <caption><title>Sample chart.</title></caption>
        <graphic xlink:href="{href}"/>
      </fig>
    </sec>
  </body>
</article>
"""


def _pdf_docx_media(xml, figures):
    captured = {}

    def fake_convert(docx_path, *args, **kwargs):
        with zipfile.ZipFile(docx_path) as archive:
            captured["media"] = [
                archive.read(name)
                for name in archive.namelist()
                if name.startswith("word/media/")
            ]
        pdf_path = docx_path[:-5] + ".pdf"
        with open(pdf_path, "wb") as fh:
            fh.write(b"%PDF-with-image")
        return pdf_path

    with patch(
        "manuscript.services.assembly.convert_docx_to_pdf",
        side_effect=fake_convert,
    ):
        generate_packtools_pdf(xml, "article.xml", figures)
    return captured["media"]


FRONT_MARKED = {
    "journal": {
        "journal_ids": [{"type": "publisher-id", "value": "scie"}],
        "issns": [{"pub_type": "epub", "value": "0124-4567"}],
    },
    "titles": [{"kind": "main", "text": "Assembly title", "language": "en"}],
    "volume": "10",
    "issue": "3",
    "fpage": "365",
}


class ManuscriptAssemblyTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="editor", password="secret")
        self.manuscript = Manuscript.objects.create(
            title="Assembly test",
            creator=self.user,
            front_marked_xml=get_front_xml(FRONT_MARKED),
            body_marked_xml=get_body_xml(
                {
                    "sections": [
                        {
                            "title": "Intro",
                            "content": [{"type": "p", "text": "Paragraph."}],
                            "sections": [],
                        }
                    ]
                }
            ),
        )
        ManuscriptReference.objects.create(
            manuscript=self.manuscript,
            mixed_citation="Author A. Article.",
            marked={"reftype": "journal", "source": "Journal", "date": "2024"},
            marked_xml=(
                '<element-citation publication-type="journal">'
                "<source>Journal</source><year>2024</year>"
                "</element-citation>"
            ),
            sort_order=0,
        )

    def test_assemble_manuscript_xml(self):
        xml = assemble_manuscript_xml(self.manuscript)
        self.assertIn("Assembly title", xml)
        self.assertIn("Paragraph.", xml)
        self.assertIn("<article", xml)

    def test_refresh_assembled_xml_skips_when_body_missing(self):
        self.manuscript.body_marked_xml = ""
        self.manuscript.save(update_fields=["body_marked_xml"])
        result = refresh_assembled_xml(self.manuscript)
        self.manuscript.refresh_from_db()
        self.assertIsNone(result)
        self.assertEqual(self.manuscript.assembled_xml, "")

    def test_save_front_marked_skips_assembly_when_incomplete(self):
        incomplete = Manuscript.objects.create(
            title="Incomplete",
            creator=self.user,
        )
        save_front_marked(
            incomplete,
            {"titles": [{"kind": "main", "text": "Only front", "language": "en"}]},
            user=self.user,
        )
        incomplete.refresh_from_db()
        self.assertIn("Only front", incomplete.front_marked_xml)
        self.assertEqual(incomplete.assembled_xml, "")

    def test_save_front_marked_updates_assembled_xml_when_complete(self):
        save_front_marked(
            self.manuscript,
            {
                "titles": [
                    {"kind": "main", "text": "Updated assembly title", "language": "en"}
                ]
            },
            user=self.user,
        )
        self.manuscript.refresh_from_db()
        self.assertIn("Updated assembly title", self.manuscript.assembled_xml)
        self.assertIn("Paragraph.", self.manuscript.assembled_xml)
        self.assertNotIn("Assembly title", self.manuscript.assembled_xml)

    def test_save_body_marked_updates_assembled_xml_when_complete(self):
        save_body_marked(
            self.manuscript,
            {
                "sections": [
                    {
                        "title": "Intro",
                        "content": [{"type": "p", "text": "Updated paragraph."}],
                        "sections": [],
                    }
                ]
            },
            user=self.user,
        )
        self.manuscript.refresh_from_db()
        self.assertIn("Updated paragraph.", self.manuscript.assembled_xml)
        self.assertIn("Assembly title", self.manuscript.assembled_xml)
        self.assertNotIn(">Paragraph.<", self.manuscript.assembled_xml)

    def test_save_references_from_payload_updates_assembled_xml_when_complete(self):
        save_references_from_payload(
            self.manuscript,
            [
                {
                    "mixed_citation": "Author B. Updated article.",
                    "marked": {
                        "reftype": "journal",
                        "source": "Updated Journal",
                        "date": "2025",
                    },
                }
            ],
            user=self.user,
        )
        self.manuscript.refresh_from_db()
        self.assertIn("Updated Journal", self.manuscript.assembled_xml)
        self.assertIn("Assembly title", self.manuscript.assembled_xml)
        self.assertNotIn(">Journal<", self.manuscript.assembled_xml)

    def test_build_sps_zip_includes_figure_files(self):
        fig1 = attach_manuscript_figure(
            self.manuscript,
            number=1,
            href="fig-1.jpg",
            original_name="fig-1.tif",
        )
        fig2 = attach_manuscript_figure(
            self.manuscript,
            number=2,
            href="fig-2.jpg",
            original_name="fig-2.jpg",
        )
        with fig1.image.file.open("rb") as fh:
            jpeg_one = fh.read()
        with fig2.image.file.open("rb") as fh:
            jpeg_two = fh.read()
        self.manuscript.body_marked_xml = get_body_xml(
            {
                "sections": [
                    {
                        "title": "Intro",
                        "content": [
                            {"type": "p", "text": "Paragraph."},
                            {"type": "fig", "id": "f1", "href": "fig-1.jpg"},
                            {"type": "fig", "id": "f2", "href": "fig-2.jpg"},
                        ],
                        "sections": [],
                    }
                ]
            }
        )
        self.manuscript.save(update_fields=["body_marked_xml"])
        assemble_manuscript_xml(self.manuscript)
        stored_xml = self.manuscript.assembled_xml
        document = build_sps_zip(self.manuscript)
        self.manuscript.refresh_from_db()
        self.assertEqual(self.manuscript.assembled_xml, stored_xml)
        self.assertIn('href="fig-1.jpg"', stored_xml)
        fig1.refresh_from_db()
        self.assertEqual(fig1.href, "fig-1.jpg")
        with document.file.open("rb") as fh:
            with zipfile.ZipFile(fh) as archive:
                names = set(archive.namelist())
                gf1 = f"{SPS_STEM}-gf01.jpg"
                gf2 = f"{SPS_STEM}-gf02.jpg"
                self.assertIn(gf1, names)
                self.assertIn(gf2, names)
                self.assertNotIn("fig-1.jpg", names)
                self.assertEqual(archive.read(gf1), jpeg_one)
                self.assertEqual(archive.read(gf2), jpeg_two)
                xml_names = [name for name in names if name.endswith(".xml")]
                self.assertEqual(xml_names, [f"{SPS_STEM}.xml"])
                packed = archive.read(xml_names[0]).decode("utf-8")
                self.assertIn(f'href="{gf1}"', packed)
                self.assertNotIn("fig-1.jpg", packed)

    def test_build_sps_zip_includes_uploaded_figures_without_xml_href(self):
        fig = attach_manuscript_figure(
            self.manuscript,
            number=1,
            href="fig-1.jpg",
            original_name="photo.tif",
        )
        with fig.image.file.open("rb") as fh:
            jpeg_one = fh.read()
        document = build_sps_zip(self.manuscript)
        with document.file.open("rb") as fh:
            with zipfile.ZipFile(fh) as archive:
                self.assertEqual(archive.read(f"{SPS_STEM}-gf01.jpg"), jpeg_one)

    def test_build_sps_zip_keeps_existing_assembled_xml(self):
        doctype = (
            '<!DOCTYPE article PUBLIC "-//NLM//DTD JATS (Z39.96) Journal '
            'Publishing DTD v1.1 20151215//EN" '
            '"https://jats.nlm.nih.gov/publishing/1.1/JATS-journalpublishing1.dtd">'
        )
        self.manuscript.assembled_xml = (
            "<?xml version='1.0' encoding='UTF-8'?>\n"
            f"{doctype}\n"
            '<article dtd-version="1.1">'
            "<front><journal-meta>"
            '<journal-id journal-id-type="publisher-id">scie</journal-id>'
            '<issn pub-type="epub">0124-4567</issn>'
            "</journal-meta><article-meta>"
            "<volume>10</volume><issue>3</issue><fpage>365</fpage>"
            "</article-meta></front>"
            "<title>Manually edited XML</title></article>"
        )
        self.manuscript.save(update_fields=["assembled_xml"])
        document = build_sps_zip(self.manuscript)
        self.manuscript.refresh_from_db()
        self.assertIn("Manually edited XML", self.manuscript.assembled_xml)
        self.assertNotIn("Assembly title", self.manuscript.assembled_xml)
        with document.file.open("rb") as fh:
            with zipfile.ZipFile(fh) as archive:
                xml_names = [
                    name for name in archive.namelist() if name.endswith(".xml")
                ]
                self.assertEqual(len(xml_names), 1)
                packed = archive.read(xml_names[0]).decode("utf-8")
                self.assertIn("Manually edited XML", packed)
                self.assertNotIn("Assembly title", packed)
                self.assertTrue(
                    packed.startswith("<?xml version='1.0' encoding='UTF-8'?>")
                )
                self.assertIn(' "JATS-journalpublishing1-3.dtd">', packed)
                self.assertNotIn("https://jats.nlm.nih.gov/", packed)
                # XML salvo com JATS 1.1 sai com @dtd-version de acordo com o DOCTYPE
                self.assertIn('dtd-version="1.3"', packed)

    def test_build_sps_zip_drops_corresp(self):
        self.manuscript.assembled_xml = (
            "<?xml version='1.0' encoding='UTF-8'?>\n"
            "<article>"
            "<front><journal-meta>"
            '<journal-id journal-id-type="publisher-id">scie</journal-id>'
            '<issn pub-type="epub">0124-4567</issn>'
            "</journal-meta><article-meta>"
            "<volume>10</volume><issue>3</issue><fpage>365</fpage>"
            '<contrib-group><contrib contrib-type="author">'
            '<xref ref-type="corresp" rid="c01"/>'
            "</contrib></contrib-group>"
            "<author-notes>"
            '<corresp id="c01">Lina Varejao</corresp>'
            "</author-notes>"
            "</article-meta></front></article>"
        )
        self.manuscript.save(update_fields=["assembled_xml"])
        document = build_sps_zip(self.manuscript)
        with document.file.open("rb") as fh:
            with zipfile.ZipFile(fh) as archive:
                xml_names = [
                    name for name in archive.namelist() if name.endswith(".xml")
                ]
                packed = archive.read(xml_names[0]).decode("utf-8")
        self.assertNotIn("<corresp", packed)
        self.assertNotIn('ref-type="corresp"', packed)

    def test_build_sps_zip_omits_pdf_by_default(self):
        with patch("manuscript.services.assembly.generate_packtools_pdf") as mock_pdf:
            document = build_sps_zip(self.manuscript)
        mock_pdf.assert_not_called()
        with document.file.open("rb") as fh:
            with zipfile.ZipFile(fh) as archive:
                names = archive.namelist()
                self.assertFalse(any(name.endswith(".pdf") for name in names))
                self.assertFalse(any(name.endswith(".docx") for name in names))

    def test_build_sps_zip_includes_pdf_when_requested(self):
        attach_manuscript_figure(
            self.manuscript,
            number=1,
            href="fig-1.jpg",
            original_name="fig-1.jpg",
        )
        self.manuscript.body_marked_xml = get_body_xml(
            {
                "sections": [
                    {
                        "title": "Intro",
                        "content": [
                            {"type": "fig", "id": "f1", "href": "fig-1.jpg"},
                        ],
                        "sections": [],
                    }
                ]
            }
        )
        self.manuscript.assembled_xml = ""
        self.manuscript.save(update_fields=["body_marked_xml", "assembled_xml"])
        with patch(
            "manuscript.services.assembly.generate_packtools_pdf",
            return_value=b"%PDF-fake",
        ) as mock_pdf:
            document = build_sps_zip(self.manuscript, include_pdf=True)
        mock_pdf.assert_called_once()
        with document.file.open("rb") as fh:
            with zipfile.ZipFile(fh) as archive:
                names = set(archive.namelist())
                self.assertIn(f"{SPS_STEM}-gf01.jpg", names)
                self.assertIn(f"{SPS_STEM}.pdf", names)
                self.assertEqual(archive.read(f"{SPS_STEM}.pdf"), b"%PDF-fake")
                self.assertFalse(any(name.endswith(".docx") for name in names))

    def test_build_sps_zip_includes_pdf_saved_on_another_instance(self):
        figure = attach_manuscript_figure(
            self.manuscript,
            number=1,
            href="fig-1.jpg",
            original_name="chart.tif",
        )
        with figure.image.file.open("rb") as fh:
            image_bytes = fh.read()
        pdf = Document(title="outside.pdf")
        pdf.file.save("outside.pdf", ContentFile(b"%PDF-outside"), save=True)
        Manuscript.objects.filter(pk=self.manuscript.pk).update(generated_pdf=pdf)
        self.assertIsNone(self.manuscript.generated_pdf_id)
        document = build_sps_zip(self.manuscript)
        with document.file.open("rb") as fh:
            with zipfile.ZipFile(fh) as archive:
                names = set(archive.namelist())
                image_name = f"{SPS_STEM}-gf01.jpg"
                pdf_name = f"{SPS_STEM}.pdf"
                self.assertIn(image_name, names)
                self.assertIn(pdf_name, names)
                self.assertEqual(archive.read(image_name), image_bytes)
                self.assertEqual(archive.read(pdf_name), b"%PDF-outside")

    def test_build_sps_zip_tiff_href_file_matches_xml_and_pdf(self):
        figure = attach_manuscript_figure(
            self.manuscript,
            number=1,
            href="fig-1.jpg",
            original_name="2179-8087-floram-33-e20250030-gf1.tif",
        )
        with figure.image.file.open("rb") as fh:
            image_bytes = fh.read()
        self.manuscript.assembled_xml = (
            "<article><front><journal-meta>"
            '<journal-id journal-id-type="publisher-id">scie</journal-id>'
            '<issn pub-type="epub">0124-4567</issn>'
            "</journal-meta><article-meta>"
            "<volume>10</volume><issue>3</issue><fpage>365</fpage>"
            "</article-meta></front><body><fig><graphic "
            'xmlns:xlink="http://www.w3.org/1999/xlink" '
            'xlink:href="2179-8087-floram-33-e20250030-gf1.tif"/>'
            "</fig></body></article>"
        )
        self.manuscript.save(update_fields=["assembled_xml"])
        with patch(
            "manuscript.services.assembly.generate_packtools_pdf",
            return_value=b"%PDF-tiff",
        ):
            document = build_sps_zip(self.manuscript, include_pdf=True)
        image_name = f"{SPS_STEM}-gf01.tif"
        with document.file.open("rb") as fh:
            with zipfile.ZipFile(fh) as archive:
                names = set(archive.namelist())
                self.assertIn(image_name, names)
                self.assertIn(f"{SPS_STEM}.pdf", names)
                self.assertEqual(archive.read(image_name), image_bytes)
                self.assertEqual(archive.read(f"{SPS_STEM}.pdf"), b"%PDF-tiff")
                packed = archive.read(f"{SPS_STEM}.xml").decode("utf-8")
                self.assertIn(f'href="{image_name}"', packed)

    def test_generate_manuscript_pdf_document_puts_pdf_and_figure_in_package(self):
        figure = attach_manuscript_figure(
            self.manuscript,
            number=1,
            href="fig-1.jpg",
            original_name="chart.tif",
        )
        with figure.image.file.open("rb") as fh:
            image_bytes = fh.read()
        self.manuscript.body_marked_xml = get_body_xml(
            {
                "sections": [
                    {
                        "title": "Intro",
                        "content": [
                            {"type": "fig", "id": "f1", "href": "fig-1.jpg"},
                        ],
                        "sections": [],
                    }
                ]
            }
        )
        self.manuscript.assembled_xml = ""
        self.manuscript.save(update_fields=["body_marked_xml", "assembled_xml"])
        with patch(
            "manuscript.services.assembly.generate_packtools_pdf",
            return_value=b"%PDF-package",
        ):
            generate_manuscript_pdf_document(self.manuscript)
        self.manuscript.refresh_from_db()
        image_name = f"{SPS_STEM}-gf01.jpg"
        with self.manuscript.sps_package.file.open("rb") as fh:
            with zipfile.ZipFile(fh) as archive:
                names = set(archive.namelist())
                self.assertIn(image_name, names)
                self.assertIn(f"{SPS_STEM}.pdf", names)
                self.assertEqual(archive.read(image_name), image_bytes)
                self.assertEqual(archive.read(f"{SPS_STEM}.pdf"), b"%PDF-package")
                packed = archive.read(f"{SPS_STEM}.xml").decode("utf-8")
                self.assertIn(f'href="{image_name}"', packed)

    def test_saving_figure_adds_image_and_keeps_pdf_in_package(self):
        self.manuscript.body_marked = {
            "sections": [
                {
                    "title": "Intro",
                    "content": [{"type": "p", "text": "See Figure 1."}],
                    "sections": [],
                }
            ]
        }
        self.manuscript.assembled_xml = ""
        self.manuscript.save(update_fields=["body_marked", "assembled_xml"])
        with patch(
            "manuscript.services.assembly.generate_packtools_pdf",
            return_value=b"%PDF-before",
        ):
            build_sps_zip(self.manuscript, include_pdf=True)
        buffer = io.BytesIO()
        Image.new("RGB", (2, 2), (9, 8, 7)).save(buffer, format="JPEG")
        save_manuscript_image_assets(
            self.manuscript,
            {
                "1": {
                    "href": "fig-1.jpg",
                    "bytes": buffer.getvalue(),
                    "original_name": "chart.png",
                }
            },
        )
        self.manuscript.refresh_from_db()
        figure = self.manuscript.figure_files.select_related("image").get()
        with figure.image.file.open("rb") as fh:
            image_bytes = fh.read()
        image_name = f"{SPS_STEM}-gf01.jpg"
        with self.manuscript.sps_package.file.open("rb") as fh:
            with zipfile.ZipFile(fh) as archive:
                names = set(archive.namelist())
                self.assertIn(image_name, names)
                self.assertIn(f"{SPS_STEM}.pdf", names)
                self.assertEqual(archive.read(image_name), image_bytes)
                self.assertEqual(archive.read(f"{SPS_STEM}.pdf"), b"%PDF-before")
                packed = archive.read(f"{SPS_STEM}.xml").decode("utf-8")
                self.assertIn(f'href="{image_name}"', packed)

    def test_build_sps_zip_replaces_previous_file_on_disk(self):
        first = build_sps_zip(self.manuscript)
        previous_name = first.file.name
        previous_path = first.file.path
        build_sps_zip(self.manuscript)
        self.manuscript.refresh_from_db()
        current = self.manuscript.sps_package
        self.assertTrue(os.path.exists(current.file.path))
        if current.file.name != previous_name:
            self.assertFalse(os.path.exists(previous_path))

    def test_build_sps_zip_pdf_failure_leaves_package_unchanged(self):
        existing = build_sps_zip(self.manuscript)
        existing_pk = existing.pk
        with existing.file.open("rb") as fh:
            previous = fh.read()
        with patch(
            "manuscript.services.assembly.generate_packtools_pdf",
            side_effect=AssemblyError("PDF generation failed"),
        ):
            with self.assertRaises(AssemblyError):
                build_sps_zip(self.manuscript, include_pdf=True)
        self.manuscript.refresh_from_db()
        self.assertEqual(self.manuscript.sps_package_id, existing_pk)
        with self.manuscript.sps_package.file.open("rb") as fh:
            self.assertEqual(fh.read(), previous)

    def test_generate_packtools_pdf_reads_converted_file(self):
        attach_manuscript_figure(
            self.manuscript,
            number=1,
            href="fig-1.jpg",
            original_name="fig-1.jpg",
        )
        document = MagicMock()
        captured = {}

        def fake_convert(docx_path, *args, **kwargs):
            pdf_path = docx_path[:-5] + ".pdf"
            with open(pdf_path, "wb") as fh:
                fh.write(b"%PDF-from-mock")
            return pdf_path

        def capture_pipeline(xml_tree, data):
            captured["layout"] = data["base_layout"]
            layout_doc = DocxDocument(data["base_layout"])
            captured["styles"] = [style.name for style in layout_doc.styles]
            return [(None, document)]

        with (
            patch(
                "manuscript.services.assembly.packtools_xml_utils.get_xml_tree"
            ) as mock_tree,
            patch(
                "manuscript.services.assembly.pipeline_docx_by_language",
                side_effect=capture_pipeline,
            ),
            patch(
                "manuscript.services.assembly.convert_docx_to_pdf",
                side_effect=fake_convert,
            ),
        ):
            pdf_bytes = generate_packtools_pdf(
                "<article/>",
                "Assembly-test.xml",
                list(self.manuscript.figure_files.all()),
            )
        self.assertEqual(pdf_bytes, b"%PDF-from-mock")
        mock_tree.assert_called_once()
        document.save.assert_called_once()
        self.assertTrue(
            captured["layout"].endswith(os.path.join("fixtures", "layout.docx"))
        )
        self.assertIn("SCL Journal Title Char", captured["styles"])
        self.assertIn("SCL Figure Caption", captured["styles"])

    def test_generate_packtools_pdf_embeds_uploaded_figure(self):
        figure = attach_manuscript_figure(
            self.manuscript,
            number=1,
            href="fig-1.jpg",
            original_name="chart.tif",
        )
        with figure.image.file.open("rb") as fh:
            image_bytes = fh.read()
        media = _pdf_docx_media(
            _article_xml_with_graphic("fig-1.jpg"),
            [figure],
        )
        self.assertIn(image_bytes, media)

    def test_generate_packtools_pdf_embeds_figure_when_xml_href_is_tiff_name(self):
        figure = attach_manuscript_figure(
            self.manuscript,
            number=1,
            href="fig-1.jpg",
            original_name="2179-8087-floram-33-e20250030-gf1.tif",
        )
        with figure.image.file.open("rb") as fh:
            image_bytes = fh.read()
        media = _pdf_docx_media(
            _article_xml_with_graphic("2179-8087-floram-33-e20250030-gf1.tif"),
            [figure],
        )
        self.assertIn(image_bytes, media)

    def test_generate_packtools_pdf_uses_configured_layout(self):
        layout_path = os.path.join(tempfile.gettempdir(), "custom-pdf-layout.docx")
        DocxDocument().save(layout_path)
        self.addCleanup(lambda: os.path.exists(layout_path) and os.remove(layout_path))
        document = MagicMock()
        captured = {}

        def fake_convert(docx_path, *args, **kwargs):
            pdf_path = docx_path[:-5] + ".pdf"
            with open(pdf_path, "wb") as fh:
                fh.write(b"%PDF-from-mock")
            return pdf_path

        def capture_pipeline(xml_tree, data):
            captured["layout"] = data["base_layout"]
            return [(None, document)]

        with (
            override_settings(PACKTOOLS_PDF_LAYOUT=layout_path),
            patch("manuscript.services.assembly.packtools_xml_utils.get_xml_tree"),
            patch(
                "manuscript.services.assembly.pipeline_docx_by_language",
                side_effect=capture_pipeline,
            ),
            patch(
                "manuscript.services.assembly.convert_docx_to_pdf",
                side_effect=fake_convert,
            ),
        ):
            generate_packtools_pdf("<article/>", "x.xml", [])
        self.assertEqual(captured["layout"], layout_path)

    def test_generate_packtools_pdf_wraps_packtools_errors(self):
        with patch(
            "manuscript.services.assembly.packtools_xml_utils.get_xml_tree",
            side_effect=RuntimeError("libreoffice missing"),
        ):
            with self.assertRaises(AssemblyError) as ctx:
                generate_packtools_pdf("<article/>", "x.xml", [])
        self.assertIn("PDF generation failed", str(ctx.exception))

    def test_build_sps_zip_requires_issn_and_acronym(self):
        self.manuscript.assembled_xml = (
            "<article><front><article-meta>"
            "<volume>10</volume><issue>3</issue><fpage>365</fpage>"
            "</article-meta></front></article>"
        )
        self.manuscript.save(update_fields=["assembled_xml"])
        with self.assertRaises(AssemblyError) as ctx:
            build_sps_zip(self.manuscript)
        self.assertIn("ISSN", str(ctx.exception))
        self.assertIn("acronym", str(ctx.exception))

    def test_build_sps_zip_uses_scielo_url_acronym_from_front_source(self):
        self.manuscript.front_source_text = "www.scielo.br/csp\n"
        self.manuscript.assembled_xml = (
            "<article><front><journal-meta>"
            '<issn pub-type="epub">0124-4567</issn>'
            "</journal-meta><article-meta>"
            "<volume>10</volume><issue>3</issue><fpage>365</fpage>"
            "</article-meta></front></article>"
        )
        self.manuscript.save(update_fields=["front_source_text", "assembled_xml"])
        document = build_sps_zip(self.manuscript)
        with document.file.open("rb") as fh:
            with zipfile.ZipFile(fh) as archive:
                self.assertIn("0124-4567-csp-10-03-365.xml", archive.namelist())

    def test_build_sps_zip_uses_journal_title_initials_without_acronym(self):
        self.manuscript.assembled_xml = (
            "<article><front><journal-meta>"
            "<journal-title-group>"
            "<abbrev-journal-title>Cad. Saúde Pública</abbrev-journal-title>"
            "</journal-title-group>"
            '<issn pub-type="epub">0124-4567</issn>'
            "</journal-meta><article-meta>"
            "<volume>10</volume><issue>3</issue><fpage>365</fpage>"
            "</article-meta></front></article>"
        )
        self.manuscript.save(update_fields=["assembled_xml"])
        document = build_sps_zip(self.manuscript)
        with document.file.open("rb") as fh:
            with zipfile.ZipFile(fh) as archive:
                self.assertIn("0124-4567-csp-10-03-365.xml", archive.namelist())

    def test_build_sps_zip_uses_elocation_when_fpage_missing(self):
        self.manuscript.assembled_xml = (
            "<article><front><journal-meta>"
            '<journal-id journal-id-type="publisher-id">scie</journal-id>'
            '<issn pub-type="epub">0124-4567</issn>'
            "</journal-meta><article-meta>"
            "<volume>41</volume><issue>1</issue>"
            "<elocation-id>e0123</elocation-id>"
            "</article-meta></front>"
            "<body><fig><graphic "
            'xmlns:xlink="http://www.w3.org/1999/xlink" '
            'xlink:href="fig-1.png"/></fig></body></article>'
        )
        self.manuscript.save(update_fields=["assembled_xml"])
        document = build_sps_zip(self.manuscript)
        with document.file.open("rb") as fh:
            with zipfile.ZipFile(fh) as archive:
                self.assertIn("0124-4567-scie-41-01-e0123.xml", archive.namelist())
                packed = archive.read("0124-4567-scie-41-01-e0123.xml").decode("utf-8")
                self.assertIn("0124-4567-scie-41-01-e0123-gf01.png", packed)
                self.assertTrue(
                    packed.startswith("<?xml version='1.0' encoding='UTF-8'?>")
                )
                self.assertIn("JATS-journalpublishing1-3.dtd", packed)

    def test_build_sps_zip_uses_doi_suffix_for_ahead_of_print(self):
        self.manuscript.assembled_xml = (
            "<article><front><journal-meta>"
            '<journal-id journal-id-type="publisher-id">scie</journal-id>'
            '<issn pub-type="epub">0124-4567</issn>'
            "</journal-meta><article-meta>"
            '<article-id pub-id-type="doi">10.1590/S0123-45672018050</article-id>'
            "</article-meta></front></article>"
        )
        self.manuscript.save(update_fields=["assembled_xml"])
        document = build_sps_zip(self.manuscript)
        with document.file.open("rb") as fh:
            with zipfile.ZipFile(fh) as archive:
                names = archive.namelist()
        self.assertIn("0124-4567-scie-S0123-45672018050.xml", names)

    def test_generate_packtools_pdf_accepts_body_wider_than_header(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
<article article-type="research-article" xml:lang="en">
  <front>
    <journal-meta>
      <journal-title-group>
        <journal-title>Test Journal</journal-title>
      </journal-title-group>
    </journal-meta>
    <article-meta>
      <article-id pub-id-type="doi">10.1590/test</article-id>
      <article-categories>
        <subj-group subj-group-type="heading">
          <subject>Article</subject>
        </subj-group>
      </article-categories>
      <title-group>
        <article-title>Wide table article</article-title>
      </title-group>
    </article-meta>
  </front>
  <body>
    <sec>
      <title>Data Availability</title>
      <table-wrap>
        <label>Table 1</label>
        <caption><title>Dataset</title></caption>
        <table>
          <thead>
            <tr><th>A</th><th>B</th></tr>
          </thead>
          <tbody>
            <tr><td>1</td><td>2</td><td>3</td><td>4</td><td>5</td></tr>
          </tbody>
        </table>
      </table-wrap>
    </sec>
  </body>
  <back>
    <ref-list>
      <ref>
        <mixed-citation>Author A. Article.</mixed-citation>
      </ref>
    </ref-list>
  </back>
</article>
"""

        def fake_convert(docx_path, *args, **kwargs):
            pdf_path = docx_path[:-5] + ".pdf"
            with open(pdf_path, "wb") as fh:
                fh.write(b"%PDF-from-mock")
            return pdf_path

        with patch(
            "manuscript.services.assembly.convert_docx_to_pdf",
            side_effect=fake_convert,
        ):
            pdf_bytes = generate_packtools_pdf(xml, "wide-table.xml", [])
        self.assertEqual(pdf_bytes, b"%PDF-from-mock")

    def test_generate_packtools_pdf_handles_missing_front_metadata_elements(self):
        xml = "<article><front/><body/><back/></article>"

        def fake_convert(docx_path, *args, **kwargs):
            pdf_path = docx_path[:-5] + ".pdf"
            with open(pdf_path, "wb") as fh:
                fh.write(b"%PDF-minimal")
            return pdf_path

        with patch(
            "manuscript.services.assembly.convert_docx_to_pdf",
            side_effect=fake_convert,
        ):
            pdf_bytes = generate_packtools_pdf(xml, "minimal.xml", [])
        self.assertEqual(pdf_bytes, b"%PDF-minimal")


class TranslationAssemblyRefreshTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="editor", password="secret")
        self.original = Manuscript.objects.create(
            title="Original",
            creator=self.user,
            language="pt",
            status=ManuscriptStatus.VALIDATED,
            front_marked_xml=get_front_xml(FRONT_MARKED),
            body_marked_xml=get_body_xml(
                {
                    "sections": [
                        {
                            "title": "Intro",
                            "content": [{"type": "p", "text": "Paragraph."}],
                            "sections": [],
                        }
                    ]
                }
            ),
            assembled_xml=sample_article_xml(language="pt", title="Titulo"),
        )
        ManuscriptReference.objects.create(
            manuscript=self.original,
            mixed_citation="Author A. Article.",
            marked={"reftype": "journal", "source": "Journal", "date": "2024"},
            marked_xml=(
                '<element-citation publication-type="journal">'
                "<source>Journal</source><year>2024</year>"
                "</element-citation>"
            ),
            sort_order=0,
        )
        self.translation = Manuscript.objects.create(
            title="English",
            creator=self.user,
            role=ManuscriptRole.TRANSLATION,
            source_manuscript=self.original,
            language="en",
            incorporation_status=IncorporationStatus.DRAFT,
            subarticle_id="S1",
            front_marked_xml=get_front_xml(
                {
                    "titles": [
                        {"kind": "main", "text": "English title", "language": "en"}
                    ],
                    "keywords": [{"language": "en", "keywords": ["science"]}],
                }
            ),
            body_marked_xml=get_body_xml(
                {
                    "sections": [
                        {
                            "title": "Intro",
                            "content": [
                                {"type": "p", "text": "The translated paragraph."}
                            ],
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

    def test_complete_refresh_marks_translation_without_touching_parent(self):
        before = self.original.assembled_xml
        xml = refresh_assembled_xml(self.translation)
        self.translation.refresh_from_db()
        self.original.refresh_from_db()
        self.assertIn("<article", xml)
        self.assertNotIn("<sub-article", xml)
        self.assertEqual(
            self.translation.incorporation_status, IncorporationStatus.MARKED
        )
        self.assertEqual(self.original.assembled_xml, before)
        self.assertNotIn("<sub-article", self.original.assembled_xml)

    def test_withdrawn_refresh_stays_withdrawn(self):
        self.translation.incorporation_status = IncorporationStatus.WITHDRAWN
        self.translation.save(update_fields=["incorporation_status", "updated"])
        refresh_assembled_xml(self.translation)
        self.translation.refresh_from_db()
        self.original.refresh_from_db()
        self.assertEqual(
            self.translation.incorporation_status, IncorporationStatus.WITHDRAWN
        )
        self.assertNotIn("<sub-article", self.original.assembled_xml)

    def test_partial_refresh_does_not_replace_incorporated_node(self):
        self.translation.incorporation_status = IncorporationStatus.INCORPORATED
        self.translation.id_suffix = "00"
        self.translation.assembled_xml = sample_article_xml(
            language="en", title="Old English", doi="10.1590/en"
        )
        self.translation.save(
            update_fields=[
                "incorporation_status",
                "id_suffix",
                "assembled_xml",
                "updated",
            ]
        )
        with patch(
            "xml_manager.services.utils.validate_zip",
            return_value=([], []),
        ):
            incorporate_translation(self.translation, user=self.user)
        self.original.refresh_from_db()
        before = self.original.assembled_xml
        self.translation.body_marked_xml = ""
        self.translation.save(update_fields=["body_marked_xml", "updated"])
        refresh_assembled_xml(self.translation, allow_partial=True)
        self.original.refresh_from_db()
        self.translation.refresh_from_db()
        self.assertEqual(self.original.assembled_xml, before)
        self.assertIn("Old English", self.translation.assembled_xml)
        self.assertEqual(
            self.translation.incorporation_status, IncorporationStatus.INCORPORATED
        )

    def test_complete_refresh_replaces_incorporated_subarticle(self):
        self.translation.incorporation_status = IncorporationStatus.INCORPORATED
        self.translation.id_suffix = "00"
        self.translation.assembled_xml = sample_article_xml(
            language="en", title="Old English", doi="10.1590/en"
        )
        self.translation.save(
            update_fields=[
                "incorporation_status",
                "id_suffix",
                "assembled_xml",
                "updated",
            ]
        )
        with patch(
            "xml_manager.services.utils.validate_zip",
            return_value=([], []),
        ):
            incorporate_translation(self.translation, user=self.user)
            refresh_assembled_xml(self.translation)
        self.original.refresh_from_db()
        self.translation.refresh_from_db()
        self.assertEqual(
            self.translation.incorporation_status, IncorporationStatus.INCORPORATED
        )
        self.assertEqual(self.original.status, ManuscriptStatus.VALIDATED)
        self.assertIn("English title", self.original.assembled_xml)
        self.assertNotIn("Old English", self.original.assembled_xml)
        root = etree.fromstring(self.original.assembled_xml.encode("utf-8"))
        self.assertEqual(len(root.findall("sub-article")), 1)

    def test_save_front_keeps_incorporated_subarticle(self):
        self.translation.incorporation_status = IncorporationStatus.INCORPORATED
        self.translation.id_suffix = "00"
        self.translation.assembled_xml = sample_article_xml(
            language="en", title="English title", doi="10.1590/en"
        )
        self.translation.save(
            update_fields=[
                "incorporation_status",
                "id_suffix",
                "assembled_xml",
                "updated",
            ]
        )
        with patch(
            "xml_manager.services.utils.validate_zip",
            return_value=([], []),
        ):
            incorporate_translation(self.translation, user=self.user)
        save_front_marked(
            self.original,
            {
                "titles": [
                    {"kind": "main", "text": "Updated parent title", "language": "pt"}
                ]
            },
            user=self.user,
        )
        self.original.refresh_from_db()
        self.assertIn("Updated parent title", self.original.assembled_xml)
        self.assertIn('id="S1"', self.original.assembled_xml)
        self.assertIn("English title", self.original.assembled_xml)

    def test_original_zip_includes_translation_figure(self):
        self.translation.incorporation_status = IncorporationStatus.MARKED
        self.translation.assembled_xml = sample_article_xml(
            language="en",
            title="English title",
            doi="10.1590/en",
            href="chart.jpg",
        )
        self.translation.save(
            update_fields=["incorporation_status", "assembled_xml", "updated"]
        )
        figure = attach_manuscript_figure(
            self.translation,
            number=1,
            href="chart.jpg",
            original_name="chart.jpg",
        )
        with figure.image.file.open("rb") as fh:
            payload = fh.read()
        with patch(
            "xml_manager.services.utils.validate_zip",
            return_value=([], []),
        ):
            incorporate_translation(self.translation, user=self.user)
        self.translation.refresh_from_db()
        self.assertIn('xlink:href="chart.jpg"', self.translation.assembled_xml)
        self.assertNotIn("chart-en.jpg", self.translation.assembled_xml)
        self.original.refresh_from_db()
        document = self.original.sps_package or build_sps_zip(
            self.original, allow_fallback_stem=True
        )
        with document.file.open("rb") as fh:
            with zipfile.ZipFile(fh) as archive:
                names = set(archive.namelist())
                self.assertIn("chart-en.jpg", names)
                self.assertEqual(archive.read("chart-en.jpg"), payload)
                packed = [
                    archive.read(name).decode("utf-8")
                    for name in names
                    if name.endswith(".xml")
                ][0]
                self.assertIn("chart-en.jpg", packed)
                self.assertIn("<sub-article", packed)
