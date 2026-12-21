from django.test import SimpleTestCase, override_settings
from lxml import etree

from xml_manager.assembly import generate_xml_sps, jats_doctype, parse_fragment

FRONT = "<front/>"
BODY = "<body/>"
BACK = "<back/>"
DEFAULT_PUBLIC = "-//NLM//DTD JATS (Z39.96) Journal Publishing DTD v1.3 20210610//EN"
DEFAULT_SYSTEM = "JATS-journalpublishing1-3.dtd"
OVERRIDE_PUBLIC = "-//EXAMPLE//DTD Test v1.4//EN"


class JatsDoctypeTests(SimpleTestCase):
    def test_default_doctype_is_jats_1_3(self):
        doctype = jats_doctype()
        self.assertEqual(
            doctype,
            f'<!DOCTYPE article PUBLIC "{DEFAULT_PUBLIC}" "{DEFAULT_SYSTEM}">',
        )

    @override_settings(
        JATS_DOCTYPE_PUBLIC=OVERRIDE_PUBLIC,
        JATS_DOCTYPE_SYSTEM="JATS-journalpublishing1-4.dtd",
    )
    def test_doctype_uses_public_and_system_from_settings(self):
        self.assertEqual(
            jats_doctype(),
            '<!DOCTYPE article PUBLIC "-//EXAMPLE//DTD Test v1.4//EN" '
            '"JATS-journalpublishing1-4.dtd">',
        )


class GenerateXmlSpsSettingsTests(SimpleTestCase):
    def test_defaults_write_jats_1_3_and_sps_1_10(self):
        xml = generate_xml_sps(FRONT, BODY, BACK)
        self.assertIn('dtd-version="1.3"', xml)
        self.assertIn('specific-use="sps-1.10"', xml)
        self.assertIn(DEFAULT_PUBLIC, xml)
        self.assertIn(DEFAULT_SYSTEM, xml)

    @override_settings(
        JATS_DTD_VERSION="1.4",
        JATS_DOCTYPE_PUBLIC=OVERRIDE_PUBLIC,
        JATS_DOCTYPE_SYSTEM="JATS-journalpublishing1-4.dtd",
        SPS_SPECIFIC_USE="sps-1.11",
    )
    def test_override_settings_are_written_into_the_article(self):
        xml = generate_xml_sps(FRONT, BODY, BACK)
        self.assertIn('dtd-version="1.4"', xml)
        self.assertIn('specific-use="sps-1.11"', xml)
        self.assertIn(OVERRIDE_PUBLIC, xml)
        self.assertIn("JATS-journalpublishing1-4.dtd", xml)
        self.assertNotIn(DEFAULT_SYSTEM, xml)
        self.assertNotIn('dtd-version="1.3"', xml)

    @override_settings(SPS_SPECIFIC_USE="sps-1.11")
    def test_explicit_specific_use_wins_over_settings(self):
        xml = generate_xml_sps(FRONT, BODY, BACK, specific_use="sps-1.10")
        self.assertIn('specific-use="sps-1.10"', xml)
        self.assertNotIn("sps-1.11", xml)


class ParseFragmentTests(SimpleTestCase):
    def test_rejects_empty_fragment(self):
        with self.assertRaises(ValueError):
            parse_fragment("   ", ("front",))
        with self.assertRaises(ValueError):
            parse_fragment(None, ("front",))

    def test_rejects_invalid_xml(self):
        with self.assertRaises(ValueError):
            parse_fragment("<front>", ("front",))

    def test_rejects_unexpected_root_tag(self):
        with self.assertRaises(ValueError):
            parse_fragment("<body/>", ("front",))

    def test_accepts_bytes_fragment(self):
        root = parse_fragment(b"<front/>", ("front",))
        self.assertEqual(etree.QName(root).localname, "front")


