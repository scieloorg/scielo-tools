import hashlib
import json
import logging
import re
import unicodedata

from django.db import IntegrityError
from lxml import etree

from core.document_sections import HISTORY_LABEL_RE, PUBLICATION_HISTORY_RE
from front.exceptions import FrontLlamaUnavailableError
from front.marking import mark_front
from front.models import Front
from front.utils import (
    ASSOCIATE_EDITOR_INLINE_RE,
    CORRESPONDENCE_HEADING_RE,
    FASCICLE_CITE_RE,
    ISSUE_IN_TEXT_RE,
    ISSUE_LABEL_RE,
    ITALIC_CLOSE,
    ITALIC_OPEN,
    PAGES_IN_TEXT_RE,
    PAGES_LABEL_RE,
    VOLUME_LABEL_RE,
    normalize_front_text,
    strip_front_markup,
)

logger = logging.getLogger(__name__)

XLINK_NS = "http://www.w3.org/1999/xlink"
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
CC_BY_HREF = "https://creativecommons.org/licenses/by/4.0/"
CC_BY_LICENSE_P = (
    "This is an Open Access article distributed under the terms of the "
    "Creative Commons Attribution License, which permits unrestricted use, "
    "distribution, and reproduction in any medium, provided the original "
    "work is properly cited."
)
CREDIT_URL = "https://credit.niso.org/contributor-roles/{}/"
CREDIT_ROLES = (
    (
        "writing-original-draft",
        "Writing – original draft",
        (
            "writing original draft",
            "writing the original draft",
            "original draft",
            "initial draft",
            "draft preparation",
            "wrote the manuscript",
            "wrote the paper",
            "redacao do manuscrito",
            "redacao original",
            "escrita do manuscrito",
        ),
    ),
    (
        "writing-review-editing",
        "Writing – review & editing",
        (
            "writing review editing",
            "writing review",
            "review and editing",
            "manuscript revision",
            "revision and approval",
            "revisao do manuscrito",
            "revisao e aprovacao",
            "approved the manuscript",
        ),
    ),
    (
        "formal-analysis",
        "Formal analysis",
        (
            "formal analysis",
            "data analysis",
            "statistical analysis",
            "analise formal",
            "analise de dados",
        ),
    ),
    (
        "investigation",
        "Investigation",
        (
            "investigation",
            "data collection",
            "field data",
            "field work",
            "fieldwork",
            "botanical identification",
            "coleta de dados",
            "trabalho de campo",
        ),
    ),
    (
        "methodology",
        "Methodology",
        ("methodology", "metodos", "metodologia"),
    ),
    (
        "conceptualization",
        "Conceptualization",
        (
            "conceptualization",
            "study design",
            "conception",
            "concepcao",
            "desenho do estudo",
        ),
    ),
    (
        "supervision",
        "Supervision",
        ("supervision", "leadership", "supervisao", "lideranca"),
    ),
    (
        "project-administration",
        "Project administration",
        ("project administration", "administracao do projeto"),
    ),
    (
        "funding-acquisition",
        "Funding acquisition",
        ("funding acquisition", "funding", "financiamento"),
    ),
    (
        "data-curation",
        "Data curation",
        ("data curation", "curadoria de dados"),
    ),
    (
        "resources",
        "Resources",
        ("resources", "recursos"),
    ),
    (
        "software",
        "Software",
        ("software",),
    ),
    (
        "validation",
        "Validation",
        ("validation", "validacao"),
    ),
    (
        "visualization",
        "Visualization",
        ("visualization", "visualizacao"),
    ),
)
HISTORY_DATE_TYPES = (
    "received",
    "rev-request",
    "rev-recd",
    "accepted",
    "pub",
)

COUNTRY_CODES = {
    "brasil": "BR",
    "brazil": "BR",
    "argentina": "AR",
    "chile": "CL",
    "colombia": "CO",
    "mexico": "MX",
    "méxico": "MX",
    "peru": "PE",
    "perú": "PE",
    "portugal": "PT",
    "spain": "ES",
    "españa": "ES",
    "espanha": "ES",
    "united states": "US",
    "usa": "US",
    "estados unidos": "US",
    "france": "FR",
    "frança": "FR",
    "francia": "FR",
    "germany": "DE",
    "alemanha": "DE",
    "alemania": "DE",
    "united kingdom": "GB",
    "uk": "GB",
    "reino unido": "GB",
    "italy": "IT",
    "itália": "IT",
    "italia": "IT",
    "canada": "CA",
    "canadá": "CA",
    "uruguay": "UY",
    "uruguai": "UY",
    "paraguay": "PY",
    "paraguai": "PY",
    "bolivia": "BO",
    "bolívia": "BO",
    "ecuador": "EC",
    "equador": "EC",
    "venezuela": "VE",
    "cuba": "CU",
    "costa rica": "CR",
    "pais imaginario": "BR",
    "país imaginário": "BR",
}

BRAZIL_STATE_CODES = {
    "acre": "AC",
    "alagoas": "AL",
    "amapa": "AP",
    "amazonas": "AM",
    "bahia": "BA",
    "ceara": "CE",
    "distrito federal": "DF",
    "espirito santo": "ES",
    "goias": "GO",
    "maranhao": "MA",
    "mato grosso": "MT",
    "mato grosso do sul": "MS",
    "minas gerais": "MG",
    "para": "PA",
    "paraiba": "PB",
    "parana": "PR",
    "pernambuco": "PE",
    "piaui": "PI",
    "rio de janeiro": "RJ",
    "rio grande do norte": "RN",
    "rio grande do sul": "RS",
    "rondonia": "RO",
    "roraima": "RR",
    "santa catarina": "SC",
    "sao paulo": "SP",
    "sergipe": "SE",
    "tocantins": "TO",
}

BRAZIL_CAPITAL_CODES = {
    "rio branco": "AC",
    "maceio": "AL",
    "macapa": "AP",
    "manaus": "AM",
    "salvador": "BA",
    "fortaleza": "CE",
    "brasilia": "DF",
    "vitoria": "ES",
    "goiania": "GO",
    "sao luis": "MA",
    "cuiaba": "MT",
    "campo grande": "MS",
    "belo horizonte": "MG",
    "belem": "PA",
    "joao pessoa": "PB",
    "curitiba": "PR",
    "recife": "PE",
    "teresina": "PI",
    "rio de janeiro": "RJ",
    "natal": "RN",
    "porto alegre": "RS",
    "porto velho": "RO",
    "boa vista": "RR",
    "florianopolis": "SC",
    "sao paulo": "SP",
    "aracaju": "SE",
    "palmas": "TO",
}

MONTH_NAMES = {
    "january": 1,
    "jan": 1,
    "janeiro": 1,
    "enero": 1,
    "ene": 1,
    "janvier": 1,
    "janv": 1,
    "february": 2,
    "feb": 2,
    "fevereiro": 2,
    "fev": 2,
    "febrero": 2,
    "fevrier": 2,
    "fevr": 2,
    "march": 3,
    "mar": 3,
    "marco": 3,
    "marzo": 3,
    "mars": 3,
    "april": 4,
    "apr": 4,
    "abril": 4,
    "abr": 4,
    "avril": 4,
    "avr": 4,
    "may": 5,
    "maio": 5,
    "mai": 5,
    "mayo": 5,
    "june": 6,
    "jun": 6,
    "junho": 6,
    "junio": 6,
    "juin": 6,
    "july": 7,
    "jul": 7,
    "julho": 7,
    "julio": 7,
    "juillet": 7,
    "juil": 7,
    "august": 8,
    "aug": 8,
    "agosto": 8,
    "ago": 8,
    "aout": 8,
    "september": 9,
    "sept": 9,
    "sep": 9,
    "setembro": 9,
    "set": 9,
    "septiembre": 9,
    "setiembre": 9,
    "septembre": 9,
    "october": 10,
    "oct": 10,
    "outubro": 10,
    "out": 10,
    "octubre": 10,
    "octobre": 10,
    "november": 11,
    "nov": 11,
    "novembro": 11,
    "noviembre": 11,
    "novembre": 11,
    "december": 12,
    "dec": 12,
    "dezembro": 12,
    "dez": 12,
    "diciembre": 12,
    "dic": 12,
    "decembre": 12,
}

HISTORY_TYPE_MAP = {
    "received": "received",
    "recebido": "received",
    "recibido": "received",
    "submitted": "received",
    "accepted": "accepted",
    "aceito": "accepted",
    "aceptado": "accepted",
    "aprovado": "accepted",
    "approved": "accepted",
    "revision requested": "rev-request",
    "revisions requested": "rev-request",
    "revisão solicitada": "rev-request",
    "revisões solicitadas": "rev-request",
    "revisión solicitada": "rev-request",
    "revised": "rev-recd",
    "revisado": "rev-recd",
}

_MONTH_ALT = "|".join(sorted(MONTH_NAMES, key=len, reverse=True))
_YMD_RE = re.compile(r"^(\d{4})\s+(\d{1,2})\s+(\d{1,2})")
_DMY_RE = re.compile(r"^(\d{1,2})\s+(\d{1,2})\s+(\d{4})")
_DMY_NAME_RE = re.compile(
    rf"^(?:the\s+)?(\d{{1,2}})\s+(?:(?:de|of)\s+)?({_MONTH_ALT})"
    rf"\s+(?:(?:de|of)\s+)?(\d{{4}})"
)
_MDY_NAME_RE = re.compile(rf"^({_MONTH_ALT})\s+(\d{{1,2}})\s+(\d{{4}})")

