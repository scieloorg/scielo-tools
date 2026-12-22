from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from users.admin import CustomUserAdmin
from users.forms import CustomUserChangeForm, CustomUserCreationForm
from users.models import CustomUser


class CustomUserAdminTests(TestCase):
    def setUp(self):
        self.admin_user = get_user_model().objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="pytest-pass",
        )
        self.client.force_login(self.admin_user)
        self.listed = get_user_model().objects.create_user(
            username="ana.silva",
            email="ana.silva@example.com",
            password="pytest-pass",
            name="Ana Silva",
        )
        get_user_model().objects.create_user(
            username="joao",
            email="joao@example.com",
            password="pytest-pass",
            name="Joao Souza",
        )

    def test_custom_user_is_registered_with_custom_admin(self):
        registered = admin.site._registry[CustomUser]
        self.assertIsInstance(registered, CustomUserAdmin)
        self.assertIs(registered.form, CustomUserChangeForm)
        self.assertIs(registered.add_form, CustomUserCreationForm)
        self.assertEqual(registered.list_display, ["username", "name", "is_superuser"])
        self.assertEqual(registered.search_fields, ["name"])

    def test_changelist_shows_list_display_columns(self):
        response = self.client.get(reverse("admin:users_customuser_changelist"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "ana.silva")
        self.assertContains(response, "Ana Silva")
        self.assertContains(response, "Username")
        self.assertContains(response, "Name of User")

    def test_changelist_search_filters_by_name(self):
        response = self.client.get(
            reverse("admin:users_customuser_changelist"),
            {"q": "Ana Silva"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "ana.silva")
        self.assertNotContains(response, "joao")
