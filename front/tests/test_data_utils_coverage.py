import pytest
from django.db import IntegrityError
from lxml import etree

from front.data_utils import (
    apply_language_fallback,
    apply_text_fields,
    get_front_xml,
    parse_marked,
    resolve_front_result,
)
from front.exceptions import FrontLlamaUnavailableError
from front.models import Front
from front.utils import ITALIC_CLOSE, ITALIC_OPEN


def test_parse_marked_returns_dict_choice():
    payload = {"titles": [{"kind": "main", "text": "T"}]}
    assert parse_marked(payload) is payload


def test_apply_language_fallback_rejects_non_dict_and_skips_plain_groups():
    assert apply_language_fallback("x", "pt") == {}
    marked = apply_language_fallback(
        {"keywords": ["plain", {"keywords": ["ciência"]}]},
        "pt",
    )
    assert marked["keywords"] == [{"keywords": ["ciência"], "language": "pt"}]


def test_get_front_xml_covers_optional_and_invalid_branches():
    xml = get_front_xml(None)
    root = etree.fromstring(xml.encode("utf-8"))
    assert root.tag == "front"

    xml = get_front_xml(
        {
            "journal": {
                "journal_ids": ["skip", {"type": "publisher-id", "value": "abc"}],
                "issns": ["skip", {"value": "1234-5678"}],
                "journal_title": "Revista",
            },
            "article_ids": [
                "skip",
                {"pub_id_type": "pmid", "value": "1"},
                {"pub_id_type": "doi", "value": ""},
            ],
            "titles": [
                {
                    "kind": "main",
                    "text": f"A {ITALIC_OPEN}B{ITALIC_CLOSE} C",
                }
            ],
            "authors": [
                {
                    "contrib_type": "unknown-role",
                    "collab": "Grupo de Pesquisa",
                    "affiliations": ["", "aff1", "aff1"],
                    "roles": [
                        {"text": "Coleta", "slug": ""},
                        "",
                        "papel livre",
                        "study design; writing original draft",
                    ],
                },
                {"given_names": "", "surname": ""},
            ],
            "affiliations": [
                "skip",
                {"id": ""},
                {"id": "aff1", "label": "1", "orgname": "USP"},
            ],
            "author_notes": {
                "corresp": {"text": "Ana Silva"},
                "fns": [{"fn_type": "other", "id": "fn1", "text": "Nota"}],
            },
            "history": [
                "skip",
                {"type": "received", "date": ""},
                {"type": "accepted", "year": "2026"},
            ],
            "pub_dates": [{"type": "collection"}],
            "permissions": {"copyright_year": "2024"},
            "abstracts": [
                {"kind": "translated", "text": "No language"},
                {
                    "kind": "main",
                    "title": "Resumo",
                    "sections": [
                        "skip",
                        {"title": "", "text": ""},
                        {"title": "Objetivo", "text": "Texto."},
                    ],
                },
                {"kind": "main", "title": "", "text": ""},
            ],
            "keywords": [
                "skip",
                {"language": "pt", "keywords": "ciência; dados"},
                {"keywords": ["", "  "]},
            ],
            "funding": {
                "awards": [
                    "skip",
                    {},
                    {"funding_source": "CNPq", "award_id": "123"},
                ]
            },
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    assert root.find(".//journal-id").text == "abc"
    assert root.find(".//issn").text == "1234-5678"
    assert root.find(".//article-title/italic").text == "B"
    assert root.find(".//contrib").get("contrib-type") == "author"
    assert root.find(".//collab").text == "Grupo de Pesquisa"
    assert root.find(".//role").text == "Coleta"
    assert root.find(".//corresp").text == "Ana Silva"
    assert root.find(".//fn").get("id") == "fn1"
    assert root.find(".//copyright-year").text == "2024"
    assert root.find(".//kwd").text == "ciência"
    assert root.find(".//award-id").text == "123"


def test_get_front_xml_drops_empty_history_and_uses_month_name():
    xml = get_front_xml(
        {
            "titles": [{"kind": "main", "text": "Title"}],
            "history": [
                {"type": "received"},
                {"type": "accepted", "month": "March", "year": "2026"},
            ],
            "pub_dates": [{"type": "pub", "year": "2026"}],
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    accepted = root.find(".//date[@date-type='accepted']")
    assert accepted.find("month").text == "03"
    assert root.find(".//pub-date[@date-type='pub']") is None
    assert root.find(".//history") is not None


def test_apply_text_fields_covers_source_edge_branches():
    marked = apply_text_fields(
        "not-a-dict",
        "Revista Exemplo 2026;\n"
        "Artigo\n"
        "Short\n"
        "Título principal suficientemente longo\n"
        "Título traduzido suficientemente longo\n"
        "Resumo: Texto do resumo em português.\n"
        "Keywords: .\n"
        "Keywords: ;;\n"
        "Abstract\n"
        "\n"
        "English abstract body.\n"
        "Title (en): .\n"
        "ISSN 1111-2222\n"
        "ISSN 1111-2222\n"
        "1 Sem pista de afiliacao\n"
        "Received: 01/01/2026\n"
        "Received: 02/02/2026\n"
        "Published online: 03/03/2026\n"
        "Published online: 04/04/2026\n"
        "This study was supported by FAPESP 2024/0001-0 and FAPESP 2024/0001-0.\n"
        "FAPEAM process no. 008/2022 and FAPEAM process no. 008/2022.\n"
        "CAPES process no. 303106-2025-5 and CAPES process no. 303106-2025-5.\n"
        "Supported by Universidade de Sao Paulo (USP).\n"
        "Autor correspondente: ana@example.com\n"
        "Authors' contributions\n"
        "Ana P. Silva: study design\n"
        "References\n"
        "Associate editor\n"
        "Bruno Lima\n"
        "Conflicts of interest\n"
        "None.\n"
        "Ethics\n"
        "Approved.\n"
        "Volume: 12\n"
        "Issue: 3\n"
        "Pages: 10-20\n"
        "Licensed under CC BY-NC 4.0.\n",
    )
    assert marked["categories"][0]["subject"] == "Artigo"
    assert marked["titles"][0]["text"] == "Título principal suficientemente longo"
    assert marked["abstracts"][0]["kind"] == "main"
    assert marked["journal"]["issns"][0]["value"] == "1111-2222"
    assert marked["history"][0]["day"] == "01"
    assert marked["volume"] == "12"
    assert marked["issue"] == "3"
    assert marked["fpage"] == "10"
    assert marked["permissions"]["license_href"].endswith("/by-nc/4.0/")
    assert marked["author_notes"]["corresp"]["label"].startswith("*Autor")


def test_apply_text_fields_reads_translated_title_before_resumo():
    marked = apply_text_fields(
        {},
        "Article\n"
        "Main title that is long enough\n"
        "Título em português suficientemente longo\n"
        "Resumo: Texto.\n",
    )
    translated = [item for item in marked["titles"] if item.get("kind") == "translated"]
    assert translated[0]["language"] == "pt"
    assert "português" in translated[0]["text"]


def test_apply_text_fields_keeps_non_doi_ids_present_in_source():
    marked = apply_text_fields(
        {
            "article_ids": [
                "skip",
                {"pub_id_type": "publisher-id", "value": "ABC-1"},
            ]
        },
        "Publisher id ABC-1\nDOI: 10.1590/example\n",
    )
    values = [item["value"] for item in marked["article_ids"]]
    assert "ABC-1" in values
    assert "10.1590/example" in values


def test_apply_text_fields_drops_empty_journal_after_issn_cleanup():
    marked = apply_text_fields(
        {"journal": {"issns": [{"value": "9999-0000"}]}},
        "Title",
    )
    assert "journal" not in marked


def test_apply_text_fields_skips_empty_abstract_and_blank_aff_parts():
    marked = apply_text_fields(
        {},
        "Abstract:\nKeywords: a\n1 , ,\n1 Universidade Exemplo, Brasil\n",
    )
    assert "abstracts" not in marked
    assert marked["affiliations"][0]["orgname"] == "Universidade Exemplo"


def test_apply_text_fields_stops_editorial_capture_on_next_heading():
    marked = apply_text_fields(
        {"authors": [{"given_names": "Ana Paula", "surname": "Silva"}]},
        "Correspondence to\n"
        "ana@example.com\n"
        "Keywords: a\n"
        "Authors' contributions\n"
        "Ana P. Silva: study design\n"
        "References\n"
        "Associate editor\n"
        "Bruno Lima\n"
        "References\n"
        "Conflicts of interest\n"
        "None declared.\n"
        "References\n"
        "Ethics\n"
        "Approved.\n"
        "References\n",
    )
    assert "ana@example.com" in marked["author_notes"]["corresp"]
    assert marked["authors"][0]["roles"] == ["study design"]
    fn_types = [fn["fn_type"] for fn in marked["author_notes"]["fns"]]
    assert "edited-by" in fn_types
    assert "coi-statement" in fn_types
    assert "other" in fn_types


def test_apply_text_fields_maps_hyphenated_initials_and_skips_duplicate_roles():
    marked = apply_text_fields(
        {
            "authors": [
                {
                    "given_names": "Ana-Maria",
                    "surname": "Silva Ortega-Quevedo",
                },
                {
                    "given_names": "Bruno",
                    "surname": "Lima",
                },
            ]
        },
        "Contribuciones de los autores: Conceptualización B.L.; "
        "metodología B.L.; conceptualización B.L.; "
        "supervisión Z.Z.\n"
        "Conclusiones B.L.\n",
    )
    slugs = [role["slug"] for role in marked["authors"][1]["roles"]]
    assert slugs.count("conceptualization") == 1
    assert "methodology" in slugs


def test_apply_text_fields_drops_invented_emails_and_plain_corresp():
    marked = apply_text_fields(
        {
            "authors": [
                {
                    "surname": "Silva",
                    "email": "invented@example.com",
                    "corresp": True,
                },
                "skip-author",
            ],
            "affiliations": [
                "skip-aff",
                {"id": "aff1", "email": "ghost@example.com"},
            ],
            "author_notes": {"corresp": "texto solto"},
        },
        "Ana Silva\n",
    )
    assert "email" not in marked["authors"][0]
    assert "email" not in marked["affiliations"][0]
    assert "corresp" not in marked["authors"][0]


def test_apply_text_fields_sets_portuguese_license_from_resumo():
    marked = apply_text_fields(
        {},
        "Resumo: Texto.\n"
        "Este é um artigo publicado em acesso aberto sob uma licença "
        "Creative Commons Attribution.\n",
    )
    assert marked["permissions"]["license_lang"] == "pt"


def test_apply_text_fields_continues_spanish_note_until_conflict_heading():
    marked = apply_text_fields(
        {},
        "Referencia: Ortega 2026.\n"
        "Linha extra da referencia.\n"
        "Conflicts of interest: none.\n",
    )
    note = marked["author_notes"]["fns"][0]
    assert "Linha extra da referencia." in note["text"]


@pytest.mark.django_db
def test_resolve_front_result_reports_progress_and_retries_invalid_json(monkeypatch):
    calls = {"n": 0}

    def fake_mark(front_text):
        calls["n"] += 1
        return "not-json"

    monkeypatch.setattr("front.data_utils.mark_front", fake_mark)
    progress = []
    with pytest.raises(FrontLlamaUnavailableError, match="invalid JSON"):
        resolve_front_result("Título inválido", on_progress=progress.append)
    assert calls["n"] == 3
    assert progress[:2] == [15, 40]


@pytest.mark.django_db
def test_resolve_front_result_recovers_from_integrity_error(monkeypatch):
    text = "Título de corrida"
    Front.objects.create(source_text=text, marked={}, marked_xml="")
    monkeypatch.setattr(
        "front.data_utils.mark_front",
        lambda front_text: '{"titles":[{"kind":"main","text":"Título de corrida"}]}',
    )
    original_get = Front.objects.get
    calls = {"n": 0}

    def get_once_missing(checksum=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise Front.DoesNotExist
        return original_get(checksum=checksum)

    def raise_integrity(checksum, defaults):
        raise IntegrityError("duplicate")

    monkeypatch.setattr(Front.objects, "get", get_once_missing)
    monkeypatch.setattr(Front.objects, "get_or_create", raise_integrity)
    progress = []
    result = resolve_front_result(text, on_progress=progress.append)
    assert result["data"]["titles"][0]["text"] == "Título de corrida"
    assert 95 in progress
    monkeypatch.undo()
    record = Front.objects.get()
    assert record.marked


@pytest.mark.django_db
def test_resolve_front_result_rewrites_cached_xml(monkeypatch):
    text = "Título cache"
    Front.objects.create(
        source_text=text,
        marked={"titles": [{"kind": "main", "text": "Título cache"}]},
        marked_xml="<front/>",
    )
    monkeypatch.setattr(
        "front.data_utils.mark_front",
        lambda front_text: '{"titles":[{"kind":"main","text":"unused"}]}',
    )
    result = resolve_front_result(text, output_type="xml")
    assert "<article-title>Título cache</article-title>" in result["data"]
    assert Front.objects.get().marked_xml != "<front/>"


def test_get_front_xml_covers_remaining_date_aff_and_history_edges():
    xml = get_front_xml(
        {
            "titles": [
                {"kind": "main", "text": "Title"},
                {"kind": "alt", "text": f"{ITALIC_OPEN}{ITALIC_CLOSE}"},
            ],
            "authors": [{"surname": "Silva", "affiliations": ["1"]}],
            "affiliations": [{"id": "aff1", "orgname": "USP"}],
            "history": [
                {"type": "received", "date": "!!!"},
                {"type": "accepted", "date": "2025-03"},
                {"type": "received", "day": "32", "month": "13", "year": "2026"},
                {"type": "rev-recd", "day": "15", "year": "2026"},
            ],
            "abstracts": [
                {
                    "kind": "main",
                    "title": "Key points",
                    "text": "One.",
                    "abstract_type": "key-points",
                }
            ],
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    assert root.find(".//article-title").text == "Title"
    assert root.find(".//alt-title") is None
    assert root.find(".//contrib/xref").get("rid") == "aff1"
    accepted = root.find(".//date[@date-type='accepted']")
    assert accepted.find("month").text == "03"
    assert accepted.find("year").text == "2025"
    assert root.find(".//abstract").get("abstract-type") == "key-points"

    copyright_xml = get_front_xml(
        {
            "titles": [{"kind": "main", "text": "Title"}],
            "permissions": {"copyright_year": "2024"},
        }
    )
    copyright_root = etree.fromstring(copyright_xml.encode("utf-8"))
    assert copyright_root.find(".//copyright-year").text == "2024"
    collection = copyright_root.find(".//pub-date[@date-type='collection']")
    assert collection.find("year").text == "2024"

    empty_history = get_front_xml(
        {
            "titles": [{"kind": "main", "text": "Title"}],
            "history": [{"type": "received"}],
        }
    )
    empty_root = etree.fromstring(empty_history.encode("utf-8"))
    assert empty_root.find(".//history") is None


def test_apply_text_fields_covers_remaining_source_edges():
    marked = apply_text_fields(
        {
            "authors": ["skip-author"],
            "abstracts": [
                "skip-abstract",
                {"kind": "translated", "title": "Abstract", "text": "En"},
                {"kind": "main", "title": "Resumo", "text": "Pt"},
            ],
            "author_notes": {"corresp": "texto solto"},
        },
        "2026;\n"
        "Revista Real\n"
        "ISSN 1234-5678\n"
        "Resumo: Texto principal.\n"
        "Resumen: Texto traducido.\n"
        "1 Universidad, \n"
        "Published online: 2026\n"
        "Associate editor\n"
        "References\n"
        "Funding\n"
        "FAPEAM process no. 008/2022. FAPEAM process no. 008/2022.\n"
        "CAPES process no. 303106-2025-5. CAPES process no. 303106-2025-5.\n"
        "Supported by Universidade de Sao Paulo (USP) and again (USP).\n"
        "Contribuciones de los autores: Conceptualización B.L.\n"
        "Conclusiones B.L.\n"
        "Creative Commons Attribution License text.\n",
    )
    assert marked["journal"]["journal_title"] == "Revista Real"
    assert any(item.get("language") == "es" for item in marked["abstracts"])
    assert marked["permissions"]["license_lang"] == "pt"
    assert marked["authors"][0] == "skip-author"
