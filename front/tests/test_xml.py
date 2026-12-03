import pytest
from lxml import etree

from front.data_utils import (
    apply_language_fallback,
    apply_text_fields,
    get_front_xml,
    parse_marked,
)
from front.utils import ITALIC_CLOSE, ITALIC_OPEN

SPS_FRONT_TAGS = {
    "front",
    "journal-meta",
    "journal-id",
    "journal-title-group",
    "journal-title",
    "abbrev-journal-title",
    "issn",
    "publisher",
    "publisher-name",
    "article-meta",
    "article-id",
    "article-categories",
    "subj-group",
    "subject",
    "title-group",
    "article-title",
    "trans-title-group",
    "trans-title",
    "contrib-group",
    "contrib",
    "contrib-id",
    "name",
    "surname",
    "given-names",
    "collab",
    "xref",
    "sup",
    "role",
    "aff",
    "label",
    "institution",
    "addr-line",
    "city",
    "state",
    "postal-code",
    "country",
    "email",
    "author-notes",
    "corresp",
    "fn",
    "pub-date",
    "day",
    "month",
    "year",
    "season",
    "volume",
    "issue",
    "fpage",
    "lpage",
    "elocation-id",
    "history",
    "date",
    "permissions",
    "copyright-statement",
    "copyright-year",
    "copyright-holder",
    "license",
    "license-p",
    "abstract",
    "trans-abstract",
    "title",
    "p",
    "sec",
    "kwd-group",
    "kwd",
    "funding-group",
    "award-group",
    "funding-source",
    "award-id",
    "funding-statement",
    "counts",
    "fig-count",
    "table-count",
    "equation-count",
    "ref-count",
}

SAMPLE_MARKED = {
    "journal": {
        "journal_ids": [
            {"type": "publisher-id", "value": "bn"},
            {"type": "nlm-ta", "value": "Biota Neotropica"},
        ],
        "journal_title": "Biota Neotropica",
        "abbrev_journal_title": "Biota Neotrop.",
        "issns": [{"pub_type": "epub", "value": "1676-0611"}],
        "publisher_name": "Instituto Virtual da Biodiversidade",
    },
    "article_ids": [
        {
            "pub_id_type": "doi",
            "value": "https://doi.org/10.1590/1676-0611-BN-2025-1870",
        }
    ],
    "categories": [{"subject": "Article"}],
    "titles": [
        {"kind": "main", "text": "Main title", "language": "en"},
        {"kind": "translated", "language": "pt", "text": "Título traduzido"},
    ],
    "authors": [
        {
            "contrib_type": "author",
            "given_names": "Jéssica S. de",
            "surname": "Lima",
            "orcid": "https://orcid.org/0000-0002-3193-9315",
            "affiliations": ["aff1"],
            "corresp": True,
            "roles": ["Writing the original draft"],
        }
    ],
    "affiliations": [
        {
            "id": "aff1",
            "label": "1",
            "original": "Instituto de Pesquisas Ambientais, São Paulo, SP, Brasil.",
            "orgname": "Instituto de Pesquisas Ambientais",
            "city": "São Paulo",
            "state": "SP",
            "country": "Brasil",
        }
    ],
    "author_notes": {"corresp": "* Correspondence: jessica@example.com"},
    "pub_dates": [
        {"type": "pub", "day": "01", "month": "01", "year": "2026"},
        {"type": "collection", "year": "2026"},
    ],
    "volume": "26",
    "issue": "2",
    "elocation_id": "e20251870",
    "history": [
        {"type": "received", "day": "10", "month": "01", "year": "2025"},
        {"type": "accepted", "day": "21", "month": "04", "year": "2026"},
    ],
    "permissions": {
        "license_href": "https://creativecommons.org/licenses/by/4.0/",
        "license_p": "This is an Open Access article.",
    },
    "abstracts": [
        {"kind": "main", "title": "Abstract", "text": "This study reports bryophytes."},
        {
            "kind": "translated",
            "language": "pt",
            "title": "Resumo",
            "text": "Este estudo relata briófitas.",
        },
    ],
    "keywords": [
        {
            "language": "en",
            "title": "Keywords",
            "keywords": ["Amazon flora", "Herbarium"],
        },
        {
            "language": "pt",
            "title": "Palavras-chave",
            "keywords": ["Flora amazônica", "Herbário"],
        },
    ],
    "funding": {
        "awards": [{"funding_source": "FAPESP", "award_id": "2024/23894-1"}],
        "funding_statement": "Processo FAPESP 2024/23894-1.",
    },
    "counts": {"fig_count": "03", "ref_count": "52"},
}


def test_get_front_xml_is_complete_front():
    xml = get_front_xml(SAMPLE_MARKED)
    root = etree.fromstring(xml.encode("utf-8"))
    assert root.tag == "front"
    assert root.find("journal-meta") is not None
    assert root.find("article-meta") is not None


def test_get_front_xml_only_sps_tags():
    xml = get_front_xml(SAMPLE_MARKED)
    root = etree.fromstring(xml.encode("utf-8"))
    found = {node.tag.split("}")[-1] for node in root.iter()}
    unexpected = found - SPS_FRONT_TAGS
    assert not unexpected, unexpected


def test_get_front_xml_article_title_and_abstract_have_no_lang():
    xml = get_front_xml(SAMPLE_MARKED)
    root = etree.fromstring(xml.encode("utf-8"))
    article_title = root.find(".//article-title")
    abstract = root.find(".//abstract")
    xml_lang = "{http://www.w3.org/XML/1998/namespace}lang"
    assert xml_lang not in article_title.attrib
    assert xml_lang not in abstract.attrib
    trans_title_group = root.find(".//trans-title-group")
    trans_abstract = root.find(".//trans-abstract")
    assert trans_title_group.get(xml_lang) == "pt"
    assert trans_abstract.get(xml_lang) == "pt"


def test_get_front_xml_normalizes_doi_orcid_and_country():
    xml = get_front_xml(SAMPLE_MARKED)
    root = etree.fromstring(xml.encode("utf-8"))
    doi = root.find(".//article-id[@pub-id-type='doi']")
    assert doi.text == "10.1590/1676-0611-BN-2025-1870"
    orcid = root.find(".//contrib-id[@contrib-id-type='orcid']")
    assert orcid.text == "0000-0002-3193-9315"
    country = root.find(".//aff/country")
    assert country.get("country") == "BR"
    assert country.text == "Brasil"


