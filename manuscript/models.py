from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _
from modelcluster.fields import ParentalKey
from modelcluster.models import ClusterableModel
from PIL import Image as PILImage
from wagtail.admin.panels import FieldPanel
from wagtail.images import get_image_model, get_image_model_string
from wagtail.models import Collection, GroupCollectionPermission, Orderable


class ArticleType(models.Model):
    code = models.CharField(_("Code"), max_length=64, unique=True)
    name = models.CharField(_("Name"), max_length=128)
    description = models.TextField(_("Description"), blank=True)
    sort_order = models.PositiveIntegerField(_("Sort order"), default=0)

    panels = [
        FieldPanel("code"),
        FieldPanel("name"),
        FieldPanel("description"),
        FieldPanel("sort_order"),
    ]

    def __str__(self):
        return f"{self.name} ({self.code})"

    class Meta:
        verbose_name = _("Article type")
        verbose_name_plural = _("Article types")
        ordering = ["sort_order", "code"]


class OriginalLanguage(models.Model):
    code = models.CharField(_("Code"), max_length=16, unique=True)
    name = models.CharField(_("Name"), max_length=128)
    sort_order = models.PositiveIntegerField(_("Sort order"), default=0)

    panels = [
        FieldPanel("code"),
        FieldPanel("name"),
        FieldPanel("sort_order"),
    ]

    def __str__(self):
        return f"{self.name} ({self.code})"

    class Meta:
        verbose_name = _("Original language")
        verbose_name_plural = _("Original languages")
        ordering = ["sort_order", "code"]


class ManuscriptStatus(models.TextChoices):
    DRAFT = "draft", _("Draft")
    FRONT = "front", _("Front")
    BODY = "body", _("Body")
    BACK = "back", _("Back")
    ASSEMBLED = "assembled", _("Assembled")
    VALIDATED = "validated", _("Validated")
    READY = "ready", _("Ready")
    PUBLISHED = "published", _("Published")


class ManuscriptRole(models.TextChoices):
    ORIGINAL = "original", _("Original")
    TRANSLATION = "translation", _("Translation")


class IncorporationStatus(models.TextChoices):
    DRAFT = "draft", _("Draft")
    MARKED = "marked", _("Marked")
    INCORPORATED = "incorporated", _("Incorporated")
    WITHDRAWN = "withdrawn", _("Withdrawn")


