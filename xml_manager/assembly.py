import re

from django.conf import settings
from lxml import etree

XLINK_NS = "http://www.w3.org/1999/xlink"
MML_NS = "http://www.w3.org/1998/Math/MathML"
XML_NS = "http://www.w3.org/XML/1998/namespace"
XML_LANG = f"{{{XML_NS}}}lang"


def jats_doctype():
    public = settings.JATS_DOCTYPE_PUBLIC
    system = settings.JATS_DOCTYPE_SYSTEM
    return f'<!DOCTYPE article PUBLIC "{public}" "{system}">'


def drop_corresp(root):
    for node in list(root.xpath(".//*[local-name()='corresp']")):
        parent = node.getparent()
        if parent is not None:
            parent.remove(node)
    for xref in list(root.xpath(".//*[local-name()='xref' and @ref-type='corresp']")):
        parent = xref.getparent()
        if parent is not None:
            parent.remove(xref)
    for notes in list(root.xpath(".//*[local-name()='author-notes']")):
        if len(notes) == 0 and not (notes.text or "").strip():
            parent = notes.getparent()
            if parent is not None:
                parent.remove(notes)


# Elementos de article-meta que vêm depois de <related-article> (JATS 1.1).
AFTER_RELATED_ARTICLE = (
    "related-object",
    "abstract",
    "trans-abstract",
    "kwd-group",
    "funding-group",
    "conference",
    "counts",
    "custom-meta-group",
)


def append_related_articles(front, items, related_article_type):
    """Grava em article-meta o documento que este corrige, retrata, comenta etc.

    ``items``: [{"doi": ...} | {"uri": ...}]. Sem ``related_article_type``
    nada é gravado, porque um tipo fora da regra do packtools é erro.
    """
    if not related_article_type or not items:
        return []
    meta = front.find("article-meta")
    if meta is None:
        return []
    existing = {
        (node.get(f"{{{XLINK_NS}}}href") or "").casefold()
        for node in meta.findall("related-article")
    }
    anchor = next(
        (
            child
            for child in meta
            if isinstance(child.tag, str)
            and etree.QName(child).localname in AFTER_RELATED_ARTICLE
        ),
        None,
    )
    created = []
    for item in items:
        if not isinstance(item, dict):
            continue
        doi = str(item.get("doi") or "").strip()
        uri = str(item.get("uri") or "").strip()
        href = doi or uri
        if not href or href.casefold() in existing:
            continue
        existing.add(href.casefold())
        node = etree.Element("related-article")
        node.set("related-article-type", related_article_type)
        node.set("id", f"ra{len(meta.findall('related-article')) + 1}")
        node.set(f"{{{XLINK_NS}}}href", href)
        node.set("ext-link-type", "doi" if doi else "uri")
        if anchor is not None:
            anchor.addprevious(node)
        else:
            meta.append(node)
        created.append(node)
    return created


def parse_fragment(xml, expected_tags):
    if xml is None or not str(xml).strip():
        raise ValueError("Empty XML fragment")
    text = xml if isinstance(xml, str) else xml.decode("utf-8")
    try:
        root = etree.fromstring(text.encode("utf-8"))
    except etree.XMLSyntaxError as exc:
        raise ValueError(f"Invalid XML: {exc}") from exc
    tag = etree.QName(root).localname
    if tag not in expected_tags:
        names = " or ".join(f"<{name}>" for name in expected_tags)
        raise ValueError(f"Expected root {names}, got <{tag}>")
    return root