class GenerateXmlSpsLanguageAndBackTests(SimpleTestCase):
    def test_uses_abstract_language_when_language_is_omitted(self):
        front = (
            "<front><article-meta><title-group>"
            "<article-title>Titulo</article-title></title-group>"
            '<abstract xml:lang="pt"><p>Resumo</p></abstract>'
            "</article-meta></front>"
        )
        xml = generate_xml_sps(front, BODY, BACK)
        root = etree.fromstring(xml.encode())
        self.assertEqual(
            root.get("{http://www.w3.org/XML/1998/namespace}lang"),
            "pt",
        )

    def test_guesses_spanish_from_body_text(self):
        body = (
            "<body><p>El estudio de los casos con este metodo "
            "sobre las muestras desde el inicio.</p></body>"
        )
        xml = generate_xml_sps(FRONT, body, BACK)
        root = etree.fromstring(xml.encode())
        self.assertEqual(
            root.get("{http://www.w3.org/XML/1998/namespace}lang"),
            "es",
        )

    def test_guesses_portuguese_from_body_text(self):
        body = (
            "<body><p>Os resultados nao foram os mesmos "
            "com o metodo tambem pela amostra.</p></body>"
        )
        xml = generate_xml_sps(FRONT, body, BACK)
        root = etree.fromstring(xml.encode())
        self.assertEqual(
            root.get("{http://www.w3.org/XML/1998/namespace}lang"),
            "pt",
        )

    def test_moves_back_notes_when_back_has_no_ref_list(self):
        front = (
            "<front><article-meta>"
            '<article-title xml:lang="en">Title</article-title>'
            "<author-notes>"
            '<fn fn-type="other" specific-use="back">'
            "<label>1</label><p>Note.</p></fn>"
            "</author-notes></article-meta></front>"
        )
        xml = generate_xml_sps(front, BODY, "<back/>")
        root = etree.fromstring(xml.encode())
        groups = root.findall(".//back/fn-group")
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0].find("fn/label").text, "1")
        self.assertIsNone(root.find(".//front//author-notes"))

    def test_appends_ack_when_back_has_no_ref_list(self):
        body = (
            "<body><ack><title>Ack</title><p>Thanks.</p></ack>"
            "<p>Body paragraph.</p></body>"
        )
        xml = generate_xml_sps(FRONT, body, "<back/>")
        root = etree.fromstring(xml.encode())
        self.assertIsNone(root.find("body/ack"))
        self.assertIsNotNone(root.find("back/ack"))
        self.assertEqual(
            root.get("{http://www.w3.org/XML/1998/namespace}lang"),
            "en",
        )

    def test_wraps_ref_list_in_back(self):
        xml = generate_xml_sps(FRONT, BODY, "<ref-list/>")
        root = etree.fromstring(xml.encode())
        self.assertIsNotNone(root.find("back/ref-list"))

    def test_guesses_english_from_body_text(self):
        body = "<body><p>The study of this method with that sample.</p></body>"
        xml = generate_xml_sps(FRONT, body, BACK)
        root = etree.fromstring(xml.encode())
        self.assertEqual(
            root.get("{http://www.w3.org/XML/1998/namespace}lang"),
            "en",
        )

    def test_keeps_front_notes_that_are_not_marked_for_back(self):
        front = (
            "<front><article-meta>"
            '<article-title xml:lang="en">Title</article-title>'
            "<author-notes>"
            '<fn fn-type="other"><label>1</label><p>Keep.</p></fn>'
            "</author-notes></article-meta></front>"
        )
        xml = generate_xml_sps(front, BODY, BACK)
        root = etree.fromstring(xml.encode())
        self.assertIsNotNone(root.find(".//front//author-notes/fn"))
        self.assertIsNone(root.find(".//back/fn-group"))

    def test_inserts_back_notes_and_ack_around_ref_list(self):
        front = (
            "<front><article-meta>"
            '<article-title xml:lang="en">Title</article-title>'
            "<author-notes>"
            '<fn fn-type="other" specific-use="back">'
            "<label>0</label><p>First.</p></fn>"
            '<fn fn-type="other" specific-use="back">'
            "<label>1</label><p>Second.</p></fn>"
            "</author-notes></article-meta></front>"
        )
        body = (
            "<body><ack><title>Ack</title><p>Thanks.</p></ack>"
            "<p>Body paragraph.</p></body>"
        )
        xml = generate_xml_sps(front, body, "<back><ref-list/></back>")
        root = etree.fromstring(xml.encode())
        children = [etree.QName(child).localname for child in root.find("back")]
        self.assertEqual(children, ["ack", "ref-list", "fn-group", "fn-group"])

    def test_corrects_language_when_configured_lang_is_translation(self):
        front = (
            "<front><article-meta>"
            "<title-group>"
            '<article-title xml:lang="en">Title</article-title>'
            '<trans-title-group xml:lang="pt">'
            "<trans-title>Titulo</trans-title>"
            "</trans-title-group></title-group>"
            '<kwd-group xml:lang="en"><kwd>Forest</kwd></kwd-group>'
            '<kwd-group xml:lang="pt"><kwd>Floresta</kwd></kwd-group>'
            "</article-meta></front>"
        )
        xml = generate_xml_sps(front, BODY, BACK, language="pt")
        root = etree.fromstring(xml.encode())
        self.assertEqual(
            root.get("{http://www.w3.org/XML/1998/namespace}lang"),
            "en",
        )

    def test_corrects_language_when_configured_lang_is_unknown(self):
        front = (
            "<front><article-meta>"
            "<title-group>"
            '<article-title xml:lang="es">Titulo</article-title>'
            "</title-group>"
            '<kwd-group xml:lang="es"><kwd>aula</kwd></kwd-group>'
            "</article-meta></front>"
        )
        xml = generate_xml_sps(front, BODY, BACK, language="pt")
        root = etree.fromstring(xml.encode())
        self.assertEqual(
            root.get("{http://www.w3.org/XML/1998/namespace}lang"),
            "es",
        )

    def test_drops_corresp_nodes(self):
        front = (
            "<front><article-meta><title-group>"
            '<article-title xml:lang="en">Title</article-title></title-group>'
            '<contrib-group><contrib contrib-type="author">'
            "<name><surname>Silva</surname></name>"
            '<xref ref-type="corresp" rid="c01"/>'
            "</contrib></contrib-group>"
            "<author-notes>"
            '<corresp id="c01">Silva</corresp>'
            "</author-notes></article-meta></front>"
        )
        xml = generate_xml_sps(front, BODY, BACK)
        root = etree.fromstring(xml.encode())
        self.assertIsNone(root.find(".//corresp"))
        self.assertIsNone(root.find('.//xref[@ref-type="corresp"]'))
        self.assertIsNone(root.find(".//author-notes"))
