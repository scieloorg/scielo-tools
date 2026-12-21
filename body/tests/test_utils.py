import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from body.exceptions import BodyDocxError
from body.tests.test_docx import make_docx_bytes
from body.utils import (
    FIG_MENTION_RE,
    apply_body_rules,
    apply_outline,
    body_from_docx_upload,
    cite_rid,
    expand_encoded_formulas,
    extract_body_section,
    fill_float_caption,
    find_named_section,
    insert_float_after_mention,
    iter_content_lists,
    nested_heading_title,
    split_body_sections,
    split_text_windows,
)


def test_split_text_windows_empty_short_and_long():
    assert split_text_windows("", 8000) == []
    assert split_text_windows("short", 8000) == ["short"]
    text = "\n".join(["line"] * 400)
    parts = split_text_windows(text, 1000)
    assert len(parts) > 1
    assert "".join(parts).replace("\n", "") == text.replace("\n", "")


def test_extract_and_split_empty_body():
    assert extract_body_section("") == ""
    assert split_body_sections("") == []
    assert nested_heading_title("1. Introduction") is None
    assert nested_heading_title("") is None


def test_expand_encoded_formulas_and_outline_reject_non_dicts():
    assert expand_encoded_formulas(None) is None
    skeleton = {"sections": [{"title": "Introduction"}]}
    assert apply_outline(skeleton, None) is skeleton
    assert apply_outline(None, {"sections": []}) == {"sections": []}
    assert find_named_section([], "") is None
    assert find_named_section(["skip", {"title": "Methods"}], "methods") == {
        "title": "Methods"
    }


def test_iter_cite_fill_and_insert_guard_clauses():
    assert list(iter_content_lists("nope")) == []
    assert cite_rid({}, "") is None
    fill_float_caption([], "fig", "1", {})
    insert_float_after_mention([], {"type": "fig"}, FIG_MENTION_RE, "1")
    marked = apply_body_rules(None, "")
    assert marked["sections"] == []


def test_body_from_docx_upload_rejects_invalid_and_empty_body():
    broken = SimpleUploadedFile(
        "article.docx",
        b"not-a-zip",
        content_type=(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ),
    )
    with pytest.raises(BodyDocxError, match="Could not read DOCX file"):
        body_from_docx_upload(broken)
    empty = SimpleUploadedFile(
        "article.docx",
        make_docx_bytes(["References", "Smith 2020"]),
        content_type=(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ),
    )
    with pytest.raises(BodyDocxError, match="No body section found in DOCX"):
        body_from_docx_upload(empty)
