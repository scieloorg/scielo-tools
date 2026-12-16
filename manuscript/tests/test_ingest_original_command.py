from io import StringIO
from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from manuscript.models import Manuscript, ManuscriptRole

COMMAND = "manuscript.management.commands.mark_original"


@pytest.mark.django_db
def test_ingest_original_rejects_unknown_language():
    with pytest.raises(CommandError, match="original language"):
        call_command(
            "mark_original",
            language="xx",
            docx="missing.docx",
        )
    assert Manuscript.objects.count() == 0


@pytest.mark.django_db
def test_ingest_original_prints_pk():
    original = Manuscript.objects.create(
        title="orig",
        role=ManuscriptRole.ORIGINAL,
        language="pt",
    )
    stdout = StringIO()
    with patch(f"{COMMAND}.mark_original_docx", return_value=original):
        call_command(
            "mark_original",
            language="pt",
            docx="article.docx",
            stdout=stdout,
        )
    assert stdout.getvalue().strip() == str(original.pk)


@pytest.mark.django_db
def test_ingest_original_output_writes_assembled_xml(tmp_path):
    original = Manuscript.objects.create(
        title="orig",
        role=ManuscriptRole.ORIGINAL,
        language="pt",
        assembled_xml="<article/>",
    )
    destination = tmp_path / "original.xml"
    with (
        patch(f"{COMMAND}.mark_original_docx", return_value=original),
        patch(f"{COMMAND}.time.sleep", side_effect=AssertionError("should not wait")),
    ):
        call_command(
            "mark_original",
            language="pt",
            docx="article.docx",
            output=str(destination),
        )
    assert destination.read_text(encoding="utf-8") == "<article/>"
