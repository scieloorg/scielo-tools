import copy
import io
import os
import re
import shutil
import tempfile
import zipfile

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from lxml import etree
from packtools.sps.formats.pdf.convert import convert_docx_to_pdf
from packtools.sps.formats.pdf.pipeline import pipeline_docx_by_language
from packtools.sps.utils import xml_utils as packtools_xml_utils
from wagtail.documents.models import Document

from body.data_utils import promote_encoded_formulas
from manuscript.document_groups import is_simple, required_related_article_type
from manuscript.models import IncorporationStatus, ManuscriptRole, OriginalLanguage
from manuscript.services.marking import build_manuscript_ref_list_xml
from xml_manager.assembly import XML_LANG, drop_corresp, generate_xml_sps, jats_doctype


class AssemblyError(Exception):
    pass


XLINK_HREF = "{http://www.w3.org/1999/xlink}href"


def _xml_text(root, path):
    node = root.find(path)
    if node is None or node.text is None:
        return ""
    return node.text.strip()


def _pad_numeric(value):
    text = (value or "").strip()
    if text.isdigit():
        return text.zfill(2)
    return text


def _doi_suffix(doi):
    text = (doi or "").strip()
    if "://" in text:
        text = text.split("://", 1)[1]
    if text.lower().startswith("doi.org/"):
        text = text.split("/", 1)[1]
    if "/" in text:
        return text.split("/", 1)[1]
    return text


def _acronym_from_journal_title(title):
    words = re.findall(r"[0-9A-Za-zÀ-ÿ]+", title or "")
    skipped = {
        "de",
        "da",
        "do",
        "dos",
        "das",
        "e",
        "of",
        "the",
        "and",
        "del",
        "la",
        "el",
    }
    words = [word for word in words if word.lower() not in skipped]
    if not words:
        return ""
    if len(words) == 1:
        return re.sub(r"[^a-z0-9]", "", words[0].lower())[:12]
    return "".join(word[0] for word in words).lower()


def _acronym_from_manuscript(manuscript):
    from front.data_utils import journal_acronym_from_text

    marked = manuscript.front_marked
    if not isinstance(marked, dict):
        marked = {}
    journal = marked.get("journal") if isinstance(marked.get("journal"), dict) else {}
    for item in journal.get("journal_ids") or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("type") or "").strip() != "publisher-id":
            continue
        value = str(item.get("value") or "").strip()
        if value:
            return value
    return journal_acronym_from_text(manuscript.front_source_text)


def sps_package_stem(xml_text, acronym="", fallback_stem=""):
    stripped = xml_text or ""
    try:
        root = etree.fromstring(stripped.encode("utf-8"))
    except etree.XMLSyntaxError as exc:
        if fallback_stem:
            return fallback_stem
        raise AssemblyError(_("Assembled XML is invalid")) from exc
    issn = (
        _xml_text(root, './/issn[@pub-type="epub"]')
        or _xml_text(root, './/issn[@pub-type="ppub"]')
        or _xml_text(root, ".//issn")
    )
    acronym = (
        _xml_text(root, './/journal-id[@journal-id-type="publisher-id"]')
        or (acronym or "").strip()
    )
    if not acronym:
        acronym = _acronym_from_journal_title(
            _xml_text(root, ".//abbrev-journal-title")
            or _xml_text(root, ".//journal-title")
        )
    missing = []
    if not issn:
        missing.append("ISSN")
    if not acronym:
        missing.append("acronym")
    if missing:
        if fallback_stem:
            return fallback_stem
        raise AssemblyError(
            _("SPS package name is missing %(fields)s") % {"fields": ", ".join(missing)}
        )
    volume = _xml_text(root, ".//article-meta/volume")
    issue = _xml_text(root, ".//article-meta/issue")
    fpage = _xml_text(root, ".//article-meta/fpage")
    elocation = _xml_text(root, ".//article-meta/elocation-id")
    parts = [issn, acronym]
    if volume or issue:
        if volume:
            parts.append(_pad_numeric(volume))
        if issue:
            parts.append(_pad_numeric(issue))
        page = fpage or elocation
        if not page:
            if fallback_stem:
                return fallback_stem
            raise AssemblyError(_("SPS package name is missing pagination"))
        parts.append(page)
    else:
        doi = _doi_suffix(_xml_text(root, './/article-id[@pub-id-type="doi"]'))
        if not doi:
            if fallback_stem:
                return fallback_stem
            raise AssemblyError(_("SPS package name is missing DOI"))
        parts.append(doi)
    return "-".join(parts)


def _graphic_href(graphic):
    for key, value in graphic.attrib.items():
        if key == "href" or key.endswith("}href"):
            return (value or "").strip()
    return ""


