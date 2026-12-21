import json
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, TestCase
from lxml import etree

from body.exceptions import BodyLlamaDisabledError, BodyLlamaUnavailableError
from body.simple_data_utils import (
    build_simple_marked,
    get_simple_body_xml,
    normalize_doi,
    normalize_related_articles,
    parse_simple_outline,
    resolve_simple_body_result,
    trim_to_body_start,
)
from body.simple_marking import mark_simple_body
from body.simple_prompts import MESSAGES, RESPONSE_FORMAT
from body.utils import NESTED_HEADING_MARK

ERRATUM = "\n".join(
    [
        "ERRATA",
        'No artigo "Carbono do solo em pastagens amazônicas", '
        "DOI: https://doi.org/10.1590/0100-204X2024v59e03512, publicado em "
        "Pesq. Agropec. Bras. 2024;59:e03512, na página 4:",
        'Onde se lê: "Tabela 2"',
        'Leia-se: "Tabela 3"',
    ]
)

EDITORIAL = "\n".join(
    [
        "Trinta anos de saúde coletiva",
        "Maria Silva",
        "A revista completa trinta anos de publicação contínua.",
        "Neste número reunimos textos sobre a trajetória do periódico.",
        "Perspectivas",
        "Os próximos anos trazem a ciência aberta como desafio.",
        "Agradecimentos",
        "Agradecemos aos pareceristas.",
    ]
)


def llm_output(payload, done_reason="stop"):
    content = payload if isinstance(payload, str) else json.dumps(payload)
    return {
        "done_reason": done_reason,
        "choices": [{"message": {"content": content}}],
    }


class SimplePromptTests(SimpleTestCase):
    def test_prompt_asks_for_outline_keys_only(self):
        system = MESSAGES[0]["content"]
        for key in ("body_start", "sections", "related_articles"):
            self.assertIn(key, system)
        self.assertEqual(RESPONSE_FORMAT, {"type": "json_object"})

    def test_example_answer_is_valid_json(self):
        parsed = json.loads(MESSAGES[-1]["content"])
        self.assertEqual(parsed["sections"], [])
        self.assertTrue(parsed["related_articles"][0]["doi"].startswith("10.1590/"))


class MarkSimpleBodyTests(SimpleTestCase):
    @patch("body.simple_marking.get_provider")
    def test_returns_model_content(self, get_provider):
        get_provider.return_value.run.return_value = llm_output({"sections": []})
        self.assertEqual(mark_simple_body("texto"), '{"sections": []}')
        _messages, _format = get_provider.call_args.args
        self.assertIs(_messages, MESSAGES)

    @patch("body.simple_marking.get_provider")
    def test_truncated_answer_is_discarded(self, get_provider):
        get_provider.return_value.run.return_value = llm_output("{", "length")
        self.assertEqual(mark_simple_body("texto"), "")

    @patch("body.simple_marking.get_provider")
    def test_disabled_provider_error_is_kept(self, get_provider):
        get_provider.return_value.run.side_effect = BodyLlamaDisabledError("off")
        with self.assertRaises(BodyLlamaDisabledError):
            mark_simple_body("texto")

    @patch("body.simple_marking.get_provider")
    def test_unexpected_error_becomes_unavailable(self, get_provider):
        get_provider.return_value.run.side_effect = RuntimeError("boom")
        with self.assertRaises(BodyLlamaUnavailableError):
            mark_simple_body("texto")


class SimpleOutlineHelpersTests(SimpleTestCase):
    def test_parse_outline_accepts_fenced_json(self):
        self.assertEqual(
            parse_simple_outline('```json\n{"sections": []}\n```'), {"sections": []}
        )
        self.assertIsNone(parse_simple_outline("sem json"))
        self.assertIsNone(parse_simple_outline(""))

    def test_normalize_doi(self):
        self.assertEqual(
            normalize_doi("https://doi.org/10.1590/abc.123."), "10.1590/abc.123"
        )
        self.assertEqual(normalize_doi("doi: 10.1590/xyz"), "10.1590/xyz")
        self.assertEqual(normalize_doi("sem doi"), "")

    def test_related_articles_not_in_text_are_dropped(self):
        items = [
            {"doi": "10.1590/0100-204X2024v59e03512", "citation": "Carbono"},
            {"doi": "10.9999/inventado"},
            "10.1590/0100-204X2024v59e03512",
        ]
        self.assertEqual(
            normalize_related_articles(items, ERRATUM),
            [{"doi": "10.1590/0100-204X2024v59e03512", "citation": "Carbono"}],
        )

    def test_trim_to_body_start_drops_title_and_authors(self):
        lines = EDITORIAL.split("\n")
        trimmed = trim_to_body_start(lines, "A revista completa trinta anos")
        self.assertEqual(trimmed[0], lines[2])

    def test_trim_keeps_text_when_anchor_is_missing(self):
        lines = EDITORIAL.split("\n")
        self.assertEqual(trim_to_body_start(lines, "frase ausente do texto"), lines)
        self.assertEqual(trim_to_body_start(lines, ""), lines)


