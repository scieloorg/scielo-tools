import hashlib
from io import StringIO
from unittest.mock import patch

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from wagtail.documents.models import Document

from manuscript.models import (
    IncorporationStatus,
    Manuscript,
    ManuscriptRole,
    ManuscriptStatus,
)
from manuscript.tests.helpers import sample_article_xml

COMMAND = "manuscript.management.commands.mark_article"


def _source(name, payload):
    document = Document(title=name)
    document.file.save(name, SimpleUploadedFile(name, payload), save=True)
    return document


def _no_wait():
    return patch(
        f"{COMMAND}.time.sleep",
        side_effect=AssertionError("should not wait"),
    )


@pytest.mark.django_db
def test_output_requires_incorporate():
    with pytest.raises(CommandError, match="--output requires --incorporate"):
        call_command(
            "mark_article",
            language="pt",
            docx="original.docx",
            translation_language="en",
            translation_docx="translation.docx",
            output="out.xml",
        )
    assert Manuscript.objects.count() == 0


@pytest.mark.django_db
def test_output_writes_original_xml_with_subarticle(tmp_path):
    original = Manuscript.objects.create(
        title="orig",
        role=ManuscriptRole.ORIGINAL,
        language="pt",
        assembled_xml="<article><sub-article/></article>",
    )
    translation = Manuscript.objects.create(
        title="tr",
        role=ManuscriptRole.TRANSLATION,
        language="en",
        source_manuscript=original,
        incorporation_status=IncorporationStatus.INCORPORATED,
        assembled_xml="<article/>",
    )
    destination = tmp_path / "original-with-sub-article.xml"
    stdout = StringIO()
    with (
        patch(
            f"{COMMAND}.mark_article",
            return_value=(original, translation),
        ),
        _no_wait(),
    ):
        call_command(
            "mark_article",
            language="pt",
            docx="original.docx",
            translation_language="en",
            translation_docx="translation.docx",
            incorporate=True,
            output=str(destination),
            stdout=stdout,
        )
    assert destination.read_text(encoding="utf-8") == original.assembled_xml
    text = stdout.getvalue()
    assert str(destination.resolve()) in text
    assert "has_sub_article True" in text


@pytest.mark.django_db
def test_output_reuses_stored_manuscripts_without_reingest(tmp_path):
    xml = '<article><sub-article article-type="translation"/></article>'
    original_path = tmp_path / "ean-2025-0195-pt.docx"
    translation_path = tmp_path / "ean-2025-0195-en.docx"
    original_path.write_bytes(b"pt-docx")
    translation_path.write_bytes(b"en-docx")
    original = Manuscript.objects.create(
        title="Original",
        role=ManuscriptRole.ORIGINAL,
        language="pt",
        source_document=_source(original_path.name, original_path.read_bytes()),
        front_marked_xml="<front>keep</front>",
        assembled_xml=xml,
    )
    Manuscript.objects.create(
        title="English",
        role=ManuscriptRole.TRANSLATION,
        language="en",
        source_manuscript=original,
        source_document=_source(
            translation_path.name,
            translation_path.read_bytes(),
        ),
        incorporate_requested=True,
        subarticle_id="S1",
        assembled_xml="<article/>",
    )
    destination = tmp_path / "nested" / "original-with-sub-article.xml"
    stdout = StringIO()
    with (
        patch(
            f"{COMMAND}.mark_article",
            side_effect=AssertionError("reingest"),
        ),
        patch(
            f"{COMMAND}.mark_translation_docx",
            side_effect=AssertionError("reingest"),
        ),
        _no_wait(),
    ):
        call_command(
            "mark_article",
            language="pt",
            docx=str(original_path),
            translation_language="en",
            translation_docx=str(translation_path),
            incorporate=True,
            output=str(destination),
            stdout=stdout,
        )
    assert destination.read_text(encoding="utf-8") == xml
    assert "has_sub_article True" in stdout.getvalue()
    assert str(destination.resolve()) in stdout.getvalue()
    original.refresh_from_db()
    assert original.front_marked_xml == "<front>keep</front>"
    assert original.assembled_xml == xml
    assert Manuscript.objects.filter(role=ManuscriptRole.ORIGINAL).count() == 1