def _figure_extension(href):
    ext = os.path.splitext(href or "")[1].lower() or ".jpg"
    if ext == ".jpeg":
        return ".jpg"
    return ext


def package_xml_with_sps_names(xml_text, acronym="", fallback_stem=""):
    stem = sps_package_stem(xml_text, acronym=acronym, fallback_stem=fallback_stem)
    root = etree.fromstring(xml_text.encode("utf-8"))
    drop_corresp(root)
    root.set("dtd-version", settings.JATS_DTD_VERSION)
    renames = []
    graphics = [
        graphic
        for graphic in root.xpath(".//*[local-name()='fig']/*[local-name()='graphic']")
        if not _inside_subarticle(graphic)
    ]
    for index, graphic in enumerate(graphics, start=1):
        old = _graphic_href(graphic)
        new_name = f"{stem}-gf{index:02d}{_figure_extension(old)}"
        graphic.set(XLINK_HREF, new_name)
        renames.append((old, new_name, index))
    packed = etree.tostring(
        root,
        xml_declaration=True,
        encoding="UTF-8",
        doctype=jats_doctype(),
    ).decode("utf-8")
    return stem, packed, renames


def _figure_for_href(figures, old_href, index):
    base = os.path.basename((old_href or "").replace("\\", "/"))
    by_href = {figure.href: figure for figure in figures}
    by_base = {
        os.path.basename(figure.href.replace("\\", "/")): figure for figure in figures
    }
    by_number = {figure.number: figure for figure in figures}
    figure = by_href.get(old_href) or by_href.get(base) or by_base.get(base)
    if figure is not None:
        return figure
    for number in reversed([int(item) for item in re.findall(r"(\d+)", base)]):
        figure = by_number.get(number)
        if figure is not None:
            return figure
    return by_number.get(index)


_DEFAULT_PDF_LAYOUT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "fixtures",
    "layout.docx",
)


def _inside_subarticle(element):
    parent = element.getparent()
    while parent is not None:
        if etree.QName(parent).localname == "sub-article":
            return True
        parent = parent.getparent()
    return False


def _parse_article_xml(xml_text):
    try:
        return etree.fromstring((xml_text or "").encode("utf-8"))
    except etree.XMLSyntaxError as exc:
        raise AssemblyError(_("Assembled XML is invalid")) from exc


def _serialize_article(root):
    return etree.tostring(
        root,
        xml_declaration=True,
        encoding="UTF-8",
        pretty_print=True,
        doctype=jats_doctype(),
    ).decode("utf-8")


def _article_is_complete(root):
    if root is None or etree.QName(root).localname != "article":
        return False
    back = root.find("back")
    return (
        root.find("front") is not None
        and root.find("body") is not None
        and back is not None
        and back.find("ref-list") is not None
    )


