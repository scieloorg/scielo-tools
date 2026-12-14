from django.test import SimpleTestCase, override_settings

from xml_manager.assembly import generate_xml_sps, jats_doctype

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
