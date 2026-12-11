import os
import re
import tempfile
import zipfile

from lxml import etree

from core.document_sections import (
    FIGURE_CAPTION_RE,
    HISTORY_LINE_RE,
    PUBLICATION_HISTORY_RE,
    TABLE_CAPTION_RE,
    back_matter_lines,
    front_matter_end_index,
    reference_run_start_index,
)
from front.exceptions import FrontDocxError

BODY_HEADING_RE = re.compile(
    r"^(?:\d+[.\)]\s*)?(?:"
    r"introduction|introdução|introducao|introducción|introduccion|"
    r"methods?|metodologia|metodología|methodology|"
    r"materials?(?:\s+and\s+methods?)?|"
    r"material(?:es)?(?:\s+y\s+métodos)?|"
    r"results?|resultados|"
    r"discussion|discussão|discusion|"
    r"conclus(?:ion|ões|iones)?"
    r")\s*$",
    re.IGNORECASE,
)

ACK_HEADING_RE = re.compile(
    r"^(?:\d+[.\)]\s*)?(?:"
    r"acknowledg(?:e?ments?)?|agradecimentos?|"
    r"funding|financiamento"
    r")\s*:?\s*$",
    re.IGNORECASE,
)

BACK_HEADING_RE = re.compile(
    r"^(?:\d+[.\)]\s*)?(?:"
    r"authors?'?\s+contributions?|"
    r"contribui[cç][aã]o\s+dos\s+autores|"
    r"conflicts?\s+of\s+interest|"
    r"conflitos?\s+de\s+interesses?|"
    r"references|refer[eê]ncias|"
    r"supplementary\s+material|"
    r"material\s+suplementar|"
    r"data\s+availability|"
    r"disponibilidade\s+de\s+dados|"
    r"ethics|associate\s+editor"
    r")\s*:?\s*$",
    re.IGNORECASE,
)

CORRESPONDENCE_HEADING_RE = re.compile(
    r"^(?:\d+[.\)]\s*)?(?:"
    r"correspondence\s+to|"
    r"correspond[eê]ncia(?:\s+(?:para|a))?"
    r")\s*:?\s*(.*)$",
    re.IGNORECASE,
)
ASSOCIATE_EDITOR_INLINE_RE = re.compile(
    r"^associate\s+editor\s*:\s*\S",
    re.IGNORECASE,
)

EDITORIAL_BACK_HEADING_RE = re.compile(
    r"^(?:\d+[.\)]\s*)?(?:"
    r"authors?'?\s+contributions?|"
    r"contribui[cç][aã]o\s+dos\s+autores|"
    r"conflicts?\s+of\s+interest|"
    r"conflitos?\s+de\s+interesses?|"
    r"ethics|associate\s+editor"
    r")\s*:?\s*$",
    re.IGNORECASE,
)

REFERENCE_HEADING_RE = re.compile(
    r"^(?:\d+[.\)]\s*)?(?:references?|referências?|referencias?|"
    r"bibliography|bibliografia)\s*$",
    re.IGNORECASE,
)

EQUATION_LABEL_RE = re.compile(
    r"(?:Equation|Equa[cç][aã]o)\s*(\d+)\s*$",
    re.IGNORECASE,
)
REFERENCE_HEADING_RE = re.compile(
    r"^(?:\d+[.\)]\s*)?(?:references?|referências?|referencias?|"
    r"bibliography|bibliografia)\s*$",
    re.IGNORECASE,
)
COUNTS_STOP_RE = re.compile(
    r"^(?:\d+[.\)]\s*)?(?:"
    r"(?:appendix|apêndice|apendice|anexo|"
    r"supplementary(?:\s+material)?|material\s+suplementar|"
    r"figures?\s+captions?|legendas?(?:\s+d[eao]s?\s+figuras?)?)"
    r"\s*:?\s*$|"
    r"(?:received|recebido|accepted|aceito|"
    r"publicado\s+online|published\s+online)\b"
    r")",
    re.IGNORECASE,
)
NUMBERED_REF_RE = re.compile(r"^(?:<[^>]+>)?(\d+)\s*[\.\)]\s*\S")
NEW_REF_RE = re.compile(
    r"^(?:(?:da|de|do|dos|das|del|van|von)\s+)?[A-ZÀ-Ý]",
)
REF_CONTINUATION_RE = re.compile(r"^(?:https?://|www\.|doi:|10\.\d{4,})")

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
DOCX_NSMAP = {"w": W_NS, "m": M_NS}

