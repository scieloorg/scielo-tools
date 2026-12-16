import time
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from manuscript.services.intake import ManuscriptIntakeError, mark_original_docx

WAIT_SECONDS = 30 * 60
POLL_SECONDS = 5


class Command(BaseCommand):
    help = "Mark an original-language DOCX without a translation."

    def add_arguments(self, parser):
        parser.add_argument("--language", required=True)
        parser.add_argument("--docx", required=True)
        parser.add_argument("--output")

    def handle(self, *args, **options):
        try:
            original = mark_original_docx(options["language"], options["docx"])
        except ManuscriptIntakeError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(str(original.pk))
        output = options["output"]
        if not output:
            return
        deadline = time.monotonic() + WAIT_SECONDS
        announced = False
        while True:
            original.refresh_from_db(fields=["assembled_xml"])
            xml = original.assembled_xml or ""
            if xml.strip():
                destination = Path(output)
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_text(xml, encoding="utf-8")
                self.stdout.write(str(destination.resolve()))
                return
            if time.monotonic() >= deadline:
                raise CommandError(
                    "Marcação Celery ainda não acabou (celeryworker ou Ollama). "
                    "O assembled_xml do original continua vazio."
                )
            if not announced:
                self.stdout.write("Aguardando a marcação (até 30 minutos).")
                announced = True
            time.sleep(POLL_SECONDS)
