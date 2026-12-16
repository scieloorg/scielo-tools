from django.core.management.base import BaseCommand, CommandError

from manuscript.services.intake import ManuscriptIntakeError, mark_translation_docx


class Command(BaseCommand):
    help = "Mark a translation DOCX for an existing original manuscript."

    def add_arguments(self, parser):
        parser.add_argument("pk", type=int)
        parser.add_argument("--language", required=True)
        parser.add_argument("--docx", required=True)
        parser.add_argument("--incorporate", action="store_true")

    def handle(self, *args, **options):
        try:
            translation = mark_translation_docx(
                options["pk"],
                options["language"],
                options["docx"],
                incorporate=options["incorporate"],
            )
        except ManuscriptIntakeError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(str(translation.pk))
