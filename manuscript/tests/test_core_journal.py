from unittest.mock import patch

import requests
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from manuscript.models import Manuscript
from manuscript.services.core_journal import (
    lookup_front_core,
    store_front_core_infos,
)
from manuscript.services.marking import mark_front, save_front_marked
from manuscript.tasks import persist_front_result


class _Response:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


def _journal_payload(title="Revista Oficial", count=1, abbrev="Rev. Of."):
    return {
        "count": count,
        "results": [
            {
                "title": title,
                "short_title": abbrev,
                "official": {
                    "title": "Outro título",
                    "iso_short_title": "Outra abrev.",
                },
            }
        ],
    }


def _issue_payload(count=1):
    return {"count": count, "results": [{"volume": "1", "number": "2"}]}


MARKED = {
    "journal": {
        "journal_title": "Revista Imaginária",
        "issns": [
            {"pub_type": "ppub", "value": "9999-0001"},
            {"pub_type": "epub", "value": "9999-0002"},
        ],
    },
    "volume": "12",
    "issue": "3",
}


@override_settings(CORE_API_BASE_URL="http://core.test", CORE_API_TIMEOUT=3)
class CoreJournalLookupTests(SimpleTestCase):
    def test_confirmed_issn_and_issue_are_reported_as_success(self):
        calls = []

        def fake_get(url, headers=None, timeout=None, verify=False, params=None):
            calls.append((url, params, timeout))
            if url.endswith("/api/v1/journal/"):
                return _Response(_journal_payload())
            return _Response(_issue_payload())

        with patch("core.utils.fetch_data.requests.get", side_effect=fake_get):
            infos = lookup_front_core(MARKED)

        self.assertEqual(
            infos["items"],
            [
                {"field": "issn", "value": "9999-0001", "ok": True},
                {"field": "issue", "value": "v. 12, n. 3", "ok": True},
            ],
        )
        self.assertEqual(infos["journal_title"], "Revista Oficial")
        self.assertEqual(infos["abbrev_journal_title"], "Rev. Of.")
        self.assertEqual(MARKED["journal"]["journal_title"], "Revista Imaginária")
        self.assertEqual(
            calls[0],
            ("http://core.test/api/v1/journal/", {"issns": "9999-0001"}, 3),
        )
        self.assertEqual(
            calls[1],
            (
                "http://core.test/api/v1/issue/",
                {"issn": "9999-0001", "volume": "12", "number": "3"},
                3,
            ),
        )
        self.assertEqual(len(calls), 2)

    def test_epub_is_used_when_print_issn_is_missing(self):
        calls = []

        def fake_get(url, headers=None, timeout=None, verify=False, params=None):
            calls.append(params)
            if url.endswith("/api/v1/journal/") and params.get("issns") == "9999-0001":
                return _Response(_journal_payload(count=0))
            if url.endswith("/api/v1/journal/"):
                return _Response(
                    {
                        "count": 1,
                        "results": [{"title": "Revista Oficial", "short_title": ""}],
                    }
                )
            return _Response(_issue_payload())

        with patch("core.utils.fetch_data.requests.get", side_effect=fake_get):
            infos = lookup_front_core(MARKED)

        self.assertEqual(
            infos["items"],
            [
                {"field": "issn", "value": "9999-0002", "ok": True},
                {"field": "issue", "value": "v. 12, n. 3", "ok": True},
            ],
        )
        self.assertEqual(infos["journal_title"], "Revista Oficial")
        self.assertNotIn("abbrev_journal_title", infos)
        self.assertEqual(calls[0], {"issns": "9999-0001"})
        self.assertEqual(calls[1], {"issns": "9999-0002"})
        self.assertEqual(
            calls[2],
            {"issn": "9999-0002", "volume": "12", "number": "3"},
        )

    def test_missing_issn_is_reported_and_issue_is_not_queried(self):
        def fake_get(url, headers=None, timeout=None, verify=False, params=None):
            self.assertTrue(url.endswith("/api/v1/journal/"))
            return _Response({"count": 0, "results": []})

        with patch("core.utils.fetch_data.requests.get", side_effect=fake_get) as get:
            infos = lookup_front_core(MARKED)

        self.assertEqual(get.call_count, 2)
        self.assertEqual(
            infos["items"],
            [
                {"field": "issn", "value": "9999-0001", "ok": False},
                {"field": "issn", "value": "9999-0002", "ok": False},
                {"field": "issue", "value": "v. 12, n. 3", "ok": False},
            ],
        )

    def test_missing_issue_is_reported(self):
        def fake_get(url, headers=None, timeout=None, verify=False, params=None):
            if url.endswith("/api/v1/journal/"):
                return _Response(_journal_payload())
            return _Response({"count": 0, "results": []})

        with patch("core.utils.fetch_data.requests.get", side_effect=fake_get):
            infos = lookup_front_core(MARKED)

        self.assertEqual(
            infos["items"],
            [
                {"field": "issn", "value": "9999-0001", "ok": True},
                {"field": "issue", "value": "v. 12, n. 3", "ok": False},
            ],
        )

    def test_missing_volume_skips_the_issue_request(self):
        marked = {
            "journal": {"issns": [{"pub_type": "epub", "value": "9999-0002"}]},
            "issue": "3",
        }

        def fake_get(url, headers=None, timeout=None, verify=False, params=None):
            self.assertTrue(url.endswith("/api/v1/journal/"))
            self.assertEqual(params, {"issns": "9999-0002"})
            return _Response(_journal_payload())

        with patch("core.utils.fetch_data.requests.get", side_effect=fake_get) as get:
            infos = lookup_front_core(marked)

        self.assertEqual(get.call_count, 1)
        self.assertEqual(
            infos["items"],
            [
                {"field": "issn", "value": "9999-0002", "ok": True},
                {"field": "issue", "value": "n. 3", "ok": False},
            ],
        )

    def test_issue_uses_the_issn_whose_journal_lookup_failed(self):
        def fake_get(url, headers=None, timeout=None, verify=False, params=None):
            if (
                url.endswith("/api/v1/journal/")
                and (params or {}).get("issns") == "9999-0001"
            ):
                return _Response({"count": 0, "results": []})
            if url.endswith("/api/v1/journal/"):
                return _Response("down", status_code=503)
            return _Response(_issue_payload())

        with (
            patch("core.utils.fetch_data.requests.get", side_effect=fake_get) as get,
            patch("tenacity.nap.time.sleep"),
        ):
            infos = lookup_front_core(MARKED)

        self.assertEqual(
            get.call_args_list[-1].kwargs["params"],
            {"issn": "9999-0002", "volume": "12", "number": "3"},
        )
        self.assertEqual(
            infos["items"],
            [
                {"field": "issn", "value": "9999-0002", "ok": True},
                {"field": "issue", "value": "v. 12, n. 3", "ok": True},
            ],
        )
        self.assertNotIn("journal_title", infos)
        self.assertNotIn("abbrev_journal_title", infos)

    def test_issue_confirms_the_issn_when_the_journal_endpoint_rejects_the_filter(self):
        def fake_get(url, headers=None, timeout=None, verify=False, params=None):
            if url.endswith("/api/v1/journal/"):
                return _Response("bad filter", status_code=400)
            return _Response(
                {
                    "count": 1,
                    "results": [
                        {
                            "volume": "12",
                            "number": "3",
                            "journal": {
                                "title": "Revista da API",
                                "short_title": "Rev. API",
                            },
                        }
                    ],
                }
            )

        with patch("core.utils.fetch_data.requests.get", side_effect=fake_get):
            infos = lookup_front_core(MARKED)

        self.assertEqual(
            infos["items"],
            [
                {"field": "issn", "value": "9999-0001", "ok": True},
                {"field": "issue", "value": "v. 12, n. 3", "ok": True},
            ],
        )
        self.assertEqual(infos["journal_title"], "Revista da API")
        self.assertEqual(infos["abbrev_journal_title"], "Rev. API")

    def test_http_error_does_not_raise_and_still_checks_the_issue(self):
        def fake_get(url, headers=None, timeout=None, verify=False, params=None):
            if url.endswith("/api/v1/journal/"):
                return _Response("down", status_code=503)
            return _Response({"count": 0, "results": []})

        with (
            patch("core.utils.fetch_data.requests.get", side_effect=fake_get) as get,
            patch("tenacity.nap.time.sleep"),
        ):
            infos = lookup_front_core(MARKED)

        self.assertEqual(get.call_count, 6)
        self.assertEqual(get.call_args_list[-1].kwargs["params"]["issn"], "9999-0001")
        self.assertEqual(
            infos["items"],
            [
                {"field": "issn", "value": "9999-0001", "ok": False},
                {"field": "issn", "value": "9999-0002", "ok": False},
                {"field": "issue", "value": "v. 12, n. 3", "ok": False},
            ],
        )

    @override_settings(CORE_API_BASE_URL="")
    def test_empty_base_url_reports_values_without_http(self):
        with patch("core.utils.fetch_data.requests.get") as get:
            infos = lookup_front_core(MARKED)
        get.assert_not_called()
        self.assertEqual(
            infos["items"],
            [
                {"field": "issn", "value": "9999-0001", "ok": False},
                {"field": "issn", "value": "9999-0002", "ok": False},
                {"field": "issue", "value": "v. 12, n. 3", "ok": False},
            ],
        )


class CoreJournalStoreTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="editor", password="secret"
        )
        self.manuscript = Manuscript.objects.create(
            title="Core lookup",
            creator=self.user,
            front_source_text="Revista\nISSN 9999-0001",
        )

    def test_save_front_marked_does_not_consult_core(self):
        with patch("manuscript.services.marking.store_front_core_infos") as store:
            save_front_marked(
                self.manuscript,
                {"titles": [{"kind": "main", "text": "Hello", "language": "en"}]},
                user=self.user,
            )
        store.assert_not_called()
        self.manuscript.refresh_from_db()
        self.assertEqual(self.manuscript.front_core_infos, {})

    @patch("manuscript.services.marking.resolve_front_result")
    def test_mark_front_stores_lookup_after_the_model(self, mock_resolve):
        mock_resolve.return_value = {"data": MARKED}
        with patch(
            "manuscript.services.core_journal.lookup_front_core",
            return_value={"items": [{"field": "issn", "value": "9999-0001"}]},
        ) as lookup:
            mark_front(self.manuscript, user=self.user)
        lookup.assert_called_once_with(MARKED)
        self.manuscript.refresh_from_db()
        self.assertEqual(
            self.manuscript.front_core_infos,
            {"items": [{"field": "issn", "value": "9999-0001"}]},
        )
        self.assertIn("9999-0001", self.manuscript.front_marked_xml)

    def test_persist_front_result_stores_lookup_without_failing_the_run(self):
        with patch(
            "manuscript.tasks.store_front_core_infos",
            side_effect=RuntimeError("core down"),
        ):
            persist_front_result(
                {"data": MARKED},
                self.manuscript.pk,
                self.user.pk,
            )
        self.manuscript.refresh_from_db()
        self.assertEqual(self.manuscript.front_marked["volume"], "12")

    @override_settings(CORE_API_BASE_URL="http://core.test", CORE_API_TIMEOUT=3)
    def test_store_replaces_journal_title_with_the_api_title(self):
        marked = {
            "journal": {
                "journal_title": "Revista Imaginária",
                "issns": [{"pub_type": "ppub", "value": "9999-0001"}],
            },
            "volume": "12",
            "issue": "3",
        }

        def fake_get(url, headers=None, timeout=None, verify=False, params=None):
            if url.endswith("/api/v1/journal/"):
                return _Response(_journal_payload("Revista da API"))
            return _Response(_issue_payload())

        with patch("core.utils.fetch_data.requests.get", side_effect=fake_get):
            store_front_core_infos(self.manuscript, marked)

        self.manuscript.refresh_from_db()
        self.assertEqual(
            self.manuscript.front_marked["journal"]["journal_title"],
            "Revista da API",
        )
        self.assertEqual(
            self.manuscript.front_marked["journal"]["abbrev_journal_title"],
            "Rev. Of.",
        )
        self.assertIn("Revista da API", self.manuscript.front_marked_xml)
        self.assertIn("Rev. Of.", self.manuscript.front_marked_xml)
        self.assertIn(
            'abbrev-type="publisher"',
            self.manuscript.front_marked_xml,
        )
        self.assertNotIn("Revista Imaginária", self.manuscript.front_marked_xml)
        self.assertEqual(
            self.manuscript.front_core_infos,
            {
                "items": [
                    {"field": "issn", "value": "9999-0001", "ok": True},
                    {"field": "issue", "value": "v. 12, n. 3", "ok": True},
                ]
            },
        )

    @override_settings(CORE_API_BASE_URL="http://core.test", CORE_API_TIMEOUT=3)
    def test_store_keeps_marked_abbrev_when_the_api_has_none(self):
        marked = {
            "journal": {
                "journal_title": "Revista Imaginária",
                "abbrev_journal_title": "Rev. Imagin.",
                "issns": [{"pub_type": "ppub", "value": "9999-0001"}],
            },
            "volume": "12",
            "issue": "3",
        }

        def fake_get(url, headers=None, timeout=None, verify=False, params=None):
            if url.endswith("/api/v1/journal/"):
                return _Response(
                    {
                        "count": 1,
                        "results": [
                            {
                                "title": "Revista da API",
                                "short_title": "",
                                "official": {"title": "Revista da API"},
                            }
                        ],
                    }
                )
            return _Response(_issue_payload())

        with patch("core.utils.fetch_data.requests.get", side_effect=fake_get):
            store_front_core_infos(self.manuscript, marked)

        self.manuscript.refresh_from_db()
        self.assertEqual(
            self.manuscript.front_marked["journal"]["journal_title"],
            "Revista da API",
        )
        self.assertEqual(
            self.manuscript.front_marked["journal"]["abbrev_journal_title"],
            "Rev. Imagin.",
        )
        self.assertIn("Rev. Imagin.", self.manuscript.front_marked_xml)

    def test_store_front_core_infos_persists_items(self):
        store_front_core_infos(
            self.manuscript,
            {"volume": "1"},
        )
        self.manuscript.refresh_from_db()
        self.assertEqual(
            self.manuscript.front_core_infos["items"][0],
            {"field": "issn", "value": "", "ok": False},
        )


class FrontCoreNoteTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username="editor", email="editor@example.com", password="secret"
        )
        self.client.force_login(self.user)
        self.manuscript = Manuscript.objects.create(
            title="Front infos",
            creator=self.user,
            front_marked_xml="<article><front/></article>",
        )

    def test_core_status_is_passed_to_the_editor(self):
        self.manuscript.front_core_infos = {
            "items": [
                {"field": "issn", "value": "9999-0001", "ok": True},
                {"field": "issue", "value": "v. 12, n. 3", "ok": False},
            ]
        }
        self.manuscript.save(update_fields=["front_core_infos"])
        response = self.client.get(
            reverse("manuscript_step_front", args=[self.manuscript.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'data-manuscript-source-tab="infos"')
        self.assertNotContains(response, 'data-manuscript-source-tab="stats"')
        self.assertContains(response, "Found in the SciELO database.")
        self.assertContains(response, "Not found in the SciELO database.")
        self.assertContains(
            response,
            "If you believe this data exists in SciELO, get in touch so we can check.",
        )
        self.assertNotContains(
            response, "It is important that this data exists in SciELO."
        )
        content = response.content.decode()
        self.assertIn('"field": "issn"', content)
        self.assertIn('"value": "9999-0001"', content)
        self.assertIn('"ok": true', content)
        self.assertIn('"field": "issue"', content)
        self.assertIn('"value": "v. 12, n. 3"', content)
        self.assertIn('"ok": false', content)

    def test_unconfirmed_items_are_passed_without_ok(self):
        self.manuscript.front_core_infos = {
            "items": [
                {"field": "issn", "value": "9999-0001"},
                {"field": "issue", "value": "v. 12, n. 3"},
            ]
        }
        self.manuscript.save(update_fields=["front_core_infos"])
        response = self.client.get(
            reverse("manuscript_step_front", args=[self.manuscript.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'data-manuscript-source-tab="infos"')
        content = response.content.decode()
        self.assertIn('"field": "issn"', content)
        self.assertIn('"value": "9999-0001"', content)
        self.assertIn('"field": "issue"', content)
        self.assertNotIn('"ok"', content)

    def test_empty_core_infos_keep_source_tabs(self):
        self.manuscript.front_core_infos = {"items": []}
        self.manuscript.save(update_fields=["front_core_infos"])
        response = self.client.get(
            reverse("manuscript_step_front", args=[self.manuscript.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'data-manuscript-source-tab="infos"')
        self.assertContains(response, 'data-manuscript-source-tab="marked"')
        self.assertContains(response, 'coreInfos: {"items": []}')
