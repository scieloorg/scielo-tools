import pytest
from django.db import IntegrityError
from lxml import etree

from body.data_utils import (
    append_block,
    append_sec,
    get_body_xml,
    is_ack_section,
    math_element,
    parse_marked,
    promote_encoded_formulas,
    resolve_body_result,
)
from body.exceptions import BodyLlamaUnavailableError
from body.models import Body
from body.utils import FORMULA_MARK, body_checksum, normalize_body_text

XLINK_HREF = "{http://www.w3.org/1999/xlink}href"
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
MML = "http://www.w3.org/1998/Math/MathML"


def test_parse_marked_wraps_plain_dict_and_rejects_empty():
    assert parse_marked({"title": "INTRODUÇÃO"}) == {
        "sections": [{"title": "INTRODUÇÃO"}]
    }
    assert parse_marked({}) is None
    assert parse_marked(None) is None
    assert parse_marked("   ") is None


def test_parse_marked_strips_leading_fence():
    marked = parse_marked('```json\n{"sections":[{"title":"MÉTODO"}]}\n```')
    assert marked == {"sections": [{"title": "MÉTODO"}]}
    listed = parse_marked('```\n[{"title":"RESULTADOS"}]\n```')
    assert listed == {"sections": [{"title": "RESULTADOS"}]}


def test_parse_marked_object_and_array_starts():
    assert parse_marked('{"title":"DISCUSSÃO"}') == {
        "sections": [{"title": "DISCUSSÃO"}]
    }
    assert parse_marked('prefix [{"title":"CONCLUSÕES"}]') == {
        "sections": [{"title": "CONCLUSÕES"}]
    }
    assert parse_marked("[1, 2]") == {"sections": [1, 2]}
    assert parse_marked("{}") is None
    decoded = parse_marked('{"sections":[{"title":"INTRO"}]} trailing')
    assert decoded == {"sections": [{"title": "INTRO"}]}
    assert parse_marked("{not json") is None


