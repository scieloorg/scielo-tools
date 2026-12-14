from django.test import SimpleTestCase, TestCase, override_settings
from lxml import etree

from body.data_utils import get_body_xml
from front.data_utils import get_front_xml
from manuscript.services.assembly import package_xml_with_sps_names
from reference.data_utils import build_ref_list
from xml_manager.assembly import generate_xml_sps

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