ISSN_OR_URL_RE = re.compile(r"^(ISSN\b|https?://|www\.)", re.IGNORECASE)
SKIP_MASTHEAD_LINE_RE = re.compile(
    r"^(?:https?://|www\.|doi\b|issn\b|articles?|artigos?|research|"
    r"original\s+article|short\s+communication|editorial|"
    r"letter\s+to\s+the\s+editor)\s*$",
    re.IGNORECASE,
)
JOURNAL_TRAILER_RE = re.compile(
    r"(?:"
    r"\s+\d+\s*\(\s*(?:\d+|suppl\.?\s*\d+|spe\d*|s\d+)\s*\)\s*:.*"
    r"|,\s*vol(?:ume|\.)?\s*\d+.*"
    r"|\s+vol(?:ume|\.)?\s*\d+.*"
    r"|\s*·\s*\d{4}.*"
    r"|\.\s+\d{4}\s*[;,].*"
    r"|,\s+\d{4}\s*[;,].*"
    r"|\s+\d{4}\s*[;,].*"
    r")$",
    re.IGNORECASE,
)
KEYWORD_LINE_RE = re.compile(
    r"^(?P<label>palavras-chave|palabras\s*clave|key\s*words?|keywords?)"
    r"\s*:?\s*(?P<body>.*)$",
    re.IGNORECASE,
)
ISSN_VALUE_RE = re.compile(r"\bISSN\s*(\d{4}-\d{3}[\dXx])", re.IGNORECASE)
SCIELO_DOI_ISSN_RE = re.compile(r"10\.1590/(\d{4}-\d{4})-", re.IGNORECASE)
ABSTRACT_START_RE = re.compile(
    r"^(abstract|resumo|resumen)\s*:?\s*(.*)$",
    re.IGNORECASE,
)
ABSTRACT_STOP_RE = re.compile(
    r"^(?:acknowledg(?:e?ments?)?|agradecimentos?|received|accepted|"
    r"recebido|aceito|recibido|aceptado|submitted|aprovado|approved|"
    r"revised|revisado)\b",
    re.IGNORECASE,
)
AFF_LINE_RE = re.compile(r"^(\d{1,2})(?!\d)\s*(.+)$")
AFF_HINT_RE = re.compile(
    r"universid|institut|faculd|hospital|centro|college|school|"
    r"laborat|oficina|departamento|dept\.?|museu|n[uú]cleo|"
    r",\s*(brasil|brazil|argentina|chile|portugal|mexico|españa|espanha|"
    r"pa[ií]s\s+imagin[aá]rio)\s*\.?$",
    re.IGNORECASE,
)
PUBLISHER_LINE_RE = re.compile(
    r"^(?:publisher|editora|publicado\s+por)\s*:?\s*(.+)$",
    re.IGNORECASE,
)
ABBREV_LINE_RE = re.compile(
    r"^(?:t[ií]tulo\s+abreviado|abreviatura|abbrev(?:iated)?(?:\s+title)?)"
    r"\s*:\s*(.+)$",
    re.IGNORECASE,
)
VOLUME_LINE_RE = re.compile(r"^volume\s*:?\s*(\d+)\s*$", re.IGNORECASE)
ISSUE_LINE_RE = re.compile(
    r"^(?:n[uú]mero|number|issue|n[uú]m\.?)\s*:?\s*(\S+)\s*$",
    re.IGNORECASE,
)
PAGES_LINE_RE = re.compile(
    r"^(?:p[aá]ginas?|pages?)\s*:?\s*(\d+)\s*[-–—]\s*(\d+)\s*$",
    re.IGNORECASE,
)
EN_TITLE_RE = re.compile(
    r"^(?:title\s*\(\s*en\s*\)|english\s+title|"
    r"t[ií]tulo\s+em\s+ingl[eê]s)\s*:\s*(.+)$",
    re.IGNORECASE,
)
_SUPERSCRIPT_TRANS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
STREET_RE = re.compile(
    r"^(av\.?|avenida|rua|r\.|rod\.?|rodovia|alameda|travessa|km)\b",
    re.IGNORECASE,
)
POSTAL_RE = re.compile(r"^(\d{5}-?\d{3})\s*(.*)$")
ORGDIV_RE = re.compile(
    r"^(laborat|institut|campus|grupo|museu|centro|faculdade|departamento|"
    r"dept\.?|herbário|herbario|escola|n[uú]cleo)\b",
    re.IGNORECASE,
)
ORCID_RE = re.compile(
    r"(?:https?://orcid\.org/)?(\d{4}-\d{4}-\d{4}-\d{3}[\dX])",
    re.IGNORECASE,
)
FUNDING_HEADING_RE = re.compile(
    r"^(?:funding|financiamento|financial support|"
    r"fuentes de financiaci[oó]n|fontes de financiamento)"
    r"\s*:?\s*(.*)$",
    re.IGNORECASE,
)
EMAIL_RE = re.compile(r"^[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}$")
CC_LICENSE_URL_RE = re.compile(
    r"https?://creativecommons\.org/licenses/"
    r"(?P<kind>[a-z0-9-]+)/(?P<version>\d+(?:\.\d+)?)/?",
    re.IGNORECASE,
)
CC_TOKEN_RE = re.compile(
    r"\bCC[\s-]+BY(?:[\s-]+(?:NC[\s-]*SA|NC[\s-]*ND|NC|SA|ND))?\b",
    re.IGNORECASE,
)
LICENSE_P_RE = re.compile(
    r"(?:licencia|licença|license).{0,80}Creative Commons|"
    r"Creative Commons Attribution",
    re.IGNORECASE,
)
INITIAL_TOKEN_RE = re.compile(r"\b[A-Z]\.(?:[A-Z]\.-)?[A-Z]\.")
INITIALS_CREDIT = (
    (
        "writing-original-draft",
        "Redacción - borrador original",
        ("redaccion del borrador original",),
    ),
    (
        "writing-review-editing",
        "Redacción - revisión y edición",
        ("redaccion revision y edicion",),
    ),
    ("validation", "Resultados", ("resultados",)),
    ("methodology", "Metodología", ("metodologia",)),
    ("conceptualization", "Conceptualización", ("conceptualizacion",)),
    ("supervision", "Supervisión", ("supervision",)),
)
INITIALS_CREDIT_SKIP = frozenset({"conclusiones", "conclusao", "conclusoes"})
SPANISH_NOTE_SPECS = (
    (
        "con",
        "author",
        None,
        re.compile(
            r"^(?:contribuciones de l[ao]s autor[ae]s\s*[:.]?\s*"
            r"|authors['’]?\s+contributions\s*[:.]\s+)(.*)$",
            re.IGNORECASE,
        ),
    ),
    (
        "conflict",
        "author",
        None,
        re.compile(
            r"^(?:conflicto de intereses\s*[:.]?\s*"
            r"|conflicts?\s+of\s+interest\s*[:.]\s+)(.*)$",
            re.IGNORECASE,
        ),
    ),
    (
        "other",
        "back",
        "0",
        re.compile(r"^referencia\s*:\s*(.*)$", re.IGNORECASE),
    ),
    (
        "other",
        "back",
        "1",
        re.compile(
            r"^(?:informaci[oó]n de la disponibilidad de (?:los )?datos "
            r"(?:del |de )?estudio\s*[:.]?\s*"
            r"|information on the availability of study data\s*[:.]\s+)(.*)$",
            re.IGNORECASE,
        ),
    ),
    (
        "other",
        "back",
        "2",
        re.compile(
            r"^(?:(?:informaci[oó]n de )?aspectos [eé]ticos\s*[:.]?\s*"
            r"|ethical information\s*[:.]\s+)(.*)$",
            re.IGNORECASE,
        ),
    ),
    (
        "financial-disclosure",
        "back",
        None,
        re.compile(
            r"^(?:fuentes de financiaci[oó]n\s*[:.]?\s*"
            r"|funding sources\s*[:.]\s+)(.*)$",
            re.IGNORECASE,
        ),
    ),
    (
        "other",
        "back",
        "6",
        re.compile(
            r"^(?:utilizaci[oó]n de ia generativa\s*[:.]?\s*"
            r"|use of generative ai\s*[:.]\s+)(.*)$",
            re.IGNORECASE,
        ),
    ),
)
FUNDING_STOP_RE = re.compile(
    r"^(?:competing interests|conflicts? of interest|conflict of interest|"
    r"acknowledg(?:e?ments?)?|agradecimentos?|authors?'?\s+contributions|"
    r"ethics|associate editor|references|refer[eê]ncias)\:?\s*$",
    re.IGNORECASE,
)
FUNDING_INLINE_RE = re.compile(
    r"^(?:this study was supported|financed by|supported by|"
    r"este trabalho foi apoiado|financiado por)\b",
    re.IGNORECASE,
)
SIMPLE_FUNDING_AWARD_RE = re.compile(
    r"\b(FAPESP|CNPq|CAPES|FAPEAM)\s+([\d][\d./-]*)",
    re.IGNORECASE,
)
FUNDING_AWARD_ID_RE = re.compile(
    r"(?:process(?:o|\s+no\.?)?|calls?\s+no\.?|no\.?|grant\s+no\.?)"
    r"\s*([\d]{2,4}/[\d]{4}(?:/[\d]+)?|[\d]{3,}-[\d]{4}-[\d]+|[\d]{3,}/[\d]{4}-[\d]+)",
    re.IGNORECASE,
)
AUTHOR_CONTRIB_HEADING_RE = re.compile(
    r"^(?:authors?'?\s+contributions?|contribui[cç][aã]o\s+dos\s+autores|"
    r"contribuciones\s+de\s+los\s+autores)\s*:?\s*(.*)$",
    re.IGNORECASE,
)
ASSOCIATE_EDITOR_HEADING_RE = re.compile(r"^associate\s+editor\s*:?\s*$", re.IGNORECASE)
COI_HEADING_RE = re.compile(
    r"^(?:conflicts?\s+of\s+interest|conflitos?\s+de\s+interesses?)\s*:?\s*$",
    re.IGNORECASE,
)
ETHICS_HEADING_RE = re.compile(r"^ethics\s*:?\s*$", re.IGNORECASE)
EDITORIAL_SECTION_STOP_RE = re.compile(
    r"^(?:authors?'?\s+contributions?|contribui[cç][aã]o\s+dos\s+autores|"
    r"associate\s+editor|conflicts?\s+of\s+interest|conflitos?\s+de\s+interesses?|"
    r"ethics|references|refer[eê]ncias|bibliography|bibliografia|"
    r"acknowledg(?:e?ments?)?|agradecimentos?|funding|financiamento|"
    r"received|accepted|recebido|aceito)\b",
    re.IGNORECASE,
)
AUTHOR_ROLE_LINE_RE = re.compile(r"^([^:]{3,}):\s*(.+)$")
CATEGORY_LINE_RE = re.compile(
    r"^(?:articles?|artigos?|original\s+articles?|short\s+communications?|"
    r"editorials?|reviews?|letters?(?:\s+to\s+the\s+editor)?|"
    r"comunica[cç][aã]o\s+breve|reseñas?|revis[oõ]es|revis[aã]o)\s*$",
    re.IGNORECASE,
)
SHORT_TITLE_RE = re.compile(
    r"^(?:t[ií]tulo\s+abreviado|t[ií]tulo\s+breve|short\s+title|running\s+title)"
    r"\s*:\s*(?P<text>.+)$",
    re.IGNORECASE,
)
BYLINE_PERSON_RE = re.compile(
    r"^(?P<name>[A-ZÀ-Ý][A-Za-zÀ-ÿ.'’-]*"
    r"(?:\s+[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ.'’-]*)+)"
    r"(?P<aff>\d{1,2}(?:,\d{1,2})*)?"
    r"(?P<star>\*)?$"
)
DOI_IN_TEXT_RE = re.compile(r"\b(10\.\d{4,9}/[^\s<>\"']+)", re.IGNORECASE)
CORRESP_INLINE_RE = re.compile(
    r"^\*?\s*(?P<label>corresponding\s+author|autor(?:a)?\s+correspondente)"
    r"\s*:\s*(?P<rest>.*)$",
    re.IGNORECASE,
)
EMAIL_RE = re.compile(r"[\w.+-]+@[\w.-]+\.\w+")
ACK_FUNDING_RE = re.compile(
    r"^(?:acknowledg(?:e?ments?)?|agradecimentos?)\s*:?\s*$",
    re.IGNORECASE,
)
FUNDING_AGENCY_RE = re.compile(
    r"\((?P<acro>[A-Z][A-Za-z0-9]{1,16}(?:[/-][A-Za-z0-9]{1,16})*)\)"
)
FUNDING_INSTITUTION_RE = re.compile(
    r"\b(?:Institute|Instituto|University|Universidade|Fundação|Fundacao|"
    r"Conselho|Council|Ministry|Ministério|Ministerio)\b",
    re.IGNORECASE,
)
FUNDING_NAME_MIDDLE = {"de", "da", "do", "das", "dos", "del", "of", "for", "the", "and"}
NAME_PARTICLES = frozenset({"de", "da", "do", "dos", "das", "del"})
DOI_PREFIXES = (
    "https://doi.org/",
    "http://doi.org/",
    "https://dx.doi.org/",
    "http://dx.doi.org/",
    "doi:",
)


NULL_TOKENS = {"null", "none", "undefined", "nil", "n/a", "na"}


def _blank(value):
    if value is None:
        return True
    text = str(value).strip()
    return text == "" or text.lower() in NULL_TOKENS


def _text_el(parent, tag, value, attrib=None):
    if _blank(value):
        return None
    element = etree.SubElement(parent, tag, attrib=attrib or {})
    element.text = str(value).strip()
    return element