@pytest.mark.django_db
def test_output_reuses_original_with_same_hash(tmp_path):
    payload = b"same-docx-bytes"
    xml = "<article><sub-article/></article>"
    original_path = tmp_path / "ean-2025-0195-pt.docx"
    translation_path = tmp_path / "ean-2025-0195-en.docx"
    original_path.write_bytes(payload)
    translation_path.write_bytes(b"en-docx")
    original = Manuscript.objects.create(
        title="Original",
        role=ManuscriptRole.ORIGINAL,
        language="pt",
        source_document=_source("other.docx", b"not-the-title"),
        source_sha256=hashlib.sha256(payload).hexdigest(),
        front_marked_xml="<front>keep</front>",
        assembled_xml=xml,
    )
    Manuscript.objects.create(
        title="English",
        role=ManuscriptRole.TRANSLATION,
        language="en",
        source_manuscript=original,
        incorporate_requested=True,
        subarticle_id="S1",
        assembled_xml="<article/>",
    )
    destination = tmp_path / "out.xml"
    with (
        patch(
            f"{COMMAND}.mark_article",
            side_effect=AssertionError("reingest"),
        ),
        patch(
            f"{COMMAND}.mark_translation_docx",
            side_effect=AssertionError("reingest"),
        ),
        _no_wait(),
    ):
        call_command(
            "mark_article",
            language="pt",
            docx=str(original_path),
            translation_language="en",
            translation_docx=str(translation_path),
            incorporate=True,
            output=str(destination),
        )
    assert destination.read_text(encoding="utf-8") == xml
    original.refresh_from_db()
    assert original.front_marked_xml == "<front>keep</front>"
    assert Manuscript.objects.filter(role=ManuscriptRole.ORIGINAL).count() == 1


@pytest.mark.django_db
def test_output_errors_when_marking_does_not_finish(tmp_path):
    original_path = tmp_path / "ean-2025-0195-pt.docx"
    translation_path = tmp_path / "ean-2025-0195-en.docx"
    original_path.write_bytes(b"pt-docx")
    translation_path.write_bytes(b"en-docx")
    original = Manuscript.objects.create(
        title="Original",
        role=ManuscriptRole.ORIGINAL,
        language="pt",
        source_document=_source(original_path.name, original_path.read_bytes()),
        assembled_xml="",
    )
    Manuscript.objects.create(
        title="English",
        role=ManuscriptRole.TRANSLATION,
        language="en",
        source_manuscript=original,
        source_document=_source(
            translation_path.name,
            translation_path.read_bytes(),
        ),
        incorporate_requested=True,
        subarticle_id="S1",
        assembled_xml="",
    )
    destination = tmp_path / "nested" / "original-with-sub-article.xml"
    with (
        patch(
            f"{COMMAND}.time.monotonic",
            side_effect=[0, 10**9],
        ),
        _no_wait(),
    ):
        with pytest.raises(
            CommandError,
            match=r"celeryworker ou Ollama",
        ) as caught:
            call_command(
                "mark_article",
                language="pt",
                docx=str(original_path),
                translation_language="en",
                translation_docx=str(translation_path),
                incorporate=True,
                output=str(destination),
            )
    assert "vazio" in str(caught.value)
    assert not destination.exists()


@pytest.mark.django_db
def test_reuses_and_incorporates_when_translation_xml_is_complete(tmp_path):
    original_path = tmp_path / "ean-2025-0195-pt.docx"
    translation_path = tmp_path / "ean-2025-0195-en.docx"
    original_path.write_bytes(b"pt-docx")
    translation_path.write_bytes(b"en-docx")
    original = Manuscript.objects.create(
        title="Original",
        role=ManuscriptRole.ORIGINAL,
        language="pt",
        status=ManuscriptStatus.VALIDATED,
        source_document=_source(original_path.name, original_path.read_bytes()),
        front_marked_xml="<front>keep</front>",
        assembled_xml=sample_article_xml(language="pt", title="Titulo"),
    )
    translation = Manuscript.objects.create(
        title="English",
        role=ManuscriptRole.TRANSLATION,
        language="en",
        source_manuscript=original,
        source_document=_source(
            translation_path.name,
            translation_path.read_bytes(),
        ),
        incorporation_status=IncorporationStatus.MARKED,
        subarticle_id="S1",
        incorporate_requested=False,
        assembled_xml=sample_article_xml(
            language="en",
            title="English title",
            doi="10.1590/en",
            href="chart.jpg",
        ),
    )
    destination = tmp_path / "nested" / "original-with-sub-article.xml"
    with (
        patch(
            "xml_manager.services.utils.validate_zip",
            return_value=([], []),
        ),
        patch(
            f"{COMMAND}.mark_article",
            side_effect=AssertionError("reingest"),
        ),
        patch(
            f"{COMMAND}.mark_translation_docx",
            side_effect=AssertionError("reingest"),
        ),
        _no_wait(),
    ):
        call_command(
            "mark_article",
            language="pt",
            docx=str(original_path),
            translation_language="en",
            translation_docx=str(translation_path),
            incorporate=True,
            output=str(destination),
        )
    assert "<sub-article" in destination.read_text(encoding="utf-8")
    original.refresh_from_db()
    translation.refresh_from_db()
    assert original.front_marked_xml == "<front>keep</front>"
    assert "<sub-article" in original.assembled_xml
    assert translation.incorporation_status == IncorporationStatus.INCORPORATED
    assert translation.incorporate_requested is False
    assert Manuscript.objects.filter(role=ManuscriptRole.ORIGINAL).count() == 1