class Manuscript(ClusterableModel):
    title = models.CharField(_("Title"), max_length=512)
    status = models.CharField(
        _("Status"),
        max_length=16,
        choices=ManuscriptStatus.choices,
        default=ManuscriptStatus.DRAFT,
    )
    source_document = models.ForeignKey(
        "wagtaildocs.Document",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="manuscripts",
        verbose_name=_("Source DOCX"),
    )
    source_sha256 = models.CharField(
        _("Source SHA256"),
        max_length=64,
        null=True,
        blank=True,
    )
    article_type = models.CharField(
        _("Article type"),
        max_length=64,
        default="research-article",
        help_text=_("Closed list of SciELO PS 1.10 @article-type values."),
    )
    language = models.CharField(
        _("Original language"),
        max_length=16,
        default="pt",
        help_text=_(
            "Closed list of ISO 639-1 codes for the article original language."
        ),
    )
    role = models.CharField(
        _("Role"),
        max_length=16,
        choices=ManuscriptRole.choices,
        default=ManuscriptRole.ORIGINAL,
    )
    source_manuscript = models.ForeignKey(
        "self",
        verbose_name=_("Source manuscript"),
        related_name="translations",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    incorporation_status = models.CharField(
        _("Incorporation status"),
        max_length=16,
        choices=IncorporationStatus.choices,
        null=True,
        blank=True,
    )
    subarticle_id = models.CharField(
        _("Sub-article id"),
        max_length=32,
        null=True,
        blank=True,
    )
    id_suffix = models.CharField(
        _("Id suffix"),
        max_length=8,
        blank=True,
        default="",
    )
    incorporate_requested = models.BooleanField(
        _("Incorporate requested"),
        default=False,
    )
    incorporated_at = models.DateTimeField(
        _("Incorporated at"),
        null=True,
        blank=True,
    )
    withdrawn_at = models.DateTimeField(
        _("Withdrawn at"),
        null=True,
        blank=True,
    )
    specific_use = models.CharField(
        _("SPS version"),
        max_length=32,
        default="sps-1.10",
    )
    front_source_text = models.TextField(_("Front source text"), blank=True)
    front_counts = models.JSONField(_("Front counts"), default=dict, blank=True)
    front_marked = models.JSONField(_("Front marked"), default=dict, blank=True)
    front_marked_xml = models.TextField(_("Front marked XML"), blank=True)
    front_core_infos = models.JSONField(
        _("Front Core infos"),
        default=dict,
        blank=True,
    )
    body_source_text = models.TextField(_("Body source text"), blank=True)
    body_marked = models.JSONField(_("Body marked"), default=dict, blank=True)
    body_marked_xml = models.TextField(_("Body marked XML"), blank=True)
    body_tables = models.JSONField(_("Body tables"), default=list, blank=True)
    body_figures = models.JSONField(_("Body figures"), default=list, blank=True)
    references_source_text = models.TextField(_("References source text"), blank=True)
    assembled_xml = models.TextField(_("Assembled XML"), blank=True)
    sps_package = models.ForeignKey(
        "wagtaildocs.Document",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="manuscript_sps_packages",
        verbose_name=_("SPS package"),
    )
    generated_pdf = models.ForeignKey(
        "wagtaildocs.Document",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="manuscript_generated_pdfs",
        verbose_name=_("Generated PDF"),
    )
    generated_html = models.ForeignKey(
        "wagtaildocs.Document",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="manuscript_generated_htmls",
        verbose_name=_("Generated HTML"),
    )
    validation = models.ForeignKey(
        "xml_manager.SPSPackageValidation",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="manuscripts",
        verbose_name=_("Validation"),
    )
    front_approved_at = models.DateTimeField(
        _("Front approved at"), null=True, blank=True
    )
    body_approved_at = models.DateTimeField(
        _("Body approved at"), null=True, blank=True
    )
    back_approved_at = models.DateTimeField(
        _("Back approved at"), null=True, blank=True
    )
    created = models.DateTimeField(_("Created"), auto_now_add=True)
    updated = models.DateTimeField(_("Updated"), auto_now=True)
    creator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("Creator"),
        related_name="manuscripts_created",
        editable=False,
        on_delete=models.SET_NULL,
        null=True,
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("Updated by"),
        related_name="manuscripts_updated",
        editable=False,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    panels = [
        FieldPanel("title"),
        FieldPanel("status"),
        FieldPanel("source_document"),
        FieldPanel("article_type"),
        FieldPanel("language"),
        FieldPanel("specific_use"),
    ]

    def __str__(self):
        return self.title

    def save(self, **kwargs):
        if self.role == ManuscriptRole.TRANSLATION:
            if not self.source_manuscript_id:
                raise ValidationError(_("A translation requires a source manuscript."))
            if self.pk and self.source_manuscript_id == self.pk:
                raise ValidationError(
                    _("A translation cannot be the source of another translation.")
                )
            parent_role = (
                Manuscript.objects.filter(pk=self.source_manuscript_id)
                .values_list("role", flat=True)
                .first()
            )
            if parent_role == ManuscriptRole.TRANSLATION:
                raise ValidationError(
                    _("A translation cannot be the source of another translation.")
                )
        elif self.source_manuscript_id:
            raise ValidationError(
                _("An original manuscript cannot reference a source manuscript.")
            )
        super().save(**kwargs)

    class Meta:
        verbose_name = _("Documento")
        verbose_name_plural = _("Documentos")
        ordering = ["-updated"]
        constraints = [
            models.UniqueConstraint(
                fields=["creator", "source_sha256"],
                name="uniq_manuscript_creator_source_sha256",
            ),
            models.UniqueConstraint(
                fields=["source_manuscript", "language"],
                condition=models.Q(role=ManuscriptRole.TRANSLATION),
                name="uniq_manuscript_translation_source_language",
            ),
            models.UniqueConstraint(
                fields=["source_manuscript", "subarticle_id"],
                condition=models.Q(role=ManuscriptRole.TRANSLATION),
                name="uniq_manuscript_translation_subarticle_id",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        role=ManuscriptRole.ORIGINAL,
                        source_manuscript__isnull=True,
                    )
                    | models.Q(
                        role=ManuscriptRole.TRANSLATION,
                        source_manuscript__isnull=False,
                    )
                ),
                name="manuscript_source_required_iff_translation",
            ),
        ]


def manuscripts_for_user(user):
    queryset = Manuscript.objects.filter(role=ManuscriptRole.ORIGINAL)
    if getattr(user, "is_superuser", False):
        return queryset
    return queryset.filter(creator=user)


def manuscripts_editable_for_user(user):
    originals = manuscripts_for_user(user)
    return Manuscript.objects.select_related("source_manuscript").filter(
        models.Q(pk__in=originals.values("pk"))
        | models.Q(
            role=ManuscriptRole.TRANSLATION,
            source_manuscript__in=originals,
        )
    )