def _build_translation_subarticle(translation, parent_root):
    translation_root = _parse_article_xml(translation.assembled_xml)
    if not _article_is_complete(translation_root):
        raise AssemblyError(_("Translation article XML is incomplete."))
    front = translation_root.find("front")
    body = translation_root.find("body")
    back = translation_root.find("back")
    parent_meta = parent_root.find("front/article-meta")
    suffix = (translation.id_suffix or "").strip() or "00"
    language = (translation.language or "").strip()
    stub = etree.Element("front-stub")
    article_meta = None
    for child in list(front):
        name = etree.QName(child).localname
        if name == "journal-meta":
            continue
        if name == "article-meta":
            article_meta = child
            continue
        stub.append(copy.deepcopy(child))
    omitted = {
        "pub-date",
        "volume",
        "elocation-id",
        "history",
        "counts",
        "article-id",
    }
    if article_meta is not None:
        for child in list(article_meta):
            name = etree.QName(child).localname
            same = False
            if parent_meta is not None and name in omitted:
                if name == "article-id":
                    pub_type = child.get("pub-id-type") or ""
                    text = "".join(child.itertext()).strip()
                    for other in parent_meta.findall("article-id"):
                        other_text = "".join(other.itertext()).strip()
                        if (other.get("pub-id-type") or "") == pub_type and (
                            other_text == text
                        ):
                            same = True
                            break
                elif name == "pub-date":
                    pub_type = child.get("pub-type") or ""
                    parts = tuple(
                        (
                            etree.QName(part).localname,
                            (part.text or "").strip(),
                        )
                        for part in child
                    )
                    for other in parent_meta.findall("pub-date"):
                        other_parts = tuple(
                            (
                                etree.QName(part).localname,
                                (part.text or "").strip(),
                            )
                            for part in other
                        )
                        if (other.get("pub-type") or "") == pub_type and (
                            other_parts == parts
                        ):
                            same = True
                            break
                elif name in {"volume", "elocation-id"}:
                    text = "".join(child.itertext()).strip()
                    for other in parent_meta.findall(name):
                        if "".join(other.itertext()).strip() == text:
                            same = True
                            break
                elif name == "history":
                    parent_history = parent_meta.find("history")
                    if parent_history is not None:
                        child_dates = tuple(
                            (
                                date.get("date-type") or "",
                                (date.findtext("year") or "").strip(),
                                (date.findtext("month") or "").strip(),
                                (date.findtext("day") or "").strip(),
                            )
                            for date in child.findall("date")
                        )
                        parent_dates = tuple(
                            (
                                date.get("date-type") or "",
                                (date.findtext("year") or "").strip(),
                                (date.findtext("month") or "").strip(),
                                (date.findtext("day") or "").strip(),
                            )
                            for date in parent_history.findall("date")
                        )
                        same = child_dates == parent_dates
                elif name == "counts":
                    parent_counts = parent_meta.find("counts")
                    if parent_counts is not None:
                        child_counts = tuple(
                            (count.get("count-type") or "", (count.text or "").strip())
                            for count in child
                        )
                        parent_count_values = tuple(
                            (count.get("count-type") or "", (count.text or "").strip())
                            for count in parent_counts
                        )
                        same = child_counts == parent_count_values
            if same:
                continue
            stub.append(copy.deepcopy(child))
    copied_back = copy.deepcopy(back)
    for ref_list in list(copied_back.findall("ref-list")):
        copied_back.remove(ref_list)
    sub = etree.Element("sub-article")
    sub.set("article-type", "translation")
    sub.set("id", translation.subarticle_id or "")
    sub.set(XML_LANG, language)
    sub.append(stub)
    sub.append(copy.deepcopy(body))
    sub.append(copied_back)
    parent_ids = set()
    for element in parent_root.iter():
        if element is parent_root or _inside_subarticle(element):
            continue
        element_id = (element.get("id") or "").strip()
        if element_id:
            parent_ids.add(element_id)
    remap = {}
    for element in sub.iter():
        if element is sub:
            continue
        element_id = (element.get("id") or "").strip()
        if element_id and element_id in parent_ids:
            renamed = f"{element_id}{suffix}"
            remap[element_id] = renamed
            element.set("id", renamed)
    for element in sub.iter():
        if etree.QName(element).localname == "xref" and (
            (element.get("ref-type") or "") == "bibr"
        ):
            continue
        rid = element.get("rid")
        if not rid:
            continue
        element.set("rid", " ".join(remap.get(part, part) for part in rid.split()))
    for element in sub.iter():
        name = etree.QName(element).localname
        if name not in {"graphic", "inline-graphic"}:
            continue
        href = ""
        href_key = None
        for key, value in element.attrib.items():
            if key == "href" or key.endswith("}href"):
                href = (value or "").strip()
                href_key = key
                break
        if not href or href.startswith(("http://", "https://")) or not language:
            continue
        base, ext = os.path.splitext(href)
        lang_suffix = f"-{language}"
        if not base.endswith(lang_suffix):
            href = f"{base}{lang_suffix}{ext}" if ext else f"{base}{lang_suffix}"
        element.set(href_key or XLINK_HREF, href)
    return sub


def translation_subarticle_xml(translation):
    try:
        translation_root = _parse_article_xml(translation.assembled_xml)
    except AssemblyError:
        return ""
    if not _article_is_complete(translation_root):
        return ""
    parent = translation.source_manuscript
    parent_root = None
    if parent is not None:
        try:
            parent_root = _parse_article_xml(parent.assembled_xml)
        except AssemblyError:
            parent_root = None
    if not _article_is_complete(parent_root):
        parent_root = etree.fromstring(
            b"<article><front><article-meta/></front>"
            b"<body/><back><ref-list/></back></article>"
        )
    try:
        sub = _build_translation_subarticle(translation, parent_root)
    except AssemblyError:
        return ""
    display = etree.Element(
        "sub-article",
        attrib=dict(sub.attrib),
        nsmap={"xlink": "http://www.w3.org/1999/xlink"},
    )
    for child in list(sub):
        display.append(child)
    return etree.tostring(display, pretty_print=True, encoding="unicode")


def _validate_without_status_change(manuscript, user):
    from manuscript.services.validation import run_manuscript_validation

    previous_status = manuscript.status
    run_manuscript_validation(manuscript, user=user)
    manuscript.refresh_from_db()
    if manuscript.status != previous_status:
        manuscript.status = previous_status
        manuscript.save(update_fields=["status", "updated"])