def test_get_body_xml_rejects_exclusive_piped_sec_type():
    xml = get_body_xml(
        {
            "sections": [
                {
                    "sec_type": "transcript|intro",
                    "title": "Notes",
                    "content": [{"type": "p", "text": "Spoken."}],
                    "sections": [],
                }
            ]
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    assert root.find("sec").get("sec-type") is None


def test_get_body_xml_skips_invalid_xrefs_and_formulas():
    xml = get_body_xml(
        {
            "sections": [
                {
                    "title": "Introduction",
                    "sec_type": "intro",
                    "content": [
                        {
                            "type": "p",
                            "text": "See Figure 1 and skip.",
                            "xrefs": [
                                {"ref_type": "fig", "rid": "f1", "text": ""},
                                {
                                    "ref_type": "unknown",
                                    "rid": "x1",
                                    "text": "Figure 1",
                                },
                                "skip",
                            ],
                            "formulas": [{"id": "", "text": "a"}, "skip"],
                        },
                        {
                            "type": "p",
                            "text": "Smith 2020 and overlap Figure 1.",
                            "xrefs": [
                                {
                                    "ref_type": "bibr",
                                    "rid": "B1",
                                    "text": "Smith 2020",
                                },
                                {
                                    "ref_type": "fig",
                                    "rid": "f1",
                                    "text": "Figure 1",
                                },
                            ],
                        },
                    ],
                    "sections": [],
                }
            ]
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    first = root.findall(".//p")[0]
    assert first.find("xref") is None
    assert first.text == "See  and skip."
    xref = root.find(".//xref[@ref-type='bibr']")
    assert xref.text == "Smith 2020"
    assert xref.find("sup") is None


def test_get_body_xml_inline_formula_and_invalid_mathml():
    xml = get_body_xml(
        {
            "sections": [
                {
                    "title": "Results",
                    "sec_type": "results",
                    "content": [
                        {
                            "type": "p",
                            "text": (
                                f"value {FORMULA_MARK}e4{FORMULA_MARK} "
                                f"and {FORMULA_MARK}e4{FORMULA_MARK}."
                            ),
                            "formulas": [
                                {
                                    "id": "e4",
                                    "mathml": "<not-closed",
                                    "text": "x+y",
                                }
                            ],
                        },
                        {
                            "type": "disp-formula",
                            "mathml": (f'<math xmlns="{MML}"><mi>z</mi></math>'),
                        },
                    ],
                    "sections": [],
                }
            ]
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    inline = root.find(".//inline-formula")
    assert inline.get("id") == "e4"
    assert inline.find("tex-math").text == "x+y"
    assert root.find(f".//{{{MML}}}mi").text == "z"


def test_get_body_xml_list_fig_type_and_table_footnotes():
    xml = get_body_xml(
        {
            "sections": [
                {
                    "title": "Methods",
                    "sec_type": "methods",
                    "content": [
                        {
                            "type": "list",
                            "id": "lst1",
                            "title": "Steps",
                            "list_type": "unknown",
                            "items": [
                                {
                                    "text": "Collect",
                                    "list_type": "bullet",
                                    "items": ["soil", "water"],
                                },
                                "Store",
                            ],
                        },
                        {
                            "type": "fig",
                            "id": "map1",
                            "label": "Map of plots",
                            "fig_type": "map",
                            "alt_text": "Study map",
                        },
                        {
                            "type": "table-wrap",
                            "rows": ["solo"],
                            "footnotes": [
                                {
                                    "id": "TFN-a",
                                    "label": "a",
                                    "text": "Primary source.",
                                },
                                "Secondary note.",
                            ],
                        },
                        "ignored",
                    ],
                    "sections": [
                        {
                            "id": "sec-nested",
                            "title": "Area",
                            "content": [{"type": "p", "text": "North."}],
                            "sections": [],
                        }
                    ],
                }
            ]
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    lst = root.find(".//list")
    assert lst.get("list-type") == "simple"
    assert lst.get("id") == "lst1"
    assert lst.find("title").text == "Steps"
    nested = lst.find(".//list")
    assert nested.get("list-type") == "bullet"
    fig = root.find(".//fig")
    assert fig.get("fig-type") == "map"
    assert fig.find("graphic/alt-text").text == "Study map"
    assert fig.find("graphic").get(XLINK_HREF) == "fig-1.jpg"
    wrap = root.find(".//table-wrap")
    assert wrap.find("caption/title") is not None
    assert wrap.find("caption/title").text in (None, "")
    assert wrap.find("table/tbody/tr/td").text == "solo"
    notes = wrap.findall("table-wrap-foot/fn")
    assert notes[0].get("id") == "TFN-a"
    assert notes[0].find("label").text == "a"
    assert notes[0].find("p").text == "Primary source."
    assert notes[1].find("p").text == "Secondary note."
    assert root.find(".//sec/sec").get("id") == "sec-nested"


def test_get_body_xml_fig_group_media_quote_and_supplement():
    xml = get_body_xml(
        {
            "sections": [
                {
                    "title": "Results",
                    "sec_type": "results",
                    "content": [
                        {
                            "type": "fig-group",
                            "id": "fg1",
                            "figs": [
                                {
                                    "id": "f1",
                                    "label": "Panel",
                                    "language": "en",
                                    "href": "fig-1.jpg",
                                },
                                "skip",
                            ],
                        },
                        {
                            "type": "media",
                            "id": "md1",
                            "mime_type": "video",
                            "mime_subtype": "mp4",
                            "href": "clip.mp4",
                            "label": "Video 1",
                            "caption": "Field clip.",
                        },
                        {
                            "type": "disp-quote",
                            "text": "Quoted sentence.",
                            "attrib": "Author",
                        },
                        {
                            "type": "supplementary-material",
                            "label": "S1",
                            "caption": "Dataset.",
                            "href": "data.pdf",
                            "mime_type": "application",
                            "mime_subtype": "pdf",
                        },
                        {
                            "type": "supplementary-material",
                            "href": "extra.jpg",
                        },
                    ],
                    "sections": [],
                },
                {"title": "", "content": []},
            ]
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    group = root.find(".//fig-group")
    assert group.get("id") == "fg1"
    assert group.find("fig").get(XML_LANG) == "en"
    media = root.find(".//media")
    assert media.get("id") == "md1"
    assert media.get("mimetype") == "video"
    assert media.get("mime-subtype") == "mp4"
    assert media.get(XLINK_HREF) == "clip.mp4"
    assert media.find("label").text == "Video 1"
    quote = root.find(".//disp-quote")
    assert quote.find("p").text == "Quoted sentence."
    assert quote.find("attrib").text == "Author"
    suppl = root.findall(".//supplementary-material")
    assert suppl[0].find("media").get(XLINK_HREF) == "data.pdf"
    graphic = suppl[1].find("graphic")
    assert graphic.get(XLINK_HREF) == "extra.jpg"


def test_append_block_and_sec_ignore_non_dicts():
    parent = etree.Element("sec")
    append_block(parent, "nope", {})
    append_sec(parent, "nope", {}, first_level=True)
    append_sec(parent, {"title": ""}, {}, first_level=True)
    assert list(parent) == []
    assert is_ack_section("Acknowledgments") is False


def test_get_body_xml_infers_remaining_data_availability_uses():
    cases = [
        ("The dataset is not available.", "data-not-available"),
        ("Os dados estão disponíveis no repositório.", "data-available"),
        ("Os dados não estão disponíveis.", "data-available"),
        ("Value is uninformed by the authors.", "uninformed"),
        (
            "Available at https://example.org/data.",
            "data-available",
        ),
    ]
    for text, expected in cases:
        xml = get_body_xml(
            {
                "sections": [
                    {
                        "title": "Data Availability",
                        "sec_type": "data-availability",
                        "content": [
                            "skip",
                            {"type": "p", "text": text},
                        ],
                        "sections": [
                            "skip-child",
                            {
                                "title": "Notes",
                                "content": ["skip-block"],
                                "sections": [],
                            },
                        ],
                    }
                ]
            }
        )
        root = etree.fromstring(xml.encode("utf-8"))
        assert root.find("sec").get("specific-use") == expected


def test_get_body_xml_skips_overlapping_xref_needles():
    xml = get_body_xml(
        {
            "sections": [
                {
                    "title": "Introduction",
                    "sec_type": "intro",
                    "content": [
                        {
                            "type": "p",
                            "text": "See Figure 1 now.",
                            "xrefs": [
                                {
                                    "ref_type": "fig",
                                    "rid": "f1",
                                    "text": "Figure 1",
                                },
                                {
                                    "ref_type": "fig",
                                    "rid": "f1b",
                                    "text": "1",
                                },
                            ],
                        }
                    ],
                    "sections": [],
                }
            ]
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    xrefs = root.findall(".//xref")
    assert len(xrefs) == 1
    assert xrefs[0].get("rid") == "f1"


def test_get_body_xml_transcript_section_uses_tr_id():
    xml = get_body_xml(
        {
            "sections": [
                {
                    "title": "Interview transcript",
                    "sec_type": "transcript",
                    "content": [{"type": "p", "text": "Hello."}],
                    "sections": [],
                }
            ]
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    sec = root.find("sec")
    assert sec.get("sec-type") == "transcript"
    assert sec.get("id") == "TR1"


def test_get_body_xml_strips_parts_on_supplementary_blocks():
    xml = get_body_xml(
        {
            "sections": [
                {
                    "title": "Supplementary Material",
                    "sec_type": "supplementary-material",
                    "content": [
                        {
                            "type": "p",
                            "text": "Figure S1.",
                            "parts": [{"text": "drop"}],
                        }
                    ],
                    "sections": [],
                }
            ]
        }
    )
    root = etree.fromstring(xml.encode("utf-8"))
    assert root.find("sec/p").text == "Figure S1."


def test_math_element_unescapes_and_repairs():
    escaped = math_element(
        f"&lt;math xmlns='{MML}'&gt;&lt;mi&gt;q&lt;/mi&gt;&lt;/math&gt;"
    )
    assert escaped.find(f"{{{MML}}}mi").text == "q"
    repaired = math_element(f"<math xmlns='{MML}'><mo><</mo></math>")
    assert repaired.find(f"{{{MML}}}mo").text == "<"
    assert math_element("") is None
    assert math_element("plain") is None


def test_promote_encoded_formulas_handles_none_and_detached():
    assert promote_encoded_formulas(None) is None
    detached = etree.Element("p")
    detached.text = "no formula"
    assert promote_encoded_formulas(detached) is detached


def test_promote_linear_display_and_inline_tex():
    body = etree.Element("body")
    display = etree.SubElement(body, "p")
    display.text = f"{FORMULA_MARK}x{FORMULA_MARK}e9{FORMULA_MARK}(9){FORMULA_MARK}a+b"
    inline = etree.SubElement(body, "p")
    inline.set("id", "p-inline")
    inline.text = f"see {FORMULA_MARK}i{FORMULA_MARK}e8{FORMULA_MARK}x^2{FORMULA_MARK}."
    repaired = promote_encoded_formulas(body)
    formula = repaired.find("disp-formula")
    assert formula.get("id") == "e9"
    assert formula.find("label").text == "(9)"
    assert formula.find("tex-math").text == "a+b"
    paragraph = repaired.find("p")
    assert paragraph.get("id") == "p-inline"
    assert paragraph.find("inline-formula/tex-math").text == "x^2"


@pytest.mark.django_db
def test_resolve_body_result_invalid_json_raises(monkeypatch):
    monkeypatch.setattr("body.data_utils.mark_body", lambda _text: "not-json")
    with pytest.raises(BodyLlamaUnavailableError, match="invalid JSON"):
        resolve_body_result("Introduction\nUnique invalid json body.")


@pytest.mark.django_db
def test_resolve_body_result_merges_figures_and_progress(monkeypatch):
    monkeypatch.setattr(
        "body.data_utils.mark_body",
        lambda _text: {
            "title": "Introduction",
            "content": [{"type": "p", "text": "See Figure 1."}],
            "figures": "keep-out",
        },
    )
    progress = []
    result = resolve_body_result(
        "Introduction\nSee Figure 1 unique merge.",
        figures=[
            {
                "id": "f1",
                "label": "Figure 1",
                "caption": "Map.",
                "href": "fig-1.jpg",
            },
            "skip",
        ],
        on_progress=progress.append,
        output_type="xml",
    )
    assert progress[:4] == [15, 45, 80, 95]
    assert 'xlink:href="fig-1.jpg"' in result["data"]


@pytest.mark.django_db
def test_resolve_body_result_integrity_error_loads_existing(monkeypatch):
    text = "Introduction\nIntegrity race unique body."
    checksum = body_checksum(normalize_body_text(text))
    Body.objects.create(
        source_text=text,
        marked={"sections": [{"title": "Cached"}]},
        marked_xml="<body/>",
    )
    calls = {"n": 0}
    real_get = Body.objects.get

    def fake_get(checksum=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise Body.DoesNotExist
        return real_get(checksum=checksum)

    def boom(checksum=None, defaults=None):
        raise IntegrityError("duplicate")

    monkeypatch.setattr("body.data_utils.Body.objects.get", fake_get)
    monkeypatch.setattr("body.data_utils.Body.objects.get_or_create", boom)
    monkeypatch.setattr(
        "body.data_utils.mark_body",
        lambda _text: {"sections": [{"title": "Introduction"}]},
    )
    result = resolve_body_result(text)
    assert result["data"]["sections"][0]["title"] == "Cached"
    assert Body.objects.get(checksum=checksum).marked["sections"][0]["title"] == (
        "Cached"
    )


@pytest.mark.django_db
def test_resolve_body_result_refills_empty_marked(monkeypatch):
    text = "Introduction\nEmpty marked unique body."
    Body.objects.create(source_text=text, marked={}, marked_xml="")
    calls = {"n": 0}
    real_get = Body.objects.get

    def fake_get(checksum=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise Body.DoesNotExist
        return real_get(checksum=checksum)

    monkeypatch.setattr("body.data_utils.Body.objects.get", fake_get)
    monkeypatch.setattr(
        "body.data_utils.mark_body",
        lambda _text: {
            "sections": [
                {
                    "title": "Introduction",
                    "content": [{"type": "p", "text": "Filled."}],
                    "sections": [],
                }
            ]
        },
    )
    result = resolve_body_result(text)
    assert result["data"]["sections"][0]["content"][0]["text"] == "Filled."
    stored = Body.objects.get(checksum=body_checksum(normalize_body_text(text)))
    assert stored.marked["sections"][0]["title"] == "Introduction"
