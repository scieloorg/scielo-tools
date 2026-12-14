import hashlib
import time
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from manuscript.models import Manuscript, ManuscriptRole
from manuscript.services.assembly import (
    AssemblyError,
    _article_is_complete,
    _parse_article_xml,
    assemble_manuscript_xml,
    incorporate_translation,
)
from manuscript.services.intake import (
    ManuscriptIntakeError,
    mark_article,
    mark_translation_docx,
)
from xml_manager.assembly import XML_LANG

WAIT_SECONDS = 30 * 60
POLL_SECONDS = 5


class Command(BaseCommand):
    help = "Mark an original DOCX and a translation DOCX."

    def add_arguments(self, parser):
        parser.add_argument("--language", required=True)
        parser.add_argument("--docx", required=True)
        parser.add_argument("--translation-language", required=True)
        parser.add_argument("--translation-docx", required=True)
        parser.add_argument("--incorporate", action="store_true")
        parser.add_argument("--output")

    def handle(
        self,
        language,
        docx,
        translation_language,
        translation_docx,
        incorporate,
        output,
        verbosity,
        settings,
        pythonpath,
        traceback,
        no_color,
        force_color,
        skip_checks,
        stdout=None,
        stderr=None,
    ):
        if output and not incorporate:
            raise CommandError(
                "--output requires --incorporate so the file includes sub-article."
            )
        language_code = (language or "").strip()
        translation_code = (translation_language or "").strip()
        docx_path = Path(docx)
        matched = Q(source_document__title=docx_path.name)
        if docx_path.is_file():
            digest = hashlib.sha256(docx_path.read_bytes()).hexdigest()
            matched = matched | Q(source_sha256=digest)
        originals = Manuscript.objects.filter(
            role=ManuscriptRole.ORIGINAL,
            language=language_code,
        ).filter(matched)
        translation = (
            Manuscript.objects.filter(
                role=ManuscriptRole.TRANSLATION,
                language=translation_code,
                source_manuscript__in=originals,
            )
            .order_by("-pk")
            .select_related("source_manuscript")
            .first()
        )
        try:
            if translation is not None:
                original = translation.source_manuscript
            else:
                original = originals.order_by("-pk").first()
                if original is None:
                    original, translation = mark_article(
                        docx,
                        language_code,
                        translation_docx,
                        translation_code,
                        incorporate=incorporate,
                    )
                else:
                    translation = mark_translation_docx(
                        original,
                        translation_code,
                        translation_docx,
                        incorporate=incorporate,
                    )
        except ManuscriptIntakeError as exc:
            raise CommandError(str(exc)) from exc
        original.refresh_from_db()
        translation.refresh_from_db()
        if incorporate and "<sub-article" not in (original.assembled_xml or ""):
            if not translation.incorporate_requested:
                translation.incorporate_requested = True
                translation.save(update_fields=["incorporate_requested", "updated"])
            parsed = None
            if (translation.assembled_xml or "").strip():
                try:
                    parsed = _parse_article_xml(translation.assembled_xml)
                except AssemblyError:
                    parsed = None
            if parsed is not None and (
                (parsed.get(XML_LANG) or "").strip() != translation_code
            ):
                assemble_manuscript_xml(translation)
                translation.refresh_from_db()
                try:
                    parsed = _parse_article_xml(translation.assembled_xml)
                except AssemblyError:
                    parsed = None
            if _article_is_complete(parsed):
                try:
                    incorporate_translation(
                        translation,
                        user=translation.updated_by,
                    )
                except AssemblyError as exc:
                    if "incomplete" not in str(exc).lower():
                        raise CommandError(str(exc)) from exc
        self.stdout.write(f"{original.pk} {translation.pk}")
        if not output:
            return
        deadline = time.monotonic() + WAIT_SECONDS
        announced = False
        while True:
            original.refresh_from_db(fields=["assembled_xml"])
            xml = original.assembled_xml or ""
            if "<sub-article" in xml:
                destination = Path(output)
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_text(xml, encoding="utf-8")
                self.stdout.write(str(destination.resolve()))
                self.stdout.write("has_sub_article True")
                return
            if time.monotonic() >= deadline:
                if xml.strip():
                    state = "O assembled_xml do original ainda não contém sub-article."
                else:
                    state = "O assembled_xml do original continua vazio."
                raise CommandError(
                    "Marcação Celery ainda não acabou (celeryworker ou Ollama). "
                    + state
                )
            if not announced:
                self.stdout.write(
                    "Aguardando sub-article (marcação Celery, até 30 minutos)."
                )
                announced = True
            time.sleep(POLL_SECONDS)