def incorporate_translation(translation, user=None, *, validate=True):
    if (
        translation.role != ManuscriptRole.TRANSLATION
        or translation.source_manuscript_id is None
    ):
        raise AssemblyError(_("Only a translation can be incorporated."))
    original = translation.source_manuscript
    original.refresh_from_db()
    code = (translation.language or "").strip()
    if code == (original.language or "").strip():
        raise AssemblyError(
            _("Translation language must differ from the original language.")
        )
    if not OriginalLanguage.objects.filter(code=code).exists():
        raise AssemblyError(_("Language is not an original language."))
    if not (translation.subarticle_id or "").strip():
        raise AssemblyError(_("Translation sub-article id is missing."))
    if (
        original.translations.filter(
            language=code,
            incorporation_status=IncorporationStatus.INCORPORATED,
        )
        .exclude(pk=translation.pk)
        .exists()
    ):
        raise AssemblyError(
            _("Another translation in this language is already incorporated.")
        )
    parent_root = _parse_article_xml(original.assembled_xml)
    if not _article_is_complete(parent_root):
        raise AssemblyError(_("Original article XML is incomplete."))
    translation_root = _parse_article_xml(translation.assembled_xml)
    if not _article_is_complete(translation_root):
        raise AssemblyError(_("Translation article XML is incomplete."))
    if (translation_root.get(XML_LANG) or "").strip() != code:
        raise AssemblyError(
            _("Translation article language does not match the manuscript language.")
        )
    if not (translation.id_suffix or "").strip():
        used = {
            value
            for value in original.translations.exclude(pk=translation.pk).values_list(
                "id_suffix", flat=True
            )
            if value
        }
        number = 0
        while f"{number:02d}" in used:
            number += 1
        translation.id_suffix = f"{number:02d}"
    sub = _build_translation_subarticle(translation, parent_root)
    replaced = False
    for child in list(parent_root):
        if etree.QName(child).localname != "sub-article":
            continue
        if (child.get("id") or "") != translation.subarticle_id:
            continue
        index = list(parent_root).index(child)
        parent_root.remove(child)
        parent_root.insert(index, sub)
        replaced = True
        break
    if not replaced:
        parent_root.append(sub)
    original.assembled_xml = _serialize_article(parent_root)
    translation.incorporation_status = IncorporationStatus.INCORPORATED
    translation.incorporated_at = timezone.now()
    translation.incorporate_requested = False
    translation_fields = [
        "id_suffix",
        "incorporation_status",
        "incorporated_at",
        "incorporate_requested",
        "updated",
    ]
    original_fields = ["assembled_xml", "updated"]
    if user is not None:
        translation.updated_by = user
        original.updated_by = user
        translation_fields.append("updated_by")
        original_fields.append("updated_by")
    with transaction.atomic():
        original.save(update_fields=original_fields)
        translation.save(update_fields=translation_fields)
        if validate:
            _validate_without_status_change(original, user)
    return translation


def withdraw_translation(translation, user=None):
    if translation.role != ManuscriptRole.TRANSLATION:
        raise AssemblyError(_("Only a translation can be withdrawn."))
    if translation.incorporation_status != IncorporationStatus.INCORPORATED:
        raise AssemblyError(_("Translation is not incorporated."))
    original = translation.source_manuscript
    if original is None:
        raise AssemblyError(_("Original manuscript was not found."))
    original.refresh_from_db()
    parent_root = _parse_article_xml(original.assembled_xml)
    for child in list(parent_root):
        if etree.QName(child).localname != "sub-article":
            continue
        if (child.get("id") or "") != (translation.subarticle_id or ""):
            continue
        parent_root.remove(child)
    original.assembled_xml = _serialize_article(parent_root)
    translation.incorporation_status = IncorporationStatus.WITHDRAWN
    translation.withdrawn_at = timezone.now()
    translation_fields = ["incorporation_status", "withdrawn_at", "updated"]
    original_fields = ["assembled_xml", "updated"]
    if user is not None:
        translation.updated_by = user
        original.updated_by = user
        translation_fields.append("updated_by")
        original_fields.append("updated_by")
    with transaction.atomic():
        original.save(update_fields=original_fields)
        translation.save(update_fields=translation_fields)
        _validate_without_status_change(original, user)
    return translation


def related_articles_kwargs(manuscript):
    """Argumentos de <related-article> para generate_xml_sps."""
    if not is_simple(manuscript):
        return {}
    marked = manuscript.body_marked if isinstance(manuscript.body_marked, dict) else {}
    return {
        "related_articles": marked.get("related_articles") or [],
        "related_article_type": required_related_article_type(manuscript.article_type),
    }


def manuscript_back_xml(manuscript):
    """<ref-list> do documento; vazio para documento simples sem referências."""
    if is_simple(manuscript) and not manuscript.references.exists():
        return ""
    return (build_manuscript_ref_list_xml(manuscript) or "").strip()