class BuildSimpleMarkedTests(SimpleTestCase):
    def test_text_without_headings_has_one_untitled_section(self):
        marked = build_simple_marked(ERRATUM, {"body_start": "No artigo"})
        self.assertEqual(len(marked["sections"]), 1)
        self.assertEqual(marked["sections"][0]["title"], "")
        self.assertEqual(len(marked["sections"][0]["content"]), 3)

    def test_headings_from_outline_split_sections(self):
        marked = build_simple_marked(
            EDITORIAL,
            {
                "body_start": "A revista completa",
                "sections": [{"title": "Perspectivas"}, {"title": "Agradecimentos"}],
            },
        )
        titles = [section["title"] for section in marked["sections"]]
        self.assertEqual(titles, ["", "Perspectivas", "Agradecimentos"])

    def test_invented_heading_is_ignored(self):
        marked = build_simple_marked(
            EDITORIAL,
            {"body_start": "A revista completa", "sections": ["Introdução"]},
        )
        self.assertEqual([s["title"] for s in marked["sections"]], [""])

    def test_docx_heading_style_opens_a_section(self):
        text = f"Primeiro parágrafo.\n{NESTED_HEADING_MARK}Bloco\nSegundo parágrafo."
        marked = build_simple_marked(text, {})
        self.assertEqual([s["title"] for s in marked["sections"]], ["", "Bloco"])

    def test_required_related_article_falls_back_to_first_doi(self):
        marked = build_simple_marked(ERRATUM, {}, require_related=True)
        self.assertEqual(
            marked["related_articles"], [{"doi": "10.1590/0100-204X2024v59e03512"}]
        )

    def test_no_fallback_when_not_required(self):
        marked = build_simple_marked(ERRATUM, {})
        self.assertEqual(marked["related_articles"], [])


class SimpleBodyXmlTests(SimpleTestCase):
    def test_untitled_text_goes_straight_into_body(self):
        marked = build_simple_marked(ERRATUM, {"body_start": "No artigo"})
        body = etree.fromstring(get_simple_body_xml(marked).encode())
        self.assertEqual([child.tag for child in body], ["p", "p", "p"])
        self.assertIsNone(body.find("sec"))

    def test_sections_have_no_sec_type_and_ack_is_kept(self):
        marked = build_simple_marked(
            EDITORIAL,
            {
                "body_start": "A revista completa",
                "sections": [{"title": "Perspectivas"}, {"title": "Agradecimentos"}],
            },
        )
        body = etree.fromstring(get_simple_body_xml(marked).encode())
        self.assertEqual([child.tag for child in body], ["p", "p", "sec", "ack"])
        sec = body.find("sec")
        self.assertIsNone(sec.get("sec-type"))
        self.assertTrue(sec.get("id"))
        self.assertEqual(sec.findtext("title"), "Perspectivas")


class ResolveSimpleBodyResultTests(SimpleTestCase):
    @patch("body.simple_data_utils.mark_simple_body")
    def test_json_result_keeps_related_articles(self, mark):
        mark.return_value = json.dumps(
            {
                "body_start": "No artigo",
                "sections": [],
                "related_articles": [{"doi": "10.1590/0100-204X2024v59e03512"}],
            }
        )
        data = resolve_simple_body_result(ERRATUM)["data"]
        self.assertEqual(
            data["related_articles"], [{"doi": "10.1590/0100-204X2024v59e03512"}]
        )
        self.assertEqual(data["sections"][0]["title"], "")

    @patch("body.simple_data_utils.mark_simple_body")
    def test_xml_result(self, mark):
        mark.return_value = json.dumps({"body_start": "No artigo"})
        xml = resolve_simple_body_result(ERRATUM, output_type="xml")["data"]
        self.assertTrue(xml.startswith("<body"))
        self.assertIn("Leia-se", xml)

    @patch("body.simple_data_utils.mark_simple_body")
    def test_invalid_outline_still_marks_paragraphs(self, mark):
        mark.return_value = "não é json"
        data = resolve_simple_body_result(EDITORIAL)["data"]
        self.assertEqual(len(data["sections"]), 1)
        self.assertTrue(data["sections"][0]["content"])

    @patch("body.simple_data_utils.mark_simple_body")
    def test_progress_is_reported(self, mark):
        mark.return_value = "{}"
        progress = MagicMock()
        resolve_simple_body_result(ERRATUM, on_progress=progress)
        self.assertEqual([c.args[0] for c in progress.call_args_list], [15, 70, 95])


class MarkSimpleBodyTaskTests(TestCase):
    @patch("body.tasks.resolve_simple_body_result")
    def test_task_forwards_arguments(self, resolve):
        from body.tasks import mark_simple_body_text

        resolve.return_value = {"data": {"sections": []}}
        result = mark_simple_body_text.apply(
            kwargs={"text": ERRATUM, "require_related": True}
        ).get()
        self.assertEqual(result, {"data": {"sections": []}})
        self.assertTrue(resolve.call_args.kwargs["require_related"])