@pytest.mark.django_db
def test_marks_translation_when_original_already_exists(tmp_path):
    original_path = tmp_path / "orig.docx"
    translation_path = tmp_path / "tr.docx"
    original_path.write_bytes(b"pt-docx")
    translation_path.write_bytes(b"en-docx")
    original = Manuscript.objects.create(
        title="Original",
        role=ManuscriptRole.ORIGINAL,
        language="pt",
        source_document=_source(original_path.name, original_path.read_bytes()),
        assembled_xml="<article/>",
    )
    stdout = StringIO()
    with (
        patch(
            f"{COMMAND}.mark_article",
            side_effect=AssertionError("should not ingest both"),
        ),
        patch(
            f"{COMMAND}.mark_translation_docx",
            side_effect=lambda original, language, docx, incorporate=False: (
                Manuscript.objects.create(
                    title="English",
                    role=ManuscriptRole.TRANSLATION,
                    language=language,
                    source_manuscript=original,
                    assembled_xml="<article/>",
                )
            ),
        ) as mock_translation,
        _no_wait(),
    ):
        call_command(
            "mark_article",
            language="pt",
            docx=str(original_path),
            translation_language="en",
            translation_docx=str(translation_path),
            stdout=stdout,
        )
    mock_translation.assert_called_once()
    created = original.translations.get(language="en")
    assert stdout.getvalue().strip() == f"{original.pk} {created.pk}"


@pytest.mark.django_db
def test_marks_article_when_original_is_missing(tmp_path):
    original = Manuscript.objects.create(
        title="orig",
        role=ManuscriptRole.ORIGINAL,
        language="pt",
        assembled_xml="<article/>",
    )
    translation = Manuscript.objects.create(
        title="tr",
        role=ManuscriptRole.TRANSLATION,
        language="en",
        source_manuscript=original,
        assembled_xml="<article/>",
    )
    stdout = StringIO()
    with patch(
        f"{COMMAND}.mark_article",
        return_value=(original, translation),
    ) as mock_article:
        call_command(
            "mark_article",
            language="pt",
            docx=str(tmp_path / "missing-orig.docx"),
            translation_language="en",
            translation_docx=str(tmp_path / "missing-tr.docx"),
            stdout=stdout,
        )
    mock_article.assert_called_once()
    assert stdout.getvalue().strip() == f"{original.pk} {translation.pk}"


@pytest.mark.django_db
def test_intake_error_becomes_command_error():
    from manuscript.services.intake import ManuscriptIntakeError

    with patch(
        f"{COMMAND}.mark_article",
        side_effect=ManuscriptIntakeError("bad docx"),
    ):
        with pytest.raises(CommandError, match="bad docx"):
            call_command(
                "mark_article",
                language="pt",
                docx="missing.docx",
                translation_language="en",
                translation_docx="missing-en.docx",
            )


@pytest.mark.django_db
def test_incomplete_assembly_error_is_swallowed():
    from manuscript.services.assembly import AssemblyError

    original = Manuscript.objects.create(
        title="orig",
        role=ManuscriptRole.ORIGINAL,
        language="pt",
        assembled_xml=sample_article_xml(language="pt"),
    )
    translation = Manuscript.objects.create(
        title="tr",
        role=ManuscriptRole.TRANSLATION,
        language="en",
        source_manuscript=original,
        assembled_xml=sample_article_xml(language="en", title="English"),
        incorporate_requested=False,
        subarticle_id="S1",
    )
    with (
        patch(
            f"{COMMAND}.mark_article",
            return_value=(original, translation),
        ),
        patch(
            f"{COMMAND}.incorporate_translation",
            side_effect=AssemblyError("Translation article XML is incomplete."),
        ),
        _no_wait(),
    ):
        call_command(
            "mark_article",
            language="pt",
            docx="original.docx",
            translation_language="en",
            translation_docx="translation.docx",
            incorporate=True,
        )
    original.refresh_from_db()
    assert "<sub-article" not in (original.assembled_xml or "")