def assemble_manuscript_xml(manuscript, allow_partial=False):
    front_xml = (manuscript.front_marked_xml or "").strip()
    body_xml = (manuscript.body_marked_xml or "").strip()
    back_xml = manuscript_back_xml(manuscript)
    if not allow_partial:
        if not front_xml:
            raise AssemblyError(_("Front XML is missing"))
        if not body_xml:
            raise AssemblyError(_("Body XML is missing"))
        # Documento simples pode não ter lista de referências.
        if not back_xml and not is_simple(manuscript):
            raise AssemblyError(_("Reference list XML is missing"))
    elif not (front_xml or body_xml or back_xml):
        raise AssemblyError(_("Front XML is missing"))
    xml = generate_xml_sps(
        front_xml or "<front/>",
        body_xml or "<body/>",
        back_xml or "<back/>",
        article_type=manuscript.article_type,
        language=manuscript.language or None,
        specific_use=manuscript.specific_use,
        **related_articles_kwargs(manuscript),
    )
    translation_language = (manuscript.language or "").strip()
    if manuscript.role == ManuscriptRole.TRANSLATION and translation_language:
        root = _parse_article_xml(xml)
        root.set(XML_LANG, translation_language)
        xml = _serialize_article(root)
    if manuscript.pk and manuscript.role == ManuscriptRole.ORIGINAL:
        incorporated = list(
            manuscript.translations.filter(
                incorporation_status=IncorporationStatus.INCORPORATED
            ).order_by("subarticle_id", "pk")
        )
        if incorporated:
            root = _parse_article_xml(xml)
            for translation in incorporated:
                root.append(_build_translation_subarticle(translation, root))
            xml = _serialize_article(root)
    manuscript.assembled_xml = xml
    manuscript.save(update_fields=["assembled_xml", "updated"])
    return xml


def refresh_assembled_xml(manuscript, allow_partial=False):
    front_xml = (manuscript.front_marked_xml or "").strip()
    body_xml = (manuscript.body_marked_xml or "").strip()
    back_xml = manuscript_back_xml(manuscript)
    complete = bool(front_xml and body_xml and (back_xml or is_simple(manuscript)))
    if not allow_partial:
        if not complete:
            return None
        xml = assemble_manuscript_xml(manuscript)
        if manuscript.role != ManuscriptRole.TRANSLATION:
            return xml
        status = manuscript.incorporation_status or IncorporationStatus.DRAFT
        requested = manuscript.incorporate_requested
        if requested or status == IncorporationStatus.INCORPORATED:
            try:
                incorporate_translation(manuscript, user=manuscript.updated_by)
            except AssemblyError:
                if status in {
                    IncorporationStatus.WITHDRAWN,
                    IncorporationStatus.INCORPORATED,
                }:
                    return xml
                manuscript.incorporation_status = IncorporationStatus.MARKED
                manuscript.save(update_fields=["incorporation_status", "updated"])
            return xml
        if status == IncorporationStatus.WITHDRAWN:
            return xml
        if status != IncorporationStatus.MARKED:
            manuscript.incorporation_status = IncorporationStatus.MARKED
            manuscript.save(update_fields=["incorporation_status", "updated"])
        return xml
    if (
        not complete
        and manuscript.role == ManuscriptRole.TRANSLATION
        and manuscript.incorporation_status == IncorporationStatus.INCORPORATED
        and (manuscript.assembled_xml or "").strip()
    ):
        return manuscript.assembled_xml
    try:
        return assemble_manuscript_xml(manuscript, allow_partial=True)
    except AssemblyError, ValueError:
        return None


