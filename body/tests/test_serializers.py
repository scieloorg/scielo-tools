import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.exceptions import ValidationError

from body.api.v1.serializers import (
    BodyDocxRequestSerializer,
    BodyImageUploadSerializer,
    BodyMarkRequestSerializer,
)


def test_images_zip_rejects_non_zip_and_empty():
    serializer = BodyImageUploadSerializer()
    bad = SimpleUploadedFile("figures.rar", b"abc", content_type="application/zip")
    with pytest.raises(ValidationError, match="Only .zip files are accepted."):
        serializer.validate_images_zip(bad)
    empty = SimpleUploadedFile("figures.zip", b"", content_type="application/zip")
    with pytest.raises(ValidationError, match="Empty file."):
        serializer.validate_images_zip(empty)
    assert serializer.validate_images_zip(None) is None


def test_image_serializer_without_request_defaults_images():
    serializer = BodyImageUploadSerializer(data={})
    assert serializer.is_valid(), serializer.errors
    assert serializer.validated_data["images"] == []
    copied = BodyImageUploadSerializer(data={"images": ["ignored"]})
    assert copied.is_valid(), copied.errors
    assert copied.validated_data["images"] == []


def test_mark_and_docx_serializers_require_payload():
    mark = BodyMarkRequestSerializer(data={"body": "Introduction\nText."})
    assert mark.is_valid(), mark.errors
    assert mark.validated_data["type"] == "json"
    docx = BodyDocxRequestSerializer(
        data={
            "file": SimpleUploadedFile(
                "article.docx",
                b"PK",
                content_type=(
                    "application/vnd.openxmlformats-officedocument."
                    "wordprocessingml.document"
                ),
            )
        }
    )
    assert docx.is_valid(), docx.errors
    empty = BodyDocxRequestSerializer()
    with pytest.raises(ValidationError, match="Empty file."):
        empty.validate_file(
            SimpleUploadedFile(
                "article.docx",
                b"",
                content_type=(
                    "application/vnd.openxmlformats-officedocument."
                    "wordprocessingml.document"
                ),
            )
        )
