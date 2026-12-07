from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TestCase
from django.urls import reverse
from django.utils.translation import gettext as _
from wagtail.snippets.models import get_snippet_models

from manuscript.document_groups import (
    FULL_ARTICLE_TYPES,
    SIMPLE_ARTICLE_TYPES,
    DocumentGroup,
)
from manuscript.forms import (
    ManuscriptCreateForm,
    SimpleDocumentAdminForm,
    SimpleDocumentCreateForm,
)
from manuscript.models import Manuscript, SimpleDocument, simple_documents_for_user

SIMPLE_LIST = "wagtailsnippets_manuscript_simpledocument:list"
SIMPLE_ADD = "wagtailsnippets_manuscript_simpledocument:add"
FULL_LIST = "wagtailsnippets_manuscript_manuscript:list"


class SimpleDocumentFormTests(TestCase):
    def test_create_form_offers_only_group_b_types(self):
        codes = {
            code
            for code, _label in SimpleDocumentCreateForm()
            .fields["article_type"]
            .choices
        }
        self.assertIn("editorial", codes)
        self.assertIn("correction", codes)
        self.assertIn("review-article", codes)
        self.assertFalse(codes & (set(FULL_ARTICLE_TYPES) - {"review-article"}))

    def test_create_form_defaults_to_editorial(self):
        self.assertEqual(
            SimpleDocumentCreateForm().fields["article_type"].initial, "editorial"
        )

    def test_full_create_form_offers_only_group_a_types(self):
        codes = {
            code
            for code, _label in ManuscriptCreateForm().fields["article_type"].choices
        }
        self.assertEqual(codes, set(FULL_ARTICLE_TYPES))
        self.assertFalse(codes & set(SIMPLE_ARTICLE_TYPES))

    def test_create_form_rejects_group_a_type(self):
        form = SimpleDocumentCreateForm(
            data={
                "title": "Errata",
                "article_type": "research-article",
                "language": "pt",
                "specific_use": "sps-1.10",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("article_type", form.errors)

    def test_edit_form_keeps_the_document_group_types(self):
        self.assertEqual(SimpleDocumentAdminForm.document_group, DocumentGroup.SIMPLE)


class SimpleDocumentMenuTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username="editor", email="editor@example.com", password="secret"
        )
        self.client.force_login(self.user)

    def test_simple_document_is_registered_as_snippet(self):
        self.assertIn(SimpleDocument, get_snippet_models())

    def test_menu_shows_simple_documents_option(self):
        response = self.client.get(reverse("wagtailadmin_home"))
        self.assertContains(response, str(_("Documentos simples")))

    def test_lists_are_split_by_group(self):
        Manuscript.objects.create(title="Artigo A", document_group=DocumentGroup.FULL)
        Manuscript.objects.create(
            title="Errata B",
            article_type="correction",
            document_group=DocumentGroup.SIMPLE,
        )
        simple = self.client.get(reverse(SIMPLE_LIST))
        self.assertContains(simple, "Errata B")
        self.assertNotContains(simple, "Artigo A")
        full = self.client.get(reverse(FULL_LIST))
        self.assertContains(full, "Artigo A")
        self.assertNotContains(full, "Errata B")

    def test_create_simple_document_sets_group_b(self):
        response = self.client.post(
            reverse(SIMPLE_ADD),
            {
                "title": "Editorial do número",
                "article_type": "editorial",
                "language": "pt",
                "specific_use": "sps-1.10",
            },
        )
        manuscript = Manuscript.objects.get(title="Editorial do número")
        self.assertEqual(manuscript.document_group, DocumentGroup.SIMPLE)
        self.assertRedirects(
            response,
            reverse("manuscript_step_front", args=[manuscript.pk]),
            fetch_redirect_response=False,
        )

    def test_create_page_names_simple_document(self):
        response = self.client.get(reverse(SIMPLE_ADD))
        self.assertContains(response, str(_("Documento simples")))

    def test_simple_list_has_no_bulk_upload_button(self):
        response = self.client.get(reverse(SIMPLE_LIST))
        self.assertNotContains(response, reverse("manuscript_bulk_upload"))

    @patch("manuscript.services.intake.enqueue_manuscript_marking")
    def test_reupload_moves_document_to_chosen_group(self, _enqueue):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from front.tests.test_docx import make_docx_bytes

        payload = make_docx_bytes(
            ["Errata", "Onde se lê 2019, leia-se 2020.", "References", "A. B. 2020."]
        )

        def upload():
            return SimpleUploadedFile(
                "errata.docx",
                payload,
                content_type=(
                    "application/vnd.openxmlformats-officedocument."
                    "wordprocessingml.document"
                ),
            )

        self.client.post(
            reverse("wagtailsnippets_manuscript_manuscript:add"),
            {
                "title": "Errata",
                "article_type": "research-article",
                "language": "pt",
                "specific_use": "sps-1.10",
                "source_docx": upload(),
            },
        )
        self.client.post(
            reverse(SIMPLE_ADD),
            {
                "title": "Errata",
                "article_type": "correction",
                "language": "pt",
                "specific_use": "sps-1.10",
                "source_docx": upload(),
            },
        )
        manuscript = Manuscript.objects.get(title="Errata")
        self.assertEqual(manuscript.document_group, DocumentGroup.SIMPLE)
        self.assertEqual(manuscript.article_type, "correction")


class SimpleDocumentPermissionTests(TestCase):
    def test_owner_only_sees_own_simple_documents(self):
        owner = get_user_model().objects.create_user(username="a", password="x")
        other = get_user_model().objects.create_user(username="b", password="x")
        mine = Manuscript.objects.create(
            title="Minha", creator=owner, document_group=DocumentGroup.SIMPLE
        )
        Manuscript.objects.create(
            title="Outra", creator=other, document_group=DocumentGroup.SIMPLE
        )
        self.assertEqual(
            list(simple_documents_for_user(owner).values_list("pk", flat=True)),
            [mine.pk],
        )

    def test_simple_document_permissions_exist(self):
        for action in ("add", "change", "delete", "view"):
            self.assertTrue(
                Permission.objects.filter(
                    content_type__app_label="manuscript",
                    codename=f"{action}_simpledocument",
                ).exists(),
                action,
            )

    def test_group_permissions_can_be_granted(self):
        group = Group.objects.create(name="Marcadores")
        group.permissions.add(
            Permission.objects.get(
                content_type__app_label="manuscript", codename="view_simpledocument"
            )
        )
        user = get_user_model().objects.create_user(username="c", password="x")
        user.groups.add(group)
        self.assertTrue(user.has_perm("manuscript.view_simpledocument"))
