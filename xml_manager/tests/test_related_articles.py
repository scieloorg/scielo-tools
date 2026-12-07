from django.test import SimpleTestCase
from lxml import etree

from xml_manager.assembly import (
    XLINK_NS,
    append_related_articles,
    generate_xml_sps,
)

FRONT = """<front>
  <article-meta>
    <title-group><article-title>Errata</article-title></title-group>
    <permissions/>
    <abstract><p>Resumo</p></abstract>
    <kwd-group><kwd>x</kwd></kwd-group>
  </article-meta>
</front>"""

DOI = "10.1590/0100-204X2024v59e03512"


class AppendRelatedArticlesTests(SimpleTestCase):
    def test_related_article_goes_before_abstract_with_ordered_attributes(self):
        front = etree.fromstring(FRONT)
        created = append_related_articles(front, [{"doi": DOI}], "corrected-article")
        self.assertEqual(len(created), 1)
        meta = front.find("article-meta")
        tags = [child.tag for child in meta]
        self.assertEqual(
            tags,
            ["title-group", "permissions", "related-article", "abstract", "kwd-group"],
        )
        node = meta.find("related-article")
        self.assertEqual(
            list(node.attrib.keys()),
            ["related-article-type", "id", f"{{{XLINK_NS}}}href", "ext-link-type"],
        )
        self.assertEqual(node.get("related-article-type"), "corrected-article")
        self.assertEqual(node.get("id"), "ra1")
        self.assertEqual(node.get(f"{{{XLINK_NS}}}href"), DOI)
        self.assertEqual(node.get("ext-link-type"), "doi")

    def test_uri_uses_uri_link_type_and_ids_increase(self):
        front = etree.fromstring(FRONT)
        append_related_articles(
            front,
            [{"doi": DOI}, {"uri": "https://example.org/a"}, {"doi": DOI}],
            "retracted-article",
        )
        nodes = front.findall(".//related-article")
        self.assertEqual([node.get("id") for node in nodes], ["ra1", "ra2"])
        self.assertEqual(nodes[1].get("ext-link-type"), "uri")

    def test_nothing_is_written_without_related_article_type(self):
        front = etree.fromstring(FRONT)
        self.assertEqual(append_related_articles(front, [{"doi": DOI}], None), [])
        self.assertIsNone(front.find(".//related-article"))

    def test_appends_when_meta_has_no_later_elements(self):
        front = etree.fromstring(
            "<front><article-meta><title-group/></article-meta></front>"
        )
        append_related_articles(front, [{"doi": DOI}], "article")
        self.assertEqual(front.find("article-meta")[-1].tag, "related-article")


class GenerateXmlSpsRelatedArticleTests(SimpleTestCase):
    def test_generate_xml_sps_writes_related_article_and_empty_back(self):
        xml = generate_xml_sps(
            FRONT,
            "<body><p>Onde se lê 2019, leia-se 2020.</p></body>",
            "<back/>",
            article_type="correction",
            language="pt",
            related_articles=[{"doi": DOI}],
            related_article_type="corrected-article",
        )
        root = etree.fromstring(xml.split("\n", 2)[2].encode())
        self.assertEqual(root.get("article-type"), "correction")
        self.assertEqual(
            root.find(".//related-article").get(f"{{{XLINK_NS}}}href"), DOI
        )
        self.assertIsNone(root.find(".//ref-list"))

    def test_without_related_articles_output_is_unchanged(self):
        args = (FRONT, "<body><p>Texto.</p></body>", "<back/>")
        self.assertEqual(
            generate_xml_sps(*args, language="pt"),
            generate_xml_sps(
                *args, language="pt", related_articles=None, related_article_type=None
            ),
        )
