import logging

from django.conf import settings
from tenacity import RetryError

from core.utils.fetch_data import NonRetryableError, fetch_data
from front.data_utils import get_front_xml

logger = logging.getLogger(__name__)


class CoreLookupError(Exception):
    pass


def lookup_front_core(marked):
    issns = _journal_issns(marked)
    volume = _plain(marked.get("volume"))
    number = _plain(marked.get("issue"))

    journal = _lookup_journal(issns)
    issue_record = None
    if volume and number and journal["issn"]:
        issue_record = _issue_record(journal["issn"], volume, number)
    if issue_record is not None and not journal["confirmed"]:
        embedded = issue_record.get("journal")
        title = ""
        abbrev = ""
        if isinstance(embedded, dict):
            title = _plain(embedded.get("title"))
            abbrev = _plain(embedded.get("short_title"))
        journal = _journal_result(True, journal["issn"], title, abbrev)

    items = []
    if journal["confirmed"]:
        items.append(_info_item("issn", journal["issn"], ok=True))
    else:
        items.extend(_info_item("issn", value, ok=False) for value in (issns or [""]))

    issue_value = _issue_value(volume, number)
    items.append(_info_item("issue", issue_value, ok=issue_record is not None))
    infos = {"items": items}
    if journal["title"]:
        infos["journal_title"] = journal["title"]
    if journal["abbrev_title"]:
        infos["abbrev_journal_title"] = journal["abbrev_title"]
    return infos


def store_front_core_infos(manuscript, marked):
    infos = lookup_front_core(marked)
    journal_title = _plain(infos.pop("journal_title", ""))
    abbrev_title = _plain(infos.pop("abbrev_journal_title", ""))
    manuscript.front_core_infos = infos
    update_fields = ["front_core_infos", "updated"]
    journal = marked.get("journal")
    if isinstance(journal, dict) and _apply_core_titles(
        journal, journal_title, abbrev_title
    ):
        manuscript.front_marked = marked
        manuscript.front_marked_xml = get_front_xml(marked)
        update_fields.extend(["front_marked", "front_marked_xml"])
    manuscript.save(update_fields=update_fields)
    if "front_marked" in update_fields:
        from manuscript.services.marking import _sync_assembled_xml

        _sync_assembled_xml(manuscript)
    return manuscript


def _lookup_journal(issns):
    for value in issns:
        try:
            payload = _get_json("/api/v1/journal/", {"issns": value})
        except CoreLookupError:
            return _journal_result(False, value)
        if payload["count"] > 0:
            record = payload["results"][0]
            if not isinstance(record, dict):
                record = {}
            title = _plain(record.get("title"))
            abbrev = _plain(record.get("short_title"))
            logger.info(
                "Core journal confirmed issn=%s title=%s abbrev=%s",
                value,
                title,
                abbrev,
            )
            return _journal_result(True, value, title, abbrev)
    return _journal_result(False, "")


def _info_item(field, value, ok):
    return {"field": field, "value": value, "ok": ok}


def _journal_result(confirmed, issn, title="", abbrev_title=""):
    return {
        "confirmed": confirmed,
        "issn": issn,
        "title": title,
        "abbrev_title": abbrev_title,
    }


def _apply_core_titles(journal, journal_title, abbrev_title):
    changed = False
    if journal_title and _plain(journal.get("journal_title")) != journal_title:
        journal["journal_title"] = journal_title
        changed = True
    if abbrev_title and _plain(journal.get("abbrev_journal_title")) != abbrev_title:
        journal["abbrev_journal_title"] = abbrev_title
        changed = True
    return changed


def _issue_record(issn, volume, number):
    try:
        payload = _get_json(
            "/api/v1/issue/",
            {"issn": issn, "volume": volume, "number": number},
        )
    except CoreLookupError:
        return None
    if not payload.get("count"):
        return None
    results = payload.get("results") or []
    if results and isinstance(results[0], dict):
        return results[0]
    return {}


def _get_json(path, params):
    base = _plain(settings.CORE_API_BASE_URL).rstrip("/")
    if not base:
        raise CoreLookupError("CORE_API_BASE_URL is empty")
    try:
        payload = fetch_data(
            f"{base}{path}",
            json=True,
            timeout=settings.CORE_API_TIMEOUT,
            verify=True,
            params=params,
        )
    except (NonRetryableError, RetryError, ValueError) as exc:
        raise CoreLookupError(str(exc)) from exc
    return payload


def _journal_issns(marked):
    journal = marked.get("journal")
    if not isinstance(journal, dict):
        return []
    values = []
    seen = set()
    for item in journal.get("issns") or []:
        value = _plain(item.get("value"))
        if not value or value in seen:
            continue
        seen.add(value)
        values.append(value)
    return values


def _issue_value(volume, number):
    parts = []
    if volume:
        parts.append(f"v. {volume}")
    if number:
        parts.append(f"n. {number}")
    return ", ".join(parts)


def _plain(value):
    return str(value or "").strip()
