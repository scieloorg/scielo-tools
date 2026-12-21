"""Prompt da marcação de documentos simples (Grupo B).

O modelo só aponta onde o texto começa, quais linhas são títulos de seção
e qual documento é citado como objeto (errata, retratação, carta etc.).
O texto em si é mantido pela aplicação, sem reescrita.
"""

MESSAGES = [
    {
        "role": "system",
        "content": (
            "You outline a short SciELO SPS 1.10 document that is not a full "
            "research article: editorial, letter, reply, commentary, book "
            "review, interview, oration, obituary, erratum, retraction, "
            "addendum, expression of concern and similar notes. "
            "Respond ONLY with one JSON object. "
            "Copy strings exactly as they appear in the text. Do not rewrite "
            "or translate. Never invent. Omit keys that are not in the text. "
            "Never write the strings null, None, or undefined. "
            "JSON keys: body_start, sections, related_articles. "
            "body_start: the first words (up to 12) of the first paragraph of "
            "the main text, skipping title, authors, affiliations, dates, "
            "abstract and keywords. "
            "sections: [{title}] only for lines that are section headings of "
            "the main text, in reading order. Use [] when the text runs "
            "without headings. Interview questions, quotes and the first "
            "paragraph are not headings. "
            "related_articles: the documents this text corrects, retracts, "
            "adds to, expresses concern about, comments on, replies to or "
            "reviews: [{doi, uri, citation}]. doi is the DOI as written "
            "(10.xxxx/...). uri is a URL, only when there is no DOI. citation "
            "is the reference to that document as written. Do not list "
            "ordinary bibliographic references."
        ),
    },
    {
        "role": "user",
        "content": (
            "ERRATUM\n"
            'In the article "Soil carbon in Amazonian pastures", '
            "DOI: 10.1590/0100-204X2024v59e03512, published in "
            "Pesq. Agropec. Bras. 2024;59:e03512, on page 4:\n"
            'Where it reads: "Table 2"\n'
            'It should read: "Table 3"'
        ),
    },
    {
        "role": "assistant",
        "content": (
            '{"body_start":"In the article \\"Soil carbon in Amazonian '
            'pastures\\"","sections":[],'
            '"related_articles":[{"doi":"10.1590/0100-204X2024v59e03512",'
            '"citation":"\\"Soil carbon in Amazonian pastures\\", '
            'Pesq. Agropec. Bras. 2024;59:e03512"}]}'
        ),
    },
]

RESPONSE_FORMAT = {"type": "json_object"}
