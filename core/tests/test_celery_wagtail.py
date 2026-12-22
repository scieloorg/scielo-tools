from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser, Permission
from django.contrib.messages import get_messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.backends.db import SessionStore
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django_celery_beat.models import IntervalSchedule, PeriodicTask
from wagtail_modeladmin.options import ModelAdmin
from wagtail_modeladmin.views import IndexView

from core.celery_wagtail import PeriodicTaskAdmin, PeriodicTaskHelper, task_run

User = get_user_model()


class PeriodicTaskAdminTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username="celery-admin",
            email="celery-admin@example.com",
            password="secret",
        )
        self.factory = RequestFactory()
        self.schedule = IntervalSchedule.objects.create(
            every=5, period=IntervalSchedule.MINUTES
        )
        self.task = PeriodicTask.objects.create(
            name="nightly-sync",
            task="core.sync",
            interval=self.schedule,
            args="[]",
            kwargs="{}",
        )
        self.admin = PeriodicTaskAdmin()
        self.admin.message_user = Mock()
        self.index_url = reverse("django_celery_beat_periodictask_modeladmin_index")

    def test_run_button_is_appended_for_superuser(self):
        request = self.factory.get(self.index_url)
        request.user = self.user
        helper = PeriodicTaskHelper(IndexView(self.admin), request)
        buttons = helper.get_buttons_for_obj(self.task)
        run_buttons = [button for button in buttons if button["label"] == "Run"]
        self.assertEqual(len(run_buttons), 1)
        self.assertEqual(
            run_buttons[0]["url"],
            reverse("celery_task_run") + f"?task_id={self.task.id}",
        )
        self.assertIn("button-small", run_buttons[0]["classname"])
        self.assertIn("icon", run_buttons[0]["classname"])

    def test_run_button_can_be_excluded(self):
        request = self.factory.get(self.index_url)
        request.user = self.user
        helper = PeriodicTaskHelper(IndexView(self.admin), request)
        buttons = helper.get_buttons_for_obj(self.task, exclude=["run"])
        self.assertFalse(any(button["label"] == "Run" for button in buttons))

    def test_changelist_view_flags_missing_scheduler_setting(self):
        request = self.factory.get(self.index_url)
        request.user = self.user
        captured = {}

        def parent_changelist(model_admin, request, extra_context=None):
            captured["extra"] = extra_context
            return extra_context

        with patch.object(
            ModelAdmin, "changelist_view", parent_changelist, create=True
        ):
            result = self.admin.changelist_view(request)
        self.assertTrue(result["wrong_scheduler"])
        self.assertTrue(captured["extra"]["wrong_scheduler"])

    def test_changelist_view_keeps_existing_extra_context(self):
        request = self.factory.get(self.index_url)
        request.user = self.user

        def parent_changelist(model_admin, request, extra_context=None):
            return extra_context

        with patch.object(
            ModelAdmin, "changelist_view", parent_changelist, create=True
        ):
            result = self.admin.changelist_view(request, extra_context={"kept": True})
        self.assertTrue(result["kept"])
        self.assertIn("wrong_scheduler", result)

    @override_settings(
        CELERYBEAT_SCHEDULER="django_celery_beat.schedulers:DatabaseScheduler"
    )
    def test_changelist_view_accepts_database_scheduler(self):
        request = self.factory.get(self.index_url)
        request.user = self.user

        def parent_changelist(model_admin, request, extra_context=None):
            return extra_context

        with patch.object(
            ModelAdmin, "changelist_view", parent_changelist, create=True
        ):
            result = self.admin.changelist_view(request)
        self.assertFalse(result["wrong_scheduler"])

    def test_get_queryset_selects_schedule_relations(self):
        request = self.factory.get(self.index_url)
        request.user = self.user
        queryset = self.admin.get_queryset(request)
        self.assertEqual(
            set(queryset.query.select_related),
            {"interval", "crontab", "solar", "clocked"},
        )
        self.assertEqual(list(queryset), [self.task])

    def test_enable_tasks_turns_disabled_rows_on(self):
        self.task.enabled = False
        self.task.save()
        request = self.factory.post(self.index_url)
        request.user = self.user
        queryset = PeriodicTask.objects.filter(pk=self.task.pk)
        self.admin.enable_tasks(request, queryset)
        self.task.refresh_from_db()
        self.assertTrue(self.task.enabled)
        self.admin.message_user.assert_called_once()
        self.assertIn("enabled", self.admin.message_user.call_args[0][1])

    def test_disable_tasks_clears_last_run_at(self):
        self.task.enabled = True
        self.task.last_run_at = timezone.now()
        self.task.save()
        request = self.factory.post(self.index_url)
        request.user = self.user
        queryset = PeriodicTask.objects.filter(pk=self.task.pk)
        self.admin.disable_tasks(request, queryset)
        self.task.refresh_from_db()
        self.assertFalse(self.task.enabled)
        self.assertIsNone(self.task.last_run_at)
        self.assertIn("disabled", self.admin.message_user.call_args[0][1])

    def test_toggle_tasks_flips_enabled_flag(self):
        other = PeriodicTask.objects.create(
            name="hourly-sync",
            task="core.sync",
            interval=self.schedule,
            args="[]",
            kwargs="{}",
            enabled=False,
        )
        request = self.factory.post(self.index_url)
        request.user = self.user
        queryset = PeriodicTask.objects.filter(pk__in=[self.task.pk, other.pk])
        self.admin.toggle_tasks(request, queryset)
        self.task.refresh_from_db()
        other.refresh_from_db()
        self.assertFalse(self.task.enabled)
        self.assertTrue(other.enabled)
        self.assertIn("toggled", self.admin.message_user.call_args[0][1])
        self.assertIn("were", self.admin.message_user.call_args[0][1])

    def test_run_tasks_dispatches_without_queue(self):
        request = self.factory.post(self.index_url)
        request.user = self.user
        celery_task = Mock()
        celery_task.apply_async.return_value = "result-1"
        self.admin.celery_app = Mock()
        self.admin.celery_app.tasks.get.return_value = celery_task
        queryset = PeriodicTask.objects.filter(pk=self.task.pk)
        self.admin.run_tasks(request, queryset)
        self.admin.celery_app.loader.import_default_modules.assert_called_once()
        celery_task.apply_async.assert_called_once_with(
            args=[],
            kwargs={},
            periodic_task_name=self.task.name,
        )
        self.assertIn("successfully run", self.admin.message_user.call_args[0][1])

    def test_run_tasks_dispatches_with_queue(self):
        self.task.queue = "priority"
        self.task.args = '["alpha"]'
        self.task.kwargs = '{"force": true}'
        self.task.save()
        request = self.factory.post(self.index_url)
        request.user = self.user
        celery_task = Mock()
        celery_task.apply_async.return_value = "result-2"
        self.admin.celery_app = Mock()
        self.admin.celery_app.tasks.get.return_value = celery_task
        queryset = PeriodicTask.objects.filter(pk=self.task.pk)
        self.admin.run_tasks(request, queryset)
        celery_task.apply_async.assert_called_once_with(
            args=["alpha"],
            kwargs={"force": True},
            queue="priority",
            periodic_task_name=self.task.name,
        )

    def test_run_tasks_stops_when_celery_task_is_missing(self):
        request = self.factory.post(self.index_url)
        request.user = self.user
        celery_task = Mock()
        self.admin.celery_app = Mock()
        self.admin.celery_app.tasks.get.return_value = None
        queryset = PeriodicTask.objects.filter(pk=self.task.pk)
        self.admin.run_tasks(request, queryset)
        celery_task.apply_async.assert_not_called()
        self.admin.message_user.assert_called_once()
        self.assertIn("not found", self.admin.message_user.call_args[0][1])

    def test_index_lists_periodic_task_for_superuser(self):
        self.client.force_login(self.user)
        response = self.client.get(self.index_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.task.name)
        self.assertContains(response, reverse("celery_task_run"))

    def test_index_redirects_anonymous_user_to_login(self):
        response = self.client.get(self.index_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("wagtailadmin_login"), response.url)

    def test_index_forbids_user_without_admin_access(self):
        outsider = User.objects.create_user(
            username="outsider",
            email="outsider@example.com",
            password="secret",
        )
        self.client.force_login(outsider)
        response = self.client.get(self.index_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("wagtailadmin_login"), response.url)

    def test_index_forbids_staff_without_periodictask_permission(self):
        staff = User.objects.create_user(
            username="staff",
            email="staff@example.com",
            password="secret",
        )
        staff.user_permissions.add(Permission.objects.get(codename="access_admin"))
        self.client.force_login(staff)
        response = self.client.get(self.index_url)
        self.assertIn(response.status_code, (302, 403))
        self.assertNotEqual(response.status_code, 200)


class TaskRunViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username="runner",
            email="runner@example.com",
            password="secret",
        )
        self.schedule = IntervalSchedule.objects.create(
            every=1, period=IntervalSchedule.HOURS
        )
        self.task = PeriodicTask.objects.create(
            name="manual-run",
            task="core.manual",
            interval=self.schedule,
            args='["item"]',
            kwargs='{"retries": 2}',
            queue="default",
        )
        self.run_url = reverse("celery_task_run")

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(self.run_url, {"task_id": self.task.id})
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("wagtailadmin_login"), response.url)

    def test_user_without_admin_access_is_redirected_to_login(self):
        outsider = User.objects.create_user(
            username="no-admin",
            email="no-admin@example.com",
            password="secret",
        )
        self.client.force_login(outsider)
        response = self.client.get(self.run_url, {"task_id": self.task.id})
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("wagtailadmin_login"), response.url)

    def test_missing_periodic_task_returns_404(self):
        self.client.force_login(self.user)
        response = self.client.get(self.run_url, {"task_id": 999999}, follow=True)
        self.assertEqual(response.status_code, 404)

    def test_unknown_celery_task_redirects_with_error(self):
        self.client.force_login(self.user)
        with patch("core.celery_wagtail.current_app") as current_app:
            current_app.tasks.get.return_value = None
            response = self.client.get(
                self.run_url,
                {"task_id": self.task.id},
                HTTP_REFERER="/admin/django_celery_beat/periodictask/",
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/admin/django_celery_beat/periodictask/")
        stored = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertTrue(any("not found" in message for message in stored))

    def test_successful_run_redirects_to_referer(self):
        self.client.force_login(self.user)
        celery_task = Mock()
        celery_task.run = lambda: None
        with patch("core.celery_wagtail.current_app") as current_app:
            current_app.tasks.get.return_value = celery_task
            response = self.client.get(
                self.run_url,
                {"task_id": self.task.id},
                HTTP_REFERER="/admin/",
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/admin/")
        celery_task.apply_async.assert_called_once_with(
            args=["item"],
            kwargs={"retries": 2},
            queue="default",
            periodic_task_name=self.task.name,
        )
        stored = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertTrue(any("successfully run" in message for message in stored))

    def test_successful_run_without_referer_redirects_home(self):
        self.client.force_login(self.user)
        celery_task = Mock()
        celery_task.run = lambda: None
        self.task.args = ""
        self.task.kwargs = ""
        self.task.queue = ""
        self.task.save()
        with patch("core.celery_wagtail.current_app") as current_app:
            current_app.tasks.get.return_value = celery_task
            response = self.client.get(self.run_url, {"task_id": self.task.id})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/")
        celery_task.apply_async.assert_called_once_with(
            args=[],
            kwargs={},
            queue=None,
            periodic_task_name=self.task.name,
        )

    def test_injects_user_id_when_task_accepts_user_id(self):
        self.client.force_login(self.user)

        def run(user_id=None):
            return user_id

        celery_task = Mock()
        celery_task.run = run
        with patch("core.celery_wagtail.current_app") as current_app:
            current_app.tasks.get.return_value = celery_task
            self.client.get(self.run_url, {"task_id": self.task.id})
        called_kwargs = celery_task.apply_async.call_args.kwargs["kwargs"]
        self.assertEqual(called_kwargs["user_id"], self.user.id)
        self.assertEqual(called_kwargs["retries"], 2)

    def test_injects_user_id_when_task_accepts_var_keyword(self):
        self.client.force_login(self.user)

        def run(**kwargs):
            return kwargs

        celery_task = Mock()
        celery_task.run = run
        with patch("core.celery_wagtail.current_app") as current_app:
            current_app.tasks.get.return_value = celery_task
            self.client.get(self.run_url, {"task_id": self.task.id})
        called_kwargs = celery_task.apply_async.call_args.kwargs["kwargs"]
        self.assertEqual(called_kwargs["user_id"], self.user.id)

    def test_skips_user_id_when_signature_cannot_be_inspected(self):
        self.client.force_login(self.user)
        celery_task = Mock()
        celery_task.run = object()
        with patch("core.celery_wagtail.current_app") as current_app:
            current_app.tasks.get.return_value = celery_task
            self.client.get(self.run_url, {"task_id": self.task.id})
        called_kwargs = celery_task.apply_async.call_args.kwargs["kwargs"]
        self.assertNotIn("user_id", called_kwargs)

    def test_skips_user_id_when_request_user_has_no_id(self):
        request = RequestFactory().get(self.run_url, {"task_id": self.task.id})
        request.user = AnonymousUser()
        request.session = SessionStore()
        request._messages = FallbackStorage(request)

        def run(user_id=None):
            return user_id

        celery_task = Mock()
        celery_task.run = run
        with patch("core.celery_wagtail.current_app") as current_app:
            current_app.tasks.get.return_value = celery_task
            response = task_run(request)
        self.assertEqual(response.status_code, 302)
        called_kwargs = celery_task.apply_async.call_args.kwargs["kwargs"]
        self.assertNotIn("user_id", called_kwargs)
