import re

HISTORY_LABELS = (
    "revision requested|revisions requested|"
    "revisão solicitada|revisões solicitadas|"
    "revisión solicitada|"
    "received|recebido|recibido|submitted|"
    "accepted|aceito|aceptado|aprovado|approved|"
    "revised|revisado"
)
HISTORY_LINE_RE = re.compile(
    rf"^({HISTORY_LABELS})\b",
    re.IGNORECASE,
)
HISTORY_LABEL_RE = re.compile(
    rf"(?<![A-Za-z])(?P<label>{HISTORY_LABELS})"
    r"(?:\s+for\s+publication)?"
    r"(?:\s+(?:on|em))?"
    r"\s*[:.]?\s*",
    re.IGNORECASE,
)
PUBLICATION_HISTORY_RE = re.compile(
    r"(?<![A-Za-z])(?:"
    r"published(?:\s+online)?|"
    r"publicado(?:\s+online|\s+en\s+l[ií]nea)?|"
    r"publica[cç][aã]o(?:\s+online)?|"
    r"publicacion(?:\s+online)?"
    r")\b"
    r"\s*[:.]?\s*",
    re.IGNORECASE,
)
FIGURE_CAPTION_RE = re.compile(
    r"^(?:Figure|Figura|Fig\.?)\s*[:.]?\s*(\d+)",
    re.IGNORECASE,
)
TABLE_CAPTION_RE = re.compile(
    r"^(?:Table|Tabela|Tabla|Cuadro|TABELA)\s*[:.]?\s*(\d+)",
    re.IGNORECASE,
)
FRONT_MATTER_LABEL_RE = re.compile(
    r"^(?:abstract|resumo|resumen|"
    r"keywords|key\s*words|"
    r"palavras-chave|palavras\s+chave|"
    r"palabras-clave|palabras\s+clave|"
    r"descritores)\b",
    re.IGNORECASE,
)
FRONT_MATTER_LABEL_ONLY_RE = re.compile(
    r"^(?:abstract|resumo|resumen|"
    r"keywords|key\s*words|"
    r"palavras-chave|palavras\s+chave|"
    r"palabras-clave|palabras\s+clave|"
    r"descritores)\s*:?\s*$",
    re.IGNORECASE,
)
APA_REFERENCE_YEAR_RE = re.compile(r"\((?:1[6-9]|20)\d{2}[a-z]?\)\s*\.")
NUMBERED_REFERENCE_LINE_RE = re.compile(r"^\d{1,3}\s*[\.\)]\s+\S")
REFERENCE_YEAR_TOKEN_RE = re.compile(r"\b(?:1[6-9]|20)\d{2}[a-z]?\b")
_CONTRIBUTION_LINE_RE = re.compile(
    r":\s*.*(?:study design|data analysis|field data|manuscript\s+revision|"
    r"manuscript\s+writing|initial draft|coleta de dados|an[aá]lise de dados|"
    r"reda[cç][aã]o do manuscrito)",
    re.IGNORECASE,
)
_CONFLICT_LINE_RE = re.compile(
    r"conflict of interest|conflito de interesses|no conflict of interest",
    re.IGNORECASE,
)
_ETHICS_LINE_RE = re.compile(
    r"did not involve human|n[aã]o envolveu seres humanos|"
    r"comit[eê] de [eé]tica|institutional committee|ethics committee",
    re.IGNORECASE,
)
_ACK_LINE_RE = re.compile(
    r"would like to (?:express|thank)|agradec(?:emos|imentos?|imento)|"
    r"financial support for the field|apoio financeiro",
    re.IGNORECASE,
)
_DATA_LINE_RE = re.compile(
    r"datasets generated|dados gerados|data availability|"
    r"disponibilidade de dados",
    re.IGNORECASE,
)
_PERSON_NAME_RE = re.compile(
    r"[A-ZÀ-Ý][\w.'’-]{1,30}(?:\s+[A-ZÀ-Ý][\w.'’-]{1,30}){1,3}"
)


def front_matter_end_index(lines):
    last = None
    for index, line in enumerate(lines):
        if FRONT_MATTER_LABEL_RE.match(str(line).strip()):
            last = index
    if last is None:
        return None
    if FRONT_MATTER_LABEL_ONLY_RE.match(str(lines[last]).strip()):
        for index in range(last + 1, len(lines)):
            if str(lines[index]).strip():
                return index
    return last


def reference_run_start_index(lines, search_from=0):
    run = 0
    run_start = None
    begin = max(0, int(search_from or 0))
    for index in range(begin, len(lines)):
        text = str(lines[index]).strip()
        if not text:
            continue
        numbered = bool(
            NUMBERED_REFERENCE_LINE_RE.match(text)
            and REFERENCE_YEAR_TOKEN_RE.search(text)
        )
        if APA_REFERENCE_YEAR_RE.search(text) or numbered:
            if run == 0:
                run_start = index
            run += 1
            if run >= 3:
                return run_start
            continue
        run = 0
        run_start = None
    return None


def back_matter_lines(lines, boundary):
    if boundary is None:
        return [], []
    move = []
    copy = []
    seen_move = False
    steps = 0
    index = int(boundary) - 1
    while index >= 0 and steps < 40:
        text = str(lines[index]).strip()
        if not text:
            index -= 1
            continue
        steps += 1
        if _DATA_LINE_RE.search(text):
            kind = "keep"
        elif _ACK_LINE_RE.search(text):
            kind = "copy"
        elif (
            _CONTRIBUTION_LINE_RE.search(text)
            or _CONFLICT_LINE_RE.search(text)
            or _ETHICS_LINE_RE.search(text)
        ):
            kind = "move"
        elif _PERSON_NAME_RE.fullmatch(text):
            kind = "name"
        else:
            kind = "stop"
        if kind == "move":
            move.append(index)
            seen_move = True
        elif kind == "copy":
            copy.append(index)
        elif kind == "name" and seen_move:
            move.append(index)
        elif kind == "keep":
            pass
        else:
            break
        index -= 1
    move.reverse()
    copy.reverse()
    return move, copy