_ISSUE_VALUE = r"(?:suppl\.?\s*\d+|suppl\.?|spe\d*|s\d+|\d{1,4})"
_ISSUE_NAME = r"(?:n[uú]mero|n[uú]m\.?|no\.?|nr\.?|n\.º|nº|number|issue|n\.)"
FASCICLE_CITE_RE = re.compile(
    rf"(?<![A-Za-z0-9])(?P<volume>\d{{1,4}})\s*"
    rf"\(\s*(?P<issue>{_ISSUE_VALUE})\s*\)\s*:\s*"
    rf"(?P<loc>[eE]\d{{3,}}|\d{{1,5}}\s*[\-–—]\s*\d{{1,5}})",
    re.IGNORECASE,
)
VOLUME_LABEL_RE = re.compile(
    r"^(?:volumen|volume|vol\.?)\s*[:.]?\s*(?P<volume>\d{1,4})\b(?P<rest>.*)$",
    re.IGNORECASE,
)
ISSUE_LABEL_RE = re.compile(
    rf"^(?:{_ISSUE_NAME})\s*[:.]?\s*(?P<issue>{_ISSUE_VALUE})\s*$",
    re.IGNORECASE,
)
PAGES_LABEL_RE = re.compile(
    r"^(?:p[aá]ginas|pages?|pp\.?|p\.)\s*[:.]?\s*"
    r"(?P<fpage>\d{1,5})\s*[\-–—]\s*(?P<lpage>\d{1,5})\s*$",
    re.IGNORECASE,
)
ISSUE_IN_TEXT_RE = re.compile(
    rf"(?<![A-Za-z])(?:{_ISSUE_NAME})\s*[:.]?\s*(?P<issue>{_ISSUE_VALUE})",
    re.IGNORECASE,
)
PAGES_IN_TEXT_RE = re.compile(
    r"(?<![A-Za-z])(?:p[aá]ginas|pages?|pp\.?|p\.)\s*[:.]?\s*"
    r"(?P<fpage>\d{1,5})\s*[\-–—]\s*(?P<lpage>\d{1,5})",
    re.IGNORECASE,
)

FRONT_CHAR_LIMIT = 12000


def normalize_front_text(value):
    return re.sub(r"\s+", " ", str(value or "").strip().lower())


ITALIC_OPEN = "\ue000"
ITALIC_CLOSE = "\ue001"


def strip_front_markup(value):
    return str(value or "").replace(ITALIC_OPEN, "").replace(ITALIC_CLOSE, "")


def paragraph_text(paragraph):
    parts = []
    italic_open = False
    for run in paragraph.xpath(".//w:r", namespaces=DOCX_NSMAP):
        text = "".join(
            node.text or "" for node in run.xpath(".//w:t", namespaces=DOCX_NSMAP)
        )
        if not text:
            continue
        italic = run.find(f"{{{W_NS}}}rPr/{{{W_NS}}}i")
        italic_val = "1" if italic is None else (italic.get(f"{{{W_NS}}}val") or "1")
        is_italic = italic is not None and italic_val.lower() not in {
            "0",
            "false",
            "off",
        }
        if is_italic and not italic_open:
            parts.append(ITALIC_OPEN)
            italic_open = True
        elif not is_italic and italic_open:
            parts.append(ITALIC_CLOSE)
            italic_open = False
        parts.append(text)
    if italic_open:
        parts.append(ITALIC_CLOSE)
    return "".join(parts).strip()


