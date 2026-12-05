import logging

from django.conf import settings
from tenacity import RetryError

from core.utils.fetch_data import NonRetryableError, fetch_data

logger = logging.getLogger(__name__)


class CoreLookupError(Exception):
    pass


def lookup_front_core(marked):
    issns = _journal_issns(marked)
    volume = _plain(marked.get("volume"))
    number = _plain(marked.get("issue"))

    journal = _lookup_journal(issns)

    items = []
    if not journal["confirmed"]:
        issn_values = [entry["value"] for entry in issns] or [""]
        items.extend({"field": "issn", "value": value} for value in issn_values)

    if (
        not volume
        or not number
        or not journal["issn"]
        or not _issue_confirmed(journal["issn"], volume, number)
    ):
        items.append({"field": "issue", "value": _issue_value(volume, number)})
    infos = {"items": items}
    if journal["title"]:
        infos["journal_title"] = journal["title"]
    if journal["abbrev_title"]:
        infos["abbrev_journal_title"] = journal["abbrev_title"]
    return infos


def store_front_core_infos(manuscript, marked):
    infos = lookup_front_core(marked)
    infos.pop("journal_title", None)
    infos.pop("abbrev_journal_title", None)
    manuscript.front_core_infos = infos
    manuscript.save(update_fields=["front_core_infos", "updated"])
    return manuscript


def _lookup_journal(issns):
    for entry in issns:
        try:
            payload = _get_json(
                "/api/v1/journal/",
                {entry["param"]: entry["value"]},
            )
        except CoreLookupError:
            return _journal_result(False, entry["value"])
        if payload["count"] > 0:
            record = payload["results"][0]
            if not isinstance(record, dict):
                record = {}
            title = _plain(record.get("title"))
            abbrev = _plain(record.get("short_title"))
            logger.info(
                "Core journal confirmed issn=%s title=%s abbrev=%s",
                entry["value"],
                title,
                abbrev,
            )
            return _journal_result(True, entry["value"], title, abbrev)
    return _journal_result(False, "")


def _journal_result(confirmed, issn, title="", abbrev_title=""):
    return {
        "confirmed": confirmed,
        "issn": issn,
        "title": title,
        "abbrev_title": abbrev_title,
    }


def _issue_confirmed(issn, volume, number):
    try:
        payload = _get_json(
            "/api/v1/issue/",
            {"issn": issn, "volume": volume, "number": number},
        )
    except CoreLookupError:
        return False
    return payload["count"] > 0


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
    entries = {}
    for item in journal.get("issns") or []:
        value = _plain(item.get("value"))
        if not value:
            continue
        pub_type = _plain(item.get("pub_type")).lower()
        param = {"ppub": "issn_print", "epub": "issn_electronic"}.get(pub_type, "issn")
        entries.setdefault((param, value), {"value": value, "param": param})
    return list(entries.values())


def _issue_value(volume, number):
    parts = []
    if volume:
        parts.append(f"v. {volume}")
    if number:
        parts.append(f"n. {number}")
    return ", ".join(parts)


def _plain(value):
    return str(value or "").strip()