def generate_xml_sps(
    front_xml,
    body_xml,
    back_xml,
    article_type="research-article",
    language=None,
    specific_use=None,
    related_articles=None,
    related_article_type=None,
):
    front = parse_fragment(front_xml, ("front",))
    append_related_articles(front, related_articles, related_article_type)
    body = parse_fragment(body_xml, ("body",))
    back_root = parse_fragment(back_xml, ("ref-list", "back"))
    if etree.QName(back_root).localname == "back":
        back = back_root
    else:
        back = etree.Element("back")
        back.append(back_root)

    xml_lang = (language or "").strip()
    trans_langs = {
        (node.get(XML_LANG) or "").strip()
        for node in front.findall(".//trans-title-group")
        if (node.get(XML_LANG) or "").strip()
    }
    trans_langs.update(
        (node.get(XML_LANG) or "").strip()
        for node in front.findall(".//trans-abstract")
        if (node.get(XML_LANG) or "").strip()
    )
    kwd_langs = {
        (node.get(XML_LANG) or "").strip()
        for node in front.findall(".//kwd-group")
        if (node.get(XML_LANG) or "").strip()
    }
    original_langs = kwd_langs - trans_langs
    tagged = set()
    for node in list(front.findall(".//abstract")) + list(
        front.findall(".//article-title")
    ):
        value = (node.get(XML_LANG) or "").strip()
        if value:
            tagged.add(value)
    document_langs = set(original_langs) | set(trans_langs) | tagged
    if xml_lang and xml_lang in trans_langs and len(original_langs) == 1:
        xml_lang = next(iter(original_langs))
    elif xml_lang and xml_lang not in document_langs and len(original_langs) == 1:
        xml_lang = next(iter(original_langs))
    if not xml_lang:
        for abstract in front.findall(".//abstract"):
            value = (abstract.get(XML_LANG) or "").strip()
            if value:
                xml_lang = value
                break
    if not xml_lang:
        title = front.find(".//article-title")
        if title is not None:
            xml_lang = (title.get(XML_LANG) or "").strip()
    needs_guess = (not xml_lang) or (
        xml_lang not in document_langs and not original_langs
    )
    if needs_guess:
        sample = " ".join((node.text or "") for node in body.findall(".//p")).casefold()
        tokens = re.findall(r"[a-zà-ÿ]+", sample)
        scores = {"es": 0, "pt": 0, "en": 0}
        es_words = {
            "el",
            "los",
            "las",
            "del",
            "este",
            "esta",
            "estos",
            "estas",
            "por",
            "con",
            "sobre",
            "entre",
            "desde",
        }
        pt_words = {
            "não",
            "nao",
            "em",
            "com",
            "são",
            "sao",
            "foi",
            "pela",
            "pelo",
            "dos",
            "das",
            "também",
            "tambem",
            "os",
        }
        en_words = {"the", "and", "of", "with", "this", "from", "that", "which"}
        for token in tokens:
            if token in es_words:
                scores["es"] += 1
            elif token in pt_words:
                scores["pt"] += 1
            elif token in en_words:
                scores["en"] += 1
        ranked = sorted(scores, key=scores.get, reverse=True)
        if scores[ranked[0]] > scores[ranked[1]]:
            xml_lang = ranked[0]
    if not xml_lang:
        xml_lang = "en"
    notes = front.find(".//author-notes")
    if notes is not None:
        moved = []
        for fn in list(notes):
            if (fn.get("specific-use") or "") != "back":
                continue
            notes.remove(fn)
            fn.attrib.pop("specific-use", None)
            moved.append(fn)
        if len(notes) == 0 and not (notes.text or "").strip():
            parent = notes.getparent()
            if parent is not None:
                parent.remove(notes)
        if moved:
            first = []
            second = []
            for fn in moved:
                label = (fn.findtext("label") or "").strip()
                if label == "0" and not first:
                    first.append(fn)
                else:
                    second.append(fn)
            groups = []
            for batch in (first, second):
                if not batch:
                    continue
                group = etree.Element("fn-group")
                for fn in batch:
                    group.append(fn)
                groups.append(group)
            ref_list = next(
                (node for node in back if etree.QName(node).localname == "ref-list"),
                None,
            )
            if ref_list is None:
                for group in groups:
                    back.append(group)
            else:
                index = list(back).index(ref_list) + 1
                for offset, group in enumerate(groups):
                    back.insert(index + offset, group)

    tail = []
    for child in list(body):
        tag = etree.QName(child).localname
        sec_type = (child.get("sec-type") or "").strip()
        if tag == "ack" or sec_type in {"data-availability", "supplementary-material"}:
            body.remove(child)
            tail.append(child)
    if tail:
        ref_list = next(
            (node for node in back if etree.QName(node).localname == "ref-list"),
            None,
        )
        if ref_list is None:
            for node in tail:
                back.append(node)
        else:
            index = list(back).index(ref_list)
            for offset, node in enumerate(tail):
                back.insert(index + offset, node)

    article = etree.Element(
        "article",
        attrib={
            "article-type": article_type or "research-article",
            "dtd-version": settings.JATS_DTD_VERSION,
            "specific-use": specific_use or settings.SPS_SPECIFIC_USE,
            XML_LANG: xml_lang,
        },
        nsmap={"mml": MML_NS, "xlink": XLINK_NS},
    )
    article.append(front)
    article.append(body)
    article.append(back)
    drop_corresp(article)
    xml_bytes = etree.tostring(
        article,
        xml_declaration=True,
        encoding="UTF-8",
        pretty_print=True,
        doctype=jats_doctype(),
    )
    return xml_bytes.decode("utf-8")