def read_docx_document(docx_path):
    with zipfile.ZipFile(docx_path) as archive:
        xml_bytes = archive.read("word/document.xml")
        root = etree.fromstring(xml_bytes)
        paragraphs = []
        for name in sorted(archive.namelist()):
            base = name.rsplit("/", 1)[-1]
            if not base.endswith(".xml"):
                continue
            if not (base.startswith("header") or base.startswith("footer")):
                continue
            part = etree.fromstring(archive.read(name))
            for paragraph in part.xpath("//w:p", namespaces=DOCX_NSMAP):
                text = paragraph_text(paragraph)
                plain = strip_front_markup(text)
                if not plain:
                    continue
                if (
                    FASCICLE_CITE_RE.search(plain)
                    or VOLUME_LABEL_RE.match(plain)
                    or ISSUE_LABEL_RE.match(plain)
                    or PAGES_LABEL_RE.match(plain)
                ):
                    paragraphs.append(text)
        for paragraph in root.xpath("//w:p", namespaces=DOCX_NSMAP):
            text = paragraph_text(paragraph)
            if strip_front_markup(text):
                paragraphs.append(text)
    return "\n".join(paragraphs), root


def extract_text_from_docx(docx_path):
    text, _root = read_docx_document(docx_path)
    return text


def document_counts(text, xml_root=None):
    lines = [
        strip_front_markup(line).strip()
        for line in str(text or "").split("\n")
        if line.strip()
    ]
    figures = set()
    tables = set()
    equations = set()
    for line in lines:
        match = FIGURE_CAPTION_RE.match(line)
        if match:
            figures.add(match.group(1))
        match = TABLE_CAPTION_RE.match(line)
        if match:
            tables.add(match.group(1))
        match = EQUATION_LABEL_RE.search(line)
        if match:
            equations.add(match.group(1))
    n_equations = len(equations)
    if n_equations == 0 and xml_root is not None:
        for paragraph in xml_root.xpath("//w:p", namespaces=DOCX_NSMAP):
            if not paragraph.xpath(".//m:oMath", namespaces=DOCX_NSMAP):
                continue
            para_text = "".join(
                node.text or ""
                for node in paragraph.xpath(".//w:t", namespaces=DOCX_NSMAP)
            ).strip()
            if not para_text:
                n_equations += 1
    start = None
    for index, line in enumerate(lines):
        if REFERENCE_HEADING_RE.match(line):
            start = index + 1
            break
    if start is None:
        start = reference_run_start_index(lines)
    n_refs = 0
    if start is not None:
        block = []
        for line in lines[start:]:
            if (
                COUNTS_STOP_RE.match(line)
                or FIGURE_CAPTION_RE.match(line)
                or TABLE_CAPTION_RE.match(line)
                or HISTORY_LINE_RE.match(line)
                or PUBLICATION_HISTORY_RE.match(line)
            ):
                break
            block.append(line)
        numbers = []
        for line in block:
            match = NUMBERED_REF_RE.match(line)
            if match:
                numbers.append(int(match.group(1)))
        if numbers and len(numbers) >= max(3, len(block) // 3):
            n_refs = max(numbers)
        else:
            for line in block:
                if NEW_REF_RE.match(line) and not REF_CONTINUATION_RE.match(line):
                    n_refs += 1
    return {
        "fig_count": str(len(figures)),
        "table_count": str(len(tables)),
        "equation_count": str(n_equations),
        "ref_count": str(n_refs),
    }


def extract_front_section(text):
    if not text:
        return ""
    raw_lines = str(text).split("\n")
    lines = [strip_front_markup(line) for line in raw_lines]
    cut = None
    for index, line in enumerate(lines):
        if BODY_HEADING_RE.match(line.strip()):
            cut = index
            break
    matter_end = None if cut is not None else front_matter_end_index(lines)
    if cut is not None:
        selected = raw_lines[:cut]
    elif matter_end is not None:
        selected = raw_lines[: matter_end + 1]
    else:
        selected = raw_lines
    if cut is not None:
        extras = []
        index = cut
        while index < len(lines):
            stripped = lines[index].strip()
            if ACK_HEADING_RE.match(stripped):
                extras.append(stripped)
                index += 1
                while index < len(lines):
                    nxt = lines[index].strip()
                    if not nxt:
                        index += 1
                        continue
                    if (
                        BODY_HEADING_RE.match(nxt)
                        or BACK_HEADING_RE.match(nxt)
                        or ACK_HEADING_RE.match(nxt)
                        or HISTORY_LINE_RE.match(nxt)
                    ):
                        break
                    extras.append(nxt)
                    index += 1
                continue
            if EDITORIAL_BACK_HEADING_RE.match(stripped):
                extras.append(stripped)
                index += 1
                while index < len(lines):
                    nxt = lines[index].strip()
                    if not nxt:
                        index += 1
                        continue
                    if (
                        EDITORIAL_BACK_HEADING_RE.match(nxt)
                        or REFERENCE_HEADING_RE.match(nxt)
                        or ACK_HEADING_RE.match(nxt)
                        or BACK_HEADING_RE.match(nxt)
                        or HISTORY_LINE_RE.match(nxt)
                        or PUBLICATION_HISTORY_RE.match(nxt)
                        or BODY_HEADING_RE.match(nxt)
                    ):
                        break
                    extras.append(nxt)
                    index += 1
                continue
            if CORRESPONDENCE_HEADING_RE.match(stripped):
                extras.append(stripped)
                index += 1
                while index < len(lines):
                    nxt = lines[index].strip()
                    if not nxt:
                        index += 1
                        continue
                    if (
                        CORRESPONDENCE_HEADING_RE.match(nxt)
                        or EDITORIAL_BACK_HEADING_RE.match(nxt)
                        or REFERENCE_HEADING_RE.match(nxt)
                        or ACK_HEADING_RE.match(nxt)
                        or HISTORY_LINE_RE.match(nxt)
                        or PUBLICATION_HISTORY_RE.match(nxt)
                        or BODY_HEADING_RE.match(nxt)
                        or BACK_HEADING_RE.match(nxt)
                    ):
                        break
                    extras.append(nxt)
                    index += 1
                continue
            if (
                HISTORY_LINE_RE.match(stripped)
                or PUBLICATION_HISTORY_RE.match(stripped)
                or ASSOCIATE_EDITOR_INLINE_RE.match(stripped)
            ):
                extras.append(stripped)
            index += 1
        selected = list(selected) + extras
    elif matter_end is not None:
        ref_start = reference_run_start_index(lines, matter_end + 1)
        move_idx, copy_idx = back_matter_lines(lines, ref_start)
        for index in sorted(set(move_idx) | set(copy_idx)):
            selected.append(lines[index])
        for line in lines[matter_end + 1 :]:
            stripped = line.strip()
            if HISTORY_LINE_RE.match(stripped) or PUBLICATION_HISTORY_RE.match(
                stripped
            ):
                selected.append(stripped)
    result = "\n".join(line.strip() for line in selected if line.strip())
    if cut is None and matter_end is None:
        result = result[:FRONT_CHAR_LIMIT]
    return result


def front_from_docx_upload(uploaded):
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tmp:
            for chunk in uploaded.chunks():
                tmp.write(chunk)
            tmp_path = tmp.name
        text, root = read_docx_document(tmp_path)
    except Exception as exc:
        raise FrontDocxError("Could not read DOCX file") from exc
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)

    front_text = extract_front_section(text)
    if not front_text.strip():
        raise FrontDocxError("No front section found in DOCX")
    return front_text, document_counts(text, root)