def generate_packtools_pdf(xml_text, xml_name, figures):
    tmp = tempfile.mkdtemp(prefix="sps-pdf-")
    try:
        figures = list(figures)
        asset_hrefs = []
        stripped_xml = re.sub(r"<!DOCTYPE[^>]+>", "", xml_text, count=1)
        try:
            asset_root = etree.fromstring(stripped_xml.encode("utf-8"))
        except etree.XMLSyntaxError:
            asset_root = None
        if asset_root is not None:
            promote_encoded_formulas(asset_root)
            xml_text = etree.tostring(asset_root, encoding="unicode")
            graphics = asset_root.xpath(
                ".//*[local-name()='graphic' or local-name()='inline-graphic']"
            )
            for index, graphic in enumerate(graphics, start=1):
                href = _graphic_href(graphic)
                if (
                    not href
                    or href.startswith(("http://", "https://"))
                    or os.path.isabs(href)
                ):
                    continue
                figure = _figure_for_href(figures, href, index)
                if figure is None:
                    base, ext = os.path.splitext(href)
                    if len(base) > 3 and base[-3] == "-" and base[-2:].isalpha():
                        plain = f"{base[:-3]}{ext}" if ext else base[:-3]
                        figure = _figure_for_href(figures, plain, index)
                if figure is not None:
                    asset_hrefs.append((href, figure))
        for figure in figures:
            if figure.href:
                asset_hrefs.append((figure.href, figure))
        written_assets = set()
        for href, figure in asset_hrefs:
            if not figure.image_id or not figure.image or not figure.image.file:
                continue
            relative = href.replace("\\", "/").split("?")[0].split("#")[0].lstrip("/")
            if not relative or relative.startswith("..") or "/../" in f"/{relative}":
                continue
            dest = os.path.normpath(os.path.join(tmp, relative))
            root_dir = os.path.normpath(tmp)
            if os.path.commonpath([dest, root_dir]) != root_dir:
                continue
            asset_key = (dest, figure.pk)
            if asset_key in written_assets:
                continue
            written_assets.add(asset_key)
            parent = os.path.dirname(dest)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with figure.image.file.open("rb") as src, open(dest, "wb") as dst:
                dst.write(src.read())
        xml_path = os.path.join(tmp, xml_name)
        with open(xml_path, "w", encoding="utf-8") as fh:
            fh.write(xml_text)
        layout = (getattr(settings, "PACKTOOLS_PDF_LAYOUT", "") or "").strip()
        if layout and os.path.isfile(layout):
            base_layout = layout
        else:
            base_layout = _DEFAULT_PDF_LAYOUT
        xml_tree = packtools_xml_utils.get_xml_tree(xml_path)
        if isinstance(xml_tree, etree._Element | etree._ElementTree):
            root_el = (
                xml_tree.getroot()
                if isinstance(xml_tree, etree._ElementTree)
                else xml_tree
            )
            if not root_el.get("article-type"):
                root_el.set("article-type", "research-article")
            if not root_el.get("{http://www.w3.org/XML/1998/namespace}lang"):
                root_el.set("{http://www.w3.org/XML/1998/namespace}lang", "en")
            front_el = root_el.find("front")
            if front_el is None:
                front_el = etree.SubElement(root_el, "front")
            if root_el.find(".//journal-title") is None:
                jm = front_el.find("journal-meta")
                if jm is None:
                    jm = etree.SubElement(front_el, "journal-meta")
                jtg = jm.find("journal-title-group")
                if jtg is None:
                    jtg = etree.SubElement(jm, "journal-title-group")
                etree.SubElement(jtg, "journal-title").text = ""
            am = front_el.find("article-meta")
            if am is None:
                am = etree.SubElement(front_el, "article-meta")
            if root_el.find('.//article-id[@pub-id-type="doi"]') is None:
                doi_el = etree.SubElement(
                    am, "article-id", attrib={"pub-id-type": "doi"}
                )
                doi_el.text = ""
            heading_xpath = './/subj-group[@subj-group-type="heading"]/subject'
            if root_el.find(heading_xpath) is None:
                ac = am.find("article-categories")
                if ac is None:
                    ac = etree.SubElement(am, "article-categories")
                sg = etree.SubElement(
                    ac, "subj-group", attrib={"subj-group-type": "heading"}
                )
                etree.SubElement(sg, "subject").text = ""
            if root_el.find(".//article-title") is None:
                tg = am.find("title-group")
                if tg is None:
                    tg = etree.SubElement(am, "title-group")
                etree.SubElement(tg, "article-title").text = ""
        stem, _ext = os.path.splitext(xml_name)
        binary = (getattr(settings, "LIBREOFFICE_BINARY", "") or "").strip() or None
        produced = []
        for index, (lang, document) in enumerate(
            pipeline_docx_by_language(
                xml_tree,
                {
                    "base_layout": base_layout,
                    "assets_dir": tmp,
                },
            )
        ):
            suffix = "" if index == 0 else f"-{(lang or index)}"
            docx_path = os.path.join(tmp, f"{stem}{suffix}.docx")
            document.save(docx_path)
            pdf_path = convert_docx_to_pdf(docx_path, binary)
            with open(pdf_path, "rb") as fh:
                produced.append((lang, fh.read()))
        if not produced:
            raise AssemblyError(_("PDF generation failed: %s") % "no document")
        return produced
    except AssemblyError:
        raise
    except Exception as exc:
        raise AssemblyError(_("PDF generation failed: %s") % exc) from exc
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _save_or_replace_manuscript_document(
    manuscript, attr_name, filename, content_bytes
):
    doc = getattr(manuscript, attr_name, None)
    if getattr(manuscript, f"{attr_name}_id", None) and doc is not None:
        if doc.file:
            doc.file.delete(save=False)
        doc.file.save(filename, ContentFile(content_bytes), save=True)
        doc.title = filename
        doc.save()
        return doc
    doc = Document(title=filename)
    doc.file.save(filename, ContentFile(content_bytes), save=True)
    setattr(manuscript, attr_name, doc)
    manuscript.save(update_fields=[attr_name, "updated"])
    return doc


