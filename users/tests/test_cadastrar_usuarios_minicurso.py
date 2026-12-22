from io import StringIO
from unittest.mock import MagicMock, patch

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.core.management.base import CommandError
from wagtail.users.models import UserProfile

from users.management.commands.cadastrar_usuarios_minicurso import (
    set_admin_portuguese,
    user_from_email,
)

COMMAND = "cadastrar_usuarios_minicurso"
EMAILS_PATH = "users.management.commands.cadastrar_usuarios_minicurso.EMAILS"
PERMISSION_FILTER = (
    "users.management.commands.cadastrar_usuarios_minicurso.Permission.objects.filter"
)
COURSE_EMAILS = ["ana.silva@example.com", "joao@example.com"]


@pytest.mark.django_db
def test_handle_requires_password_without_remover():
    with pytest.raises(CommandError, match="Informe a senha"):
        call_command(COMMAND)


@pytest.mark.django_db
def test_handle_rejects_blank_password():
    with pytest.raises(CommandError, match="Informe a senha"):
        call_command(COMMAND, password="   ")


@pytest.mark.django_db
def test_missing_permissions_raise_command_error():
    missing = MagicMock()
    missing.first.return_value = None
    with patch(PERMISSION_FILTER, return_value=missing):
        with pytest.raises(CommandError, match="Permissões em falta"):
            call_command(COMMAND, password="pytest-pass")


@pytest.mark.django_db
def test_create_users_from_emails_with_password():
    stdout = StringIO()
    with patch(EMAILS_PATH, COURSE_EMAILS):
        call_command(COMMAND, password="pytest-pass", stdout=stdout)

    User = get_user_model()
    ana = User.objects.get(email="ana.silva@example.com")
    joao = User.objects.get(email="joao@example.com")
    group = Group.objects.get(name="Mini-curso JATS")

    assert ana.username == "ana.silva@example.com"
    assert ana.first_name == "Ana"
    assert ana.last_name == "Silva"
    assert ana.name == "Ana Silva"
    assert ana.check_password("pytest-pass")
    assert joao.username == "joao@example.com"
    assert joao.first_name == "Joao"
    assert joao.last_name == ""
    assert joao.name == "Joao"
    assert ana.groups.filter(pk=group.pk).exists()
    assert joao.groups.filter(pk=group.pk).exists()
    assert group.permissions.filter(
        content_type__app_label="wagtailadmin",
        codename="access_admin",
    ).exists()
    assert UserProfile.get_for_user(ana).preferred_language == "pt-br"
    assert UserProfile.get_for_user(joao).preferred_language == "pt-br"
    output = stdout.getvalue()
    assert "criado: Ana Silva <ana.silva@example.com>" in output
    assert "2 criado(s), 0 já existente(s)." in output


@pytest.mark.django_db
def test_create_parses_compound_last_name():
    with patch(EMAILS_PATH, ["maria.da.silva@example.com"]):
        call_command(COMMAND, password="pytest-pass")

    user = get_user_model().objects.get(email="maria.da.silva@example.com")
    assert user.first_name == "Maria"
    assert user.last_name == "Da Silva"
    assert user.name == "Maria Da Silva"


@pytest.mark.django_db
def test_existing_user_matched_by_email_is_skipped_and_grouped():
    User = get_user_model()
    existing = User.objects.create_user(
        username="old-ana",
        email="ana.silva@example.com",
        password="old-pass",
        first_name="Ana",
        last_name="Silva",
    )
    stdout = StringIO()
    with patch(EMAILS_PATH, ["ana.silva@example.com"]):
        call_command(COMMAND, password="pytest-pass", stdout=stdout)

    existing.refresh_from_db()
    group = Group.objects.get(name="Mini-curso JATS")
    assert User.objects.filter(email="ana.silva@example.com").count() == 1
    assert existing.username == "old-ana"
    assert existing.groups.filter(pk=group.pk).exists()
    assert UserProfile.get_for_user(existing).preferred_language == "pt-br"
    assert "já existia: Ana Silva <ana.silva@example.com>" in stdout.getvalue()
    assert "0 criado(s), 1 já existente(s)." in stdout.getvalue()