def _append_mixed(parent, tag, value, attrib=None):
    if _blank(strip_front_markup(value)):
        return None
    element = etree.SubElement(parent, tag, attrib=attrib or {})
    text = str(value).strip()
    if ITALIC_OPEN not in text and ITALIC_CLOSE not in text:
        element.text = text
        return element
    parts = re.split(f"({re.escape(ITALIC_OPEN)}|{re.escape(ITALIC_CLOSE)})", text)
    italic = False
    chunks = []
    current = []
    for part in parts:
        if part == ITALIC_OPEN:
            if current and not italic:
                chunks.append((False, "".join(current)))
            current = []
            italic = True
            continue
        if part == ITALIC_CLOSE:
            if current and italic:
                chunks.append((True, "".join(current)))
            current = []
            italic = False
            continue
        current.append(part)
    if current:
        chunks.append((italic, "".join(current)))
    started = False
    last = None
    for is_italic, chunk in chunks:
        if not chunk:
            continue
        if is_italic:
            last = etree.SubElement(element, "italic")
            last.text = chunk
            started = True
            continue
        if not started:
            element.text = chunk
        elif last is not None:
            last.tail = (last.tail or "") + chunk
        started = True
    return element


def _normalize_orcid(value):
    if _blank(value):
        return ""
    match = ORCID_RE.search(str(value).strip())
    return match.group(1) if match else str(value).strip()


