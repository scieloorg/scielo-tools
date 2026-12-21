from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from manuscript.models import (
    Manuscript,
    ManuscriptMarkingPart,
    ManuscriptMarkingRun,
    ManuscriptMarkingRunStatus,
    ManuscriptStatus,
)
from manuscript.services.workflow import (
    WorkflowError,
    approve_back,
    approve_body,
    approve_front,
    current_step_url_name,
    mark_ready,
    mark_validated,
    open_step,
)

User = get_user_model()


class WorkflowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="editor", password="secret")
        self.manuscript = Manuscript.objects.create(
            title="Test article",
            status=ManuscriptStatus.DRAFT,
            creator=self.user,
        )

    def test_open_step_moves_to_front(self):
        open_step(self.manuscript, ManuscriptStatus.FRONT, user=self.user)
        self.manuscript.refresh_from_db()
        self.assertEqual(self.manuscript.status, ManuscriptStatus.FRONT)

    def test_approve_front_moves_to_body(self):
        open_step(self.manuscript, ManuscriptStatus.FRONT, user=self.user)
        approve_front(self.manuscript, user=self.user)
        self.manuscript.refresh_from_db()
        self.assertEqual(self.manuscript.status, ManuscriptStatus.BODY)
        self.assertIsNotNone(self.manuscript.front_approved_at)

    def test_approve_body_requires_body_status(self):
        with self.assertRaises(WorkflowError):
            approve_body(self.manuscript, user=self.user)

    def test_full_workflow_to_assembled(self):
        open_step(self.manuscript, ManuscriptStatus.FRONT, user=self.user)
        approve_front(self.manuscript, user=self.user)
        approve_body(self.manuscript, user=self.user)
        approve_back(self.manuscript, user=self.user)
        self.manuscript.refresh_from_db()
        self.assertEqual(self.manuscript.status, ManuscriptStatus.ASSEMBLED)

    def test_open_step_rejects_invalid_step(self):
        with self.assertRaises(WorkflowError):
            open_step(self.manuscript, "unknown", user=self.user)

    def test_open_step_body_and_back_clear_approval(self):
        self.manuscript.body_approved_at = timezone.now()
        self.manuscript.back_approved_at = timezone.now()
        self.manuscript.save(update_fields=["body_approved_at", "back_approved_at"])
        open_step(self.manuscript, ManuscriptStatus.BODY, user=self.user)
        self.manuscript.refresh_from_db()
        self.assertIsNone(self.manuscript.body_approved_at)
        self.assertIsNone(self.manuscript.validation)
        open_step(self.manuscript, ManuscriptStatus.BACK)
        self.manuscript.refresh_from_db()
        self.assertIsNone(self.manuscript.back_approved_at)

    def test_approve_front_rejects_wrong_status(self):
        self.manuscript.status = ManuscriptStatus.BODY
        self.manuscript.save(update_fields=["status"])
        with self.assertRaises(WorkflowError):
            approve_front(self.manuscript, user=self.user)

    def test_approve_front_blocked_while_marking_active(self):
        open_step(self.manuscript, ManuscriptStatus.FRONT, user=self.user)
        ManuscriptMarkingRun.objects.create(
            manuscript=self.manuscript,
            part=ManuscriptMarkingPart.FRONT,
            status=ManuscriptMarkingRunStatus.RUNNING,
        )
        with self.assertRaises(WorkflowError):
            approve_front(self.manuscript, user=self.user)

    def test_approve_back_errors(self):
        with self.assertRaises(WorkflowError):
            approve_back(self.manuscript, user=self.user)
        self.manuscript.status = ManuscriptStatus.BACK
        self.manuscript.save(update_fields=["status"])
        ManuscriptMarkingRun.objects.create(
            manuscript=self.manuscript,
            part=ManuscriptMarkingPart.BACK,
            status=ManuscriptMarkingRunStatus.PENDING,
        )
        with self.assertRaises(WorkflowError):
            approve_back(self.manuscript, user=self.user)

    def test_approve_body_blocked_while_marking_active(self):
        open_step(self.manuscript, ManuscriptStatus.FRONT, user=self.user)
        approve_front(self.manuscript, user=self.user)
        ManuscriptMarkingRun.objects.create(
            manuscript=self.manuscript,
            part=ManuscriptMarkingPart.BODY,
            status=ManuscriptMarkingRunStatus.RUNNING,
        )
        with self.assertRaises(WorkflowError):
            approve_body(self.manuscript, user=self.user)

    def test_mark_validated_and_mark_ready(self):
        with self.assertRaises(WorkflowError):
            mark_validated(self.manuscript, user=self.user)
        with self.assertRaises(WorkflowError):
            mark_ready(self.manuscript, user=self.user)
        self.manuscript.status = ManuscriptStatus.ASSEMBLED
        self.manuscript.save(update_fields=["status"])
        mark_validated(self.manuscript, user=self.user)
        self.manuscript.refresh_from_db()
        self.assertEqual(self.manuscript.status, ManuscriptStatus.VALIDATED)
        mark_validated(self.manuscript)
        mark_ready(self.manuscript, user=self.user)
        self.manuscript.refresh_from_db()
        self.assertEqual(self.manuscript.status, ManuscriptStatus.READY)

    def test_current_step_url_name(self):
        self.assertEqual(
            current_step_url_name(self.manuscript), "manuscript_step_front"
        )
        self.manuscript.status = ManuscriptStatus.READY
        self.assertEqual(
            current_step_url_name(self.manuscript), "manuscript_step_package"
        )
        self.manuscript.status = ManuscriptStatus.PUBLISHED
        self.assertEqual(
            current_step_url_name(self.manuscript), "manuscript_step_front"
        )