@pytest.mark.django_db
def test_existing_user_matched_by_username_is_skipped_and_grouped():
    User = get_user_model()
    existing = User.objects.create_user(
        username="ana.silva@example.com",
        email="other@example.com",
        password="old-pass",
    )
    with patch(EMAILS_PATH, ["ana.silva@example.com"]):
        call_command(COMMAND, password="pytest-pass")

    existing.refresh_from_db()
    group = Group.objects.get(name="Mini-curso JATS")
    assert User.objects.filter(username="ana.silva@example.com").count() == 1
    assert existing.groups.filter(pk=group.pk).exists()


@pytest.mark.django_db
def test_dry_run_does_not_create_users():
    stdout = StringIO()
    with patch(EMAILS_PATH, COURSE_EMAILS):
        call_command(COMMAND, password="pytest-pass", dry_run=True, stdout=stdout)

    assert get_user_model().objects.filter(email__in=COURSE_EMAILS).count() == 0
    output = stdout.getvalue()
    assert "criaria: Ana Silva <ana.silva@example.com>" in output
    assert "criaria: Joao <joao@example.com>" in output
    assert "dry run — 2 criado(s), 0 já existente(s)." in output


@pytest.mark.django_db
def test_dry_run_skips_existing_without_grouping():
    User = get_user_model()
    existing = User.objects.create_user(
        username="ana.silva@example.com",
        email="ana.silva@example.com",
        password="old-pass",
    )
    stdout = StringIO()
    with patch(EMAILS_PATH, ["ana.silva@example.com"]):
        call_command(COMMAND, password="pytest-pass", dry_run=True, stdout=stdout)

    existing.refresh_from_db()
    assert existing.groups.count() == 0
    assert "já existia:" in stdout.getvalue()
    assert "dry run — 0 criado(s), 1 já existente(s)." in stdout.getvalue()


@pytest.mark.django_db
def test_remover_with_empty_list_prints_message():
    stdout = StringIO()
    call_command(COMMAND, remover=True, stdout=stdout)
    assert "Nenhuma conta da lista para remover." in stdout.getvalue()


@pytest.mark.django_db
def test_remover_with_missing_users_prints_message():
    stdout = StringIO()
    with patch(EMAILS_PATH, COURSE_EMAILS):
        call_command(COMMAND, remover=True, stdout=stdout)
    assert "Nenhuma conta da lista para remover." in stdout.getvalue()


@pytest.mark.django_db
def test_remover_dry_run_lists_users():
    User = get_user_model()
    User.objects.create_user(
        username="ana.silva@example.com",
        email="ana.silva@example.com",
        password="pytest-pass",
    )
    stdout = StringIO()
    with patch(EMAILS_PATH, ["ana.silva@example.com"]):
        call_command(COMMAND, remover=True, dry_run=True, stdout=stdout)

    assert User.objects.filter(email="ana.silva@example.com").exists()
    output = stdout.getvalue()
    assert "removeria: ana.silva@example.com" in output
    assert "Dry run — 1 conta(s), 0 superusuário(s) mantido(s)." in output


@pytest.mark.django_db
def test_remover_aborts_without_yes():
    User = get_user_model()
    User.objects.create_user(
        username="ana.silva@example.com",
        email="ana.silva@example.com",
        password="pytest-pass",
    )
    stdout = StringIO()
    with patch(EMAILS_PATH, ["ana.silva@example.com"]):
        with patch("builtins.input", return_value="no"):
            call_command(COMMAND, remover=True, stdout=stdout)

    assert User.objects.filter(email="ana.silva@example.com").exists()
    assert "Aborted." in stdout.getvalue()


@pytest.mark.django_db
def test_remover_deletes_after_yes():
    User = get_user_model()
    User.objects.create_user(
        username="ana.silva@example.com",
        email="ana.silva@example.com",
        password="pytest-pass",
    )
    stdout = StringIO()
    with patch(EMAILS_PATH, ["ana.silva@example.com"]):
        with patch("builtins.input", return_value="yes"):
            call_command(COMMAND, remover=True, stdout=stdout)

    assert not User.objects.filter(email="ana.silva@example.com").exists()
    assert "1 removido(s), 0 superusuário(s) mantido(s)." in stdout.getvalue()


