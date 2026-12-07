from unittest.mock import MagicMock, patch

from django.test import TestCase
from lxml import etree

from manuscript.document_groups import DocumentGroup
from manuscript.models import Manuscript
from manuscript.preview import preview_article_xml
from manuscript.services.assembly import (
    AssemblyError,
    assemble_manuscript_xml,
    refresh_assembled_xml,
)
from manuscript.services.marking import mark_body, save_body_marked
from manuscript.services.marking_jobs import enqueue_body

XLINK_HREF = "{http://www.w3.org/1999/xlink}href"
DOI = "10.1590/0100-204X2024v59e03512"
FRONT_XML = (
    "<front><article-meta><title-group>"
    "<article-title>Errata</article-title>"
    "</title-group></article-meta></front>"
)
BODY_TEXT = (
    f"No artigo publicado com DOI {DOI}, na página 4:\n"
    'Onde se lê: "Tabela 2"\n'
    'Leia-se: "Tabela 3"'
)
SIMPLE_MARKED = {
    "sections": [
        {
            "title": "",
            "content": [{"type": "p", "text": 'Onde se lê: "Tabela 2"'}],
            "sections": [],
        }
    ],
    "related_articles": [{"doi": DOI}],
}


def _article(xml):
    return etree.fromstring(xml.split("\n", 2)[2].encode())


def make_document(group=DocumentGroup.SIMPLE, article_type="correction", **extra):
    return Manuscript.objects.create(
        title="Errata",
        article_type=article_type,
        document_group=group,
        language="pt",
        **extra,
    )


class EnqueueBodyRoutingTests(TestCase):
    @patch("body.tasks.mark_body_text.apply_async")
    @patch("body.tasks.mark_simple_body_text.apply_async")
    def test_simple_document_uses_simple_task(self, simple_task, full_task):
        simple_task.return_value = MagicMock(id="task-1")
        manuscript = make_document(body_source_text=BODY_TEXT)
        enqueue_body(manuscript)
        simple_task.assert_called_once()
        full_task.assert_not_called()
        kwargs = simple_task.call_args.kwargs["kwargs"]
        self.assertEqual(kwargs["text"], BODY_TEXT)
        self.assertTrue(kwargs["require_related"])

    @patch("body.tasks.mark_simple_body_text.apply_async")
    def test_editorial_does_not_require_related_article(self, simple_task):
        simple_task.return_value = MagicMock(id="task-1")
        enqueue_body(make_document(article_type="editorial", body_source_text="Texto."))
        self.assertFalse(simple_task.call_args.kwargs["kwargs"]["require_related"])

    @patch("body.tasks.mark_simple_body_text.apply_async")
    @patch("body.tasks.mark_body_text.apply_async")
    def test_full_document_keeps_full_task(self, full_task, simple_task):
        full_task.return_value = MagicMock(id="task-2")
        enqueue_body(
            make_document(
                group=DocumentGroup.FULL,
                article_type="research-article",
                body_source_text="Introduction\nTexto.",
            )
        )
        full_task.assert_called_once()
        simple_task.assert_not_called()
        self.assertNotIn("require_related", full_task.call_args.kwargs["kwargs"])


class SimpleBodyMarkingTests(TestCase):
    @patch("manuscript.services.marking.resolve_body_result")
    @patch("manuscript.services.marking.resolve_simple_body_result")
    def test_sync_mark_body_uses_simple_resolver(self, simple, full):
        simple.return_value = {"data": SIMPLE_MARKED}
        manuscript = make_document(body_source_text=BODY_TEXT)
        mark_body(manuscript)
        simple.assert_called_once()
        full.assert_not_called()
        self.assertTrue(simple.call_args.kwargs["require_related"])
        manuscript.refresh_from_db()
        self.assertTrue(manuscript.body_marked_xml.startswith("<body"))

    def test_save_body_marked_writes_paragraphs_without_sec(self):
        manuscript = make_document()
        save_body_marked(manuscript, dict(SIMPLE_MARKED))
        body = etree.fromstring(manuscript.body_marked_xml.encode())
        self.assertEqual([child.tag for child in body], ["p"])
        self.assertEqual(manuscript.body_marked["related_articles"], [{"doi": DOI}])


class SimpleAssemblyTests(TestCase):
    def _marked_document(self, **extra):
        manuscript = make_document(front_marked_xml=FRONT_XML, **extra)
        save_body_marked(manuscript, dict(SIMPLE_MARKED))
        return manuscript

    def test_simple_document_assembles_without_references(self):
        manuscript = self._marked_document()
        article = _article(assemble_manuscript_xml(manuscript))
        self.assertEqual(article.get("article-type"), "correction")
        self.assertIsNone(article.find(".//ref-list"))
        related = article.find("front/article-meta/related-article")
        self.assertEqual(related.get("related-article-type"), "corrected-article")
        self.assertEqual(related.get(XLINK_HREF), DOI)

    def test_refresh_assembles_simple_document_without_references(self):
        manuscript = self._marked_document()
        self.assertIsNotNone(refresh_assembled_xml(manuscript))

    def test_editorial_has_no_related_article(self):
        manuscript = self._marked_document(article_type="editorial")
        article = _article(assemble_manuscript_xml(manuscript))
        self.assertIsNone(article.find(".//related-article"))

    def test_full_document_keeps_ref_list(self):
        manuscript = make_document(
            group=DocumentGroup.FULL,
            article_type="research-article",
            front_marked_xml=FRONT_XML,
            body_marked_xml="<body><sec><title>Intro</title><p>x</p></sec></body>",
        )
        article = _article(assemble_manuscript_xml(manuscript))
        self.assertIsNotNone(article.find("back/ref-list"))
        self.assertIsNone(article.find(".//related-article"))

    def test_simple_document_without_body_cannot_be_assembled(self):
        manuscript = make_document(front_marked_xml=FRONT_XML)
        with self.assertRaises(AssemblyError):
            assemble_manuscript_xml(manuscript)

    def test_preview_shows_related_article(self):
        manuscript = self._marked_document()
        article = _article(preview_article_xml(manuscript, "front"))
        self.assertIsNotNone(article.find(".//related-article"))