def _translation_figures(manuscript):
    if not getattr(manuscript, "pk", None):
        return []
    if manuscript.role != ManuscriptRole.ORIGINAL:
        return []
    figures = []
    incorporated = manuscript.translations.filter(
        incorporation_status=IncorporationStatus.INCORPORATED
    ).order_by("subarticle_id", "pk")
    for translation in incorporated:
        figures.extend(
            translation.figure_files.select_related("image").order_by("number", "pk")
        )
    return figures


def build_sps_zip(
    manuscript,
    include_pdf=False,
    allow_fallback_stem=False,
    pdf_bytes=None,
    translation_pdfs=None,
):
    if not (manuscript.assembled_xml or "").strip():
        assemble_manuscript_xml(manuscript, allow_partial=allow_fallback_stem)
    if manuscript.pk and manuscript.role == ManuscriptRole.ORIGINAL:
        ready = manuscript.translations.exclude(
            incorporation_status=IncorporationStatus.WITHDRAWN
        ).order_by("subarticle_id", "pk")
        for translation in ready:
            xml_text = (translation.assembled_xml or "").strip()
            if not xml_text:
                assembled = None
                try:
                    assembled = assemble_manuscript_xml(translation)
                except AssemblyError:
                    assembled = None
                if assembled:
                    translation.refresh_from_db()
                    xml_text = (translation.assembled_xml or "").strip()
            parsed = None
            if xml_text:
                try:
                    parsed = _parse_article_xml(xml_text)
                except AssemblyError:
                    parsed = None
            if parsed is None or not _article_is_complete(parsed):
                continue
            incorporate_translation(
                translation,
                user=manuscript.updated_by,
                validate=False,
            )
        manuscript.refresh_from_db()
    fallback_stem = (
        f"manuscript-{manuscript.pk or 'draft'}" if allow_fallback_stem else ""
    )
    if manuscript.pk:
        figures = list(
            manuscript.figure_files.model.objects.filter(manuscript_id=manuscript.pk)
            .select_related("image")
            .order_by("number", "pk")
        )
    else:
        figures = list(
            manuscript.figure_files.select_related("image").order_by("number")
        )
    translation_pdfs = list(translation_pdfs or [])
    if include_pdf:
        pdf_figures = list(figures)
        pdf_figures.extend(_translation_figures(manuscript))
        produced = generate_packtools_pdf(
            manuscript.assembled_xml,
            "article.xml",
            pdf_figures,
        )
        pdf_bytes = produced[0][1]
        translation_pdfs = produced[1:]
    elif pdf_bytes is None and manuscript.pk:
        stored = (
            type(manuscript)
            .objects.filter(pk=manuscript.pk)
            .select_related("generated_pdf")
            .first()
        )
        pdf_doc = stored.generated_pdf if stored is not None else None
        if pdf_doc is not None and pdf_doc.file:
            try:
                with pdf_doc.file.open("rb") as pdf_fh:
                    pdf_bytes = pdf_fh.read()
            except OSError:
                pdf_bytes = None
    stem, packed_xml, renames = package_xml_with_sps_names(
        manuscript.assembled_xml,
        acronym=_acronym_from_manuscript(manuscript),
        fallback_stem=fallback_stem,
    )
    if include_pdf and pdf_bytes is not None:
        _save_or_replace_manuscript_document(
            manuscript, "generated_pdf", f"{stem}.pdf", pdf_bytes
        )
    used = set()
    slots = []
    for old_href, new_name, index in renames:
        available = [figure for figure in figures if figure.pk not in used]
        figure = _figure_for_href(available, old_href, index)
        if figure is not None:
            used.add(figure.pk)
        slots.append([new_name, figure])
    for slot in slots:
        if slot[1] is not None:
            continue
        remaining = [figure for figure in figures if figure.pk not in used]
        if not remaining:
            break
        slot[1] = remaining[0]
        used.add(remaining[0].pk)
    entries = [(name, figure) for name, figure in slots if figure is not None]
    for figure in figures:
        if figure.pk in used:
            continue
        entries.append(
            (
                f"{stem}-gf{figure.number:02d}{_figure_extension(figure.href)}",
                figure,
            )
        )
    renamed_translation_figure = False
    if manuscript.pk and manuscript.role == ManuscriptRole.ORIGINAL:
        packed_root = etree.fromstring(packed_xml.encode("utf-8"))
        for sub in packed_root.findall("sub-article"):
            sub_id = (sub.get("id") or "").strip()
            language = (sub.get(XML_LANG) or "").strip()
            translation = manuscript.translations.filter(
                subarticle_id=sub_id,
                incorporation_status=IncorporationStatus.INCORPORATED,
            ).first()
            if translation is None:
                continue
            trans_figures = list(
                translation.figure_files.select_related("image").order_by(
                    "number", "pk"
                )
            )
            used_ids = set()
            graphics = sub.xpath(".//*[local-name()='fig']/*[local-name()='graphic']")
            for index, graphic in enumerate(graphics, start=1):
                href = _graphic_href(graphic)
                if not href or href.startswith(("http://", "https://")):
                    continue
                base, ext = os.path.splitext(href)
                lang_suffix = f"-{language}" if language else ""
                plain = href
                if lang_suffix and base.endswith(lang_suffix):
                    plain = f"{base[: -len(lang_suffix)]}{ext}"
                available = [
                    figure for figure in trans_figures if figure.pk not in used_ids
                ]
                figure = _figure_for_href(available, plain, index)
                if figure is None:
                    figure = _figure_for_href(available, href, index)
                if figure is None:
                    continue
                used_ids.add(figure.pk)
                sps_name = f"{stem}-gf{index:02d}"
                if language:
                    sps_name = f"{sps_name}-{language}"
                sps_name = f"{sps_name}{_figure_extension(href)}"
                for key in list(graphic.attrib):
                    if key == "href" or key.endswith("}href"):
                        graphic.set(key, sps_name)
                        break
                entries.append((sps_name, figure))
                renamed_translation_figure = True
        if renamed_translation_figure:
            packed_xml = etree.tostring(
                packed_root,
                xml_declaration=True,
                encoding="UTF-8",
                doctype=jats_doctype(),
            ).decode("utf-8")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(f"{stem}.xml", packed_xml.encode("utf-8"))
        written_names = set()
        for name, figure in entries:
            if (
                name in written_names
                or not figure.image_id
                or not figure.image
                or not figure.image.file
            ):
                continue
            with figure.image.file.open("rb") as fh:
                payload = fh.read()
            archive.writestr(name, payload)
            written_names.add(name)
        if pdf_bytes:
            archive.writestr(f"{stem}.pdf", pdf_bytes)
        for lang, payload in translation_pdfs:
            code = (lang or "").strip() or "translation"
            archive.writestr(f"{stem}-{code}.pdf", payload)
    buffer.seek(0)
    zip_name = f"{stem}.zip"
    return _save_or_replace_manuscript_document(
        manuscript, "sps_package", zip_name, buffer.read()
    )


