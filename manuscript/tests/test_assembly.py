from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from lxml import etree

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
    incorporate_translation,
    package_xml_with_sps_names,
    withdraw_translation,
)
from manuscript.tests.helpers import sample_article_xml
from reference.data_utils import build_ref_list
from xml_manager.assembly import XML_LANG, generate_xml_sps

MINIMAL_FRONT = get_front_xml(
    {
        "titles": [{"kind": "main", "text": "Sample title", "language": "en"}],
        "abstracts": [
            {"kind": "main", "title": "Abstract", "text": "Sample abstract."}
        ],
    }
)

MINIMAL_BODY = get_body_xml(
    {
        "sections": [
            {
                "title": "Introduction",
                "content": [{"type": "p", "text": "Body paragraph."}],
                "sections": [],
            }
        ]
    }
)

MINIMAL_BACK = build_ref_list(
    [
        {
            "mixed_citation": "Author A. Sample reference.",
            "data": (
                '<element-citation publication-type="journal">'
                '<person-group person-group-type="author">'
                "<name><surname>Author</surname></name>"
                "</person-group>"
                "<article-title>Sample</article-title>"
                "<source>Journal</source>"
                "<year>2024</year>"
                "</element-citation>"
            ),
        }
    ]
)


class GenerateXmlSpsTests(TestCase):
    def test_generate_xml_sps_builds_article(self):
        xml = generate_xml_sps(MINIMAL_FRONT, MINIMAL_BODY, MINIMAL_BACK)
        self.assertIn("<article", xml)
        self.assertIn("<front>", xml)
        self.assertIn("<body>", xml)
        self.assertIn("<back>", xml)
        self.assertIn("Sample title", xml)
        self.assertIn("Body paragraph.", xml)
        self.assertIn('specific-use="sps-1.10"', xml)
        self.assertIn(
            '<!DOCTYPE article PUBLIC "-//NLM//DTD JATS (Z39.96) Journal '
            'Publishing DTD v1.3 20210610//EN" "JATS-journalpublishing1-3.dtd">',
            xml,
        )
        self.assertIn('dtd-version="1.3"', xml)

    def test_generate_xml_sps_uses_keyword_language_when_configured_lang_is_translation(
        self,
    ):
        front = get_front_xml(
            {
                "titles": [
                    {"kind": "main", "text": "English title"},
                    {
                        "kind": "translated",
                        "language": "pt",
                        "text": "Título em português",
                    },
                ],
                "keywords": [
                    {"language": "en", "keywords": ["Forest"]},
                    {"language": "pt", "keywords": ["Floresta"]},
                ],
                "abstracts": [
                    {"kind": "main", "title": "Abstract", "text": "English abstract."}
                ],
            }
        )
        xml = generate_xml_sps(front, MINIMAL_BODY, MINIMAL_BACK, language="pt")
        root = etree.fromstring(xml.encode())
        self.assertEqual(
            root.get("{http://www.w3.org/XML/1998/namespace}lang"),
            "en",
        )

    def test_generate_xml_sps_keeps_original_language_when_translation_is_other(self):
        front = get_front_xml(
            {
                "titles": [
                    {"kind": "main", "text": "Título em português"},
                    {"kind": "translated", "language": "en", "text": "English title"},
                ],
                "keywords": [
                    {"language": "pt", "keywords": ["Floresta"]},
                    {"language": "en", "keywords": ["Forest"]},
                ],
            }
        )
        xml = generate_xml_sps(front, MINIMAL_BODY, MINIMAL_BACK, language="pt")
        root = etree.fromstring(xml.encode())
        self.assertEqual(
            root.get("{http://www.w3.org/XML/1998/namespace}lang"),
            "pt",
        )

    def test_generate_xml_sps_uses_spanish_keywords_over_default_pt(self):
        front = get_front_xml(
            {
                "titles": [
                    {"kind": "main", "text": "Título en español"},
                    {"kind": "translated", "language": "en", "text": "English title"},
                ],
                "keywords": [
                    {"language": "es", "keywords": ["aula"]},
                    {"language": "en", "keywords": ["classroom"]},
                ],
                "abstracts": [{"kind": "main", "title": "Resumen", "text": "Texto."}],
                "author_notes": {
                    "fns": [
                        {
                            "fn_type": "other",
                            "label": "0",
                            "heading": "REFERENCIA:",
                            "text": "Cita.",
                            "specific_use": "back",
                        },
                        {
                            "fn_type": "other",
                            "label": "1",
                            "heading": "DATOS:",
                            "text": "Disponibles.",
                            "specific_use": "back",
                        },
                    ]
                },
            }
        )
        xml = generate_xml_sps(front, MINIMAL_BODY, MINIMAL_BACK, language="pt")
        root = etree.fromstring(xml.encode())
        self.assertEqual(
            root.get("{http://www.w3.org/XML/1998/namespace}lang"),
            "es",
        )
        groups = root.findall(".//back/fn-group")
        self.assertEqual(len(groups), 2)
        self.assertEqual(groups[0].find("fn/label").text, "0")
        self.assertIsNone(groups[0].find("fn").get("specific-use"))
        self.assertEqual(groups[1].find("fn/label").text, "1")
        self.assertIsNone(root.find(".//front//fn-group"))

    def test_generate_xml_sps_moves_ack_and_data_availability_to_back(self):
        body = get_body_xml(
            {
                "sections": [
                    {
                        "title": "Final considerations",
                        "sec_type": "conclusions",
                        "content": [{"type": "p", "text": "Done."}],
                        "sections": [],
                    },
                    {
                        "title": "Acknowledgements",
                        "sec_type": "acknowledgments",
                        "content": [{"type": "p", "text": "Thanks."}],
                        "sections": [],
                    },
                    {
                        "title": "Data availability",
                        "sec_type": "data-availability",
                        "specific_use": "data-in-article",
                        "content": [
                            {
                                "type": "p",
                                "text": "All data are included within the article.",
                            }
                        ],
                        "sections": [],
                    },
                ]
            }
        )
        xml = generate_xml_sps(MINIMAL_FRONT, body, MINIMAL_BACK)
        root = etree.fromstring(xml.encode())
        body_el = root.find("body")
        back_el = root.find("back")
        assert body_el.find("ack") is None
        assert body_el.find("sec[@sec-type='data-availability']") is None
        assert body_el.find("sec[@sec-type='conclusions']") is not None
        children = [child.tag for child in back_el]
        assert children[:3] == ["ack", "sec", "ref-list"]
        assert back_el.find("sec").get("sec-type") == "data-availability"
        assert back_el.find("sec").get("specific-use") == "data-in-article"

    def test_generate_xml_sps_drops_corresp(self):
        front = (
            "<front><article-meta><title-group>"
            "<article-title>Sample title</article-title></title-group>"
            '<contrib-group><contrib contrib-type="author">'
            "<name><surname>Varejao</surname><given-names>Lina</given-names></name>"
            '<xref ref-type="corresp" rid="c01"/>'
            "</contrib></contrib-group>"
            "<author-notes>"
            '<corresp id="c01">Lina Varejao<label>Correspondence</label></corresp>'
            "</author-notes></article-meta></front>"
        )
        xml = generate_xml_sps(front, MINIMAL_BODY, MINIMAL_BACK)
        root = etree.fromstring(xml.encode())
        assert root.find(".//corresp") is None
        assert root.find('.//xref[@ref-type="corresp"]') is None
        assert root.find(".//author-notes") is None