@pytest.mark.django_db
def test_remover_no_input_deletes_regular_and_keeps_superuser():
    User = get_user_model()
    User.objects.create_user(
        username="ana.silva@example.com",
        email="ana.silva@example.com",
        password="pytest-pass",
    )
    User.objects.create_superuser(
        username="joao@example.com",
        email="joao@example.com",
        password="pytest-pass",
    )
    stdout = StringIO()
    with patch(EMAILS_PATH, COURSE_EMAILS):
        call_command(COMMAND, remover=True, no_input=True, stdout=stdout)

    assert not User.objects.filter(email="ana.silva@example.com").exists()
    assert User.objects.filter(email="joao@example.com", is_superuser=True).exists()
    output = stdout.getvalue()
    assert "superusuário mantido: joao@example.com" in output
    assert "remove: ana.silva@example.com" in output
    assert "1 removido(s), 1 superusuário(s) mantido(s)." in output


@pytest.mark.django_db
def test_remover_dry_run_keeps_superuser_in_count():
    User = get_user_model()
    User.objects.create_user(
        username="ana.silva@example.com",
        email="ana.silva@example.com",
        password="pytest-pass",
    )
    User.objects.create_superuser(
        username="joao@example.com",
        email="joao@example.com",
        password="pytest-pass",
    )
    stdout = StringIO()
    with patch(EMAILS_PATH, COURSE_EMAILS):
        call_command(COMMAND, remover=True, dry_run=True, stdout=stdout)

    assert User.objects.filter(email="ana.silva@example.com").exists()
    output = stdout.getvalue()
    assert "superusuário mantido: joao@example.com" in output
    assert "removeria: ana.silva@example.com" in output
    assert "Dry run — 1 conta(s), 1 superusuário(s) mantido(s)." in output


@pytest.mark.django_db
def test_user_from_email_matches_email_then_username():
    User = get_user_model()
    by_email = User.objects.create_user(
        username="ana-old",
        email="ana.silva@example.com",
        password="pytest-pass",
    )
    by_username = User.objects.create_user(
        username="joao@example.com",
        email="other@example.com",
        password="pytest-pass",
    )
    assert user_from_email(User, "ANA.SILVA@EXAMPLE.COM") == by_email
    assert user_from_email(User, "JOAO@EXAMPLE.COM") == by_username
    assert user_from_email(User, "missing@example.com") is None


@pytest.mark.django_db
def test_set_admin_portuguese_noop_when_already_pt_br():
    user = get_user_model().objects.create_user(
        username="ana.silva@example.com",
        email="ana.silva@example.com",
        password="pytest-pass",
    )
    profile = UserProfile.get_for_user(user)
    profile.preferred_language = "pt-br"
    profile.save(update_fields=["preferred_language"])

    set_admin_portuguese(user)

    profile.refresh_from_db()
    assert profile.preferred_language == "pt-br"


@pytest.mark.django_db
def test_set_admin_portuguese_updates_other_language():
    user = get_user_model().objects.create_user(
        username="joao@example.com",
        email="joao@example.com",
        password="pytest-pass",
    )
    profile = UserProfile.get_for_user(user)
    profile.preferred_language = "en"
    profile.save(update_fields=["preferred_language"])

    set_admin_portuguese(user)

    profile.refresh_from_db()
    assert profile.preferred_language == "pt-br"


@pytest.mark.django_db
def test_create_reuses_existing_group():
    Group.objects.create(name="Mini-curso JATS")
    with patch(EMAILS_PATH, ["ana.silva@example.com"]):
        call_command(COMMAND, password="pytest-pass")
    assert Group.objects.filter(name="Mini-curso JATS").count() == 1
    permission = Permission.objects.filter(
        content_type__app_label="manuscript",
        codename="add_manuscript",
    ).first()
    group = Group.objects.get(name="Mini-curso JATS")
    assert permission is not None
    assert group.permissions.filter(pk=permission.pk).exists()
