import pytest
from django.contrib.auth import get_user_model

from users.forms import CustomUserChangeForm, CustomUserCreationForm
from users.models import CustomUser


@pytest.mark.django_db
def test_creation_form_saves_custom_user_with_password():
    form = CustomUserCreationForm(
        data={
            "first_name": "Ana",
            "last_name": "Silva",
            "password1": "pytest-pass",
            "password2": "pytest-pass",
        }
    )
    assert form.Meta.model is CustomUser
    assert form.Meta.error_messages["username"]["unique"] == (
        "This username has already been taken."
    )
    assert form.is_valid(), form.errors
    user = form.save()
    assert isinstance(user, CustomUser)
    assert user.first_name == "Ana"
    assert user.last_name == "Silva"
    assert user.check_password("pytest-pass")


@pytest.mark.django_db
def test_creation_form_rejects_password_mismatch():
    form = CustomUserCreationForm(
        data={
            "first_name": "Ana",
            "last_name": "Silva",
            "password1": "pytest-pass",
            "password2": "wrong-pass",
        }
    )
    assert not form.is_valid()
    assert "password2" in form.errors


@pytest.mark.django_db
def test_change_form_updates_custom_user_names():
    user = get_user_model().objects.create_user(
        username="ana.silva",
        email="ana.silva@example.com",
        password="pytest-pass",
        first_name="Ana",
        last_name="Silva",
    )
    form = CustomUserChangeForm(
        data={"first_name": "Ana Maria", "last_name": "Souza"},
        instance=user,
    )
    assert form.Meta.model is CustomUser
    assert form.is_valid(), form.errors
    saved = form.save()
    saved.refresh_from_db()
    assert saved.first_name == "Ana Maria"
    assert saved.last_name == "Souza"