def generate_manuscript_pdf_document(manuscript):
    if not (manuscript.assembled_xml or "").strip():
        assemble_manuscript_xml(manuscript, allow_partial=True)
    fallback_stem = f"manuscript-{manuscript.pk or 'draft'}"
    stem = sps_package_stem(
        manuscript.assembled_xml,
        acronym=_acronym_from_manuscript(manuscript),
        fallback_stem=fallback_stem,
    )
    pdf_figures = list(manuscript.figure_files.select_related("image").all())
    pdf_figures.extend(_translation_figures(manuscript))
    produced = generate_packtools_pdf(
        manuscript.assembled_xml,
        "article.xml",
        pdf_figures,
    )
    pdf_bytes = produced[0][1]
    doc = _save_or_replace_manuscript_document(
        manuscript, "generated_pdf", f"{stem}.pdf", pdf_bytes
    )
    build_sps_zip(
        manuscript,
        allow_fallback_stem=True,
        pdf_bytes=pdf_bytes,
        translation_pdfs=produced[1:],
    )
    return doc


def generate_manuscript_html_document(manuscript):
    from django.template.loader import render_to_string

    from manuscript.preview import (
        ManuscriptPreviewError,
        apply_figure_urls,
        figure_urls_for_manuscript,
        preview_article_xml,
        render_article_preview,
        render_article_preview_packtools,
    )

    if not (manuscript.assembled_xml or "").strip():
        assemble_manuscript_xml(manuscript, allow_partial=True)
    fallback_stem = f"manuscript-{manuscript.pk or 'draft'}"
    stem = sps_package_stem(
        manuscript.assembled_xml,
        acronym=_acronym_from_manuscript(manuscript),
        fallback_stem=fallback_stem,
    )
    figure_urls = figure_urls_for_manuscript(manuscript)
    article_xml = preview_article_xml(manuscript, "article")
    try:
        raw_html = render_article_preview_packtools(
            article_xml,
            language=manuscript.language,
        )
        preview_html = apply_figure_urls(
            raw_html,
            figure_urls,
            xml_text=article_xml,
        )
    except ManuscriptPreviewError:
        preview_html = render_article_preview(article_xml, figure_urls=figure_urls)
    rendered = render_to_string(
        "manuscript/article_preview_frame.html",
        {
            "manuscript": manuscript,
            "preview_html": preview_html,
            "part": "article",
        },
    )
    return _save_or_replace_manuscript_document(
        manuscript, "generated_html", f"{stem}.html", rendered.encode("utf-8")
    )
