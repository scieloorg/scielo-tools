from unittest.mock import PropertyMock, patch

from django.contrib.auth import get_user_model
from django.contrib.messages.storage.fallback import FallbackStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone
from wagtail.documents.models import Document

from xml_manager.exceptions import SPS_Package_Validation_Error
from xml_manager.forms import SPSPackageValidationForm
from xml_manager.models import SPSPackageValidation, SPSPackageValidationStatus
from xml_manager.tests.test_sps_package_validation import (
    make_minimal_sps_zip,
    make_package_document,
)
from xml_manager.wagtail_hooks import (
    SPSPackageValidationCreateView,
    SPSPackageValidationEditView,
    WagtailDocumentLinkColumn,
    sps_package_validation_listing_buttons,
)

User = get_user_model()


class SPSPackageValidationErrorTests(TestCase):
    def test_sps_package_validation_error_can_be_raised(self):
        with self.assertRaises(SPS_Package_Validation_Error):
            raise SPS_Package_Validation_Error("invalid package")


class WagtailDocumentLinkColumnTests(TestCase):
    def test_missing_document_renders_dash(self):
        package, zip_size = make_package_document()
        validation = SPSPackageValidation.objects.create(
            package_document=package,
            zip_size_bytes=zip_size,
        )
        column = WagtailDocumentLinkColumn("validation_document")
        self.assertEqual(column.get_value(validation), "-")

    def test_document_url_is_used_when_available(self):
        package, zip_size = make_package_document()
        validation = SPSPackageValidation.objects.create(
            package_document=package,
            zip_size_bytes=zip_size,
        )
        column = WagtailDocumentLinkColumn("package_document")
        html = str(column.get_value(validation))
        self.assertIn(package.url, html)
        self.assertIn(package.title, html)
        self.assertIn('target="_blank"', html)

    def test_falls_back_to_file_url_when_document_url_raises(self):
        package, zip_size = make_package_document()
        validation = SPSPackageValidation.objects.create(
            package_document=package,
            zip_size_bytes=zip_size,
        )
        column = WagtailDocumentLinkColumn("package_document")
        with patch.object(
            Document, "url", new_callable=PropertyMock, side_effect=Exception("no url")
        ):
            html = str(column.get_value(validation))
        self.assertIn(package.file.url, html)
        self.assertIn(package.title, html)


class SPSPackageValidationAdminViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="staff", password="secret", is_staff=True
        )
        self.request = RequestFactory().post("/admin/snippets/")
        self.request.user = self.user
        self.request.session = {}
        self.request._messages = FallbackStorage(self.request)

    def test_create_view_uses_zip_form_without_bound_panel(self):
        view = SPSPackageValidationCreateView()
        self.assertIs(view.get_form_class(), SPSPackageValidationForm)
        self.assertIsNone(view.get_bound_panel(form=None))

    def test_edit_view_uses_zip_form_without_bound_panel(self):
        view = SPSPackageValidationEditView()
        self.assertIs(view.get_form_class(), SPSPackageValidationForm)
        self.assertIsNone(view.get_bound_panel(form=None))

    def test_create_form_valid_uploads_zip_and_starts_validation(self):
        upload = SimpleUploadedFile(
            "pkg.zip",
            make_minimal_sps_zip(),
            content_type="application/zip",
        )
        form = SPSPackageValidationForm(files={"zip_upload": upload}, data={})
        self.assertTrue(form.is_valid())
        view = SPSPackageValidationCreateView()
        view.request = self.request
        view.get_success_url = lambda: "/admin/snippets/"
        with patch("xml_manager.wagtail_hooks.run_sps_package_validation") as mock_run:
            response = view.form_valid(form)
        validation = SPSPackageValidation.objects.get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/admin/snippets/")
        self.assertEqual(validation.status, SPSPackageValidationStatus.PENDING)
        self.assertEqual(validation.validated_by, self.user)
        self.assertEqual(validation.zip_size_bytes, upload.size)
        self.assertEqual(validation.package_document.title, "pkg.zip")
        mock_run.assert_called_once_with(validation.pk)

    def test_edit_form_valid_replaces_zip_and_resets_status(self):
        package, zip_size = make_package_document()
        csv_doc = Document(title="report.validation.csv")
        csv_doc.file.save(
            "report.validation.csv",
            SimpleUploadedFile("report.validation.csv", b"a,b\n"),
            save=True,
        )
        exc_doc = Document(title="report.exceptions.json")
        exc_doc.file.save(
            "report.exceptions.json",
            SimpleUploadedFile("report.exceptions.json", b"{}"),
            save=True,
        )
        csv_pk = csv_doc.pk
        exc_pk = exc_doc.pk
        validation = SPSPackageValidation.objects.create(
            package_document=package,
            validation_document=csv_doc,
            exceptions_document=exc_doc,
            zip_size_bytes=zip_size,
            status=SPSPackageValidationStatus.DONE,
            validated_by=self.user,
            validated_at=timezone.now(),
            error_message="old error",
        )
        new_zip = make_minimal_sps_zip(xml_name="replaced.xml")
        upload = SimpleUploadedFile(
            "replaced.zip",
            new_zip,
            content_type="application/zip",
        )
        form = SPSPackageValidationForm(
            files={"zip_upload": upload},
            data={},
            instance=validation,
        )
        self.assertTrue(form.is_valid())
        view = SPSPackageValidationEditView()
        view.request = self.request
        view.get_success_url = lambda: "/admin/snippets/"
        with patch("xml_manager.wagtail_hooks.run_sps_package_validation") as mock_run:
            response = view.form_valid(form)
        validation.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(validation.status, SPSPackageValidationStatus.PENDING)
        self.assertEqual(validation.validated_by, self.user)
        self.assertIsNone(validation.validated_at)
        self.assertEqual(validation.error_message, "")
        self.assertEqual(validation.zip_size_bytes, upload.size)
        self.assertIsNone(validation.validation_document)
        self.assertIsNone(validation.exceptions_document)
        self.assertFalse(Document.objects.filter(pk=csv_pk).exists())
        self.assertFalse(Document.objects.filter(pk=exc_pk).exists())
        mock_run.assert_called_once_with(validation.pk)

    def test_edit_form_valid_revalidates_without_replacing_zip(self):
        package, zip_size = make_package_document()
        validation = SPSPackageValidation.objects.create(
            package_document=package,
            zip_size_bytes=zip_size,
            status=SPSPackageValidationStatus.ERROR,
            error_message="old error",
        )
        form = SPSPackageValidationForm(data={}, instance=validation)
        self.assertTrue(form.is_valid())
        view = SPSPackageValidationEditView()
        view.request = self.request
        view.get_success_url = lambda: "/admin/snippets/"
        with patch("xml_manager.wagtail_hooks.run_sps_package_validation") as mock_run:
            response = view.form_valid(form)
        validation.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(validation.status, SPSPackageValidationStatus.PENDING)
        self.assertEqual(validation.zip_size_bytes, zip_size)
        self.assertEqual(validation.package_document_id, package.pk)
        mock_run.assert_called_once_with(validation.pk)


class SPSPackageValidationListingButtonTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="staff", password="secret", is_staff=True
        )
        package, zip_size = make_package_document()
        self.validation = SPSPackageValidation.objects.create(
            package_document=package,
            zip_size_bytes=zip_size,
        )

    def test_revalidate_button_is_yielded_for_sps_package_validation(self):
        buttons = list(
            sps_package_validation_listing_buttons(self.validation, self.user)
        )
        self.assertEqual(len(buttons), 1)
        self.assertEqual(str(buttons[0].label), "Revalidar")
        self.assertEqual(
            buttons[0].url,
            reverse("revalidate_sps_package_pk", args=[self.validation.pk]),
        )

    def test_revalidate_button_is_omitted_for_other_snippets(self):
        buttons = list(
            sps_package_validation_listing_buttons(Document(title="other"), self.user)
        )
        self.assertEqual(buttons, [])


class SPSPackageValidationAdminPermissionTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_superuser(
            username="editor", email="editor@example.com", password="secret"
        )
        package, zip_size = make_package_document()
        self.validation = SPSPackageValidation.objects.create(
            package_document=package,
            zip_size_bytes=zip_size,
        )
        self.list_url = reverse("wagtailsnippets_xml_manager_spspackagevalidation:list")
        self.add_url = reverse("wagtailsnippets_xml_manager_spspackagevalidation:add")
        self.edit_url = reverse(
            "wagtailsnippets_xml_manager_spspackagevalidation:edit",
            args=[self.validation.pk],
        )

    def test_anonymous_user_is_redirected_from_snippet_admin(self):
        for url in (self.list_url, self.add_url, self.edit_url):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertIn(reverse("wagtailadmin_login"), response.url)

    def test_non_staff_user_cannot_open_snippet_admin(self):
        user = User.objects.create_user(username="regular", password="secret")
        self.client.force_login(user)
        for url in (self.list_url, self.add_url, self.edit_url):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertIn(reverse("wagtailadmin_login"), response.url)

    def test_staff_user_can_open_list_add_and_edit(self):
        self.client.force_login(self.staff)
        list_response = self.client.get(self.list_url)
        add_response = self.client.get(self.add_url)
        edit_response = self.client.get(self.edit_url)
        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(add_response.status_code, 200)
        self.assertEqual(edit_response.status_code, 200)
        self.assertContains(list_response, "Revalidar")