class ManuscriptFigureFile(Orderable):
    manuscript = ParentalKey(
        Manuscript,
        on_delete=models.CASCADE,
        related_name="figure_files",
    )
    number = models.PositiveIntegerField(_("Figure number"))
    href = models.CharField(_("Href"), max_length=64)
    original_name = models.CharField(_("Original name"), max_length=255)
    image = models.ForeignKey(
        get_image_model_string(),
        verbose_name=_("Image"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    panels = [
        FieldPanel("number"),
        FieldPanel("href"),
        FieldPanel("original_name"),
        FieldPanel("image"),
    ]

    def __str__(self):
        return self.href

    class Meta:
        verbose_name = _("Arquivo de figura do documento")
        verbose_name_plural = _("Arquivos de figura do documento")
        ordering = ["number"]
        constraints = [
            models.UniqueConstraint(
                fields=["manuscript", "number"],
                name="uniq_manuscript_figure_file_number",
            )
        ]


def get_or_create_manuscript_collection(name):
    name = Path(str(name or "")).name.strip()[:255]
    if not name:
        name = "untitled"
    root = Collection.get_first_root_node()
    existing = Collection.objects.child_of(root).filter(name=name).first()
    if existing:
        return existing
    collection = root.add_child(name=name)
    for perm in GroupCollectionPermission.objects.filter(collection=root):
        GroupCollectionPermission.objects.create(
            collection=collection,
            group=perm.group,
            permission=perm.permission,
        )
    return collection


def create_figure_image(title, data, filename, collection=None):
    source = BytesIO(data)
    pil = PILImage.open(source)
    pil.load()
    if pil.mode != "RGB":
        pil = pil.convert("RGB")
    jpeg = BytesIO()
    pil.save(jpeg, format="JPEG")
    jpeg.seek(0)
    width, height = pil.size
    image = get_image_model()(title=title, width=width, height=height)
    if collection is not None:
        image.collection = collection
    image.file.save(filename, ContentFile(jpeg.getvalue(), name=filename), save=False)
    image.width = width
    image.height = height
    image.save()
    return image


class ManuscriptReference(Orderable):
    manuscript = ParentalKey(
        Manuscript,
        on_delete=models.CASCADE,
        related_name="references",
    )
    mixed_citation = models.TextField(_("Mixed citation"), blank=True)
    marked = models.JSONField(_("Marked"), default=dict, blank=True)
    marked_xml = models.TextField(_("Marked XML"), blank=True)
    score = models.IntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(10)],
    )

    panels = [
        FieldPanel("mixed_citation"),
        FieldPanel("marked"),
        FieldPanel("marked_xml"),
        FieldPanel("score"),
    ]

    class Meta:
        verbose_name = _("Referência do documento")
        verbose_name_plural = _("Referências do documento")


class ManuscriptMarkingPart(models.TextChoices):
    FRONT = "front", _("Front")
    BODY = "body", _("Body")
    BACK = "back", _("Back")
    VALIDATE = "validate", _("Validate")
    PDF = "pdf", _("PDF")
    HTML = "html", _("HTML")
    PACKAGE = "package", _("Package")


class ManuscriptMarkingRunStatus(models.TextChoices):
    IDLE = "idle", _("Idle")
    PENDING = "pending", _("Pending")
    RUNNING = "running", _("Running")
    DONE = "done", _("Done")
    ERROR = "error", _("Error")


class ManuscriptMarkingRun(models.Model):
    manuscript = models.ForeignKey(
        Manuscript,
        on_delete=models.CASCADE,
        related_name="marking_runs",
        verbose_name=_("Documento"),
    )
    part = models.CharField(
        _("Part"),
        max_length=16,
        choices=ManuscriptMarkingPart.choices,
    )
    status = models.CharField(
        _("Status"),
        max_length=16,
        choices=ManuscriptMarkingRunStatus.choices,
        default=ManuscriptMarkingRunStatus.IDLE,
    )
    task_id = models.CharField(_("Task id"), max_length=255, blank=True)
    error = models.TextField(_("Error"), blank=True)
    started_at = models.DateTimeField(_("Started at"), null=True, blank=True)
    finished_at = models.DateTimeField(_("Finished at"), null=True, blank=True)
    endpoints = models.CharField(_("Endpoints"), max_length=16, blank=True)

    class Meta:
        verbose_name = _("Execução de marcação do documento")
        verbose_name_plural = _("Execuções de marcação do documento")
        constraints = [
            models.UniqueConstraint(
                fields=["manuscript", "part"],
                name="uniq_manuscript_marking_run_part",
            )
        ]


class ManuscriptPublication(models.Model):
    manuscript = models.ForeignKey(
        Manuscript,
        on_delete=models.CASCADE,
        related_name="publications",
        verbose_name=_("Documento"),
    )
    external_id = models.CharField(_("External ID"), max_length=255, blank=True)
    preview_url = models.URLField(_("Preview URL"), blank=True)
    published_at = models.DateTimeField(_("Published at"), null=True, blank=True)
    status = models.CharField(_("Status"), max_length=32, default="pending")

    class Meta:
        verbose_name = _("Publicação do documento")
        verbose_name_plural = _("Publicações do documento")


class ManuscriptComparison(models.Model):
    manuscript = models.OneToOneField(
        Manuscript,
        on_delete=models.CASCADE,
        related_name="comparison",
        verbose_name=_("Documento"),
    )
    reference_xml = models.TextField(_("Reference XML"))
    reference_xml_name = models.CharField(
        _("Reference XML name"), max_length=255, blank=True
    )
    docx_similarity = models.FloatField(_("DOCX similarity"), default=0)
    report = models.JSONField(_("Comparison report"), default=dict, blank=True)
    report_generated_at = models.DateTimeField(
        _("Report generated at"), null=True, blank=True
    )
    created = models.DateTimeField(_("Created"), auto_now_add=True)
    updated = models.DateTimeField(_("Updated"), auto_now=True)

    class Meta:
        verbose_name = _("Comparação de XML do documento")
        verbose_name_plural = _("Comparações de XML do documento")