def _fold_name(value):
    text = (
        unicodedata.normalize("NFKD", str(value or ""))
        .encode("ascii", "ignore")
        .decode()
        .lower()
    )
    text = re.sub(r"[^\w\s-]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _given_without_surname(given, surname):
    given_text = str(given or "").strip()
    surname_text = str(surname or "").strip()
    if not given_text or not surname_text:
        return given_text
    given_words = given_text.split()
    surname_words = surname_text.split()
    if len(given_words) <= len(surname_words):
        return given_text
    tail = " ".join(given_words[-len(surname_words) :])
    if _fold_name(tail) == _fold_name(surname_text):
        return " ".join(given_words[: -len(surname_words)]).strip()
    return given_text


def _normalize_doi(value):
    if _blank(value):
        return ""
    text = str(value).strip()
    lower = text.lower()
    for prefix in DOI_PREFIXES:
        if lower.startswith(prefix):
            text = text[len(prefix) :].strip()
            break
    return text.rstrip(".,;:)]}»\"'")


def _country_code(affiliation):
    code = str(affiliation.get("country_code") or "").strip().upper()
    if len(code) == 2:
        return code
    name = str(affiliation.get("country") or "").strip().lower()
    return COUNTRY_CODES.get(name, "")


def _fold_date(value):
    text = (
        unicodedata.normalize("NFKD", str(value or ""))
        .encode("ascii", "ignore")
        .decode()
        .lower()
    )
    text = re.sub(r"(\d+)(?:st|nd|rd|th)\b", r"\1", text)
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _as_int_part(value, lo, hi):
    if _blank(value):
        return None
    text = str(value).strip().strip(".")
    if not re.fullmatch(r"\d{1,4}", text):
        return None
    number = int(text)
    if lo <= number <= hi:
        return number
    return None


def _month_number(value):
    number = _as_int_part(value, 1, 12)
    if number is not None:
        return number
    return MONTH_NAMES.get(_fold_date(value))


def _parse_date_text(value):
    folded = _fold_date(value)
    if not folded:
        return {}
    day_n = None
    month_n = None
    year_n = None
    match = _YMD_RE.match(folded)
    if match:
        year_n = int(match.group(1))
        month_n = int(match.group(2))
        day_n = int(match.group(3))
    if day_n is None:
        match = _DMY_NAME_RE.match(folded)
        if match:
            day_n = int(match.group(1))
            month_n = MONTH_NAMES.get(match.group(2))
            year_n = int(match.group(3))
    if day_n is None:
        match = _MDY_NAME_RE.match(folded)
        if match:
            month_n = MONTH_NAMES.get(match.group(1))
            day_n = int(match.group(2))
            year_n = int(match.group(3))
    if day_n is None:
        match = _DMY_RE.match(folded)
        if match:
            day_n = int(match.group(1))
            month_n = int(match.group(2))
            year_n = int(match.group(3))
    if day_n is None or month_n is None or year_n is None:
        match = re.match(r"^(\d{4})\s+(\d{1,2})$", folded)
        if match:
            month_n = int(match.group(2))
            year_n = int(match.group(1))
            if 1 <= month_n <= 12 and 1000 <= year_n <= 9999:
                return {"month": f"{month_n:02d}", "year": str(year_n)}
        match = re.match(r"^(\d{4})$", folded)
        if match and 1000 <= int(match.group(1)) <= 9999:
            return {"year": match.group(1)}
        return {}
    if month_n > 12 and 1 <= day_n <= 12:
        day_n, month_n = month_n, day_n
    if not (1 <= day_n <= 31 and 1 <= month_n <= 12 and 1000 <= year_n <= 9999):
        return {}
    return {"day": f"{day_n:02d}", "month": f"{month_n:02d}", "year": str(year_n)}


def _date_parts(item):
    if not isinstance(item, dict):
        return {}
    parts = {"season": item.get("season")}
    raw = item.get("date")
    if _blank(raw):
        raw = " ".join(
            str(item.get(key)).strip()
            for key in ("day", "month", "year")
            if not _blank(item.get(key))
        )
    parsed = _parse_date_text(raw) if not _blank(raw) else {}
    if parsed:
        parts.update(parsed)
        return parts
    if not _blank(item.get("year")):
        parts["year"] = str(item.get("year")).strip()
    month_n = _month_number(item.get("month"))
    if month_n:
        parts["month"] = f"{month_n:02d}"
    day_n = _as_int_part(item.get("day"), 1, 31)
    if day_n:
        parts["day"] = f"{day_n:02d}"
    return parts


def _append_date_parts(parent, item):
    parts = _date_parts(item)
    _text_el(parent, "season", parts.get("season"))
    _text_el(parent, "day", parts.get("day"))
    _text_el(parent, "month", parts.get("month"))
    _text_el(parent, "year", parts.get("year"))
    return bool(list(parent))


def _append_abstract(parent, tag, item, with_lang=False):
    if not isinstance(item, dict):
        return
    text = item.get("text")
    sections = item.get("sections") or []
    title = item.get("title")
    if _blank(text) and not sections and _blank(title):
        return
    attrib = {}
    if with_lang and not _blank(item.get("language")):
        attrib["{http://www.w3.org/XML/1998/namespace}lang"] = str(
            item["language"]
        ).strip()
    abstract_type = item.get("abstract_type")
    if abstract_type == "key-points":
        attrib["abstract-type"] = "key-points"
    node = etree.SubElement(parent, tag, attrib=attrib)
    _text_el(node, "title", title)
    if sections:
        for section in sections:
            if not isinstance(section, dict):
                continue
            if _blank(section.get("title")) and _blank(section.get("text")):
                continue
            sec = etree.SubElement(node, "sec")
            _text_el(sec, "title", section.get("title"))
            _append_mixed(sec, "p", section.get("text"))
    elif not _blank(text):
        _append_mixed(node, "p", text)


def parse_marked(choice):
    if isinstance(choice, dict):
        return choice
    if not isinstance(choice, str) or not choice.strip():
        return None
    text = choice.strip()
    text = re.sub(
        r"<think>.*?</think>",
        "",
        text,
        flags=re.DOTALL | re.IGNORECASE,
    ).strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```.*$", "", text, flags=re.DOTALL).strip()
    text = re.sub(r"(\}\]\}){2,}$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    snippet = text[start : end + 1] if start >= 0 and end > start else text
    previous = None
    while previous != snippet:
        previous = snippet
        snippet = re.sub(r",+\s*([}\]])", r"\1", snippet)
        snippet = re.sub(r",+\s*$", "", snippet)
    for candidate in (text, snippet):
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            parsed = None
        try:
            parsed, _ = json.JSONDecoder().raw_decode(candidate)
            if isinstance(parsed, dict):
                return parsed
        except (json.JSONDecodeError, ValueError):
            parsed = None
    return None


def apply_language_fallback(data, language):
    if not isinstance(data, dict) or _blank(language):
        return data if isinstance(data, dict) else {}
    lang = str(language).strip()
    marked = dict(data)
    keywords = []
    for group in marked.get("keywords") or []:
        if not isinstance(group, dict):
            continue
        item = dict(group)
        if _blank(item.get("language")):
            item["language"] = lang
        keywords.append(item)
    if keywords:
        marked["keywords"] = keywords
    return marked


SCIELO_ACRON_RE = re.compile(
    r"scielo\.br/(?:j/)?([a-z0-9]{2,16})\b",
    re.IGNORECASE,
)
_ACRON_SKIP = {"pdf", "journal", "articles", "search", "scielo", "www"}


def journal_acronym_from_text(text):
    for match in SCIELO_ACRON_RE.finditer(str(text or "")):
        token = match.group(1).lower()
        if token not in _ACRON_SKIP:
            return token
    return ""


def apply_text_fields(data, front_text):
    marked = dict(data) if isinstance(data, dict) else {}
    raw_lines = [
        line.strip() for line in str(front_text or "").splitlines() if line.strip()
    ]
    lines = [strip_front_markup(line) for line in raw_lines]
    journal_title = None
    for index, line in enumerate(lines[:8]):
        if SKIP_MASTHEAD_LINE_RE.match(line):
            continue
        stripped = JOURNAL_TRAILER_RE.sub("", line).strip()
        if not stripped:
            continue
        next_line = lines[index + 1] if index + 1 < len(lines) else ""
        if JOURNAL_TRAILER_RE.search(line) or ISSN_OR_URL_RE.match(next_line):
            journal_title = stripped.strip(" .,;")
            break
    if journal_title:
        journal = (
            dict(marked["journal"]) if isinstance(marked.get("journal"), dict) else {}
        )
        journal["journal_title"] = journal_title
        marked["journal"] = journal
    acronym = journal_acronym_from_text(front_text)
    if acronym:
        journal = (
            dict(marked["journal"]) if isinstance(marked.get("journal"), dict) else {}
        )
        journal_ids = [
            item
            for item in (journal.get("journal_ids") or [])
            if isinstance(item, dict)
        ]
        if not any(
            str(item.get("type") or "").strip() == "publisher-id"
            and not _blank(item.get("value"))
            for item in journal_ids
        ):
            journal_ids.append({"type": "publisher-id", "value": acronym})
            journal["journal_ids"] = journal_ids
            marked["journal"] = journal
    fascicle_lines = []
    for line in lines[:40]:
        if ABSTRACT_START_RE.match(line):
            break
        fascicle_lines.append(line)
    fascicle = {}
    for line in fascicle_lines:
        cite = FASCICLE_CITE_RE.search(line)
        if cite:
            if not fascicle.get("cited"):
                fascicle["cited"] = True
                fascicle["volume"] = cite.group("volume")
                fascicle["issue"] = cite.group("issue")
                loc = cite.group("loc")
                if loc[:1].lower() == "e":
                    fascicle["elocation_id"] = "e" + loc[1:]
                    fascicle.pop("fpage", None)
                    fascicle.pop("lpage", None)
                else:
                    fpage, lpage = re.split(r"[-–—]", loc, maxsplit=1)
                    fascicle["fpage"] = fpage.strip()
                    fascicle["lpage"] = lpage.strip()
                    fascicle.pop("elocation_id", None)
            continue
        if fascicle.get("cited"):
            continue
        label = VOLUME_LABEL_RE.match(line)
        if label:
            if "volume" not in fascicle:
                fascicle["volume"] = label.group("volume")
            rest = label.group("rest") or ""
            issue = ISSUE_IN_TEXT_RE.search(rest)
            if issue and "issue" not in fascicle:
                fascicle["issue"] = issue.group("issue")
            pages = PAGES_IN_TEXT_RE.search(rest)
            if pages and "fpage" not in fascicle and "elocation_id" not in fascicle:
                fascicle["fpage"] = pages.group("fpage")
                fascicle["lpage"] = pages.group("lpage")
            continue
        issue_line = ISSUE_LABEL_RE.match(line)
        if issue_line and "issue" not in fascicle:
            fascicle["issue"] = issue_line.group("issue")
            continue
        pages_line = PAGES_LABEL_RE.match(line)
        if pages_line and "fpage" not in fascicle and "elocation_id" not in fascicle:
            fascicle["fpage"] = pages_line.group("fpage")
            fascicle["lpage"] = pages_line.group("lpage")
    fascicle.pop("cited", None)
    if fascicle.get("issue"):
        raw_issue = re.sub(r"\s+", " ", fascicle["issue"]).strip(" .")
        suppl = re.fullmatch(r"suppl\.?\s*(\d+)?", raw_issue, re.IGNORECASE)
        if suppl:
            fascicle["issue"] = (
                "suppl" if not suppl.group(1) else f"suppl {suppl.group(1)}"
            )
        elif re.fullmatch(r"spe\d*", raw_issue, re.IGNORECASE):
            fascicle["issue"] = raw_issue.lower()
        else:
            fascicle["issue"] = raw_issue
    for key in ("volume", "issue", "elocation_id", "fpage", "lpage"):
        if fascicle.get(key):
            marked[key] = fascicle[key]
        else:
            marked.pop(key, None)
    if marked.get("elocation_id"):
        marked.pop("fpage", None)
        marked.pop("lpage", None)
    elif marked.get("fpage"):
        marked.pop("elocation_id", None)
    groups = []
    for line in lines:
        match = KEYWORD_LINE_RE.match(line)
        if not match:
            continue
        body = match.group("body").strip().strip(".")
        if not body:
            continue
        parts = body.split(";") if ";" in body else body.split(",")
        words = [part.strip().strip(".") for part in parts if part.strip().strip(".")]
        if not words:
            continue
        label = re.sub(r"\s+", " ", match.group("label")).strip()
        lower = label.lower()
        if lower.startswith("palavra"):
            language = "pt"
            title = "Palavras-chave"
        elif lower.startswith("palabra"):
            language = "es"
            title = "Palabras clave"
        else:
            language = "en"
            title = "Keywords"
        groups.append({"language": language, "title": title, "keywords": words})
    if groups:
        marked["keywords"] = groups
    category_label = None
    for line in lines[:15]:
        if CATEGORY_LINE_RE.match(line):
            folded = re.sub(r"\s+", " ", line).strip().lower()
            if folded in {"article", "articles"}:
                category_label = "Article"
            elif folded in {"artigo", "artigos"}:
                category_label = "Artigo"
            else:
                small = {"to", "the", "de", "da", "do", "del"}
                category_label = " ".join(
                    word if word.lower() in small else word.capitalize()
                    for word in line.split()
                )
            break
    if category_label:
        marked["categories"] = [
            {"subj_group_type": "heading", "subject": category_label}
        ]
    else:
        marked.pop("categories", None)
    source_titles = []
    short_title = None
    for index, line in enumerate(lines[:30]):
        short = SHORT_TITLE_RE.match(line)
        if not short:
            continue
        raw_short = SHORT_TITLE_RE.match(raw_lines[index])
        short_text = raw_short.group("text") if raw_short else short.group("text")
        short_title = short_text.strip()
        break
    main_index = None
    for index, line in enumerate(lines[:15]):
        if not CATEGORY_LINE_RE.match(line):
            continue
        for follow in range(index + 1, min(len(lines), index + 6)):
            candidate = lines[follow]
            if (
                not candidate
                or len(candidate) < 12
                or SHORT_TITLE_RE.match(candidate)
                or ABSTRACT_START_RE.match(candidate)
                or KEYWORD_LINE_RE.match(candidate)
                or ISSN_OR_URL_RE.match(candidate)
                or candidate.lower().startswith("lista de autor")
                or AFF_LINE_RE.match(candidate)
                or CORRESP_INLINE_RE.match(candidate)
                or DOI_IN_TEXT_RE.search(candidate)
            ):
                continue
            main_index = follow
            break
        break
    if main_index is not None:
        source_titles.append({"kind": "main", "text": raw_lines[main_index].strip()})
    if short_title:
        source_titles.append({"kind": "alt", "text": short_title})
    for index, line in enumerate(lines):
        translated = re.match(r"^(resumo|resumen)\b", line, re.IGNORECASE)
        if not translated:
            continue
        previous = index - 1
        while previous >= 0 and not lines[previous].strip():
            previous -= 1
        if previous < 0 or previous == main_index:
            break
        candidate = lines[previous]
        if (
            len(candidate) < 12
            or SHORT_TITLE_RE.match(candidate)
            or KEYWORD_LINE_RE.match(candidate)
            or ABSTRACT_START_RE.match(candidate)
            or CATEGORY_LINE_RE.match(candidate)
        ):
            break
        language = "pt" if translated.group(1).lower() == "resumo" else "es"
        source_titles.append(
            {
                "kind": "translated",
                "language": language,
                "text": raw_lines[previous].strip(),
            }
        )
        break
    if source_titles:
        marked["titles"] = source_titles
    found_dois = []
    doi_text = "\n".join(lines)
    for match in DOI_IN_TEXT_RE.finditer(doi_text):
        value = _normalize_doi(match.group(1))
        if value and value not in found_dois:
            found_dois.append(value)
    article_ids = []
    for item in marked.get("article_ids") or []:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("pub_id_type") or "").strip()
        value = str(item.get("value") or "").strip()
        if kind == "doi" or not value or value not in doi_text:
            continue
        article_ids.append(item)
    for value in found_dois:
        article_ids.append({"pub_id_type": "doi", "value": value})
    if article_ids:
        marked["article_ids"] = article_ids
    else:
        marked.pop("article_ids", None)
    byline_authors = []
    for line in lines:
        parts = [
            part.strip(" .")
            for part in re.split(r"\s*(?:,|&)\s+|\s+\band\b\s+", line)
            if part.strip(" .")
        ]
        persons = []
        for part in parts:
            person = BYLINE_PERSON_RE.match(part)
            if not person:
                persons = []
                break
            persons.append(person)
        if len(persons) < 2 or not any(person.group("aff") for person in persons):
            continue
        for person in persons:
            tokens = person.group("name").split()
            item = {
                "contrib_type": "author",
                "given_names": " ".join(tokens[:-1]),
                "surname": tokens[-1],
            }
            if person.group("aff"):
                item["affiliations"] = [
                    f"aff{label}" for label in person.group("aff").split(",")
                ]
            if person.group("star"):
                item["corresp"] = True
            byline_authors.append(item)
        break
    if byline_authors:
        marked["authors"] = byline_authors
    authors = [
        dict(item) for item in (marked.get("authors") or []) if isinstance(item, dict)
    ]
    if authors:
        for author in authors:
            author["given_names"] = _given_without_surname(
                author.get("given_names"), author.get("surname")
            )
        pairs = []
        for line in lines:
            normalized_line = line.translate(_SUPERSCRIPT_TRANS)
            matches = list(ORCID_RE.finditer(normalized_line))
            for index, match in enumerate(matches):
                start = 0 if index == 0 else matches[index - 1].end()
                pairs.append(
                    (
                        _fold_name(normalized_line[start : match.start()]),
                        match.group(1),
                    )
                )
        used = set()
        filled = []
        for author in authors:
            current = _normalize_orcid(author.get("orcid"))
            if current:
                author["orcid"] = current
                used.add(current)
                filled.append(author)
                continue
            surname = _fold_name(author.get("surname")).strip()
            given = _fold_name(author.get("given_names"))
            best = None
            best_score = 0
            if surname:
                surname_re = re.compile(
                    r"(?<!\w)" + re.escape(surname) + r"\d{0,2}(?!\w)"
                )
                given_tokens = [
                    tok
                    for tok in re.findall(r"[a-z]+", given)
                    if tok not in {"de", "da", "do", "dos", "das", "del"}
                ]
                for folded, orcid in pairs:
                    if orcid in used or not surname_re.search(folded):
                        continue
                    score = 1 + sum(
                        1
                        for tok in given_tokens
                        if re.search(r"(?<!\w)" + re.escape(tok) + r"(?!\w)", folded)
                    )
                    if score > best_score:
                        best_score = score
                        best = orcid
            if best:
                author["orcid"] = best
                used.add(best)
            filled.append(author)
        marked["authors"] = filled
    source_issns = []
    seen_issn = set()
    for line in lines:
        match = ISSN_VALUE_RE.search(line)
        if not match:
            continue
        issn_value = match.group(1).upper()
        if issn_value in seen_issn:
            continue
        seen_issn.add(issn_value)
        folded = line.lower()
        if re.search(r"print|impresso|printed|ppub", folded):
            pub_type = "ppub"
        elif re.search(r"online|eletr[oô]nico|on-line|epub", folded):
            pub_type = "epub"
        else:
            pub_type = "epub"
        source_issns.append({"pub_type": pub_type, "value": issn_value})
    if not source_issns:
        match = SCIELO_DOI_ISSN_RE.search(" ".join(lines))
        if match:
            source_issns.append({"pub_type": "epub", "value": match.group(1)})
    journal = dict(marked["journal"]) if isinstance(marked.get("journal"), dict) else {}
    if source_issns:
        journal["issns"] = source_issns
        marked["journal"] = journal
    elif "issns" in journal:
        journal.pop("issns")
        if journal:
            marked["journal"] = journal
        else:
            marked.pop("journal", None)
    raw_abstracts = []
    index = 0
    while index < len(lines):
        match = ABSTRACT_START_RE.match(lines[index])
        if not match:
            index += 1
            continue
        label = match.group(1).strip().lower()
        chunks = []
        body = match.group(2).strip()
        if body:
            raw_body = re.sub(
                rf"^(?:{re.escape(ITALIC_OPEN)})?(?:abstract|resumo|resumen)"
                rf"(?:{re.escape(ITALIC_CLOSE)})?\s*:?\s*",
                "",
                raw_lines[index],
                count=1,
                flags=re.IGNORECASE,
            )
            chunks.append(raw_body.strip())
        index += 1
        while index < len(lines):
            nxt = lines[index]
            if (
                ABSTRACT_START_RE.match(nxt)
                or KEYWORD_LINE_RE.match(nxt)
                or ABSTRACT_STOP_RE.match(nxt)
            ):
                break
            chunks.append(raw_lines[index])
            index += 1
        text = " ".join(chunks).strip()
        if not text:
            continue
        raw_abstracts.append({"label": label, "text": text})
    has_resumo = any(item["label"] == "resumo" for item in raw_abstracts)
    has_resumen = any(item["label"] == "resumen" for item in raw_abstracts)
    abstracts = []
    for item in raw_abstracts:
        label = item["label"]
        text = item["text"]
        if label == "resumo":
            abstracts.append({"kind": "main", "title": "Resumo", "text": text})
        elif label == "resumen":
            if has_resumo:
                abstracts.append(
                    {
                        "kind": "translated",
                        "language": "es",
                        "title": "Resumen",
                        "text": text,
                    }
                )
            else:
                abstracts.append({"kind": "main", "title": "Resumen", "text": text})
        elif label == "abstract":
            if has_resumo or has_resumen:
                abstracts.append(
                    {
                        "kind": "translated",
                        "language": "en",
                        "title": "Abstract",
                        "text": text,
                    }
                )
            else:
                abstracts.append({"kind": "main", "title": "Abstract", "text": text})
    if abstracts:
        marked["abstracts"] = abstracts
    for line in lines:
        match = EN_TITLE_RE.match(line)
        if not match:
            continue
        en_title = match.group(1).strip().rstrip(".")
        if _blank(en_title):
            continue
        titles = [
            dict(item)
            for item in (marked.get("titles") or [])
            if isinstance(item, dict)
        ]
        titles = [
            item
            for item in titles
            if not (
                item.get("kind") == "translated"
                and str(item.get("language") or "").strip().lower() == "en"
            )
        ]
        titles.append({"kind": "translated", "language": "en", "text": en_title})
        marked["titles"] = titles
        break
    affiliations = []
    for line in lines:
        normalized_line = line.translate(_SUPERSCRIPT_TRANS)
        match = AFF_LINE_RE.match(normalized_line)
        if not match or "orcid" in normalized_line.lower():
            continue
        original = match.group(2).strip().rstrip(".")
        if not AFF_HINT_RE.search(original):
            continue
        label = match.group(1)
        parts = [part.strip() for part in original.split(",") if part.strip()]
        if not parts:
            continue
        orgname = parts[0]
        rest = parts[1:]
        email = None
        kept_rest = []
        for part in rest:
            token = part.strip().rstrip(".")
            if EMAIL_RE.match(token):
                if not email:
                    email = token
                continue
            kept_rest.append(part)
        rest = kept_rest
        country = None
        state = None
        city = None
        postal_code = None
        if rest:
            tail = rest[-1].rstrip(".").lower()
            if tail in COUNTRY_CODES:
                country = rest.pop().rstrip(".")
        if rest and re.fullmatch(r"[A-Z]{2}", rest[-1].rstrip(".")):
            state = rest.pop().rstrip(".")
        while rest:
            part = rest[-1]
            postal_match = POSTAL_RE.match(part)
            if postal_match:
                postal_code = postal_match.group(1)
                leftover = postal_match.group(2).strip().rstrip(".")
                if leftover and not city:
                    city = leftover
                rest.pop()
                continue
            if STREET_RE.match(part) or re.fullmatch(r"\d+", part):
                rest.pop()
                continue
            if not city and not ORGDIV_RE.match(part):
                city = part.rstrip(".")
                rest.pop()
                continue
            break
        orgdivs = [
            part.rstrip(".")
            for part in rest
            if not STREET_RE.match(part) and not re.fullmatch(r"\d+", part)
        ]
        item = {
            "id": f"aff{label}",
            "label": label,
            "original": original,
            "orgname": orgname,
        }
        if email:
            item["email"] = email
        if orgdivs:
            item["orgdiv1"] = orgdivs[0]
        if len(orgdivs) > 1:
            item["orgdiv2"] = orgdivs[1]
        if city:
            item["city"] = city
        if postal_code:
            item["postal_code"] = postal_code
        if country:
            item["country"] = country
            item["country_code"] = COUNTRY_CODES.get(country.lower(), "")
        if not state and city and item.get("country_code") == "BR":
            folded_city = _fold_name(city).strip()
            state = BRAZIL_STATE_CODES.get(folded_city) or BRAZIL_CAPITAL_CODES.get(
                folded_city
            )
        if state:
            item["state"] = state
        affiliations.append(item)
    if affiliations:
        marked["affiliations"] = affiliations
        label_to_id = {
            str(item["label"]): item["id"] for item in affiliations if item.get("label")
        }
        authors = [
            dict(item)
            for item in (marked.get("authors") or [])
            if isinstance(item, dict)
        ]
        if authors and label_to_id:
            linked_authors = []
            for author in authors:
                item = dict(author)
                surname = _fold_name(item.get("surname")).strip()
                found = []
                if surname:
                    surname_re = re.compile(r"(?<!\w)" + re.escape(surname) + r"(?!\w)")
                    for line in lines:
                        normalized_line = line.translate(_SUPERSCRIPT_TRANS)
                        if not surname_re.search(_fold_name(normalized_line)):
                            continue
                        cleaned = ORCID_RE.sub(" ", normalized_line)
                        for number in re.findall(r"(?<!\d)(\d{1,2})(?!\d)", cleaned):
                            aff_id = label_to_id.get(number)
                            if aff_id and aff_id not in found:
                                found.append(aff_id)
                if found:
                    item["affiliations"] = found
                linked_authors.append(item)
            marked["authors"] = linked_authors
    history = []
    seen = set()
    history_text = "\n".join(lines)
    for match in HISTORY_LABEL_RE.finditer(history_text):
        date_type = HISTORY_TYPE_MAP.get(match.group("label").lower())
        if not date_type or date_type in seen:
            continue
        parsed = _parse_date_text(history_text[match.end() : match.end() + 80])
        if _blank(parsed.get("year")):
            continue
        history.append({"type": date_type, **parsed})
        seen.add(date_type)
    for match in PUBLICATION_HISTORY_RE.finditer(history_text):
        if "pub" in seen:
            continue
        parsed = _parse_date_text(history_text[match.end() : match.end() + 80])
        if (
            _blank(parsed.get("year"))
            or _blank(parsed.get("month"))
            or _blank(parsed.get("day"))
        ):
            continue
        history.append({"type": "pub", **parsed})
        seen.add("pub")
    if history:
        marked["history"] = history
        for item in history:
            if str(item.get("type")).strip() != "pub":
                continue
            if (
                _blank(item.get("day"))
                or _blank(item.get("month"))
                or _blank(item.get("year"))
            ):
                continue
            pub_dates = [
                entry
                for entry in (marked.get("pub_dates") or [])
                if isinstance(entry, dict)
            ]
            have_pub = any(
                str(entry.get("type")).strip() == "pub" for entry in pub_dates
            )
            if not have_pub:
                pub_dates.append(
                    {
                        "type": "pub",
                        "day": item["day"],
                        "month": item["month"],
                        "year": item["year"],
                    }
                )
                marked["pub_dates"] = pub_dates
            break
    funding_lines = []
    capture_funding = False
    for line in lines:
        funding_heading = FUNDING_HEADING_RE.match(line)
        if funding_heading:
            capture_funding = True
            if funding_heading.group(1).strip():
                funding_lines.append(line.strip())
            continue
        if capture_funding:
            if FUNDING_STOP_RE.match(line):
                break
            funding_lines.append(line)
            continue
        if FUNDING_INLINE_RE.match(line):
            funding_lines.append(line)
    if not funding_lines:
        for line in lines:
            if SIMPLE_FUNDING_AWARD_RE.search(line) and not KEYWORD_LINE_RE.match(line):
                funding_lines.append(line)
    if not funding_lines:
        capture_ack = False
        for line in lines:
            if ACK_FUNDING_RE.match(line):
                capture_ack = True
                continue
            if not capture_ack:
                continue
            if FUNDING_STOP_RE.match(line) or EDITORIAL_SECTION_STOP_RE.match(line):
                break
            funding_lines.append(line)
    funding_statement = " ".join(funding_lines).strip()
    if funding_statement:
        awards = []
        seen_awards = set()
        for agency, award_id in SIMPLE_FUNDING_AWARD_RE.findall(funding_statement):
            source = "CNPq" if agency.upper() == "CNPQ" else agency.upper()
            award_id = award_id.strip().rstrip(".,;")
            if not award_id:
                continue
            key = (source, award_id)
            if key in seen_awards:
                continue
            seen_awards.add(key)
            awards.append({"funding_source": source, "award_id": award_id})
        if re.search(r"\bFAPEAM\b", funding_statement, re.IGNORECASE):
            fapeam_part = funding_statement
            if re.search(r"\bCAPES\b", funding_statement, re.IGNORECASE):
                fapeam_part = re.split(
                    r"\bCAPES\b", funding_statement, maxsplit=1, flags=re.IGNORECASE
                )[0]
            for award_id in FUNDING_AWARD_ID_RE.findall(fapeam_part):
                key = ("FAPEAM", award_id)
                if key in seen_awards:
                    continue
                seen_awards.add(key)
                awards.append({"funding_source": "FAPEAM", "award_id": award_id})
        if re.search(r"\bCAPES\b", funding_statement, re.IGNORECASE):
            capes_part = re.split(
                r"\bCAPES\b", funding_statement, maxsplit=1, flags=re.IGNORECASE
            )[-1]
            for award_id in FUNDING_AWARD_ID_RE.findall(capes_part):
                key = ("CAPES", award_id)
                if key in seen_awards:
                    continue
                seen_awards.add(key)
                awards.append({"funding_source": "CAPES", "award_id": award_id})
        for match in FUNDING_AGENCY_RE.finditer(funding_statement):
            acro = match.group("acro")
            before = funding_statement[: match.start()]
            cut = max(before.rfind(". "), before.rfind(") "))
            clause = before[cut + 2 :] if cut >= 0 else before
            clause = re.split(r"\s+\band\b\s+", clause)[-1].strip(" ,;:")
            found = FUNDING_INSTITUTION_RE.search(clause)
            if not found:
                continue
            prefix = []
            for word in reversed(clause[: found.start()].split()):
                token = word.strip(",;")
                if token[:1].isupper() or token.lower() in FUNDING_NAME_MIDDLE:
                    prefix.insert(0, token)
                else:
                    break
            while prefix and prefix[0].lower() in {
                "the",
                "a",
                "an",
                "and",
                "for",
                "of",
            }:
                prefix.pop(0)
            tail = clause[found.start() :].strip(" ,;:")
            if any(char.isdigit() for char in acro):
                continue
            source = f"{' '.join(prefix + [tail])} ({acro})"
            key = (source, "")
            already = any(acro in item["funding_source"] for item in awards)
            if key in seen_awards or already:
                continue
            seen_awards.add(key)
            awards.append({"funding_source": source})
        financed = re.search(
            r"\b(?:financiado por|financed by|supported by|"
            r"este trabalho foi apoiado por|apoiado por)\s+",
            funding_statement,
            re.IGNORECASE,
        )
        if financed:
            rest = funding_statement[financed.end() :]
            inst = re.match(
                r"(?:(?:el|la|los|las|the|o|a)\s+)?(.+?)(?=\s*\()",
                rest,
                re.IGNORECASE,
            )
            source = inst.group(1).strip(" ,.;") if inst else ""
            fpu_codes = re.findall(
                r"\(?\b(FPU\s*\d[\w/-]*)\)?",
                funding_statement,
                re.IGNORECASE,
            )
            edu = re.search(
                r"\b(EDU[\w-]+(?:\s*\([^)]+\))?)",
                funding_statement,
                re.IGNORECASE,
            )
            award_ids = []
            if fpu_codes:
                award_ids.append(" ".join(f"({code.strip()})" for code in fpu_codes))
            if edu:
                award_ids.append(re.sub(r"\s+", " ", edu.group(1)).strip())
            known_agencies = {"FAPESP", "CNPQ", "CAPES", "FAPEAM"}
            same_source = any(
                str(item.get("funding_source") or "").upper() == source.upper()
                for item in awards
            )
            if source and award_ids and source.upper() not in known_agencies:
                if not same_source:
                    awards.append({"funding_source": source, "award_ids": award_ids})
        marked["funding"] = {
            "awards": awards,
            "funding_statement": funding_statement,
        }
    else:
        marked.pop("funding", None)
    spanish_notes = []
    consumed_note_lines = set()
    note_index = 0
    while note_index < len(lines):
        note_line = lines[note_index]
        note_match = None
        for fn_type, place, label, pattern in SPANISH_NOTE_SPECS:
            found = pattern.match(note_line)
            if found:
                note_match = (fn_type, place, label, found.group(1).strip())
                break
        if note_match is None:
            note_index += 1
            continue
        fn_type, place, label, first_bit = note_match
        chunks = [first_bit] if first_bit else []
        consumed_note_lines.add(note_index)
        note_index += 1
        while note_index < len(lines):
            nxt = lines[note_index]
            if any(spec[3].match(nxt) for spec in SPANISH_NOTE_SPECS):
                break
            if EDITORIAL_SECTION_STOP_RE.match(nxt) or ABSTRACT_START_RE.match(nxt):
                break
            if re.match(
                r"^(?:conflicts?\s+of\s+interest|ethics|financiamento|funding|"
                r"recibido|aceptado|publicado)\b",
                nxt,
                re.IGNORECASE,
            ):
                break
            chunks.append(nxt)
            consumed_note_lines.add(note_index)
            note_index += 1
        heading = note_line.split(":", 1)[0].strip()
        if not heading.endswith(":"):
            heading = f"{heading}:"
        note = {
            "fn_type": fn_type,
            "heading": heading,
            "text": " ".join(bit for bit in chunks if bit).strip(),
        }
        if label:
            note["label"] = label
        if place == "back":
            note["specific_use"] = "back"
        spanish_notes.append(note)
    contrib_role_lines = []
    capture_contrib = False
    associate_editor_name = None
    capture_editor = False
    corresp_lines = []
    capture_corresp = False
    coi_lines = []
    capture_coi = False
    ethics_lines = []
    capture_ethics = False
    for line_index, line in enumerate(lines):
        if line_index in consumed_note_lines:
            continue
        inline_corresp = CORRESP_INLINE_RE.match(line)
        if inline_corresp:
            email = EMAIL_RE.search(inline_corresp.group("rest") or "")
            label = inline_corresp.group("label").strip()
            if label.lower().startswith("autor"):
                label = "*Autor correspondente:"
            else:
                label = "*Corresponding author:"
            notes = (
                dict(marked["author_notes"])
                if isinstance(marked.get("author_notes"), dict)
                else {}
            )
            if _blank(notes.get("corresp")):
                notes["corresp"] = {
                    "label": label,
                    "email": email.group(0) if email else "",
                }
                marked["author_notes"] = notes
            capture_contrib = False
            capture_editor = False
            capture_coi = False
            capture_ethics = False
            capture_corresp = False
            continue
        inline_editor = ASSOCIATE_EDITOR_INLINE_RE.match(line)
        if inline_editor and not associate_editor_name:
            associate_editor_name = line.split(":", 1)[1].strip()
            capture_contrib = False
            capture_editor = False
            capture_coi = False
            capture_ethics = False
            capture_corresp = False
            continue
        corresp_heading = CORRESPONDENCE_HEADING_RE.match(line)
        if corresp_heading:
            capture_contrib = False
            capture_editor = False
            capture_coi = False
            capture_ethics = False
            rest = (corresp_heading.group(1) or "").strip()
            if rest:
                corresp_lines.append(rest)
                capture_corresp = False
            else:
                capture_corresp = True
            continue
        if AUTHOR_CONTRIB_HEADING_RE.match(line):
            capture_contrib = True
            capture_editor = False
            capture_coi = False
            capture_ethics = False
            capture_corresp = False
            continue
        if ASSOCIATE_EDITOR_HEADING_RE.match(line):
            capture_editor = True
            capture_contrib = False
            capture_coi = False
            capture_ethics = False
            capture_corresp = False
            continue
        if COI_HEADING_RE.match(line):
            capture_coi = True
            capture_contrib = False
            capture_editor = False
            capture_ethics = False
            capture_corresp = False
            continue
        if ETHICS_HEADING_RE.match(line):
            capture_ethics = True
            capture_contrib = False
            capture_editor = False
            capture_coi = False
            capture_corresp = False
            continue
        if capture_corresp:
            if (
                EDITORIAL_SECTION_STOP_RE.match(line)
                or ABSTRACT_START_RE.match(line)
                or KEYWORD_LINE_RE.match(line)
                or re.match(
                    r"^(?:data\s+availability|disponibilidade\s+de\s+dados)\b",
                    line,
                    re.IGNORECASE,
                )
            ):
                capture_corresp = False
            else:
                corresp_lines.append(line)
                continue
        if capture_contrib:
            if EDITORIAL_SECTION_STOP_RE.match(line):
                capture_contrib = False
                continue
            role_match = AUTHOR_ROLE_LINE_RE.match(line)
            if role_match:
                contrib_role_lines.append(
                    (role_match.group(1).strip(), role_match.group(2).strip())
                )
            continue
        if capture_editor:
            if EDITORIAL_SECTION_STOP_RE.match(line):
                capture_editor = False
                continue
            associate_editor_name = line
            capture_editor = False
            continue
        if capture_coi:
            if EDITORIAL_SECTION_STOP_RE.match(line):
                capture_coi = False
                continue
            coi_lines.append(line)
            continue
        if capture_ethics:
            if EDITORIAL_SECTION_STOP_RE.match(line):
                capture_ethics = False
                continue
            ethics_lines.append(line)
    if contrib_role_lines:
        authors_for_roles = [
            dict(item)
            for item in (marked.get("authors") or [])
            if isinstance(item, dict)
        ]
        if authors_for_roles:
            updated_authors = []
            for author in authors_for_roles:
                item = dict(author)
                surname = _fold_name(item.get("surname")).strip()
                given = _fold_name(item.get("given_names"))
                given_tokens = [
                    token
                    for token in re.findall(r"[a-z]+", given)
                    if token not in NAME_PARTICLES
                ]
                best_roles = None
                best_score = 0
                for name_part, roles_text in contrib_role_lines:
                    folded = _fold_name(name_part)
                    if not surname or not re.search(
                        r"(?<!\w)" + re.escape(surname) + r"(?!\w)", folded
                    ):
                        continue
                    score = 2
                    for token in given_tokens:
                        if len(token) == 1:
                            if re.search(
                                r"(?<!\w)" + re.escape(token) + r"(?!\w)", folded
                            ):
                                score += 1
                        elif re.search(
                            r"(?<!\w)" + re.escape(token) + r"(?!\w)", folded
                        ):
                            score += 2
                        elif token[:1] and re.search(
                            r"(?<!\w)" + re.escape(token[:1]) + r"(?!\w)", folded
                        ):
                            score += 1
                    if score > best_score:
                        best_score = score
                        best_roles = [
                            part.strip().rstrip(".")
                            for part in re.split(r"\s*;\s*", roles_text)
                            if part.strip()
                        ]
                if best_roles:
                    item["roles"] = best_roles
                updated_authors.append(item)
            marked["authors"] = updated_authors
    con_text = " ".join(
        note.get("text") or "" for note in spanish_notes if note.get("fn_type") == "con"
    ).strip()
    if con_text and INITIAL_TOKEN_RE.search(con_text):
        authors_for_initials = [
            dict(item)
            for item in (marked.get("authors") or [])
            if isinstance(item, dict)
        ]
        if authors_for_initials:
            key_owners = {}
            for author_index, author in enumerate(authors_for_initials):
                given = _given_without_surname(
                    author.get("given_names"), author.get("surname")
                )
                author["given_names"] = given
                given_tokens = [
                    token
                    for token in given.split()
                    if token and _fold_name(token) not in NAME_PARTICLES
                ]
                surname_tokens = [
                    token
                    for token in str(author.get("surname") or "").split()
                    if token and _fold_name(token) not in NAME_PARTICLES
                ]

                given_ini = ""
                for token in given_tokens:
                    bits = [bit for bit in token.split("-") if bit]
                    if len(bits) > 1:
                        given_ini += ".-".join(bit[0].upper() for bit in bits) + "."
                    else:
                        given_ini += token[0].upper() + "."
                surname_ini = ""
                for token in surname_tokens:
                    bits = [bit for bit in token.split("-") if bit]
                    if len(bits) > 1:
                        surname_ini += ".-".join(bit[0].upper() for bit in bits) + "."
                    else:
                        surname_ini += token[0].upper() + "."
                keys = set()
                if given_ini and surname_ini:
                    keys.add(given_ini + surname_ini)
                if given_ini and len(surname_tokens) > 1:
                    last = surname_tokens[-1]
                    last_bits = [bit for bit in last.split("-") if bit]
                    if len(last_bits) > 1:
                        last_ini = ".-".join(bit[0].upper() for bit in last_bits) + "."
                    else:
                        last_ini = last[0].upper() + "."
                    keys.add(given_ini + last_ini)
                for key in keys:
                    key_owners.setdefault(key, set()).add(author_index)
            role_by_author = {index: [] for index in range(len(authors_for_initials))}
            seen_role = {index: set() for index in range(len(authors_for_initials))}
            for chunk in re.split(r"\s*;\s*", con_text):
                initials = INITIAL_TOKEN_RE.findall(chunk)
                label = INITIAL_TOKEN_RE.sub(" ", chunk)
                label = re.sub(r"\s+", " ", label).strip(" ,;.")
                folded = _fold_name(label)
                if not folded or folded in INITIALS_CREDIT_SKIP:
                    continue
                matched_role = None
                for slug, display, aliases in INITIALS_CREDIT:
                    if any(alias in folded for alias in aliases):
                        matched_role = {"text": display, "slug": slug}
                        break
                if matched_role is None:
                    continue
                for token in initials:
                    owners = key_owners.get(token) or set()
                    if len(owners) != 1:
                        continue
                    owner = next(iter(owners))
                    if matched_role["slug"] in seen_role[owner]:
                        continue
                    seen_role[owner].add(matched_role["slug"])
                    role_by_author[owner].append(dict(matched_role))
            updated_authors = []
            for author_index, author in enumerate(authors_for_initials):
                item = dict(author)
                if role_by_author[author_index]:
                    item["roles"] = role_by_author[author_index]
                updated_authors.append(item)
            marked["authors"] = updated_authors
    editorial_fns = list(spanish_notes)
    if associate_editor_name:
        editorial_fns.append(
            {
                "fn_type": "edited-by",
                "label": "Associate Editor",
                "text": associate_editor_name,
            }
        )
    coi_text = " ".join(coi_lines).strip()
    if coi_text:
        editorial_fns.append(
            {
                "fn_type": "coi-statement",
                "label": "Conflicts of Interest",
                "text": coi_text,
            }
        )
    ethics_text = " ".join(ethics_lines).strip()
    if ethics_text:
        editorial_fns.append(
            {
                "fn_type": "other",
                "label": "Ethics",
                "text": ethics_text,
            }
        )
    if editorial_fns:
        notes = (
            dict(marked["author_notes"])
            if isinstance(marked.get("author_notes"), dict)
            else {}
        )
        replace_types = {fn["fn_type"] for fn in editorial_fns}
        existing = [
            item
            for item in (notes.get("fns") or [])
            if not (isinstance(item, dict) and item.get("fn_type") in replace_types)
        ]
        notes["fns"] = existing + editorial_fns
        marked["author_notes"] = notes
    corresp_text = " ".join(corresp_lines).strip()
    notes = (
        dict(marked["author_notes"])
        if isinstance(marked.get("author_notes"), dict)
        else {}
    )
    kept_corresp = notes.get("corresp")
    if corresp_text:
        notes["corresp"] = corresp_text
        marked["author_notes"] = notes
    elif isinstance(kept_corresp, dict) and (
        not _blank(kept_corresp.get("email")) or not _blank(kept_corresp.get("label"))
    ):
        marked["author_notes"] = notes
    elif kept_corresp:
        notes.pop("corresp", None)
        if notes:
            marked["author_notes"] = notes
        else:
            marked.pop("author_notes", None)
        cleaned_authors = []
        for author in marked.get("authors") or []:
            if isinstance(author, dict) and author.get("corresp"):
                author = dict(author)
                author.pop("corresp", None)
            cleaned_authors.append(author)
        if cleaned_authors:
            marked["authors"] = cleaned_authors
    source_lower = str(front_text or "").lower()
    affiliations = []
    for affiliation in marked.get("affiliations") or []:
        if not isinstance(affiliation, dict):
            affiliations.append(affiliation)
            continue
        item = dict(affiliation)
        email = str(item.get("email") or "").strip()
        if email and email.lower() not in source_lower:
            item.pop("email", None)
        affiliations.append(item)
    if affiliations:
        marked["affiliations"] = affiliations
    authors = []
    for author in marked.get("authors") or []:
        if not isinstance(author, dict):
            authors.append(author)
            continue
        item = dict(author)
        email = str(item.get("email") or "").strip()
        if email and email.lower() not in source_lower:
            item.pop("email", None)
        authors.append(item)
    if authors:
        marked["authors"] = authors
    for line in lines:
        match = ABBREV_LINE_RE.match(line)
        if match:
            abbrev = match.group(1).strip().rstrip(".")
            if not _blank(abbrev):
                journal = (
                    dict(marked["journal"])
                    if isinstance(marked.get("journal"), dict)
                    else {}
                )
                if _blank(journal.get("abbrev_journal_title")):
                    journal["abbrev_journal_title"] = abbrev
                    marked["journal"] = journal
            continue
        match = PUBLISHER_LINE_RE.match(line)
        if match:
            publisher_name = match.group(1).strip().rstrip(".")
            if not _blank(publisher_name):
                journal = (
                    dict(marked["journal"])
                    if isinstance(marked.get("journal"), dict)
                    else {}
                )
                if _blank(journal.get("publisher_name")):
                    journal["publisher_name"] = publisher_name
                    marked["journal"] = journal
            continue
        match = VOLUME_LINE_RE.match(line)
        if match and _blank(marked.get("volume")):
            marked["volume"] = match.group(1)
            continue
        match = ISSUE_LINE_RE.match(line)
        if match and _blank(marked.get("issue")):
            marked["issue"] = match.group(1)
            continue
        match = PAGES_LINE_RE.match(line)
        if match and _blank(marked.get("fpage")):
            marked["fpage"] = match.group(1)
            marked["lpage"] = match.group(2)
    license_href = ""
    license_p = ""
    for line in lines:
        url_match = CC_LICENSE_URL_RE.search(line)
        if url_match and not license_href:
            kind = url_match.group("kind").lower()
            version = url_match.group("version")
            license_href = f"https://creativecommons.org/licenses/{kind}/{version}/"
        if LICENSE_P_RE.search(line) and not license_p:
            license_p = line.strip()
    if not license_href:
        for line in lines:
            token = CC_TOKEN_RE.search(line)
            if not token:
                continue
            slug = re.sub(r"[\s]+", "-", token.group(0).upper())
            slug = re.sub(r"^CC-", "", slug).lower()
            license_href = f"https://creativecommons.org/licenses/{slug}/4.0/"
            break
    if license_href or license_p:
        license_lang = "en"
        folded_license = license_p.casefold()
        if "artículo" in folded_license or "licencia" in folded_license:
            license_lang = "es"
        elif "artigo" in folded_license or "licença" in folded_license:
            license_lang = "pt"
        for abstract in marked.get("abstracts") or []:
            if not isinstance(abstract, dict):
                continue
            if str(abstract.get("kind") or "") == "translated":
                continue
            title = str(abstract.get("title") or "").casefold()
            if title.startswith("resumen"):
                license_lang = "es"
            elif title.startswith("resumo"):
                license_lang = "pt"
            elif title.startswith("abstract"):
                license_lang = "en"
            break
        permissions = (
            dict(marked["permissions"])
            if isinstance(marked.get("permissions"), dict)
            else {}
        )
        if license_href:
            permissions["license_href"] = license_href
        if license_p:
            permissions["license_p"] = license_p
        permissions["license_lang"] = license_lang
        marked["permissions"] = permissions
    return marked


def get_front_xml(data):
    if not isinstance(data, dict):
        data = {}

    front = etree.Element("front", nsmap={"xlink": XLINK_NS})
    journal = data.get("journal") if isinstance(data.get("journal"), dict) else {}

    journal_ids = journal.get("journal_ids") or []
    issns = journal.get("issns") or []
    has_journal = any(
        [
            journal_ids,
            not _blank(journal.get("journal_title")),
            not _blank(journal.get("abbrev_journal_title")),
            issns,
            not _blank(journal.get("publisher_name")),
        ]
    )
    if has_journal:
        journal_meta = etree.SubElement(front, "journal-meta")
        for item in journal_ids:
            if not isinstance(item, dict):
                continue
            jtype = str(item.get("type") or "").strip()
            if jtype not in ("publisher-id", "nlm-ta"):
                continue
            _text_el(
                journal_meta,
                "journal-id",
                item.get("value"),
                attrib={"journal-id-type": jtype},
            )
        if not _blank(journal.get("journal_title")) or not _blank(
            journal.get("abbrev_journal_title")
        ):
            title_group = etree.SubElement(journal_meta, "journal-title-group")
            _text_el(title_group, "journal-title", journal.get("journal_title"))
            _text_el(
                title_group,
                "abbrev-journal-title",
                journal.get("abbrev_journal_title"),
                attrib={"abbrev-type": "publisher"},
            )
        for item in issns:
            if not isinstance(item, dict):
                continue
            pub_type = str(item.get("pub_type") or "").strip()
            attrib = {}
            if pub_type in ("epub", "ppub"):
                attrib["pub-type"] = pub_type
            _text_el(journal_meta, "issn", item.get("value"), attrib=attrib)
        if not _blank(journal.get("publisher_name")):
            publisher = etree.SubElement(journal_meta, "publisher")
            _text_el(publisher, "publisher-name", journal.get("publisher_name"))

    article_meta = etree.SubElement(front, "article-meta")

    for item in data.get("article_ids") or []:
        if not isinstance(item, dict):
            continue
        pub_id_type = str(item.get("pub_id_type") or "").strip()
        if pub_id_type not in ("doi", "publisher-id", "other"):
            continue
        value = item.get("value")
        if pub_id_type == "doi":
            value = _normalize_doi(value)
        _text_el(
            article_meta,
            "article-id",
            value,
            attrib={"pub-id-type": pub_id_type},
        )

    categories = [
        item
        for item in (data.get("categories") or [])
        if isinstance(item, dict) and not _blank(item.get("subject"))
    ]
    if categories:
        article_categories = etree.SubElement(article_meta, "article-categories")
        for item in categories:
            group_type = str(item.get("subj_group_type") or "").strip() or "heading"
            group = etree.SubElement(
                article_categories,
                "subj-group",
                attrib={"subj-group-type": group_type},
            )
            _text_el(group, "subject", item.get("subject"))

    titles = [item for item in (data.get("titles") or []) if isinstance(item, dict)]
    main_titles = [
        item
        for item in titles
        if item.get("kind") == "main" and not _blank(item.get("text"))
    ]
    trans_titles = [
        item
        for item in titles
        if item.get("kind") == "translated"
        and not _blank(item.get("text"))
        and not _blank(item.get("language"))
    ]
    if not main_titles:
        main_titles = [
            item
            for item in titles
            if item.get("kind") not in ("translated",) and not _blank(item.get("text"))
        ]
    if main_titles or trans_titles:
        title_group = etree.SubElement(article_meta, "title-group")
        if main_titles:
            _append_mixed(title_group, "article-title", main_titles[0].get("text"))
        alt_titles = [
            item
            for item in titles
            if item.get("kind") == "alt" and not _blank(item.get("text"))
        ]
        for item in alt_titles:
            _append_mixed(title_group, "alt-title", item.get("text"))
        for item in trans_titles:
            group = etree.SubElement(
                title_group,
                "trans-title-group",
                attrib={
                    "{http://www.w3.org/XML/1998/namespace}lang": str(
                        item["language"]
                    ).strip()
                },
            )
            _append_mixed(group, "trans-title", item.get("text"))

    affiliations = [
        item
        for item in (data.get("affiliations") or [])
        if isinstance(item, dict) and not _blank(item.get("id"))
    ]
    aff_by_id = {}
    aff_by_label = {}
    for affiliation in affiliations:
        aff_id = str(affiliation.get("id")).strip()
        aff_by_id[aff_id] = affiliation
        label = str(affiliation.get("label") or "").strip()
        if label:
            aff_by_label[label] = affiliation
    default_aff_id = next(iter(aff_by_id), None)

    authors = [item for item in (data.get("authors") or []) if isinstance(item, dict)]
    if authors:
        contrib_group = etree.SubElement(article_meta, "contrib-group")
        for author in authors:
            contrib_type = str(author.get("contrib_type") or "author").strip()
            allowed = (
                "author",
                "compiler",
                "editor",
                "illustrator",
                "translator",
                "research-assistant",
                "reviewer",
            )
            if contrib_type not in allowed:
                contrib_type = "author"
            contrib = etree.SubElement(
                contrib_group, "contrib", attrib={"contrib-type": contrib_type}
            )
            orcid = _normalize_orcid(author.get("orcid"))
            if orcid:
                _text_el(
                    contrib,
                    "contrib-id",
                    orcid,
                    attrib={"contrib-id-type": "orcid"},
                )
            if (
                not _blank(author.get("collab"))
                and _blank(author.get("surname"))
                and _blank(author.get("given_names"))
            ):
                _text_el(contrib, "collab", author.get("collab"))
            elif not _blank(author.get("surname")) or not _blank(
                author.get("given_names")
            ):
                name = etree.SubElement(contrib, "name")
                _text_el(name, "surname", author.get("surname"))
                _text_el(
                    name,
                    "given-names",
                    _given_without_surname(
                        author.get("given_names"), author.get("surname")
                    ),
                )
            resolved_affs = []
            seen_affs = set()
            for aff_id in author.get("affiliations") or []:
                key = str(aff_id).strip()
                if _blank(key):
                    continue
                if key in aff_by_id:
                    resolved = key
                elif key in aff_by_label:
                    resolved = str(aff_by_label[key].get("id")).strip()
                elif f"aff{key}" in aff_by_id:
                    resolved = f"aff{key}"
                else:
                    continue
                if resolved in seen_affs:
                    continue
                seen_affs.add(resolved)
                resolved_affs.append(resolved)
            if not resolved_affs and default_aff_id:
                resolved_affs = [default_aff_id]
            for aff_id in resolved_affs:
                xref = etree.SubElement(
                    contrib,
                    "xref",
                    attrib={"ref-type": "aff", "rid": aff_id},
                )
                affiliation = aff_by_id.get(aff_id)
                label = affiliation.get("label") if affiliation else None
                if not _blank(label):
                    _text_el(xref, "sup", label)
            notes_data = data.get("author_notes")
            corresp_note = (
                notes_data.get("corresp") if isinstance(notes_data, dict) else None
            )
            if author.get("corresp") and isinstance(corresp_note, dict):
                xref = etree.SubElement(
                    contrib, "xref", attrib={"ref-type": "corresp", "rid": "c01"}
                )
                xref.text = "*"
            role_texts = []
            for role in author.get("roles") or []:
                if isinstance(role, dict):
                    if not _blank(role.get("text")) or not _blank(role.get("slug")):
                        role_texts.append(role)
                    continue
                if _blank(role):
                    continue
                text = str(role).strip().rstrip(".")
                if ";" in text:
                    role_texts.extend(
                        part.strip().rstrip(".")
                        for part in text.split(";")
                        if part.strip()
                    )
                else:
                    role_texts.append(text)
            for role_text in role_texts:
                if isinstance(role_text, dict):
                    slug = str(role_text.get("slug") or "").strip()
                    label = str(role_text.get("text") or "").strip()
                    if slug and label:
                        _text_el(
                            contrib,
                            "role",
                            label,
                            attrib={"content-type": CREDIT_URL.format(slug)},
                        )
                    elif label:
                        _text_el(contrib, "role", label)
                    continue
                folded = _fold_name(role_text)
                matched = None
                for slug, term, aliases in CREDIT_ROLES:
                    if any(alias in folded for alias in aliases):
                        matched = (slug, term)
                        break
                if matched:
                    slug, term = matched
                    _text_el(
                        contrib,
                        "role",
                        term,
                        attrib={"content-type": CREDIT_URL.format(slug)},
                    )
                else:
                    _text_el(contrib, "role", role_text)

    for affiliation in data.get("affiliations") or []:
        if not isinstance(affiliation, dict):
            continue
        aff_id = str(affiliation.get("id") or "").strip()
        if not aff_id:
            continue
        aff = etree.SubElement(article_meta, "aff", attrib={"id": aff_id})
        _text_el(aff, "label", affiliation.get("label"))
        _text_el(
            aff,
            "institution",
            affiliation.get("original"),
            attrib={"content-type": "original"},
        )
        _text_el(
            aff,
            "institution",
            affiliation.get("orgname"),
            attrib={"content-type": "orgname"},
        )
        _text_el(
            aff,
            "institution",
            affiliation.get("orgdiv1"),
            attrib={"content-type": "orgdiv1"},
        )
        _text_el(
            aff,
            "institution",
            affiliation.get("orgdiv2"),
            attrib={"content-type": "orgdiv2"},
        )
        addr_fields = (
            affiliation.get("city"),
            affiliation.get("state"),
            affiliation.get("postal_code"),
        )
        if any(not _blank(field) for field in addr_fields):
            addr_line = etree.SubElement(aff, "addr-line")
            _text_el(addr_line, "city", affiliation.get("city"))
            _text_el(addr_line, "state", affiliation.get("state"))
            _text_el(addr_line, "postal-code", affiliation.get("postal_code"))
        country_name = affiliation.get("country")
        code = _country_code(affiliation)
        if not _blank(country_name) or code:
            attrib = {"country": code} if code else {}
            _text_el(aff, "country", country_name or code, attrib=attrib)
        _text_el(aff, "email", affiliation.get("email"))

    author_notes = data.get("author_notes")
    if not isinstance(author_notes, dict):
        author_notes = {}
    notes = etree.Element("author-notes")
    corresp = author_notes.get("corresp")
    if isinstance(corresp, dict):
        corresp_el = etree.SubElement(notes, "corresp", attrib={"id": "c01"})
        _text_el(corresp_el, "label", corresp.get("label"))
        _text_el(corresp_el, "email", corresp.get("email"))
        if not list(corresp_el) and not _blank(corresp.get("text")):
            corresp_el.text = str(corresp.get("text")).strip()
    elif isinstance(corresp, dict) and not _blank(corresp.get("text")):
        _text_el(notes, "corresp", corresp.get("text"), attrib={"id": "c01"})
    for fn_item in author_notes.get("fns") or []:
        if not isinstance(fn_item, dict):
            continue
        fn_type = str(fn_item.get("fn_type") or "").strip()
        if not fn_type:
            continue
        label = fn_item.get("label")
        text = fn_item.get("text")
        fn_id = fn_item.get("id")
        attrib = {"fn-type": fn_type}
        if not _blank(fn_id):
            attrib["id"] = str(fn_id).strip()
        specific_use = str(fn_item.get("specific_use") or "").strip()
        if specific_use:
            attrib["specific-use"] = specific_use
        fn = etree.SubElement(notes, "fn", attrib=attrib)
        _text_el(fn, "label", label)
        heading = fn_item.get("heading")
        if not _blank(heading):
            paragraph = etree.SubElement(fn, "p")
            bold = etree.SubElement(paragraph, "bold")
            bold.text = str(heading).strip()
            if not _blank(text):
                bold.tail = " " + str(text).strip()
        else:
            _text_el(fn, "p", text)
    if list(notes):
        article_meta.append(notes)

    pub_dates = [
        item
        for item in (data.get("pub_dates") or [])
        if isinstance(item, dict)
        and str(item.get("type") or "").strip() in ("pub", "collection")
    ]
    have_collection = any(
        str(item.get("type")).strip() == "collection" for item in pub_dates
    )
    pub_year = None
    for item in pub_dates:
        parts = _date_parts(item)
        if not _blank(parts.get("year")):
            pub_year = parts["year"]
            break
    if not pub_year:
        history_source = data.get("history") or data.get("dates") or []
        preferred = []
        others = []
        for item in history_source:
            if not isinstance(item, dict):
                continue
            if str(item.get("type") or "").strip() == "accepted":
                preferred.append(item)
            else:
                others.append(item)
        for item in preferred + others:
            parts = _date_parts(item)
            if not _blank(parts.get("year")):
                pub_year = parts["year"]
                break
    if not pub_year:
        permissions = data.get("permissions")
        if isinstance(permissions, dict) and not _blank(
            permissions.get("copyright_year")
        ):
            pub_year = str(permissions.get("copyright_year")).strip()
    if pub_year and not have_collection:
        pub_dates.append({"type": "collection", "year": pub_year})
    for item in pub_dates:
        date_type = str(item.get("type") or "").strip()
        pub_date = etree.SubElement(
            article_meta,
            "pub-date",
            attrib={
                "date-type": date_type,
                "publication-format": "electronic",
            },
        )
        parts = _date_parts(item)
        if date_type == "pub":
            year = parts.get("year")
            month = parts.get("month")
            day = parts.get("day")
            if _blank(year) or _blank(month) or _blank(day):
                article_meta.remove(pub_date)
                continue
            _text_el(pub_date, "day", day)
            _text_el(pub_date, "month", month)
            _text_el(pub_date, "year", year)
        elif not _append_date_parts(pub_date, item):
            article_meta.remove(pub_date)

    _text_el(article_meta, "volume", data.get("volume"))
    _text_el(article_meta, "issue", data.get("issue"))
    if not _blank(data.get("elocation_id")):
        _text_el(article_meta, "elocation-id", data.get("elocation_id"))
    else:
        _text_el(article_meta, "fpage", data.get("fpage"))
        _text_el(article_meta, "lpage", data.get("lpage"))

    history_items = [
        item
        for item in (data.get("history") or data.get("dates") or [])
        if isinstance(item, dict)
        and str(item.get("type") or "").strip() in HISTORY_DATE_TYPES
    ]
    if history_items:
        history = etree.SubElement(article_meta, "history")
        for item in history_items:
            date_el = etree.SubElement(
                history,
                "date",
                attrib={"date-type": str(item.get("type")).strip()},
            )
            if not _append_date_parts(date_el, item):
                history.remove(date_el)
        if not list(history):
            article_meta.remove(history)

    perm = etree.Element("permissions")
    permissions = data.get("permissions")
    if isinstance(permissions, dict):
        _text_el(perm, "copyright-statement", permissions.get("copyright_statement"))
        _text_el(perm, "copyright-year", permissions.get("copyright_year"))
        _text_el(perm, "copyright-holder", permissions.get("copyright_holder"))
    license_href = CC_BY_HREF
    license_p = CC_BY_LICENSE_P
    license_lang = "en"
    if isinstance(permissions, dict):
        if not _blank(permissions.get("license_href")):
            license_href = str(permissions.get("license_href")).strip()
        if not _blank(permissions.get("license_p")):
            license_p = str(permissions.get("license_p")).strip()
        if not _blank(permissions.get("license_lang")) and not _blank(
            permissions.get("license_href")
        ):
            license_lang = str(permissions.get("license_lang")).strip()
    license_el = etree.SubElement(
        perm,
        "license",
        attrib={
            "license-type": "open-access",
            f"{{{XLINK_NS}}}href": license_href,
            XML_LANG: license_lang,
        },
    )
    _text_el(license_el, "license-p", license_p)
    article_meta.append(perm)

    abstracts = [
        item for item in (data.get("abstracts") or []) if isinstance(item, dict)
    ]
    for item in abstracts:
        kind = item.get("kind")
        if kind == "translated":
            if _blank(item.get("language")):
                continue
            _append_abstract(article_meta, "trans-abstract", item, with_lang=True)
        else:
            _append_abstract(article_meta, "abstract", item, with_lang=False)

    for group in data.get("keywords") or []:
        if not isinstance(group, dict):
            continue
        words = []
        raw_words = group.get("keywords") or []
        if isinstance(raw_words, str):
            raw_words = [raw_words]
        for word in raw_words:
            if _blank(word):
                continue
            text = str(word).strip().rstrip(".")
            if ";" in text:
                for part in text.split(";"):
                    part = part.strip().strip(".")
                    if part:
                        words.append(part)
            else:
                words.append(text)
        if not words:
            continue
        attrib = {}
        if not _blank(group.get("language")):
            attrib["{http://www.w3.org/XML/1998/namespace}lang"] = str(
                group["language"]
            ).strip()
        kwd_group = etree.SubElement(article_meta, "kwd-group", attrib=attrib)
        _text_el(kwd_group, "title", group.get("title"))
        for word in words:
            _text_el(kwd_group, "kwd", word)

    funding = data.get("funding")
    if isinstance(funding, dict):
        funding_group = etree.Element("funding-group")
        named_sources = []
        identified_awards = []
        for award in funding.get("awards") or []:
            if not isinstance(award, dict):
                continue
            award_ids = award.get("award_ids")
            if not isinstance(award_ids, list) or not award_ids:
                award_ids = [award.get("award_id")]
            award_ids = [item for item in award_ids if not _blank(item)]
            if _blank(award.get("funding_source")) and not award_ids:
                continue
            if award_ids:
                identified_awards.append((award, award_ids))
            else:
                named_sources.append(award.get("funding_source"))
        if named_sources:
            award_group = etree.SubElement(funding_group, "award-group")
            for source in named_sources:
                _text_el(award_group, "funding-source", source)
        for award, award_ids in identified_awards:
            award_group = etree.SubElement(funding_group, "award-group")
            _text_el(award_group, "funding-source", award.get("funding_source"))
            for award_id in award_ids:
                _text_el(award_group, "award-id", award_id)
        _text_el(funding_group, "funding-statement", funding.get("funding_statement"))
        if list(funding_group):
            article_meta.append(funding_group)

    counts = data.get("counts")
    if isinstance(counts, dict):
        counts_el = etree.Element("counts")
        for key, tag in (
            ("fig_count", "fig-count"),
            ("table_count", "table-count"),
            ("equation_count", "equation-count"),
            ("ref_count", "ref-count"),
        ):
            count_value = str(counts.get(key)).strip()
            if _blank(count_value) or set(count_value) <= {"0"}:
                continue
            etree.SubElement(counts_el, tag, attrib={"count": count_value})
        if list(counts_el):
            article_meta.append(counts_el)

    return etree.tostring(front, pretty_print=True, encoding="unicode")


def resolve_front_result(
    front_text,
    user=None,
    output_type="json",
    language=None,
    counts=None,
    on_progress=None,
):
    if on_progress is not None:
        on_progress(15)
    normalized = normalize_front_text(front_text)
    checksum = hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    try:
        record = Front.objects.get(checksum=checksum)
    except Front.DoesNotExist:
        if on_progress is not None:
            on_progress(40)
        marked = None
        raw = ""
        for attempt in range(3):
            raw = mark_front(front_text)
            marked = parse_marked(raw)
            if marked is not None:
                break
            logger.warning(
                "Front Llama invalid JSON attempt %d/3 (%d chars): %r",
                attempt + 1,
                len(str(raw or "")),
                str(raw or "")[:500],
            )
        if marked is None:
            raise FrontLlamaUnavailableError(
                "Front Llama returned invalid JSON"
            ) from None
        if on_progress is not None:
            on_progress(75)
        marked = apply_language_fallback(marked, language)
        marked = apply_text_fields(marked, front_text)
        if on_progress is not None:
            on_progress(90)
        xml = get_front_xml(marked)
        try:
            record, created = Front.objects.get_or_create(
                checksum=checksum,
                defaults={
                    "source_text": front_text,
                    "marked": marked,
                    "marked_xml": xml,
                    "creator": user,
                },
            )
        except IntegrityError:
            record = Front.objects.get(checksum=checksum)
            created = False
        if not created and not record.marked:
            record.marked = marked
            record.marked_xml = xml
            record.save(update_fields=["marked", "marked_xml", "updated"])

    marked = apply_text_fields(record.marked or {}, front_text)
    if isinstance(counts, dict) and any(not _blank(value) for value in counts.values()):
        marked = dict(marked)
        marked["counts"] = counts
    xml = get_front_xml(marked)
    if xml != (record.marked_xml or "") or marked != record.marked:
        record.marked = marked
        record.marked_xml = xml
        record.save(update_fields=["marked", "marked_xml", "updated"])
    if on_progress is not None:
        on_progress(95)
    if output_type == "xml":
        data = xml
    else:
        data = marked
    return {"data": data}
