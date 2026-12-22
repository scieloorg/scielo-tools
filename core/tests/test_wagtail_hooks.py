from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse
from wagtail.admin.menu import MenuItem
from wagtail.images import get_image_model
from wagtail.images.tests.utils import get_test_image_file

from core.wagtail_hooks import ensure_image_title, replace_help_menu_items

User = get_user_model()


class EnsureImageTitleTests(TestCase):
    def test_empty_title_gets_file_basename(self):
        image = get_image_model().objects.create(
            title="",
            file=get_test_image_file(filename="cover-photo.png"),
        )
        self.assertEqual(image.title, "cover-photo")

    def test_whitespace_title_gets_file_basename(self):
        image = get_image_model().objects.create(
            title="   ",
            file=get_test_image_file(filename="figure-panel.jpg"),
        )
        self.assertEqual(image.title, "figure-panel")

    def test_existing_title_is_unchanged(self):
        image = get_image_model().objects.create(
            title="Kept title",
            file=get_test_image_file(filename="ignored-name.png"),
        )
        self.assertEqual(image.title, "Kept title")

    def test_missing_file_leaves_empty_title(self):
        instance = SimpleNamespace(title="", file=None)
        ensure_image_title(None, instance)
        self.assertEqual(instance.title, "")

    def test_nested_path_uses_basename_without_extension(self):
        instance = SimpleNamespace(
            title="",
            file=SimpleNamespace(name="uploads/2026/fig-2.final.tif"),
        )
        ensure_image_title(None, instance)
        self.assertEqual(instance.title, "fig-2.final")


class HelpMenuHookTests(TestCase):
    def test_replace_help_menu_items_keeps_only_project_wiki(self):
        request = RequestFactory().get("/admin/")
        request.user = User.objects.create_superuser(
            username="help-admin",
            email="help-admin@example.com",
            password="secret",
        )
        help_menu_items = [
            MenuItem("Old help", "/admin/help/", name="old_help"),
            MenuItem("Editor guide", "/admin/editor/", name="editor_guide"),
        ]
        replace_help_menu_items(request, help_menu_items)
        self.assertEqual(len(help_menu_items), 1)
        self.assertEqual(help_menu_items[0].name, "project_wiki")
        self.assertEqual(
            help_menu_items[0].url,
            "https://github.com/scieloorg/scielo-tools/wiki",
        )

    def test_admin_home_help_menu_links_to_project_wiki(self):
        user = User.objects.create_superuser(
            username="wiki-admin",
            email="wiki-admin@example.com",
            password="secret",
        )
        self.client.force_login(user)
        response = self.client.get(reverse("wagtailadmin_home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "https://github.com/scieloorg/scielo-tools/wiki")
        self.assertContains(response, "Project Wiki")