def test_get_front_xml_maps_credit_role_and_defaults_aff_xref():
    xml = get_front_xml(
        {
            "titles": [{"kind": "main", "text": "Title"}],
            "authors": [
                {
                    "given_names": "Karoline A.F.",
                    "surname": "Ribeiro",
                    "roles": ["study design", "initial draft preparation"],
                }
            ],
            "affiliations": [
                {
                    "id": "aff1",
                    "label": "1",
                    "orgname": "Instituto Mamirauá",
                }
            ],
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    contrib = root.find(".//contrib")
    xref = contrib.find("xref[@ref-type='aff']")
    assert xref.get("rid") == "aff1"
    assert xref.find("sup").text == "1"
    roles = contrib.findall("role")
    assert [role.text for role in roles] == [
        "Conceptualization",
        "Writing – original draft",
    ]
    assert roles[0].get("content-type") == (
        "https://credit.niso.org/contributor-roles/conceptualization/"
    )
    assert roles[1].get("content-type") == (
        "https://credit.niso.org/contributor-roles/writing-original-draft/"
    )


def test_get_front_xml_resolves_numeric_affiliation_ids():
    xml = get_front_xml(
        {
            "titles": [{"kind": "main", "text": "Title"}],
            "authors": [
                {
                    "given_names": "Leonardo P.",
                    "surname": "Reis",
                    "affiliations": ["1", "aff2"],
                }
            ],
            "affiliations": [
                {"id": "aff1", "label": "1", "orgname": "IDSM"},
                {"id": "aff2", "label": "2", "orgname": "UFRA"},
            ],
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    rids = [
        xref.get("rid") for xref in root.findall(".//contrib/xref[@ref-type='aff']")
    ]
    assert rids == ["aff1", "aff2"]


def test_get_front_xml_fills_collection_year_without_placeholder_pub_date():
    xml = get_front_xml(
        {
            "titles": [{"kind": "main", "text": "Title"}],
            "history": [
                {"type": "received", "day": "05", "month": "08", "year": "2025"},
                {"type": "accepted", "day": "27", "month": "03", "year": "2026"},
            ],
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    assert root.find(".//pub-date[@date-type='pub']") is None
    collection = root.find(".//pub-date[@date-type='collection']")
    assert collection.get("publication-format") == "electronic"
    assert collection.find("year").text == "2026"
    assert collection.find("month") is None
    assert collection.find("day") is None


def test_get_front_xml_omits_incomplete_electronic_pub_date():
    xml = get_front_xml(
        {
            "titles": [{"kind": "main", "text": "Title"}],
            "pub_dates": [
                {"type": "pub", "day": "00", "month": "00", "year": "2025"},
            ],
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    assert root.find(".//pub-date[@date-type='pub']") is None
    collection = root.find(".//pub-date[@date-type='collection']")
    assert collection.find("year").text == "2025"


def test_get_front_xml_keeps_explicit_pub_dates():
    xml = get_front_xml(SAMPLE_MARKED)
    root = etree.fromstring(xml.encode("utf-8"))
    pub = root.find(".//pub-date[@date-type='pub']")
    assert pub.find("day").text == "01"
    assert pub.find("month").text == "01"
    assert pub.find("year").text == "2026"
    roles = root.findall(".//contrib/role")
    assert roles[0].text == "Writing – original draft"
    assert roles[0].get("content-type") == (
        "https://credit.niso.org/contributor-roles/writing-original-draft/"
    )


def test_get_front_xml_emits_history_rev_request_and_pub():
    xml = get_front_xml(
        {
            "titles": [{"kind": "main", "text": "Title"}],
            "history": [
                {"type": "received", "day": "05", "month": "08", "year": "2025"},
                {"type": "rev-request", "day": "10", "month": "10", "year": "2025"},
                {"type": "rev-recd", "day": "01", "month": "02", "year": "2026"},
                {"type": "accepted", "day": "27", "month": "03", "year": "2026"},
                {"type": "pub", "day": "15", "month": "05", "year": "2026"},
            ],
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    types = [el.get("date-type") for el in root.findall(".//history/date")]
    assert types == [
        "received",
        "rev-request",
        "rev-recd",
        "accepted",
        "pub",
    ]


def test_get_front_xml_omits_zero_counts():
    xml = get_front_xml(
        {
            "titles": [{"kind": "main", "text": "Title"}],
            "counts": {
                "fig_count": "8",
                "table_count": "1",
                "equation_count": "0",
                "ref_count": "23",
            },
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    counts = root.find(".//counts")
    assert counts.find("fig-count").get("count") == "8"
    assert counts.find("table-count").get("count") == "1"
    assert counts.find("equation-count") is None
    assert counts.find("ref-count").get("count") == "23"


def test_get_front_xml_history_parses_day_month_year_and_swaps_invalid_month():
    xml = get_front_xml(
        {
            "titles": [{"kind": "main", "text": "Title"}],
            "history": [
                {"type": "received", "date": "22/12/2025"},
                {
                    "type": "accepted",
                    "day": "04",
                    "month": "21",
                    "year": "2026",
                },
            ],
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    received = root.find(".//date[@date-type='received']")
    assert received.find("day").text == "22"
    assert received.find("month").text == "12"
    assert received.find("year").text == "2025"
    accepted = root.find(".//date[@date-type='accepted']")
    assert accepted.find("day").text == "21"
    assert accepted.find("month").text == "04"
    assert accepted.find("year").text == "2026"


def test_get_front_xml_omits_null_history_parts():
    xml = get_front_xml(
        {
            "titles": [{"kind": "main", "text": "Title"}],
            "history": [
                {
                    "type": "received",
                    "day": "null",
                    "month": "null",
                    "year": "null",
                },
                {
                    "type": "accepted",
                    "day": "21",
                    "month": "04",
                    "year": "2026",
                },
            ],
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    assert root.find(".//date[@date-type='received']") is None
    accepted = root.find(".//date[@date-type='accepted']")
    assert accepted.find("day").text == "21"
    assert accepted.find("month").text == "04"
    assert accepted.find("year").text == "2026"


@pytest.mark.parametrize(
    "item,day,month,year",
    [
        ({"type": "received", "date": "23 Sept. 2025"}, "23", "09", "2025"),
        ({"type": "accepted", "date": "09 Dec. 2025"}, "09", "12", "2025"),
        ({"type": "received", "date": "23 09 2025"}, "23", "09", "2025"),
        ({"type": "accepted", "date": "09 12 2025"}, "09", "12", "2025"),
        ({"type": "received", "date": "23 de setembro de 2025"}, "23", "09", "2025"),
        ({"type": "accepted", "date": "09 de dezembro de 2025"}, "09", "12", "2025"),
        ({"type": "received", "date": "23 de septiembre de 2025"}, "23", "09", "2025"),
        ({"type": "received", "date": "23 de set. de 2025"}, "23", "09", "2025"),
        (
            {"type": "received", "date": "the 23rd of September 2025"},
            "23",
            "09",
            "2025",
        ),
        ({"type": "received", "date": "16 de novembro de 2025"}, "16", "11", "2025"),
        ({"type": "received", "date": "18 June 2025"}, "18", "06", "2025"),
        ({"type": "accepted", "date": "11 December 2025"}, "11", "12", "2025"),
        ({"type": "received", "date": "July 07, 2025"}, "07", "07", "2025"),
        ({"type": "accepted", "date": "January 05, 2026"}, "05", "01", "2026"),
        ({"type": "received", "date": "November 6, 2025"}, "06", "11", "2025"),
        ({"type": "received", "date": "01 Dec. 2025"}, "01", "12", "2025"),
        ({"type": "accepted", "date": "24 Feb. 2026"}, "24", "02", "2026"),
        ({"type": "received", "date": "15 August 2025"}, "15", "08", "2025"),
        ({"type": "received", "date": "19 de agosto de 2025"}, "19", "08", "2025"),
        ({"type": "accepted", "date": "03 de janeiro de 2026"}, "03", "01", "2026"),
        ({"type": "received", "date": "23/09/2025"}, "23", "09", "2025"),
        ({"type": "received", "date": "2025-09-23"}, "23", "09", "2025"),
        ({"type": "accepted", "date": "01/29/2026"}, "29", "01", "2026"),
        (
            {"type": "received", "day": "23", "month": "Sept", "year": "2025"},
            "23",
            "09",
            "2025",
        ),
        (
            {"type": "accepted", "day": "09", "month": "dezembro", "year": "2025"},
            "09",
            "12",
            "2025",
        ),
    ],
)
def test_get_front_xml_parses_history_date_formats(item, day, month, year):
    xml = get_front_xml(
        {
            "titles": [{"kind": "main", "text": "Title"}],
            "history": [item],
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    date = root.find(f".//date[@date-type='{item['type']}']")
    assert date.find("day").text == day
    assert date.find("month").text == month
    assert date.find("year").text == year


def test_get_front_xml_splits_semicolon_keywords():
    xml = get_front_xml(
        {
            "titles": [{"kind": "main", "text": "Title"}],
            "keywords": [
                {
                    "language": "en",
                    "title": "Keywords",
                    "keywords": ["amazon flora; collections; herbarium; mosses."],
                }
            ],
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    words = [kwd.text for kwd in root.findall(".//kwd")]
    assert words == ["amazon flora", "collections", "herbarium", "mosses"]


def test_get_front_xml_subj_group_type_defaults_to_heading():
    xml = get_front_xml(SAMPLE_MARKED)
    root = etree.fromstring(xml.encode("utf-8"))
    group = root.find(".//subj-group")
    assert group.get("subj-group-type") == "heading"
    assert group.find("subject").text == "Article"


def test_get_front_xml_uses_subj_group_type_from_marked():
    xml = get_front_xml(
        {
            "titles": [{"kind": "main", "text": "Title"}],
            "categories": [
                {
                    "subj_group_type": "heading",
                    "subject": "Short Communication",
                }
            ],
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    group = root.find(".//subj-group")
    assert group.get("subj-group-type") == "heading"
    assert group.find("subject").text == "Short Communication"


def test_get_front_xml_always_emits_cc_by_40_permissions():
    xml = get_front_xml({"titles": [{"kind": "main", "text": "Title"}]})
    root = etree.fromstring(xml.encode("utf-8"))
    license_el = root.find(".//article-meta/permissions/license")
    xml_lang = "{http://www.w3.org/XML/1998/namespace}lang"
    xlink_href = "{http://www.w3.org/1999/xlink}href"
    assert license_el.get("license-type") == "open-access"
    assert license_el.get(xlink_href) == "https://creativecommons.org/licenses/by/4.0/"
    assert license_el.get(xml_lang) == "en"
    assert license_el.find("license-p").text == (
        "This is an Open Access article distributed under the terms of the "
        "Creative Commons Attribution License, which permits unrestricted use, "
        "distribution, and reproduction in any medium, provided the original "
        "work is properly cited."
    )


def test_get_front_xml_uses_marked_license_text():
    xml = get_front_xml(
        {
            "titles": [{"kind": "main", "text": "Title"}],
            "permissions": {
                "license_href": "https://creativecommons.org/licenses/by-nc/4.0/",
                "license_p": (
                    "Este es un artículo publicado en acceso abierto bajo una "
                    "licencia Creative Commons"
                ),
                "license_lang": "es",
            },
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    license_el = root.find(".//article-meta/permissions/license")
    xml_lang = "{http://www.w3.org/XML/1998/namespace}lang"
    xlink_href = "{http://www.w3.org/1999/xlink}href"
    assert license_el.get(xlink_href) == (
        "https://creativecommons.org/licenses/by-nc/4.0/"
    )
    assert license_el.get(xml_lang) == "es"
    assert "licencia Creative Commons" in license_el.find("license-p").text


def test_get_front_xml_omits_missing_optional_tags():
    xml = get_front_xml(
        {
            "titles": [{"kind": "main", "text": "Only a title"}],
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    assert root.tag == "front"
    assert root.find("journal-meta") is None
    assert root.find("article-meta/title-group/article-title").text == "Only a title"
    assert root.find(".//volume") is None
    assert root.find(".//funding-group") is None
    assert root.find(".//counts") is None
    assert root.find(".//abstract") is None
    assert root.find(".//article-meta/permissions/license") is not None


def test_get_front_xml_ignores_unknown_journal_id_type():
    xml = get_front_xml(
        {
            "journal": {
                "journal_ids": [{"type": "invented", "value": "xxx"}],
                "journal_title": "Journal",
            }
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    assert root.find(".//journal-id") is None
    assert root.find(".//journal-title").text == "Journal"


def test_apply_language_fallback_fills_keyword_language():
    marked = apply_language_fallback(
        {"keywords": [{"keywords": ["ciência"]}]},
        "pt",
    )
    assert marked["keywords"][0]["language"] == "pt"


def test_apply_text_fields_reads_masthead_and_keyword_lines():
    text = (
        "Biota Neotropica 26(2): e20251870, 2026\n"
        "www.scielo.br/bn\n"
        "Articles\n"
        "What do scientific collections reveal about the past of the Amazon?\n"
        "Keywords: amazon flora; collections; herbarium; liverworts; mosses.\n"
        "Palavras-chave: flora amazônica; coleções; herbário; hepáticas; musgos."
    )
    marked = apply_text_fields({"titles": [{"kind": "main", "text": "Title"}]}, text)
    assert marked["journal"]["journal_title"] == "Biota Neotropica"
    assert marked["volume"] == "26"
    assert marked["issue"] == "2"
    assert marked["elocation_id"] == "e20251870"
    xml = get_front_xml(marked)
    root = etree.fromstring(xml.encode("utf-8"))
    assert root.find(".//volume").text == "26"
    assert root.find(".//issue").text == "2"
    assert root.find(".//elocation-id").text == "e20251870"
    assert marked["journal"]["journal_ids"] == [{"type": "publisher-id", "value": "bn"}]
    assert marked["keywords"] == [
        {
            "language": "en",
            "title": "Keywords",
            "keywords": [
                "amazon flora",
                "collections",
                "herbarium",
                "liverworts",
                "mosses",
            ],
        },
        {
            "language": "pt",
            "title": "Palavras-chave",
            "keywords": [
                "flora amazônica",
                "coleções",
                "herbário",
                "hepáticas",
                "musgos",
            ],
        },
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Revista Exemplo 12(3): 10-28, 2024\n",
            {"volume": "12", "issue": "3", "fpage": "10", "lpage": "28"},
        ),
        (
            "Journal of Things 26 (suppl. 1): e123\n",
            {"volume": "26", "issue": "suppl 1", "elocation_id": "e123"},
        ),
        (
            "Journal of Things 26(spe): 1-10\n",
            {"volume": "26", "issue": "spe", "fpage": "1", "lpage": "10"},
        ),
        (
            "Ensayos\nVolume: 41\nNúmero: 1\nPáginas: 53-73\n",
            {"volume": "41", "issue": "1", "fpage": "53", "lpage": "73"},
        ),
        (
            "Revista\nVolumen: 40\nNúm. 2\n",
            {"volume": "40", "issue": "2"},
        ),
        (
            "Revista\nIssue: spe1\n",
            {"issue": "spe1"},
        ),
        (
            "Revista\nvol. 26, n. 1, pp. 10–28\n",
            {"volume": "26", "issue": "1", "fpage": "10", "lpage": "28"},
        ),
        (
            "Journal. 2026;26(1):e20251828\n",
            {"volume": "26", "issue": "1", "elocation_id": "e20251828"},
        ),
        (
            "Biota Neotropica 26(1): e20251828, 2026\n"
            "Como citar: Ribeiro et al. Biota Neotropica 9(4): 1-2.\n",
            {"volume": "26", "issue": "1", "elocation_id": "e20251828"},
        ),
    ],
)
def test_apply_text_fields_reads_fascicle_forms(text, expected):
    marked = apply_text_fields(
        {"volume": "99", "issue": "9", "elocation_id": "e000", "fpage": "4"},
        text,
    )
    for key in ("volume", "issue", "elocation_id", "fpage", "lpage"):
        if key in expected:
            assert marked[key] == expected[key]
        else:
            assert key not in marked


def test_apply_text_fields_drops_fascicle_absent_from_source():
    marked = apply_text_fields(
        {
            "volume": "99",
            "issue": "8",
            "elocation_id": "e1",
            "fpage": "1",
            "lpage": "2",
        },
        "Título\nAna Silva\n",
    )
    assert "volume" not in marked
    assert "issue" not in marked
    assert "elocation_id" not in marked
    assert "fpage" not in marked
    assert "lpage" not in marked


def test_apply_text_fields_ignores_fascicle_inside_abstract():
    text = "Título\nAna Silva\nAbstract: Birds in Journal 9(4): 1-2, 2020.\n"
    marked = apply_text_fields({"volume": "3"}, text)
    assert "volume" not in marked


def test_apply_text_fields_reads_journal_name_before_issn():
    text = "Revista Exemplo de Ciências\nISSN 1111-2222\nOriginal Article"
    marked = apply_text_fields({}, text)
    assert marked["journal"]["journal_title"] == "Revista Exemplo de Ciências"
    assert marked["journal"]["issns"] == [{"pub_type": "epub", "value": "1111-2222"}]


def test_apply_text_fields_replaces_llm_issns_with_source():
    text = (
        "Biota Neotropica 26(2): e20251878, 2025\n"
        "https://doi.org/10.1590/1676-0611-BN-2025-1878\n"
        "Short Communication\n"
    )
    marked = apply_text_fields(
        {
            "journal": {
                "journal_title": "Biota Neotropica",
                "issns": [
                    {"pub_type": "ppub", "value": "1111-2222"},
                    {"pub_type": "epub", "value": "3333-4444"},
                ],
            }
        },
        text,
    )
    assert marked["journal"]["issns"] == [{"pub_type": "epub", "value": "1676-0611"}]


def test_apply_text_fields_drops_llm_issns_absent_from_source():
    text = "Original Article\nSeasonal rainfall and forest birds in the Cerrado\n"
    marked = apply_text_fields(
        {
            "journal": {
                "journal_title": "Biota Neotropica",
                "issns": [
                    {"pub_type": "ppub", "value": "1111-2222"},
                    {"pub_type": "epub", "value": "3333-4444"},
                ],
            }
        },
        text,
    )
    assert "issns" not in marked["journal"]
    assert marked["journal"]["journal_title"] == "Biota Neotropica"


def test_apply_text_fields_reads_print_and_online_issn_from_source():
    text = (
        "Revista Exemplo de Ciências\n"
        "ISSN 1414-8145 (Print)\n"
        "ISSN 2177-9465 (Online)\n"
        "Original Article\n"
    )
    marked = apply_text_fields(
        {
            "journal": {
                "issns": [
                    {"pub_type": "ppub", "value": "1111-2222"},
                    {"pub_type": "epub", "value": "3333-4444"},
                ]
            }
        },
        text,
    )
    assert marked["journal"]["issns"] == [
        {"pub_type": "ppub", "value": "1414-8145"},
        {"pub_type": "epub", "value": "2177-9465"},
    ]


def test_apply_text_fields_does_not_use_article_title_as_journal():
    text = (
        "What do scientific collections reveal about the past of the Amazon?\n"
        "Jéssica S. de Lima\n"
        "Abstract: A study."
    )
    marked = apply_text_fields({}, text)
    assert "journal" not in marked


def test_apply_text_fields_fills_missing_orcid_from_name_lines():
    text = (
        "Jéssica S. de Lima https://orcid.org/0000-0002-3193-9315\n"
        "Felipe Gonzatti https://orcid.org/0000-0003-1971-0558\n"
        "Olga Yano http://orcid.org/0009-0005-7077-5260\n"
    )
    marked = apply_text_fields(
        {
            "authors": [
                {
                    "given_names": "Jéssica S. de",
                    "surname": "Lima",
                    "orcid": "0000-0002-3193-9315",
                },
                {"given_names": "Felipe", "surname": "Gonzatti"},
                {"given_names": "Olga", "surname": "Yano"},
            ]
        },
        text,
    )
    authors = marked["authors"]
    assert authors[0]["orcid"] == "0000-0002-3193-9315"
    assert authors[1]["orcid"] == "0000-0003-1971-0558"
    assert authors[2]["orcid"] == "0009-0005-7077-5260"


def test_apply_text_fields_fills_issn_abstracts_and_affiliations():
    text = (
        "Biota Neotropica 26(2): e20251870, 2026\n"
        "www.scielo.br/bn\n"
        "1Instituto de Pesquisas Ambientais, Av. Miguel Stéfano, 3687, "
        "04301-902 São Paulo, SP, Brasil.\n"
        "2Universidade Federal do ABC, Laboratório de Interação Planta-Animal, "
        "Campus de São Bernardo do Campo, São Bernardo do Campo, SP, Brasil.\n"
        "3 Universidade Federal de São Carlos, Centro de Ciências da Natureza, "
        "Campus Lagoa do Sino, Rod. Lauri Simões de Barros, km 12, Buri, SP, Brasil\n"
        "4 Universidade de Caxias do Sul, Museu de Ciências Naturais, "
        "Caxias do Sul, RS, Brasil.\n"
        "https://doi.org/10.1590/1676-0611-BN-2025-1870\n"
        "Abstract: First sentence of the abstract. Second sentence stays.\n"
        "Keywords: mosses.\n"
        "Resumo: Primeira frase do resumo. Segunda frase permanece.\n"
        "Palavras-chave: musgos.\n"
    )
    marked = apply_text_fields({}, text)
    assert marked["journal"]["issns"] == [{"pub_type": "epub", "value": "1676-0611"}]
    assert marked["abstracts"][0]["kind"] == "translated"
    assert marked["abstracts"][0]["language"] == "en"
    assert marked["abstracts"][0]["text"].startswith("First sentence")
    assert "Second sentence stays" in marked["abstracts"][0]["text"]
    assert marked["abstracts"][1]["kind"] == "main"
    assert marked["abstracts"][1]["title"] == "Resumo"
    assert "Segunda frase permanece" in marked["abstracts"][1]["text"]
    affs = marked["affiliations"]
    assert [item["id"] for item in affs] == ["aff1", "aff2", "aff3", "aff4"]
    assert affs[0]["orgname"] == "Instituto de Pesquisas Ambientais"
    assert affs[0]["city"] == "São Paulo"
    assert affs[0]["state"] == "SP"
    assert affs[0]["country"] == "Brasil"
    assert affs[1]["orgname"] == "Universidade Federal do ABC"
    assert affs[1]["city"] == "São Bernardo do Campo"
    assert affs[1]["orgdiv1"] == "Laboratório de Interação Planta-Animal"
    assert affs[2]["orgname"] == "Universidade Federal de São Carlos"
    assert affs[2]["city"] == "Buri"
    assert affs[3]["orgname"] == "Universidade de Caxias do Sul"
    assert affs[3]["city"] == "Caxias do Sul"


@pytest.mark.parametrize(
    "text,expected",
    [
        (
            "Received: 23 Sept. 2025\nAccepted: 09 Dec. 2025",
            [
                {
                    "type": "received",
                    "day": "23",
                    "month": "09",
                    "year": "2025",
                },
                {
                    "type": "accepted",
                    "day": "09",
                    "month": "12",
                    "year": "2025",
                },
            ],
        ),
        (
            "Received: 23 09 2025\nAccepted: 09 12 2025",
            [
                {
                    "type": "received",
                    "day": "23",
                    "month": "09",
                    "year": "2025",
                },
                {
                    "type": "accepted",
                    "day": "09",
                    "month": "12",
                    "year": "2025",
                },
            ],
        ),
        (
            "Recebido em 16 de novembro de 2025. "
            "Revisado em 29 de novembro de 2025. "
            "Aceito em 03 de janeiro de 2026.",
            [
                {
                    "type": "received",
                    "day": "16",
                    "month": "11",
                    "year": "2025",
                },
                {
                    "type": "rev-recd",
                    "day": "29",
                    "month": "11",
                    "year": "2025",
                },
                {
                    "type": "accepted",
                    "day": "03",
                    "month": "01",
                    "year": "2026",
                },
            ],
        ),
        (
            "Received: July 07, 2025; Accepted: January 05, 2026.",
            [
                {
                    "type": "received",
                    "day": "07",
                    "month": "07",
                    "year": "2025",
                },
                {
                    "type": "accepted",
                    "day": "05",
                    "month": "01",
                    "year": "2026",
                },
            ],
        ),
        (
            "Received: 18 June 2025; Accepted: 11 December 2025",
            [
                {
                    "type": "received",
                    "day": "18",
                    "month": "06",
                    "year": "2025",
                },
                {
                    "type": "accepted",
                    "day": "11",
                    "month": "12",
                    "year": "2025",
                },
            ],
        ),
        (
            "Submitted on 11/06/2025.Accepted on 03/05/2026.",
            [
                {
                    "type": "received",
                    "day": "11",
                    "month": "06",
                    "year": "2025",
                },
                {
                    "type": "accepted",
                    "day": "03",
                    "month": "05",
                    "year": "2026",
                },
            ],
        ),
        (
            "Recebido em 06/11/2025.Aprovado em 05/03/2026.",
            [
                {
                    "type": "received",
                    "day": "06",
                    "month": "11",
                    "year": "2025",
                },
                {
                    "type": "accepted",
                    "day": "05",
                    "month": "03",
                    "year": "2026",
                },
            ],
        ),
        (
            "Received July 19, 2025. Accepted for publication January 06, 2026.",
            [
                {
                    "type": "received",
                    "day": "19",
                    "month": "07",
                    "year": "2025",
                },
                {
                    "type": "accepted",
                    "day": "06",
                    "month": "01",
                    "year": "2026",
                },
            ],
        ),
        (
            "Received: 05/08/2025Accepted: 27/03/2026Published online: 17/09/2026",
            [
                {
                    "type": "received",
                    "day": "05",
                    "month": "08",
                    "year": "2025",
                },
                {
                    "type": "accepted",
                    "day": "27",
                    "month": "03",
                    "year": "2026",
                },
                {
                    "type": "pub",
                    "day": "17",
                    "month": "09",
                    "year": "2026",
                },
            ],
        ),
        (
            "Received: 05/08/2025. Revision requested: 20/09/2025. "
            "Revised: 29/11/2025. Accepted: 27/03/2026.",
            [
                {
                    "type": "received",
                    "day": "05",
                    "month": "08",
                    "year": "2025",
                },
                {
                    "type": "rev-request",
                    "day": "20",
                    "month": "09",
                    "year": "2025",
                },
                {
                    "type": "rev-recd",
                    "day": "29",
                    "month": "11",
                    "year": "2025",
                },
                {
                    "type": "accepted",
                    "day": "27",
                    "month": "03",
                    "year": "2026",
                },
            ],
        ),
        (
            "Recebido em 05/08/2025. Revisão solicitada em 20/09/2025. "
            "Revisado em 29/11/2025. Aceito em 27/03/2026.",
            [
                {
                    "type": "received",
                    "day": "05",
                    "month": "08",
                    "year": "2025",
                },
                {
                    "type": "rev-request",
                    "day": "20",
                    "month": "09",
                    "year": "2025",
                },
                {
                    "type": "rev-recd",
                    "day": "29",
                    "month": "11",
                    "year": "2025",
                },
                {
                    "type": "accepted",
                    "day": "27",
                    "month": "03",
                    "year": "2026",
                },
            ],
        ),
        (
            "Received: November 6, 2025; Revised: February 10, 2026; "
            "Accepted: March 8, 2026",
            [
                {
                    "type": "received",
                    "day": "06",
                    "month": "11",
                    "year": "2025",
                },
                {
                    "type": "rev-recd",
                    "day": "10",
                    "month": "02",
                    "year": "2026",
                },
                {
                    "type": "accepted",
                    "day": "08",
                    "month": "03",
                    "year": "2026",
                },
            ],
        ),
    ],
)
def test_apply_text_fields_reads_history_dates(text, expected):
    marked = apply_text_fields({}, text)
    assert marked["history"] == expected


def test_apply_text_fields_reads_published_label_as_third_history_date():
    text = "Received: 18 June 2025.\nAccepted: 11 Dec. 2025.\nPublished: 20 Dec. 2025."
    marked = apply_text_fields({}, text)
    assert [item["type"] for item in marked["history"]] == [
        "received",
        "accepted",
        "pub",
    ]
    assert marked["history"][-1] == {
        "type": "pub",
        "day": "20",
        "month": "12",
        "year": "2025",
    }
    xml = get_front_xml(marked)
    root = etree.fromstring(xml.encode("utf-8"))
    history_dates = root.findall(".//history/date")
    assert [item.get("date-type") for item in history_dates] == [
        "received",
        "accepted",
        "pub",
    ]
    published = history_dates[-1]
    assert published.find("day").text == "20"
    assert published.find("month").text == "12"
    assert published.find("year").text == "2025"


def test_apply_text_fields_reads_publicado_label_as_history_date():
    text = "Recebido: 18/06/2025. Aceito: 11/12/2025. Publicado: 20 dez. 2025."
    marked = apply_text_fields({}, text)
    assert marked["history"][-1] == {
        "type": "pub",
        "day": "20",
        "month": "12",
        "year": "2025",
    }


def test_apply_text_fields_reads_published_online_into_history_and_pub_date():
    text = "Received: 18/06/2025. Accepted: 11/12/2025. Published online: 17/09/2026."
    marked = apply_text_fields({}, text)
    assert marked["history"][-1] == {
        "type": "pub",
        "day": "17",
        "month": "09",
        "year": "2026",
    }
    xml = get_front_xml(marked)
    root = etree.fromstring(xml.encode("utf-8"))
    history_pub = root.find(".//history/date[@date-type='pub']")
    assert history_pub.find("day").text == "17"
    assert history_pub.find("month").text == "09"
    assert history_pub.find("year").text == "2026"
    pub = root.find(".//pub-date[@date-type='pub']")
    assert pub.find("day").text == "17"
    assert pub.find("month").text == "09"
    assert pub.find("year").text == "2026"


def test_apply_text_fields_ignores_received_in_running_text():
    text = (
        "This research received no specific grants from any funding agency.\n"
        "I received lectures in classes."
    )
    marked = apply_text_fields({}, text)
    assert "history" not in marked


def test_parse_marked_extracts_json_object_from_noise():
    marked = parse_marked('prefix {"titles":[{"kind":"main","text":"T"}]} suffix')
    assert marked == {"titles": [{"kind": "main", "text": "T"}]}


def test_parse_marked_strips_thinking_and_fenced_json():
    marked = parse_marked(
        "<think>slow reasoning</think>\n"
        '```json\n{"titles":[{"kind":"main","text":"T"}]}\n```'
    )
    assert marked == {"titles": [{"kind": "main", "text": "T"}]}


def test_parse_marked_uses_raw_decode_before_trailing_garbage():
    marked = parse_marked('{"titles":[{"kind":"main","text":"T"}]}]}]}]}')
    assert marked == {"titles": [{"kind": "main", "text": "T"}]}


def test_apply_text_fields_extracts_funding_from_heading_and_inline_grant():
    text = (
        "Funding\n"
        "This study was supported by FAPEAM under calls no. 008/2022 and no. 038/2022. "
        "CAPES process no. 303106-2025-5.\n"
        "Competing interests\n"
        "None.\n"
        "Acknowledgments\n"
        "CNPq 312345/2023-0"
    )
    marked = apply_text_fields({}, text)
    funding = marked["funding"]
    assert "FAPEAM" in funding["funding_statement"]
    sources = {item["funding_source"] for item in funding["awards"]}
    assert sources >= {"FAPEAM", "CAPES"}


def test_apply_text_fields_extracts_simple_grant_line():
    marked = apply_text_fields({}, "Title\nCNPq 312345/2023-0")
    assert marked["funding"]["awards"] == [
        {"funding_source": "CNPq", "award_id": "312345/2023-0"}
    ]


def test_apply_text_fields_reads_source_front_like_the_fixture():
    text = (
        "Biota Neotropica 26(1): e20251828, 2026\n"
        "www.scielo.br/bn\n"
        "Article\n"
        f"{ITALIC_OPEN}Mauritia flexuosa{ITALIC_CLOSE} "
        "(Buriti) forest description\n"
        "Título abreviado: Hydro-edaphic effects on buriti forest\n"
        "Karoline A. F. Ribeiro1*, Leonardo P. Reis1,2\n"
        "Karoline A.F. Ribeiro - https://orcid.org/0000-0001-5931-4336\n"
        "1Instituto de Desenvolvimento Sustentável Mamirauá, Tefé, AM, Brasil.\n"
        "2Universidade Federal Rural da Amazônia, Capitão Poço, PA, Brasil.\n"
        "*Corresponding author: karolfr@usal.es\n"
        "https://doi.org/10.1590/1676-0611-BN-2025-1828\n"
        f"Descrição de floresta de {ITALIC_OPEN}Mauritia flexuosa{ITALIC_CLOSE}\n"
        "Resumo: Texto do resumo.\n"
        "Acknowledgments\n"
        "Support from the Mamirauá Institute for Sustainable Development (IDSM).\n"
        "Author Contributions\n"
        "Karoline A. F. Ribeiro: study design\n"
    )
    marked = apply_text_fields({}, text)
    assert marked["categories"] == [
        {"subj_group_type": "heading", "subject": "Article"}
    ]
    assert marked["article_ids"] == [
        {"pub_id_type": "doi", "value": "10.1590/1676-0611-BN-2025-1828"}
    ]
    assert marked["authors"][0]["given_names"] == "Karoline A. F."
    assert marked["authors"][0]["surname"] == "Ribeiro"
    assert marked["authors"][0]["corresp"] is True
    assert marked["authors"][0]["orcid"] == "0000-0001-5931-4336"
    assert marked["authors"][1]["affiliations"] == ["aff1", "aff2"]
    assert marked["author_notes"]["corresp"]["email"] == "karolfr@usal.es"
    assert marked["titles"][1]["kind"] == "alt"
    assert marked["titles"][2]["language"] == "pt"
    assert "IDSM" in marked["funding"]["awards"][0]["funding_source"]
    xml = get_front_xml(marked)
    root = etree.fromstring(xml.encode("utf-8"))
    assert root.find(".//article-title/italic").text == "Mauritia flexuosa"
    assert root.find(".//trans-title/italic").text == "Mauritia flexuosa"
    assert root.find(".//alt-title").text == "Hydro-edaphic effects on buriti forest"
    assert root.find(".//email").text == "karolfr@usal.es"
    assert root.find(".//xref[@ref-type='corresp']").text == "*"
    assert root.find(".//funding-source").text.startswith("Mamirauá Institute")


def test_apply_text_fields_maps_barroalto_credit_roles():
    text = (
        "Title\n"
        "Author Contributions\n"
        "Lina Varejão: conceptualization\n"
        "Pedro Lamego: formal analysis\n"
        "Nara Quitanda: data curation\n"
        "Caio Besouro: investigation\n"
        "Helena Moringa: writing original draft\n"
        "Ivo Candeia: writing review and editing\n"
    )
    authors = [
        {"given_names": "Lina", "surname": "Varejão"},
        {"given_names": "Pedro", "surname": "Lamego"},
        {"given_names": "Nara", "surname": "Quitanda"},
        {"given_names": "Caio", "surname": "Besouro"},
        {"given_names": "Helena", "surname": "Moringa"},
        {"given_names": "Ivo", "surname": "Candeia"},
    ]
    marked = apply_text_fields({"authors": authors}, text)
    xml = get_front_xml(marked)
    root = etree.fromstring(xml.encode("utf-8"))
    roles = [
        contrib.find("role").get("content-type")
        for contrib in root.findall(".//contrib")
    ]
    assert roles == [
        "https://credit.niso.org/contributor-roles/conceptualization/",
        "https://credit.niso.org/contributor-roles/formal-analysis/",
        "https://credit.niso.org/contributor-roles/data-curation/",
        "https://credit.niso.org/contributor-roles/investigation/",
        "https://credit.niso.org/contributor-roles/writing-original-draft/",
        "https://credit.niso.org/contributor-roles/writing-review-editing/",
    ]


def test_apply_text_fields_reads_author_contributions_and_editorial_notes():
    text = (
        "Biota Neotropica\n"
        "Title\n"
        "Associate Editor\n"
        "Alexander Vibrans\n"
        "Author Contributions\n"
        "Karoline A. F. Ribeiro: study design; field data collection; data analysis\n"
        "Leonardo P. Reis: study design; leadership of field expeditions\n"
        "Conflicts of Interest\n"
        "The author(s) declare(s) that they have no conflict of interest.\n"
        "Ethics\n"
        "This study did not involve human beings.\n"
    )
    marked = apply_text_fields(
        {
            "authors": [
                {
                    "given_names": "Karoline A.F.",
                    "surname": "Ribeiro",
                },
                {
                    "given_names": "Leonardo P.",
                    "surname": "Reis",
                },
            ]
        },
        text,
    )
    karoline = marked["authors"][0]
    leonardo = marked["authors"][1]
    assert karoline["roles"] == [
        "study design",
        "field data collection",
        "data analysis",
    ]
    assert leonardo["roles"] == [
        "study design",
        "leadership of field expeditions",
    ]
    fns = marked["author_notes"]["fns"]
    assert fns[0] == {
        "fn_type": "edited-by",
        "label": "Associate Editor",
        "text": "Alexander Vibrans",
    }
    assert fns[1]["fn_type"] == "coi-statement"
    assert "no conflict of interest" in fns[1]["text"]
    assert fns[2]["fn_type"] == "other"
    assert fns[2]["label"] == "Ethics"


def test_apply_text_fields_reads_inline_editor_and_correspondence():
    text = (
        "Title\n"
        "Associate editor: Bruno Araujo: http://orcid.org/0000-0003-0288-0024\n"
        "Correspondence to\n"
        "Belém, PA\n"
        "e-mail: author@example.com\n"
        "Authors' contributions\n"
        "Ana: writing.\n"
    )
    marked = apply_text_fields({}, text)
    assert marked["author_notes"]["corresp"] == "Belém, PA e-mail: author@example.com"
    assert marked["author_notes"]["fns"][0]["fn_type"] == "edited-by"
    assert marked["author_notes"]["fns"][0]["text"].startswith("Bruno Araujo")


def test_apply_text_fields_replaces_invented_corresp_with_source():
    marked = apply_text_fields(
        {"author_notes": {"corresp": "* Correspondence: lina@example.com"}},
        "Title\nCorrespondence to\nBelém, PA\ne-mail: author@example.com\n",
    )
    assert marked["author_notes"]["corresp"] == "Belém, PA e-mail: author@example.com"
    assert "lina@example.com" not in marked["author_notes"]["corresp"]


def test_apply_text_fields_drops_corresp_absent_from_text():
    marked = apply_text_fields(
        {
            "authors": [
                {
                    "given_names": "Lina",
                    "surname": "Varejão",
                    "corresp": True,
                }
            ],
            "author_notes": {"corresp": "Lina Varejão, Rua do Forno 40."},
        },
        "Title\nResumo: Texto do resumo.\n",
    )
    assert "corresp" not in (marked.get("author_notes") or {})
    assert not marked["authors"][0].get("corresp")


def test_apply_text_fields_drops_invented_email_absent_from_text():
    marked = apply_text_fields(
        {
            "authors": [
                {
                    "given_names": "Lina",
                    "surname": "Varejão",
                    "email": "lina@example.com",
                }
            ],
            "affiliations": [
                {
                    "id": "aff1",
                    "orgname": "Instituto",
                    "email": "lina@example.com",
                }
            ],
        },
        "Title\nLina Varejão\n1 Instituto de Cerâmica de Barroalto.\n",
    )
    assert "email" not in marked["authors"][0]
    assert "email" not in marked["affiliations"][0]


def test_apply_text_fields_reads_correspondence_on_same_line():
    text = (
        "Title\n"
        "Correspondência para: Lina Varejão, Rua do Forno 40. "
        "lina.varejao@barroalto.example\n"
        "Resumo: Texto do resumo.\n"
    )
    marked = apply_text_fields({}, text)
    assert "Lina Varejão" in marked["author_notes"]["corresp"]
    assert "lina.varejao@barroalto.example" in marked["author_notes"]["corresp"]


def test_apply_text_fields_reads_abbrev_and_journal_id():
    text = (
        "Ensayos. Revista de la facultad de educación de Albacete\n"
        "https://www.scielo.br/j/ensayos\n"
        "Título abreviado: Ensayos\n"
        "ISSN 0214-4824 (print)\n"
        "ISSN 2171-9098 (online)\n"
    )
    marked = apply_text_fields({}, text)
    journal = marked["journal"]
    assert journal["abbrev_journal_title"] == "Ensayos"
    assert journal["journal_ids"] == [{"type": "publisher-id", "value": "ensayos"}]
    assert journal["journal_title"].startswith("Ensayos. Revista")
    assert journal["issns"] == [
        {"pub_type": "ppub", "value": "0214-4824"},
        {"pub_type": "epub", "value": "2171-9098"},
    ]
    xml = get_front_xml(marked)
    root = etree.fromstring(xml.encode("utf-8"))
    assert root.find(".//abbrev-journal-title").text == "Ensayos"


def test_apply_text_fields_reads_volume_issue_and_pages():
    text = (
        "Title\n"
        "Publisher: Instituto de Cerâmica de Barroalto\n"
        "Volume: 12\n"
        "Número: 1\n"
        "Páginas: 10-28\n"
    )
    marked = apply_text_fields({}, text)
    assert marked["journal"]["publisher_name"] == "Instituto de Cerâmica de Barroalto"
    assert marked["volume"] == "12"
    assert marked["issue"] == "1"
    assert marked["fpage"] == "10"
    assert marked["lpage"] == "28"


def test_get_front_xml_omits_invented_corresp():
    xml = get_front_xml(
        {
            "titles": [{"kind": "main", "text": "Title"}],
            "authors": [
                {
                    "given_names": "Lina",
                    "surname": "Varejão",
                    "affiliations": ["aff1"],
                    "corresp": True,
                    "email": "lina@example.com",
                },
                {
                    "given_names": "Pedro",
                    "surname": "Lamego",
                    "affiliations": ["aff1"],
                },
            ],
            "affiliations": [{"id": "aff1", "label": "1", "orgname": "Instituto"}],
            "author_notes": {
                "corresp": "* Correspondence: lina@example.com",
            },
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    assert root.find(".//corresp") is None
    assert root.find('.//xref[@ref-type="corresp"]') is None
    assert "lina@example.com" not in xml
    assert "Correspondence" not in xml


def test_get_front_xml_renders_structured_author_notes():
    xml = get_front_xml(
        {
            "titles": [{"kind": "main", "text": "Title"}],
            "author_notes": {
                "corresp": "* Corresponding author: ana@example.com",
                "fns": [
                    {
                        "fn_type": "edited-by",
                        "label": "Associate Editor",
                        "text": "Alexander Vibrans",
                    },
                    {
                        "fn_type": "coi-statement",
                        "label": "Conflicts of Interest",
                        "text": "The authors declare no conflict.",
                    },
                ],
            },
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    notes = root.find(".//author-notes")
    assert notes.find("corresp") is None
    assert "ana@example.com" not in xml
    edited = notes.find('fn[@fn-type="edited-by"]')
    assert edited.find("label").text == "Associate Editor"
    assert edited.find("p").text == "Alexander Vibrans"
    coi = notes.find('fn[@fn-type="coi-statement"]')
    assert coi.find("label").text == "Conflicts of Interest"


def test_get_front_xml_omits_fn_without_fn_type():
    xml = get_front_xml(
        {
            "titles": [{"kind": "main", "text": "Title"}],
            "author_notes": {
                "fns": [
                    {"text": "Note without type"},
                    "plain note",
                    {
                        "fn_type": "coi-statement",
                        "text": "No conflict.",
                    },
                ]
            },
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    notes = root.find(".//author-notes")
    assert [fn.get("fn-type") for fn in notes.findall("fn")] == ["coi-statement"]


def test_apply_text_fields_marks_brazil_state_from_city():
    text = (
        "1 Universidade de São Paulo, Faculdade de Economia, São Paulo, Brasil.\n"
        "2 Instituto de Pesquisa Econômica Aplicada, Brasília, Brasil."
    )
    marked = apply_text_fields({}, text)
    affs = marked["affiliations"]
    assert affs[0]["city"] == "São Paulo"
    assert affs[0]["state"] == "SP"
    assert affs[0]["orgdiv1"] == "Faculdade de Economia"
    assert affs[1]["city"] == "Brasília"
    assert affs[1]["state"] == "DF"


def test_apply_text_fields_strips_period_from_award_id():
    text = (
        "Funding\n"
        "This study was supported by CNPq 123456/2024-0 and FAPESP 2024/12345-6."
    )
    marked = apply_text_fields({}, text)
    awards = marked["funding"]["awards"]
    assert {"funding_source": "FAPESP", "award_id": "2024/12345-6"} in awards
    assert {"funding_source": "CNPq", "award_id": "123456/2024-0"} in awards


def test_apply_text_fields_links_numbered_author_to_affiliation():
    text = (
        "Ana Souza 1, https://orcid.org/0000-0002-1825-0097\n"
        "Bruno Lima 2, https://orcid.org/0000-0001-5109-3700\n"
        "1 Universidade de São Paulo, Faculdade de Economia, São Paulo, Brasil.\n"
        "2 Instituto de Pesquisa Econômica Aplicada, Brasília, Brasil.\n"
        "Author contributions\n"
        "Ana Souza: Conceptualization; Writing – original draft\n"
        "Bruno Lima: Formal analysis; Writing – review & editing\n"
    )
    marked = apply_text_fields(
        {
            "authors": [
                {"given_names": "Ana", "surname": "Souza"},
                {"given_names": "Bruno", "surname": "Lima"},
            ]
        },
        text,
    )
    assert marked["authors"][0]["affiliations"] == ["aff1"]
    assert marked["authors"][1]["affiliations"] == ["aff2"]
    assert marked["authors"][0]["roles"] == [
        "Conceptualization",
        "Writing – original draft",
    ]


def test_sample_front_xml_covers_validation_dates_roles_and_funding():
    text = (
        "Revista de Economia Pública\n"
        "ISSN 1234-5678\n"
        "Redistribution, tax sharing and inter-regional spillovers\n"
        "Ana Souza 1, https://orcid.org/0000-0002-1825-0097\n"
        "Bruno Lima 2, https://orcid.org/0000-0001-5109-3700\n"
        "1 Universidade de São Paulo, Faculdade de Economia, São Paulo, Brasil.\n"
        "2 Instituto de Pesquisa Econômica Aplicada, Brasília, Brasil.\n"
        "Received: 12 January 2024.\n"
        "Accepted: 3 June 2024.\n"
        "Published: 15 July 2024.\n"
        "Associate editor: Carla Mendes\n"
        "Funding\n"
        "This study was supported by CNPq 123456/2024-0 and FAPESP 2024/12345-6.\n"
        "Author contributions\n"
        "Ana Souza: Conceptualization; Writing – original draft\n"
        "Bruno Lima: Formal analysis; Writing – review & editing\n"
    )
    marked = apply_text_fields(
        {
            "authors": [
                {"given_names": "Ana", "surname": "Souza"},
                {"given_names": "Bruno", "surname": "Lima"},
            ]
        },
        text,
    )
    xml = get_front_xml(marked)
    root = etree.fromstring(xml.encode("utf-8"))
    pub = root.find(".//pub-date[@date-type='pub']")
    assert pub.get("publication-format") == "electronic"
    assert [child.tag for child in pub] == ["day", "month", "year"]
    assert pub.find("year").text == "2024"
    collection = root.find(".//pub-date[@date-type='collection']")
    assert collection.get("publication-format") == "electronic"
    assert collection.find("year").text == "2024"
    assert root.find(".//history/date[@date-type='received']") is not None
    assert root.find(".//history/date[@date-type='accepted']") is not None
    contribs = root.findall(".//contrib")
    rids = [contrib.find("xref[@ref-type='aff']").get("rid") for contrib in contribs]
    assert rids == ["aff1", "aff2"]
    assert all(contrib.find("role") is not None for contrib in contribs)
    states = [state.text for state in root.findall(".//aff/addr-line/state")]
    assert states == ["SP", "DF"]
    edited = root.find(".//author-notes/fn[@fn-type='edited-by']")
    assert edited.find("p").text == "Carla Mendes"
    award_ids = [node.text for node in root.findall(".//award-id")]
    assert "2024/12345-6" in award_ids
    assert "123456/2024-0" in award_ids


def test_get_front_xml_drops_unknown_affiliation_and_uses_default():
    xml = get_front_xml(
        {
            "titles": [{"kind": "main", "text": "Title"}],
            "authors": [
                {"given_names": "Ana", "surname": "Souza", "affiliations": ["zzz"]}
            ],
            "affiliations": [{"id": "aff1", "label": "1", "orgname": "USP"}],
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    xref = root.find(".//contrib/xref[@ref-type='aff']")
    assert xref.get("rid") == "aff1"


def test_parse_marked_rejects_invalid_json():
    assert parse_marked("{") is None
    assert parse_marked("") is None
    assert parse_marked(None) is None


def test_apply_text_fields_orcid_en_title_state_and_editor():
    text = (
        "Revista X\n"
        "ISSN 9999-0001\n"
        "Title (en): English title here\n"
        "Ana Souza1 https://orcid.org/0000-0001-9999-0013, "
        "Bruno Lima2 https://orcid.org/0000-0001-9999-0021\n"
        "1 Universidade de Sao Paulo, Departamento de Economia, "
        "Grupo de Estudos, Sao Paulo, SP, Brasil.\n"
        "2 Instituto de Pesquisa, Departamento de Dados, "
        "Grupo Beta, Brasilia, DF, Brasil.\n"
        "Associate editor: Rita Fornalha\n"
        "Conflicts of interest\n"
        "No conflict.\n"
    )
    marked = apply_text_fields(
        {
            "authors": [
                {"surname": "Souza", "given_names": "Ana"},
                {"surname": "Lima", "given_names": "Bruno"},
            ],
            "titles": [{"kind": "main", "text": "Titulo PT"}],
        },
        text,
    )
    assert marked["authors"][0]["orcid"] == "0000-0001-9999-0013"
    assert marked["authors"][1]["orcid"] == "0000-0001-9999-0021"
    assert any(
        item.get("kind") == "translated" and item.get("language") == "en"
        for item in marked["titles"]
    )
    assert marked["affiliations"][0]["state"] == "SP"
    assert marked["affiliations"][0]["orgdiv1"] == "Departamento de Economia"
    assert any(fn.get("fn_type") == "edited-by" for fn in marked["author_notes"]["fns"])
    root = etree.fromstring(get_front_xml(marked).encode("utf-8"))
    assert len(root.xpath(".//contrib-id[@contrib-id-type='orcid']")) == 2
    assert root.xpath(".//trans-title-group[@xml:lang='en']/trans-title")
    assert [node.text for node in root.xpath(".//state")] == ["SP", "DF"]


def test_apply_text_fields_spanish_front_matches_ensayos_shape():
    text = (
        "Ensayos. Revista de la facultad de educación de Albacete\n"
        "https://www.scielo.br/j/ensayos\n"
        "Título abreviado: Ensayos\n"
        "https://creativecommons.org/licenses/by-nc/4.0/\n"
        "Este es un artículo publicado en acceso abierto bajo una licencia "
        "Creative Commons\n"
        "Resumen: Texto del resumen.\n"
        "Palabras clave: ciencia; aula\n"
        "Vanessa Ortega-Quevedo https://orcid.org/0000-0002-5742-4678\n"
        "Carmela García-Marigómez https://orcid.org/0000-0002-2642-9265\n"
        "Cristina Gil-Puente https://orcid.org/0000-0001-5794-5564\n"
        "Rui Marqués Vieira https://orcid.org/0000-0003-0610-6896\n"
        "1 Universidad Complutense de Madrid, vanessao@ucm.es\n"
        "CONTRIBUCIONES DE LOS AUTORES: Conceptualización V.O.-Q., C.G.-M., "
        "C.G.-P. y R.V.; metodología, V.O.-Q. y C.G.-M.; resultados, V.O.-Q. y "
        "C.G.-M.; conclusiones, V.O.-Q., C.G.-M., C.G.-P. y R.V.; redacción del "
        "borrador original V.O.-Q. y C.G.-M.; redacción, revisión y edición "
        "V.O.-Q., C.G.-M., C.G.-P. y R.V.; supervisión, C.G.-M., C.G.-P. y R.V.\n"
        "Conflicts of interest\n"
        "CONFLICTO DE INTERESES: no existen conflictos de interés.\n"
        "Ethics\n"
        "INFORMACIÓN DE ASPECTOS ÉTICOS: Se han seguido los criterios éticos.\n"
        "REFERENCIA: Ortega-Quevedo, V. (2026). La opinión.\n"
        "INFORMACIÓN DE LA DISPONIBILIDAD DE LOS DATOS DEL ESTUDIO: Los datos "
        "están disponibles previa solicitud a los autores.\n"
        "FUENTES DE FINANCIACIÓN: este trabajo ha sido financiado por el "
        "Ministerio de Universidades español (FPU17/00184) (FPU 21/04817) y "
        "mediante el proyecto EDU2015-64642-R (MINECO/FEDER).\n"
        "UTILIZACIÓN DE IA GENERATIVA: no se ha utilizado IA generativa.\n"
    )
    marked = apply_text_fields(
        {
            "authors": [
                {
                    "given_names": "Vanessa Ortega-Quevedo",
                    "surname": "Ortega-Quevedo",
                    "orcid": "0000-0002-5742-4678",
                },
                {
                    "given_names": "Carmela García-Marigómez",
                    "surname": "García-Marigómez",
                    "orcid": "0000-0002-2642-9265",
                },
                {
                    "given_names": "Cristina Gil-Puente",
                    "surname": "Gil-Puente",
                    "orcid": "0000-0001-5794-5564",
                },
                {
                    "given_names": "Rui Marqués Vieira",
                    "surname": "Marqués Vieira",
                    "orcid": "0000-0003-0610-6896",
                },
            ]
        },
        text,
    )
    assert marked["authors"][0]["given_names"] == "Vanessa"
    assert marked["authors"][3]["given_names"] == "Rui"
    assert marked["affiliations"][0]["email"] == "vanessao@ucm.es"
    assert "city" not in marked["affiliations"][0]
    assert marked["abstracts"][0]["title"] == "Resumen"
    assert marked["permissions"]["license_href"] == (
        "https://creativecommons.org/licenses/by-nc/4.0/"
    )
    assert marked["permissions"]["license_lang"] == "es"
    award = marked["funding"]["awards"][0]
    assert award["funding_source"] == "Ministerio de Universidades español"
    assert award["award_ids"] == [
        "(FPU17/00184) (FPU 21/04817)",
        "EDU2015-64642-R (MINECO/FEDER)",
    ]
    vanessa = marked["authors"][0]["roles"]
    assert vanessa[0] == {"text": "Conceptualización", "slug": "conceptualization"}
    assert {"text": "Resultados", "slug": "validation"} in vanessa
    assert all(role["text"] != "Conclusiones" for role in vanessa)
    rui = marked["authors"][3]["roles"]
    assert [role["slug"] for role in rui] == [
        "conceptualization",
        "writing-review-editing",
        "supervision",
    ]
    fns = marked["author_notes"]["fns"]
    by_type = {}
    for fn in fns:
        by_type.setdefault(fn["fn_type"], []).append(fn)
    assert by_type["con"][0]["heading"] == "CONTRIBUCIONES DE LOS AUTORES:"
    assert "label" not in by_type["con"][0]
    assert by_type["conflict"][0]["text"].startswith("no existen")
    assert "Conflicts of Interest" not in str(by_type["conflict"][0])
    ethics = next(fn for fn in fns if fn.get("label") == "2")
    assert ethics["specific_use"] == "back"
    assert ethics["fn_type"] == "other"
    referencia = next(fn for fn in fns if fn.get("label") == "0")
    assert referencia["specific_use"] == "back"
    funding_fn = next(fn for fn in fns if fn["fn_type"] == "financial-disclosure")
    assert "label" not in funding_fn
    ai = next(fn for fn in fns if fn.get("label") == "6")
    assert ai["heading"].startswith("UTILIZACIÓN DE IA")
    xml = get_front_xml(marked)
    root = etree.fromstring(xml.encode("utf-8"))
    assert root.find(".//given-names").text == "Vanessa"
    assert root.find(".//aff/email").text == "vanessao@ucm.es"
    assert root.find(".//aff/addr-line") is None
    bold = root.find(".//author-notes/fn[@fn-type='con']/p/bold")
    assert bold.text == "CONTRIBUCIONES DE LOS AUTORES:"
    role = root.find(".//contrib/role")
    assert role.text == "Conceptualización"
    assert role.get("content-type").endswith("/conceptualization/")
    award_ids = root.findall(".//award-id")
    assert [node.text for node in award_ids] == [
        "(FPU17/00184) (FPU 21/04817)",
        "EDU2015-64642-R (MINECO/FEDER)",
    ]


def test_apply_text_fields_reads_variant_note_labels():
    text = (
        "https://creativecommons.org/licenses/by-nc/4.0/\n"
        "Este es un artículo publicado en acceso abierto bajo una licencia "
        "Creative Commons\n"
        "Información de la disponibilidad de datos de estudio: no están "
        "disponibles\n"
        "Aspectos éticos. No aplica.\n"
        "Contribuciones de las autoras: L.S.F.: Conceptualización\n"
        "Conflict of interest: There are no conflicts of interest.\n"
        "Funding sources: University of Valencia\n"
        "Use of generative AI: No AI has been used.\n"
        "REFERENCIA: Autor (2026). Título.\n"
        "Recibido: 01/01/2026\n"
    )
    marked = apply_text_fields({}, text)
    fns = marked["author_notes"]["fns"]
    assert [(fn["fn_type"], fn.get("label")) for fn in fns] == [
        ("other", "1"),
        ("other", "2"),
        ("con", None),
        ("conflict", None),
        ("financial-disclosure", None),
        ("other", "6"),
        ("other", "0"),
    ]
    assert fns[1]["text"] == "No aplica."
    assert marked["permissions"]["license_lang"] == "es"
