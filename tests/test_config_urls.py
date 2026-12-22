import importlib

import pytest
from django.contrib.auth import get_user_model
from django.test import Client, override_settings
from django.urls import clear_url_caches
from rest_framework.routers import DefaultRouter, SimpleRouter

import config.api_router
import config.urls


@pytest.mark.django_db
def test_root_redirects_to_wagtail_admin():
    response = Client().get("/")
    assert response.status_code == 302
    assert "/admin/" in response["Location"]


@pytest.mark.django_db
def test_i18n_set_language_endpoint():
    response = Client().post("/i18n/setlang/", {"language": "en", "next": "/"})
    assert response.status_code == 302


@pytest.mark.django_db
def test_jwt_token_obtain_and_refresh():
    User = get_user_model()
    User.objects.create_user(
        username="jwt-user",
        email="jwt@example.com",
        password="jwt-pass",
    )
    client = Client()
    obtain = client.post(
        "/api/v1/auth/token/",
        data={"username": "jwt-user", "password": "jwt-pass"},
        content_type="application/json",
    )
    assert obtain.status_code == 200
    payload = obtain.json()
    assert payload["access"]
    assert payload["refresh"]

    refresh = client.post(
        "/api/v1/auth/token/refresh/",
        data={"refresh": payload["refresh"]},
        content_type="application/json",
    )
    assert refresh.status_code == 200
    assert refresh.json()["access"]


def test_debug_urlconf_adds_staticfiles_and_default_router():
    try:
        with override_settings(DEBUG=True):
            importlib.reload(config.api_router)
            importlib.reload(config.urls)
            clear_url_caches()
            patterns = [str(pattern.pattern) for pattern in config.urls.urlpatterns]
            assert any("static" in pattern for pattern in patterns)
            assert isinstance(config.api_router.router, DefaultRouter)
    finally:
        importlib.reload(config.api_router)
        importlib.reload(config.urls)
        clear_url_caches()
        assert isinstance(config.api_router.router, SimpleRouter)