JATS_1_1_XML = (
    "<?xml version='1.0' encoding='UTF-8'?>\n"
    '<!DOCTYPE article PUBLIC "-//NLM//DTD JATS (Z39.96) Journal '
    'Publishing DTD v1.1 20151215//EN" '
    '"https://jats.nlm.nih.gov/publishing/1.1/JATS-journalpublishing1.dtd">\n'
    '<article dtd-version="1.1"><front/><body/><back/></article>'
)


class PackageXmlSettingsTests(SimpleTestCase):
    def test_package_rewrites_old_jats_to_defaults(self):
        _stem, packed, _renames = package_xml_with_sps_names(
            JATS_1_1_XML,
            fallback_stem="scie",
        )
        self.assertIn('dtd-version="1.3"', packed)
        self.assertIn("JATS-journalpublishing1-3.dtd", packed)
        self.assertNotIn('dtd-version="1.1"', packed)
        self.assertNotIn("jats.nlm.nih.gov", packed)

    @override_settings(
        JATS_DTD_VERSION="1.4",
        JATS_DOCTYPE_PUBLIC="-//EXAMPLE//DTD Test v1.4//EN",
        JATS_DOCTYPE_SYSTEM="JATS-journalpublishing1-4.dtd",
    )
    def test_package_rewrites_dtd_version_and_doctype_from_settings(self):
        _stem, packed, _renames = package_xml_with_sps_names(
            JATS_1_1_XML,
            fallback_stem="scie",
        )
        self.assertIn('dtd-version="1.4"', packed)
        self.assertIn(
            '<!DOCTYPE article PUBLIC "-//EXAMPLE//DTD Test v1.4//EN" '
            '"JATS-journalpublishing1-4.dtd">',
            packed,
        )
        self.assertNotIn("JATS-journalpublishing1-3.dtd", packed)
        self.assertNotIn("jats.nlm.nih.gov", packed)


class TranslationSubarticleTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="editor", password="secret"
        )
        self.original = Manuscript.objects.create(
            title="Original",
            creator=self.user,
            language="pt",
            status=ManuscriptStatus.VALIDATED,
            assembled_xml=sample_article_xml(language="pt", title="Titulo"),
        )
        self.translation = Manuscript.objects.create(
            title="English",
            creator=self.user,
            role=ManuscriptRole.TRANSLATION,
            source_manuscript=self.original,
            language="en",
            incorporation_status=IncorporationStatus.MARKED,
            subarticle_id="S1",
            assembled_xml=sample_article_xml(
                language="en",
                title="English title",
                doi="10.1590/en",
                href="chart.jpg",
            ),
        )

    def _incorporate(self, translation):
        with patch(
            "xml_manager.services.utils.validate_zip",
            return_value=([], []),
        ):
            return incorporate_translation(translation, user=self.user)

    def test_translation_assembly_keeps_manuscript_language(self):
        self.translation.front_marked_xml = "<front/>"
        self.translation.body_marked_xml = "<body/>"
        self.translation.save(update_fields=["front_marked_xml", "body_marked_xml"])
        produced = sample_article_xml(language="pt", title="English title")
        with (
            patch(
                "manuscript.services.assembly.generate_xml_sps",
                return_value=produced,
            ),
            patch(
                "manuscript.services.assembly.build_manuscript_ref_list_xml",
                return_value="<back><ref-list/></back>",
            ),
        ):
            xml = assemble_manuscript_xml(self.translation)
        root = etree.fromstring(xml.encode("utf-8"))
        self.assertEqual(root.get(XML_LANG), "en")

    def test_incorporate_builds_front_stub_without_ref_list_or_second_generator(self):
        with patch("manuscript.services.assembly.generate_xml_sps") as generate:
            self._incorporate(self.translation)
            generate.assert_not_called()
        self.original.refresh_from_db()
        self.translation.refresh_from_db()
        self.assertEqual(self.original.status, ManuscriptStatus.VALIDATED)
        self.assertEqual(
            self.translation.incorporation_status,
            IncorporationStatus.INCORPORATED,
        )
        self.assertEqual(self.translation.id_suffix, "00")
        self.assertIn("<ref-list>", self.translation.assembled_xml)
        self.assertIn("mixed-citation", self.translation.assembled_xml)
        self.assertIn('xlink:href="chart.jpg"', self.translation.assembled_xml)
        root = etree.fromstring(self.original.assembled_xml.encode("utf-8"))
        sub = root.find("sub-article")
        self.assertEqual(sub.get("article-type"), "translation")
        self.assertEqual(sub.get("id"), "S1")
        self.assertEqual(sub.get(XML_LANG), "en")
        self.assertEqual([child.tag for child in sub], ["front-stub", "body", "back"])
        stub = sub.find("front-stub")
        self.assertIsNone(stub.find("journal-meta"))
        self.assertIsNone(stub.find("article-meta"))
        self.assertIsNone(sub.find(".//journal-meta"))
        self.assertIsNone(stub.find("volume"))
        self.assertIsNone(stub.find("pub-date"))
        self.assertIsNone(stub.find("elocation-id"))
        self.assertIsNone(stub.find("history"))
        self.assertIsNone(stub.find("counts"))
        self.assertIsNotNone(root.find("front/article-meta/volume"))
        self.assertEqual(stub.find("article-id").text, "10.1590/en")
        self.assertEqual(stub.find("aff").get("id"), "aff100")
        self.assertEqual(stub.find("author-notes/corresp").get("id"), "c0100")
        self.assertEqual(sub.find("body/fig").get("id"), "f100")
        self.assertEqual(sub.find(".//xref[@ref-type='aff']").get("rid"), "aff100")
        self.assertEqual(sub.find(".//xref[@ref-type='corresp']").get("rid"), "c0100")
        self.assertEqual(sub.find(".//xref[@ref-type='fig']").get("rid"), "f100")
        self.assertEqual(sub.find(".//xref[@ref-type='bibr']").get("rid"), "B1")
        self.assertIsNone(sub.find("back/ref-list"))
        self.assertIsNotNone(sub.find("back/ack"))
        graphic = sub.find("body/fig/graphic")
        href = graphic.get("{http://www.w3.org/1999/xlink}href")
        self.assertEqual(href, "chart-en.jpg")
        self.assertIsNotNone(root.find("back/ref-list"))
        self.assertEqual(len(root.findall("sub-article")), 1)

    def test_repeat_incorporate_replaces_the_same_id(self):
        self._incorporate(self.translation)
        self.translation.assembled_xml = sample_article_xml(
            language="en",
            title="Updated English",
            doi="10.1590/en",
        )
        self.translation.save(update_fields=["assembled_xml", "updated"])
        self._incorporate(self.translation)
        self.original.refresh_from_db()
        root = etree.fromstring(self.original.assembled_xml.encode("utf-8"))
        self.assertEqual(len(root.findall("sub-article")), 1)
        self.assertEqual(
            root.find("sub-article/front-stub/title-group/article-title").text,
            "Updated English",
        )
        self.assertEqual(self.original.status, ManuscriptStatus.VALIDATED)

    def test_withdraw_removes_only_that_subarticle(self):
        self._incorporate(self.translation)
        autonomous = self.translation.assembled_xml
        with patch(
            "xml_manager.services.utils.validate_zip",
            return_value=([], []),
        ):
            withdraw_translation(self.translation, user=self.user)
        self.original.refresh_from_db()
        self.translation.refresh_from_db()
        self.assertNotIn("<sub-article", self.original.assembled_xml)
        self.assertEqual(self.translation.assembled_xml, autonomous)
        self.assertEqual(
            self.translation.incorporation_status,
            IncorporationStatus.WITHDRAWN,
        )
        self.assertIsNotNone(self.translation.withdrawn_at)
        self.assertTrue(Manuscript.objects.filter(pk=self.translation.pk).exists())
        self.assertEqual(self.original.status, ManuscriptStatus.VALIDATED)

    def test_second_language_uses_next_numeric_suffix(self):
        self._incorporate(self.translation)
        spanish = Manuscript.objects.create(
            title="Spanish",
            creator=self.user,
            role=ManuscriptRole.TRANSLATION,
            source_manuscript=self.original,
            language="es",
            incorporation_status=IncorporationStatus.MARKED,
            subarticle_id="S2",
            assembled_xml=sample_article_xml(
                language="es",
                title="Titulo espanol",
                doi="10.1590/es",
                href="chart.jpg",
            ),
        )
        self._incorporate(spanish)
        self.original.refresh_from_db()
        spanish.refresh_from_db()
        self.assertEqual(spanish.id_suffix, "01")
        root = etree.fromstring(self.original.assembled_xml.encode("utf-8"))
        subs = root.findall("sub-article")
        self.assertEqual([sub.get("id") for sub in subs], ["S1", "S2"])
        self.assertEqual(subs[1].find("front-stub/aff").get("id"), "aff101")
        self.assertEqual(subs[1].find("body/fig").get("id"), "f101")
        href = (
            subs[1].find("body/fig/graphic").get("{http://www.w3.org/1999/xlink}href")
        )
        self.assertEqual(href, "chart-es.jpg")

    def test_incomplete_or_mismatched_language_does_not_write_parent(self):
        before = self.original.assembled_xml
        self.translation.assembled_xml = sample_article_xml(language="pt", title="Bad")
        self.translation.save(update_fields=["assembled_xml", "updated"])
        with self.assertRaises(AssemblyError):
            self._incorporate(self.translation)
        self.original.refresh_from_db()
        self.assertEqual(self.original.assembled_xml, before)
        self.translation.assembled_xml = ""
        self.translation.save(update_fields=["assembled_xml", "updated"])
        with self.assertRaises(AssemblyError):
            self._incorporate(self.translation)
        self.original.assembled_xml = "<article/>"
        self.original.save(update_fields=["assembled_xml", "updated"])
        self.translation.assembled_xml = sample_article_xml(language="en")
        self.translation.save(update_fields=["assembled_xml", "updated"])
        with self.assertRaises(AssemblyError):
            self._incorporate(self.translation)
        self.original.refresh_from_db()
        self.assertEqual(self.original.assembled_xml, "<article/>")

    def test_assemble_reinserts_incorporated_subarticle_after_generate(self):
        self.original.front_marked_xml = get_front_xml(
            {"titles": [{"kind": "main", "text": "Parent title", "language": "pt"}]}
        )
        self.original.body_marked_xml = get_body_xml(
            {
                "sections": [
                    {
                        "title": "Intro",
                        "content": [{"type": "p", "text": "Parent paragraph."}],
                        "sections": [],
                    }
                ]
            }
        )
        self.original.save(update_fields=["front_marked_xml", "body_marked_xml"])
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
        self.translation.incorporation_status = IncorporationStatus.INCORPORATED
        self.translation.id_suffix = "00"
        self.translation.save(
            update_fields=["incorporation_status", "id_suffix", "updated"]
        )
        xml = assemble_manuscript_xml(self.original)
        root = etree.fromstring(xml.encode("utf-8"))
        self.assertIn('specific-use="sps-1.10"', xml)
        self.assertIn("<!DOCTYPE", xml)
        self.assertEqual(root.get(XML_LANG), "pt")
        self.assertIn("Parent title", xml)
        sub = root.find("sub-article")
        self.assertIsNotNone(sub)
        self.assertEqual(sub.get("id"), "S1")
        self.assertIsNone(sub.find(".//journal-meta"))
        self.assertIsNone(sub.find("back/ref-list"))
        self.assertIn("English title", xml)

    def test_assemble_without_translation_has_no_subarticle(self):
        bare = Manuscript.objects.create(
            title="Bare",
            creator=self.user,
            language="en",
            front_marked_xml=MINIMAL_FRONT,
            body_marked_xml=MINIMAL_BODY,
        )
        ManuscriptReference.objects.create(
            manuscript=bare,
            mixed_citation="Author A. Sample reference.",
            marked_xml=(
                '<element-citation publication-type="journal">'
                "<source>Journal</source><year>2024</year>"
                "</element-citation>"
            ),
            sort_order=0,
        )
        xml = assemble_manuscript_xml(bare)
        self.assertNotIn("sub-article", xml)
        self.assertIn('specific-use="sps-1.10"', xml)
        self.assertIn("<front>", xml)
        self.assertIn("<body>", xml)
        self.assertIn("<back>", xml)
