from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from manuscript.models import Manuscript, ManuscriptPublication
from manuscript.publishers.base import (
    BasePublisher,
    PublishError,
    get_publisher,
    scielo_preview_base_url,
)
from manuscript.publishers.scielo_upload import SciELOUploadPublisher


class PublisherTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="editor", password="secret"
        )
        self.manuscript = Manuscript.objects.create(
            title="Publish me",
            creator=self.user,
        )

    def test_base_publisher_methods_raise(self):
        publisher = BasePublisher()
        with self.assertRaises(NotImplementedError):
            publisher.publish(self.manuscript)
        with self.assertRaises(NotImplementedError):
            publisher.preview_url(self.manuscript)

    def test_get_publisher_returns_scielo_upload(self):
        self.assertIsInstance(get_publisher(), SciELOUploadPublisher)

    def test_scielo_preview_base_url_defaults_empty(self):
        self.assertEqual(scielo_preview_base_url(), "")

    @override_settings(SCIELO_PREVIEW_BASE_URL="https://preview.example.org/")
    def test_scielo_preview_base_url_reads_setting(self):
        self.assertEqual(
            scielo_preview_base_url(),
            "https://preview.example.org/",
        )

    def test_publish_without_assembled_xml_raises(self):
        publisher = SciELOUploadPublisher()
        with self.assertRaises(PublishError):
            publisher.publish(self.manuscript)
        self.assertFalse(ManuscriptPublication.objects.exists())

    def test_publish_with_xml_creates_pending_publication(self):
        self.manuscript.assembled_xml = "<article/>"
        self.manuscript.save(update_fields=["assembled_xml"])
        publication = SciELOUploadPublisher().publish(self.manuscript)
        self.assertEqual(publication.status, "pending")
        self.assertEqual(publication.external_id, "")
        self.assertEqual(publication.preview_url, "")
        self.assertEqual(publication.manuscript_id, self.manuscript.pk)

    @override_settings(SCIELO_PREVIEW_BASE_URL="")
    def test_preview_url_empty_when_base_unset(self):
        self.assertEqual(SciELOUploadPublisher().preview_url(self.manuscript), "")

    @override_settings(SCIELO_PREVIEW_BASE_URL="https://preview.example.org/")
    def test_preview_url_uses_base(self):
        self.manuscript.assembled_xml = "<article/>"
        self.manuscript.save(update_fields=["assembled_xml"])
        publisher = SciELOUploadPublisher()
        expected = f"https://preview.example.org/preview/{self.manuscript.pk}"
        self.assertEqual(publisher.preview_url(self.manuscript), expected)
        publication = publisher.publish(self.manuscript)
        self.assertEqual(publication.preview_url, expected)