@pytest.mark.django_db
def test_non_incomplete_assembly_error_becomes_command_error():
    from manuscript.services.assembly import AssemblyError

    original = Manuscript.objects.create(
        title="orig",
        role=ManuscriptRole.ORIGINAL,
        language="pt",
        assembled_xml=sample_article_xml(language="pt"),
    )
    translation = Manuscript.objects.create(
        title="tr",
        role=ManuscriptRole.TRANSLATION,
        language="en",
        source_manuscript=original,
        assembled_xml=sample_article_xml(language="en", title="English"),
        subarticle_id="S1",
    )
    with (
        patch(
            f"{COMMAND}.mark_article",
            return_value=(original, translation),
        ),
        patch(
            f"{COMMAND}.incorporate_translation",
            side_effect=AssemblyError("Parent XML cannot be updated."),
        ),
    ):
        with pytest.raises(CommandError, match="Parent XML cannot be updated"):
            call_command(
                "mark_article",
                language="pt",
                docx="original.docx",
                translation_language="en",
                translation_docx="translation.docx",
                incorporate=True,
            )


@pytest.mark.django_db
def test_language_mismatch_reassembles_translation():
    original = Manuscript.objects.create(
        title="orig",
        role=ManuscriptRole.ORIGINAL,
        language="pt",
        assembled_xml=sample_article_xml(language="pt"),
    )
    translation = Manuscript.objects.create(
        title="tr",
        role=ManuscriptRole.TRANSLATION,
        language="en",
        source_manuscript=original,
        assembled_xml=sample_article_xml(language="pt", title="Wrong lang"),
        subarticle_id="S1",
    )
    with (
        patch(
            f"{COMMAND}.mark_article",
            return_value=(original, translation),
        ),
        patch(
            f"{COMMAND}.assemble_manuscript_xml",
            side_effect=lambda manuscript: manuscript,
        ) as mock_assemble,
        patch(f"{COMMAND}._article_is_complete", return_value=False),
    ):
        call_command(
            "mark_article",
            language="pt",
            docx="original.docx",
            translation_language="en",
            translation_docx="translation.docx",
            incorporate=True,
        )
    mock_assemble.assert_called_once()


@pytest.mark.django_db
def test_output_timeout_when_xml_has_no_subarticle(tmp_path):
    original = Manuscript.objects.create(
        title="orig",
        role=ManuscriptRole.ORIGINAL,
        language="pt",
        assembled_xml="<article><front/></article>",
    )
    translation = Manuscript.objects.create(
        title="tr",
        role=ManuscriptRole.TRANSLATION,
        language="en",
        source_manuscript=original,
        assembled_xml=sample_article_xml(language="en", title="English"),
        incorporate_requested=True,
        subarticle_id="S1",
    )
    destination = tmp_path / "out.xml"
    with (
        patch(
            f"{COMMAND}.mark_article",
            return_value=(original, translation),
        ),
        patch(f"{COMMAND}._article_is_complete", return_value=False),
        patch(f"{COMMAND}.time.monotonic", side_effect=[0, 10**9]),
        _no_wait(),
    ):
        with pytest.raises(CommandError, match="celeryworker ou Ollama") as caught:
            call_command(
                "mark_article",
                language="pt",
                docx="original.docx",
                translation_language="en",
                translation_docx="translation.docx",
                incorporate=True,
                output=str(destination),
            )
    assert "sub-article" in str(caught.value)
    assert not destination.exists()


@pytest.mark.django_db
def test_invalid_translation_xml_is_treated_as_incomplete():
    original = Manuscript.objects.create(
        title="orig",
        role=ManuscriptRole.ORIGINAL,
        language="pt",
        assembled_xml="<article/>",
    )
    translation = Manuscript.objects.create(
        title="tr",
        role=ManuscriptRole.TRANSLATION,
        language="en",
        source_manuscript=original,
        assembled_xml="<article>",
        subarticle_id="S1",
    )
    with patch(
        f"{COMMAND}.mark_article",
        return_value=(original, translation),
    ):
        call_command(
            "mark_article",
            language="pt",
            docx="original.docx",
            translation_language="en",
            translation_docx="translation.docx",
            incorporate=True,
        )
    original.refresh_from_db()
    assert "<sub-article" not in (original.assembled_xml or "")
