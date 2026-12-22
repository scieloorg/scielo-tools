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
from manuscript.models import (
    ArticleType,
    Manuscript,
    SimpleDocument,
    simple_documents_for_user,
)

SIMPLE_LIST = "wagtailsnippets_manuscript_simpledocument:list"
SIMPLE_ADD = "wagtailsnippets_manuscript_simpledocument:add"
FULL_LIST = "wagtailsnippets_manuscript_manuscript:list"
FULL_ADD = "wagtailsnippets_manuscript_manuscript:add"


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
    def assert_create_breadcrumb(self, response):
        self.assertContains(response, 'aria-label="Breadcrumb"')
        self.assertContains(response, "Home")
        self.assertContains(response, "Documents")
        self.assertContains(response, reverse(FULL_LIST))

    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username="editor", email="editor@example.com", password="secret"
        )
        self.client.force_login(self.user)

    def test_simple_document_is_registered_as_snippet(self):
        self.assertIn(SimpleDocument, get_snippet_models())

    def test_menu_has_a_single_documents_item(self):
        response = self.client.get(reverse("wagtailadmin_home"))
        self.assertContains(response, str(_("Documentos")))
        self.assertNotContains(response, str(_("Documentos simples")))

    def test_both_groups_share_the_document_list(self):
        Manuscript.objects.create(title="Artigo A", document_group=DocumentGroup.FULL)
        Manuscript.objects.create(
            title="Errata B",
            article_type="correction",
            document_group=DocumentGroup.SIMPLE,
        )
        response = self.client.get(reverse(FULL_LIST))
        self.assertContains(response, "Artigo A")
        self.assertContains(response, "Errata B")
        self.assertContains(response, "Status")
        self.assertContains(response, "Creator")
        self.assertContains(response, "Progress")
        self.assertContains(response, "Source DOCX")
        self.assertContains(response, "Article type")
        self.assertContains(response, "Original language")
        self.assertContains(response, reverse("manuscript_bulk_upload"))

    def test_simple_list_and_add_redirect_to_documents(self):
        listing = self.client.get(reverse(SIMPLE_LIST))
        self.assertRedirects(listing, reverse(FULL_LIST))
        adding = self.client.get(reverse(SIMPLE_ADD))
        self.assertRedirects(adding, reverse(FULL_ADD))

    def test_add_page_shows_type_mosaic(self):
        response = self.client.get(reverse(FULL_ADD))
        self.assertContains(response, "document-kind-mosaic")
        self.assertContains(response, "Editorial")
        self.assertContains(response, "Artigo original")
        self.assertContains(response, "article_type=editorial")
        self.assertContains(response, "article_type=research-article")
        self.assertNotContains(response, "Grupo A")
        self.assertNotContains(response, "Grupo B")
        self.assertNotContains(response, 'name="title"')
        self.assert_create_breadcrumb(response)

    def test_unknown_article_type_shows_the_mosaic(self):
        response = self.client.get(reverse(FULL_ADD) + "?article_type=not-a-type")
        self.assertContains(response, "document-kind-mosaic")
        self.assertNotContains(response, 'name="title"')

    def test_new_article_type_appears_in_the_mosaic(self):
        ArticleType.objects.create(
            code="custom-type",
            name="Tipo customizado",
            description="Um tipo acrescentado ao catálogo.",
            sort_order=99,
        )
        response = self.client.get(reverse(FULL_ADD))
        self.assertContains(response, "Tipo customizado")
        self.assertContains(response, "article_type=custom-type")

    def test_chosen_type_opens_the_create_form(self):
        response = self.client.get(reverse(FULL_ADD) + "?article_type=editorial")
        self.assertContains(response, 'name="article_type"')
        self.assertContains(response, "editorial")
        self.assertContains(response, 'name="title"')
        self.assertNotContains(response, "research-article")
        self.assertNotContains(response, "document-kind-mosaic")
        self.assert_create_breadcrumb(response)

    def test_create_simple_document_sets_group_b(self):
        response = self.client.post(
            reverse(FULL_ADD),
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

    def test_create_full_document_sets_group_a(self):
        response = self.client.post(
            reverse(FULL_ADD),
            {
                "title": "Artigo de pesquisa",
                "article_type": "research-article",
                "language": "pt",
                "specific_use": "sps-1.10",
            },
        )
        manuscript = Manuscript.objects.get(title="Artigo de pesquisa")
        self.assertEqual(manuscript.document_group, DocumentGroup.FULL)
        self.assertRedirects(
            response,
            reverse("manuscript_step_front", args=[manuscript.pk]),
            fetch_redirect_response=False,
        )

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
            reverse(FULL_ADD),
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
