from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from manuscript.models import (
    Manuscript,
    ManuscriptMarkingPart,
    ManuscriptMarkingRun,
    ManuscriptMarkingRunStatus,
    ManuscriptStatus,
)
from manuscript.services.marking import MarkingError
from manuscript.tasks import (
    fail_marking_run,
    generate_manuscript_html_task,
    generate_manuscript_pdf_task,
    persist_back_result,
    persist_body_result,
    persist_front_result,
    run_manuscript_validation_task,
)
from xml_manager.models import SPSPackageValidationStatus


class PersistResultTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="editor", password="secret"
        )
        self.manuscript = Manuscript.objects.create(
            title="Tasks",
            status=ManuscriptStatus.FRONT,
            creator=self.user,
            front_source_text="Hello front",
            body_source_text="Hello body",
            references_source_text="Smith J. Nature. 2024.",
        )
        for part in (
            ManuscriptMarkingPart.FRONT,
            ManuscriptMarkingPart.BODY,
            ManuscriptMarkingPart.BACK,
        ):
            ManuscriptMarkingRun.objects.create(
                manuscript=self.manuscript,
                part=part,
                status=ManuscriptMarkingRunStatus.PENDING,
            )

    @patch("manuscript.tasks.advance_marking_queue")
    def test_persist_front_non_dict_result_saves_empty_marked(self, mock_advance):
        persist_front_result("not-a-dict", self.manuscript.pk, self.user.pk)
        self.manuscript.refresh_from_db()
        self.assertEqual(self.manuscript.front_marked, {})
        mock_advance.assert_called()

    @patch("manuscript.tasks.advance_marking_queue")
    def test_persist_front_non_dict_data_saves_empty_marked(self, mock_advance):
        persist_front_result({"data": "bad"}, self.manuscript.pk, None)
        self.manuscript.refresh_from_db()
        self.assertEqual(self.manuscript.front_marked, {})
        mock_advance.assert_called()

    @patch("manuscript.tasks.advance_marking_queue")
    def test_persist_front_missing_manuscript_advances_queue(self, mock_advance):
        persist_front_result({"data": {}}, 999999, self.user.pk)
        mock_advance.assert_called_once_with()

    @patch("manuscript.tasks.advance_marking_queue")
    @patch(
        "manuscript.tasks.save_front_marked",
        side_effect=RuntimeError("save failed"),
    )
    def test_persist_front_save_failure_marks_error(self, _mock_save, mock_advance):
        with self.assertRaises(RuntimeError):
            persist_front_result({"data": {}}, self.manuscript.pk, self.user.pk)
        run = ManuscriptMarkingRun.objects.get(
            manuscript=self.manuscript, part=ManuscriptMarkingPart.FRONT
        )
        self.assertEqual(run.status, ManuscriptMarkingRunStatus.ERROR)
        self.assertIn("save failed", run.error)
        mock_advance.assert_called()

    @patch("manuscript.tasks.advance_marking_queue")
    @patch(
        "manuscript.tasks.store_front_core_infos",
        side_effect=RuntimeError("core lookup"),
    )
    def test_persist_front_core_lookup_failure_still_completes(
        self, _mock_core, mock_advance
    ):
        persist_front_result(
            {"data": {"titles": [{"kind": "main", "text": "T", "language": "en"}]}},
            self.manuscript.pk,
            self.user.pk,
        )
        run = ManuscriptMarkingRun.objects.get(
            manuscript=self.manuscript, part=ManuscriptMarkingPart.FRONT
        )
        self.assertEqual(run.status, ManuscriptMarkingRunStatus.DONE)
        mock_advance.assert_called()

    @patch("manuscript.tasks.advance_marking_queue")
    def test_persist_body_non_dict_and_missing_manuscript(self, mock_advance):
        persist_body_result(["bad"], self.manuscript.pk, self.user.pk)
        self.manuscript.refresh_from_db()
        self.assertEqual(self.manuscript.body_marked, {})
        persist_body_result({"data": "bad"}, 999999, None)
        self.assertEqual(mock_advance.call_count, 2)

    @patch("manuscript.tasks.advance_marking_queue")
    @patch("manuscript.tasks.save_body_marked", side_effect=RuntimeError("body save"))
    def test_persist_body_save_failure_marks_error(self, _mock_save, mock_advance):
        with self.assertRaises(RuntimeError):
            persist_body_result({"data": {}}, self.manuscript.pk, self.user.pk)
        run = ManuscriptMarkingRun.objects.get(
            manuscript=self.manuscript, part=ManuscriptMarkingPart.BODY
        )
        self.assertEqual(run.status, ManuscriptMarkingRunStatus.ERROR)
        mock_advance.assert_called()

    @patch("manuscript.tasks.advance_marking_queue")
    def test_persist_back_accepts_list_result(self, mock_advance):
        persist_back_result(
            [
                {
                    "mixed_citation": "Smith J. Nature. 2024.",
                    "data": {"reftype": "journal", "source": "Nature"},
                }
            ],
            self.manuscript.pk,
            self.user.pk,
        )
        run = ManuscriptMarkingRun.objects.get(
            manuscript=self.manuscript, part=ManuscriptMarkingPart.BACK
        )
        self.assertEqual(run.status, ManuscriptMarkingRunStatus.DONE)
        mock_advance.assert_called()

    @patch("manuscript.tasks.advance_marking_queue")
    def test_persist_back_missing_manuscript_and_empty_items(self, mock_advance):
        persist_back_result({"items": []}, 999999, None)
        mock_advance.assert_called_once_with()
        with self.assertRaises(MarkingError):
            persist_back_result("nope", self.manuscript.pk, self.user.pk)
        run = ManuscriptMarkingRun.objects.get(
            manuscript=self.manuscript, part=ManuscriptMarkingPart.BACK
        )
        self.assertEqual(run.status, ManuscriptMarkingRunStatus.ERROR)

    @patch("manuscript.tasks.advance_marking_queue")
    @patch(
        "manuscript.tasks.save_references_items",
        side_effect=RuntimeError("back save"),
    )
    def test_persist_back_generic_failure_marks_error(self, _mock_save, mock_advance):
        with self.assertRaises(RuntimeError):
            persist_back_result(
                {"items": [{"mixed_citation": "A", "data": {}}]},
                self.manuscript.pk,
                self.user.pk,
            )
        run = ManuscriptMarkingRun.objects.get(
            manuscript=self.manuscript, part=ManuscriptMarkingPart.BACK
        )
        self.assertEqual(run.status, ManuscriptMarkingRunStatus.ERROR)
        mock_advance.assert_called()


class PostMarkingTaskTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="editor", password="secret"
        )
        self.manuscript = Manuscript.objects.create(
            title="Post marking",
            creator=self.user,
            assembled_xml="<article/>",
        )
        for part in (
            ManuscriptMarkingPart.VALIDATE,
            ManuscriptMarkingPart.PDF,
            ManuscriptMarkingPart.HTML,
            ManuscriptMarkingPart.PACKAGE,
        ):
            ManuscriptMarkingRun.objects.create(
                manuscript=self.manuscript,
                part=part,
                status=ManuscriptMarkingRunStatus.PENDING,
            )

    def test_validation_pdf_html_missing_manuscript_return(self):
        self.assertIsNone(run_manuscript_validation_task.run(999999, self.user.pk))
        self.assertIsNone(generate_manuscript_pdf_task.run(999999, None))
        self.assertIsNone(generate_manuscript_html_task.run(999999, None))

    @patch(
        "manuscript.tasks.run_manuscript_validation",
        side_effect=RuntimeError("validate boom"),
    )
    def test_validation_exception_marks_error(self, _mock_validate):
        with self.assertRaises(RuntimeError):
            run_manuscript_validation_task.run(self.manuscript.pk, self.user.pk)
        run = ManuscriptMarkingRun.objects.get(
            manuscript=self.manuscript, part=ManuscriptMarkingPart.VALIDATE
        )
        self.assertEqual(run.status, ManuscriptMarkingRunStatus.ERROR)

    @patch("manuscript.tasks.run_manuscript_validation")
    def test_validation_error_status_marks_run_error(self, mock_validate):
        validation = MagicMock()
        validation.status = SPSPackageValidationStatus.ERROR
        validation.error_message = "schema failed"
        mock_validate.return_value = validation
        run_manuscript_validation_task.run(self.manuscript.pk, self.user.pk)
        run = ManuscriptMarkingRun.objects.get(
            manuscript=self.manuscript, part=ManuscriptMarkingPart.VALIDATE
        )
        self.assertEqual(run.status, ManuscriptMarkingRunStatus.ERROR)
        self.assertEqual(run.error, "schema failed")

    @patch("manuscript.tasks.run_manuscript_validation", return_value=None)
    def test_validation_none_result_completes_run(self, _mock_validate):
        run_manuscript_validation_task.run(self.manuscript.pk, None)
        run = ManuscriptMarkingRun.objects.get(
            manuscript=self.manuscript, part=ManuscriptMarkingPart.VALIDATE
        )
        self.assertEqual(run.status, ManuscriptMarkingRunStatus.DONE)

    @patch(
        "manuscript.tasks.generate_manuscript_pdf_document",
        side_effect=RuntimeError("pdf boom"),
    )
    def test_pdf_exception_marks_error_and_refreshes_package(self, _mock_pdf):
        ManuscriptMarkingRun.objects.filter(
            manuscript=self.manuscript, part=ManuscriptMarkingPart.HTML
        ).update(status=ManuscriptMarkingRunStatus.DONE)
        with self.assertRaises(RuntimeError):
            generate_manuscript_pdf_task.run(self.manuscript.pk, self.user.pk)
        run = ManuscriptMarkingRun.objects.get(
            manuscript=self.manuscript, part=ManuscriptMarkingPart.PDF
        )
        self.assertEqual(run.status, ManuscriptMarkingRunStatus.ERROR)
        package = ManuscriptMarkingRun.objects.get(
            manuscript=self.manuscript, part=ManuscriptMarkingPart.PACKAGE
        )
        self.assertEqual(package.status, ManuscriptMarkingRunStatus.ERROR)

    @patch(
        "manuscript.tasks.generate_manuscript_html_document",
        side_effect=RuntimeError("html boom"),
    )
    def test_html_exception_marks_error_and_refreshes_package(self, _mock_html):
        with self.assertRaises(RuntimeError):
            generate_manuscript_html_task.run(self.manuscript.pk, self.user.pk)
        run = ManuscriptMarkingRun.objects.get(
            manuscript=self.manuscript, part=ManuscriptMarkingPart.HTML
        )
        self.assertEqual(run.status, ManuscriptMarkingRunStatus.ERROR)


class FailMarkingRunTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="editor", password="secret"
        )
        self.manuscript = Manuscript.objects.create(
            title="Fail run",
            creator=self.user,
            front_source_text="Hello front",
        )
        ManuscriptMarkingRun.objects.create(
            manuscript=self.manuscript,
            part=ManuscriptMarkingPart.FRONT,
            status=ManuscriptMarkingRunStatus.RUNNING,
        )
        ManuscriptMarkingRun.objects.create(
            manuscript=self.manuscript,
            part=ManuscriptMarkingPart.PDF,
            status=ManuscriptMarkingRunStatus.RUNNING,
        )
        ManuscriptMarkingRun.objects.create(
            manuscript=self.manuscript,
            part=ManuscriptMarkingPart.HTML,
            status=ManuscriptMarkingRunStatus.DONE,
        )
        ManuscriptMarkingRun.objects.create(
            manuscript=self.manuscript,
            part=ManuscriptMarkingPart.PACKAGE,
            status=ManuscriptMarkingRunStatus.PENDING,
        )
        ManuscriptMarkingRun.objects.create(
            manuscript=self.manuscript,
            part=ManuscriptMarkingPart.VALIDATE,
            status=ManuscriptMarkingRunStatus.RUNNING,
        )

    def test_fail_marking_run_ignores_missing_ids(self):
        fail_marking_run(None, exc="ignored")
        run = ManuscriptMarkingRun.objects.get(
            manuscript=self.manuscript, part=ManuscriptMarkingPart.FRONT
        )
        self.assertEqual(run.status, ManuscriptMarkingRunStatus.RUNNING)

    @patch("manuscript.tasks.advance_marking_queue")
    def test_fail_marking_run_reads_request_exception(self, mock_advance):
        request = MagicMock()
        request.exception = RuntimeError("worker died")
        fail_marking_run(
            request,
            manuscript_id=self.manuscript.pk,
            part=ManuscriptMarkingPart.FRONT,
        )
        run = ManuscriptMarkingRun.objects.get(
            manuscript=self.manuscript, part=ManuscriptMarkingPart.FRONT
        )
        self.assertEqual(run.status, ManuscriptMarkingRunStatus.ERROR)
        self.assertIn("worker died", run.error)
        mock_advance.assert_called()

    def test_fail_marking_run_pdf_refreshes_package(self):
        fail_marking_run(
            None,
            exc="pdf failed",
            manuscript_id=self.manuscript.pk,
            part=ManuscriptMarkingPart.PDF,
        )
        pdf_run = ManuscriptMarkingRun.objects.get(
            manuscript=self.manuscript, part=ManuscriptMarkingPart.PDF
        )
        self.assertEqual(pdf_run.status, ManuscriptMarkingRunStatus.ERROR)

    def test_fail_marking_run_validate_does_not_advance(self):
        with patch("manuscript.tasks.advance_marking_queue") as mock_advance:
            fail_marking_run(
                None,
                exc="validate failed",
                manuscript_id=self.manuscript.pk,
                part=ManuscriptMarkingPart.VALIDATE,
            )
        mock_advance.assert_not_called()
        run = ManuscriptMarkingRun.objects.get(
            manuscript=self.manuscript, part=ManuscriptMarkingPart.VALIDATE
        )
        self.assertEqual(run.status, ManuscriptMarkingRunStatus.ERROR)

    @patch("manuscript.tasks.advance_marking_queue")
    def test_fail_marking_run_without_exc_uses_request_string(self, mock_advance):
        fail_marking_run(
            "plain-request",
            manuscript_id=self.manuscript.pk,
            part=ManuscriptMarkingPart.FRONT,
        )
        run = ManuscriptMarkingRun.objects.get(
            manuscript=self.manuscript, part=ManuscriptMarkingPart.FRONT
        )
        self.assertEqual(run.error, "plain-request")
        mock_advance.assert_called()
