"""Marcação de documentos simples (Grupo B).

O corpo de um documento simples é texto corrido: os parágrafos vão direto
em ``<body>`` e só viram ``<sec>`` quando o texto tem títulos de seção.
O documento que ele corrige, retrata, comenta ou responde sai em
``related_articles`` e vai para ``<related-article>`` na montagem.
"""

import json
import logging
import re

from lxml import etree

from body.data_utils import (
    XLINK_NS,
    append_ack,
    append_block,
    append_sec,
    is_ack_section,
    promote_encoded_formulas,
)
from body.images import attach_figure_hrefs
from body.simple_marking import mark_simple_body
from body.utils import NESTED_HEADING_MARK, apply_body_rules, parse_lines_to_blocks

logger = logging.getLogger(__name__)

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"'<>]+)", re.IGNORECASE)
DOI_PREFIX_RE = re.compile(
    r"^(?:https?://(?:dx\.)?doi\.org/|doi\s*:\s*)", re.IGNORECASE
)
URI_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)
TRAILING_PUNCT = ".,;:)]}"


def _fold(value):
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()


def _clean_line(line):
    text = str(line or "").strip()
    if text.startswith(NESTED_HEADING_MARK):
        return text[len(NESTED_HEADING_MARK) :].strip(), True
    return text, False


def parse_simple_outline(raw):
    if isinstance(raw, dict):
        return raw
    text = str(raw or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```.*$", "", text, flags=re.DOTALL).strip()
    start = text.find("{")
    if start < 0:
        return None
    try:
        parsed, _end = json.JSONDecoder().raw_decode(text[start:])
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


def normalize_doi(value):
    text = DOI_PREFIX_RE.sub("", str(value or "").strip())
    match = DOI_RE.search(text)
    if not match:
        return ""
    return match.group(1).rstrip(TRAILING_PUNCT)


def normalize_related_articles(items, source_text):
    """Mantém só DOIs e URLs que aparecem no texto, sem repetição."""
    folded_source = str(source_text or "").casefold()
    result = []
    seen = set()
    for item in items or []:
        if isinstance(item, str):
            item = {"doi": item}
        if not isinstance(item, dict):
            continue
        doi = normalize_doi(item.get("doi")) or normalize_doi(item.get("uri"))
        uri = ""
        if not doi:
            candidate = str(item.get("uri") or "").strip().rstrip(TRAILING_PUNCT)
            if URI_RE.match(candidate):
                uri = candidate
        key = (doi or uri).casefold()
        if not key or key in seen or key not in folded_source:
            continue
        seen.add(key)
        entry = {"doi": doi} if doi else {"uri": uri}
        citation = str(item.get("citation") or "").strip()
        if citation:
            entry["citation"] = citation
        result.append(entry)
    return result


def first_doi_in_text(source_text):
    for match in DOI_RE.finditer(str(source_text or "")):
        doi = match.group(1).rstrip(TRAILING_PUNCT)
        if doi:
            return doi
    return ""


def trim_to_body_start(lines, body_start):
    """Descarta título, autoria e datas que antecedem o início do texto."""
    anchor = _fold(body_start)[:60]
    if len(anchor) < 8:
        return lines
    for index, line in enumerate(lines):
        folded = _fold(_clean_line(line)[0])
        if folded.startswith(anchor) or anchor in folded:
            return lines[index:]
    return lines


def split_simple_sections(lines, titles):
    """Separa o texto pelos títulos indicados ou marcados por estilo no DOCX.

    O que vem antes do primeiro título fica numa seção sem título, que vira
    parágrafos direto em ``<body>``.
    """
    wanted = {_fold(title) for title in titles if _fold(title)}
    chunks = [{"title": "", "lines": []}]
    for line in lines:
        text, styled_heading = _clean_line(line)
        if not text:
            continue
        if _fold(text) in wanted or styled_heading:
            chunks.append({"title": text, "lines": []})
            continue
        chunks[-1]["lines"].append(text)
    sections = []
    for chunk in chunks:
        if not chunk["title"] and not chunk["lines"]:
            continue
        sections.append(
            {
                "title": chunk["title"],
                "content": parse_lines_to_blocks(chunk["lines"]),
                "sections": [],
            }
        )
    return sections


def build_simple_marked(body_text, outline, require_related=False):
    outline = outline if isinstance(outline, dict) else {}
    lines = [line for line in str(body_text or "").split("\n") if line.strip()]
    lines = trim_to_body_start(lines, outline.get("body_start"))
    titles = []
    for item in outline.get("sections") or []:
        if isinstance(item, dict):
            titles.append(str(item.get("title") or ""))
        elif isinstance(item, str):
            titles.append(item)
    related = normalize_related_articles(outline.get("related_articles"), body_text)
    if require_related and not related:
        doi = first_doi_in_text(body_text)
        if doi:
            related = [{"doi": doi}]
    return {
        "sections": split_simple_sections(lines, titles),
        "related_articles": related,
    }


def get_simple_body_xml(data):
    marked = data if isinstance(data, dict) else {}
    body = etree.Element("body", nsmap={"xlink": XLINK_NS})
    counters = {}
    acks = []
    for section in marked.get("sections") or []:
        if not isinstance(section, dict):
            continue
        if not str(section.get("title") or "").strip():
            for block in section.get("content") or []:
                append_block(body, block, counters)
            continue
        if is_ack_section(section):
            acks.append(section)
            continue
        append_sec(body, section, counters, first_level=False)
    for section in acks:
        append_ack(body, section, counters)
    promote_encoded_formulas(body)
    return etree.tostring(body, pretty_print=True, encoding="unicode")


def resolve_simple_body_result(
    body_text,
    user=None,
    output_type="json",
    language=None,
    tables=None,
    figures=None,
    image_hrefs=None,
    require_related=False,
    on_progress=None,
):
    if on_progress is not None:
        on_progress(15)
    raw = mark_simple_body(body_text)
    outline = parse_simple_outline(raw)
    if outline is None:
        # Sem roteiro válido, o texto ainda sai em parágrafos.
        logger.warning("Simple body Llama invalid JSON (%d chars)", len(raw or ""))
        outline = {}
    if on_progress is not None:
        on_progress(70)
    marked = build_simple_marked(body_text, outline, require_related=require_related)
    if figures:
        marked["figures"] = [item for item in figures if isinstance(item, dict)]
    marked = apply_body_rules(marked, body_text, tables=tables)
    if image_hrefs:
        attach_figure_hrefs(marked, image_hrefs)
    if on_progress is not None:
        on_progress(95)
    if output_type == "xml":
        return {"data": get_simple_body_xml(marked)}
    return {"data": marked}
