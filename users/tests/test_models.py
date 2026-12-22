from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.urls import NoReverseMatch


@pytest.mark.django_db
def test_get_absolute_url_reverses_users_detail():
    user = get_user_model().objects.create_user(
        username="ana.silva",
        email="ana.silva@example.com",
        password="pytest-pass",
    )
    with patch("users.models.reverse", return_value="/users/ana.silva/") as mocked:
        assert user.get_absolute_url() == "/users/ana.silva/"
        mocked.assert_called_once_with("users:detail", kwargs={"username": "ana.silva"})


@pytest.mark.django_db
def test_get_absolute_url_without_detail_route():
    user = get_user_model().objects.create_user(
        username="joao",
        email="joao@example.com",
        password="pytest-pass",
    )
    with pytest.raises(NoReverseMatch):
        user.get_absolute_url()
