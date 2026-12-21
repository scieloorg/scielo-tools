"""packtools 4.20.0: message, advice e guide no idioma do usuário."""

import os
import tempfile
import zipfile
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase
from django.utils import translation

from xml_manager.models import SPSPackageValidation, SPSPackageValidationStatus
from xml_manager.services import run_sps_package_validation
from xml_manager.tests.test_sps_package_validation import make_package_document
from xml_manager.utils import (
    FIELDNAMES,
    packtools_locale,
    validate_zip,
    validator_version,
)

ARTICLE_WITHOUT_PERMISSIONS = b"""<?xml version="1.0" encoding="UTF-8"?>
<article xmlns:xlink="http://www.w3.org/1999/xlink"
 article-type="research-article" xml:lang="pt" dtd-version="1.3"
 specific-use="sps-1.10">
<front>
<journal-meta>
<journal-title-group><journal-title>Revista</journal-title></journal-title-group>
<issn pub-type="epub">1234-5678</issn>
<publisher><publisher-name>Editora</publisher-name></publisher>
</journal-meta>
<article-meta>
<article-id pub-id-type="doi">10.1234/abc.2025.001</article-id>
<title-group><article-title>Titulo</article-title></title-group>
<pub-date publication-format="electronic" date-type="pub"><year>2025</year></pub-date>
</article-meta>
</front>
<body><sec><title>Intro</title><p>Texto.</p></sec></body>
</article>
"""


def _zip_path(tmpdir):
    path = os.path.join(tmpdir, "pkg.zip")
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("article.xml", ARTICLE_WITHOUT_PERMISSIONS)
    return path


class PacktoolsLocaleTests(SimpleTestCase):
    def test_maps_django_language_codes(self):
        self.assertEqual(packtools_locale("pt-br"), "pt_BR")
        self.assertEqual(packtools_locale("pt-BR"), "pt_BR")
        self.assertEqual(packtools_locale("es"), "es")
        self.assertEqual(packtools_locale("en"), "en")
        self.assertEqual(packtools_locale(None), "en")
        self.assertEqual(packtools_locale("fr"), "en")

    def test_fieldnames_include_message_and_guide(self):
        self.assertIn("message", FIELDNAMES)
        self.assertIn("guide", FIELDNAMES)

    def test_validator_version_is_packtools_version(self):
        from packtools.version import __version__

        self.assertEqual(validator_version(), __version__)


class ValidateZipGuideTests(SimpleTestCase):
    def _permissions_rows(self, language_code):
        with tempfile.TemporaryDirectory() as tmpdir:
            rows, _exceptions = validate_zip(
                _zip_path(tmpdir), language_code=language_code
            )
        return [row for row in rows if row["group"] == "permissions" and row["guide"]]

    def test_guide_and_message_follow_language(self):
        for language_code, guide_start, message_word in (
            ("pt-br", "Sem <permissions>", "não tem"),
            ("es", "Sin <permissions>", "no tiene"),
            ("en", "Without <permissions>", "does not have"),
        ):
            with self.subTest(language_code=language_code):
                rows = self._permissions_rows(language_code)
                self.assertTrue(rows)
                self.assertTrue(rows[0]["guide"].startswith(guide_start))
                self.assertIn(message_word, rows[0]["message"])

    def test_language_does_not_leak_to_next_validation(self):
        self._permissions_rows("es")
        rows = self._permissions_rows(None)
        self.assertTrue(rows[0]["guide"].startswith("Without <permissions>"))


class RunValidationLanguageTests(TestCase):
    def test_passes_active_django_language(self):
        package, _zip_size = make_package_document()
        validation = SPSPackageValidation.objects.create(
            package_document=package, status=SPSPackageValidationStatus.PENDING
        )
        with patch(
            "xml_manager.services.utils.validate_zip", return_value=([], [])
        ) as mock_validate:
            with translation.override("es"):
                run_sps_package_validation(validation.pk)
        self.assertEqual(mock_validate.call_args.kwargs["language_code"], "es")
