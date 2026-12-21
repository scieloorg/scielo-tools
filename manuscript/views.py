import json
import re
from pathlib import Path

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError as FormValidationError
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.html import format_html
from django.utils.http import content_disposition_header
from django.utils.translation import gettext_lazy as _
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from lxml import etree
from wagtail.admin.auth import require_admin_access

from body.exceptions import BodyImageError
from body.images import collect_image_assets
from body.utils import expand_encoded_formulas
from manuscript.forms import (
    BackStepForm,
    BodyStepForm,
    FrontStepForm,
    validate_docx_file,
)
from manuscript.i18n import get_manuscript_js_i18n
from manuscript.models import (
    IncorporationStatus,
    Manuscript,
    ManuscriptComparison,
    ManuscriptFigureFile,
    ManuscriptRole,
    ManuscriptStatus,
    OriginalLanguage,
    manuscripts_editable_for_user,
    manuscripts_for_user,
)
from manuscript.preview import (
    ManuscriptPreviewError,
    apply_figure_urls,
    figure_urls_for_manuscript,
    preview_article_xml,
    render_article_preview_packtools,
)
from manuscript.publishers.base import get_publisher, scielo_preview_base_url
from manuscript.services.assembly import (
    AssemblyError,
    assemble_manuscript_xml,
    build_sps_zip,
    incorporate_translation,
    refresh_assembled_xml,
    translation_subarticle_xml,
    withdraw_translation,
)
from manuscript.services.comparison import (
    ComparisonError,
    generate_comparison_report,
    words,
)
from manuscript.services.figures import (
    delete_manuscript_figure,
    rename_manuscript_figure,
    save_manuscript_image_assets,
)
from manuscript.services.intake import (
    ManuscriptIntakeError,
    mark_docx_into_manuscript,
    mark_translation_docx,
)
from manuscript.services.marking import (
    MarkingError,
    align_publication_history,
    append_source_references,
    build_manuscript_ref_list_xml,
    mark_single_reference,
    merge_front_history_from_source,
    save_body_marked,
    save_front_marked,
    save_references_from_payload,
    save_references_marked_xml,
)
from manuscript.services.marking_jobs import (
    enqueue_back,
    enqueue_body,
    enqueue_front,
    marking_status_payload,
)
from manuscript.services.validation import (
    ValidationError,
    confirm_validation_review,
    read_validation_csv,
    response_for_validation_row,
    run_manuscript_validation,
    validation_summary,
)
from manuscript.services.workflow import (
    STEP_ORDER,
    WorkflowError,
    approve_back,
    approve_body,
    approve_front,
    mark_ready,
    open_step,
)
from users.testers import is_tester
from xml_manager.models import SPSPackageValidationStatus


def _manuscript_or_404(request, pk):
    return get_object_or_404(manuscripts_editable_for_user(request.user), pk=pk)


def _original_or_404(request, pk):
    return get_object_or_404(manuscripts_for_user(request.user), pk=pk)


def _deny_tester(request):
    if is_tester(request.user):
        raise PermissionDenied


def _lock_source_for_tester(request, form):
    if is_tester(request.user):
        form.fields["source_text"].disabled = True
        form.fields.pop("docx_file", None)
    return form


def _is_ajax(request):
    return request.headers.get("X-Requested-With") == "XMLHttpRequest" or (
        "application/json" in (request.headers.get("Accept") or "")
    )


def _error_text(exc):
    error_messages = getattr(exc, "messages", None)
    if error_messages:
        return "; ".join(str(item) for item in error_messages)
    return str(exc)


def _ajax_error(message, status=400):
    return JsonResponse(
        {"success": False, "error_message": message},
        status=status,
    )


_WIZARD_STEPS = {
    "front": "manuscript_step_front",
    "body": "manuscript_step_body",
    "back": "manuscript_step_back",
    "xml": "manuscript_step_xml",
    "validate": "manuscript_step_validate",
    "package": "manuscript_step_package",
    "comparison": "manuscript_step_comparison",
}


def _step_url(manuscript, step):
    target = step
    if manuscript.role == ManuscriptRole.TRANSLATION:
        if step == "validate":
            target = "xml"
        elif step not in ("front", "body", "back", "xml"):
            target = "back"
    elif step == "xml":
        target = "validate"
    return reverse(_WIZARD_STEPS[target], args=[manuscript.pk])


def _posted_step(request):
    step = request.POST.get("step") or "back"
    if step not in ("front", "body", "back", "xml"):
        return "back"
    return step


def _serialize_manuscript_figures(manuscript, request=None):
    items = []
    for fig in manuscript.figure_files.select_related("image").order_by("number"):
        html = render_to_string(
            "wagtailadmin/manuscript/figure_upload_item.html",
            {"manuscript": manuscript, "fig": fig},
            request=request,
        )
        items.append(
            {
                "id": fig.pk,
                "number": fig.number,
                "href": fig.href,
                "original_name": fig.original_name,
                "html": html,
            }
        )
    return items


@require_admin_access
@require_http_methods(["GET", "POST"])
def bulk_upload(request):
    _deny_tester(request)
    list_url = reverse("wagtailsnippets_manuscript_manuscript:list")
    is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest" or (
        "application/json" in (request.headers.get("Accept") or "")
    )
    if request.method == "POST":
        files = request.FILES.getlist("files[]") or request.FILES.getlist("source_docx")
        if not files and request.FILES:
            files = [next(iter(request.FILES.values()))]
        if not files:
            msg = str(_("Only .docx files are accepted."))
            if is_ajax:
                return JsonResponse(
                    {"success": False, "error_message": msg}, status=400
                )
            messages.error(request, msg)
            return redirect("manuscript_bulk_upload")

        created_items = []
        errors = []
        seen_ids = set()
        for upload in files:
            try:
                validate_docx_file(upload)
            except FormValidationError as exc:
                err_text = "; ".join(exc.messages)
                errors.append(f"{upload.name}: {err_text}")
                continue

            package_name = Path(getattr(upload, "name", "") or "").stem.strip()
            if not package_name:
                package_name = "untitled"
            manuscript = Manuscript(
                title=package_name,
                creator=request.user,
                updated_by=request.user,
                status=ManuscriptStatus.DRAFT,
            )
            try:
                manuscript, extracted, created = mark_docx_into_manuscript(
                    manuscript,
                    upload,
                    user=request.user,
                    sync_metadata=False,
                )
            except ManuscriptIntakeError as exc:
                errors.append(f"{upload.name}: {exc}")
                continue
            if manuscript.pk in seen_ids:
                continue
            seen_ids.add(manuscript.pk)
            package_html = render_to_string(
                "wagtailadmin/manuscript/bulk_upload_package_item.html",
                {"manuscript": manuscript},
                request=request,
            )
            created_items.append(
                {
                    "manuscript_id": manuscript.pk,
                    "title": manuscript.title,
                    "reused": not created,
                    "warnings": extracted.get("errors") or [],
                    "step_url": reverse("manuscript_step_front", args=[manuscript.pk]),
                    "add_figures_url": reverse(
                        "manuscript_api_add_figure", args=[manuscript.pk]
                    ),
                    "html": package_html,
                }
            )

        if is_ajax:
            if errors and not created_items:
                return JsonResponse(
                    {"success": False, "error_message": "; ".join(errors)},
                    status=400,
                )
            first = created_items[0]
            return JsonResponse(
                {
                    "success": True,
                    "manuscript_id": first["manuscript_id"],
                    "title": first["title"],
                    "reused": first["reused"],
                    "step_url": first["step_url"],
                    "add_figures_url": first["add_figures_url"],
                    "html": first["html"],
                    "redirect_url": list_url,
                }
            )

        for err in errors:
            messages.error(request, err)
        if created_items:
            messages.success(
                request,
                _("%(count)d documento(s) enviado(s) para marcação.")
                % {"count": len(created_items)},
            )
            return redirect(list_url)
        return redirect("manuscript_bulk_upload")

    return render(
        request,
        "wagtailadmin/manuscript/bulk_upload.html",
        {
            "header_title": _("Envio em lote de documentos"),
            "header_icon": "manuscript",
            "list_url": list_url,
            "breadcrumbs_items": [
                {"url": reverse("wagtailadmin_home"), "label": _("Home")},
                {"url": list_url, "label": _("Documentos")},
                {"url": "", "label": _("Bulk upload")},
            ],
        },
    )


def _wizard_context(request, manuscript, step, form=None):
    status_rank = (
        STEP_ORDER.index(manuscript.status) if manuscript.status in STEP_ORDER else 0
    )
    completed_steps = []
    if status_rank > STEP_ORDER.index(ManuscriptStatus.FRONT):
        completed_steps.append("front")
    if status_rank > STEP_ORDER.index(ManuscriptStatus.BODY):
        completed_steps.append("body")
    if status_rank > STEP_ORDER.index(ManuscriptStatus.BACK):
        completed_steps.append("back")
    if status_rank > STEP_ORDER.index(ManuscriptStatus.ASSEMBLED):
        completed_steps.append("validate")
    if status_rank > STEP_ORDER.index(ManuscriptStatus.READY):
        completed_steps.append("package")
    marking_state = marking_status_payload(manuscript)
    marking_active = {
        part: state.get("status") in ("pending", "running")
        for part, state in marking_state.items()
    }
    validation = manuscript.validation
    validate_has_error = False
    validate_is_complete = "validate" in completed_steps
    if validation is not None:
        if (
            validation.status == SPSPackageValidationStatus.ERROR
            or validation.error_message
        ):
            validate_has_error = True
        else:
            rows, report_unreadable = read_validation_csv(
                validation.validation_document
            )
            if report_unreadable:
                validate_has_error = True
            else:
                validate_has_error = any(
                    response_for_validation_row(row) in ("CRITICAL", "ERROR")
                    for row in rows
                )
            if (
                validation.status == SPSPackageValidationStatus.DONE
                and not validate_has_error
            ):
                validate_is_complete = True
    breadcrumbs = [
        {"url": reverse("wagtailadmin_home"), "label": _("Home")},
        {
            "url": reverse("wagtailsnippets_manuscript_manuscript:list"),
            "label": _("Documentos"),
        },
    ]
    if (
        manuscript.role == ManuscriptRole.TRANSLATION
        and manuscript.source_manuscript_id
    ):
        source = manuscript.source_manuscript
        breadcrumbs.append(
            {
                "url": reverse("manuscript_step_front", args=[source.pk]),
                "label": source.title,
            }
        )
    else:
        source = manuscript
    breadcrumbs.append({"url": "", "label": manuscript.title})
    catalog = list(OriginalLanguage.objects.order_by("sort_order", "code"))
    labels = {item.code: str(item) for item in catalog}
    family = [source]
    family.extend(source.translations.order_by("subarticle_id", "pk"))
    wizard_tabs = [
        {
            "label": labels.get(item.language, item.language),
            "url": _step_url(item, step),
            "active": item.pk == manuscript.pk,
        }
        for item in family
    ]
    used = {(item.language or "").strip() for item in family}
    tester = is_tester(request.user)
    available_languages = [
        {"code": item.code, "label": labels[item.code]}
        for item in catalog
        if item.code not in used and not tester
    ]
    translation_xml = ""
    if manuscript.role == ManuscriptRole.TRANSLATION:
        translation_xml = translation_subarticle_xml(manuscript)
        progress_percent = {"front": 25, "body": 50, "back": 75, "xml": 100}.get(
            step, 100
        )
    else:
        progress_percent = {
            "front": 20,
            "body": 40,
            "back": 60,
            "validate": 80,
            "package": 100,
        }.get(step, 100)
    return {
        "manuscript": manuscript,
        "step": step,
        "form": form,
        "completed_steps": completed_steps,
        "marking_state": marking_state,
        "marking_active": marking_active,
        "validate_has_error": validate_has_error,
        "validate_is_complete": validate_is_complete,
        "preview_base_url": scielo_preview_base_url(),
        "js_i18n": get_manuscript_js_i18n(),
        "header_title": manuscript.title,
        "header_icon": "manuscript",
        "translations_source_pk": source.pk,
        "wizard_tabs": wizard_tabs,
        "available_languages": available_languages,
        "progress_percent": progress_percent,
        "is_translation": manuscript.role == ManuscriptRole.TRANSLATION,
        "translation_xml": translation_xml,
        "translation_i18n": {
            "chooseLanguage": _("Escolha o idioma antes de enviar."),
            "uploadFailed": _("Falha no envio."),
        },
        "breadcrumbs_items": breadcrumbs,
        "is_tester": tester,
        "comparison": ManuscriptComparison.objects.filter(
            manuscript=manuscript
        ).first(),
    }


@require_admin_access
def step_front(request, pk):
    manuscript = _manuscript_or_404(request, pk)
    if manuscript.status == ManuscriptStatus.DRAFT:
        open_step(manuscript, ManuscriptStatus.FRONT, user=request.user)

    form = _lock_source_for_tester(
        request,
        FrontStepForm(
            request.POST or None,
            request.FILES or None,
            initial={"source_text": manuscript.front_source_text},
        ),
    )
    if request.method == "POST":
        action = request.POST.get("action", "")
        if action in ("save_source", "mark"):
            source_ready = False
            extracted_counts = None
            if form.is_valid():
                try:
                    text, extracted_counts = form.extract_text()
                except FormValidationError as exc:
                    if (
                        action == "mark"
                        and not form.cleaned_data.get("docx_file")
                        and (manuscript.front_source_text or "").strip()
                    ):
                        text = manuscript.front_source_text
                    else:
                        form.add_error(None, exc)
                        text = None
                if text is not None:
                    manuscript.front_source_text = text
                    update_fields = ["front_source_text", "updated"]
                    if extracted_counts:
                        manuscript.front_counts = extracted_counts
                        update_fields.append("front_counts")
                    manuscript.save(update_fields=update_fields)
                    source_ready = True
            if action == "save_source" and source_ready:
                merge_front_history_from_source(manuscript, user=request.user)
                messages.success(request, _("Front source saved."))
                return redirect("manuscript_step_front", pk=pk)
            if action == "mark" and source_ready:
                try:
                    enqueue_front(
                        manuscript,
                        user=request.user,
                        counts=extracted_counts or manuscript.front_counts,
                    )
                    messages.success(request, _("Front marking started."))
                except MarkingError as exc:
                    messages.error(request, str(exc))
                return redirect("manuscript_step_front", pk=pk)
        if action == "save_marked_xml":
            xml_text = request.POST.get("front_marked_xml", "")
            try:
                etree.fromstring(xml_text.encode("utf-8"))
            except etree.XMLSyntaxError:
                messages.error(request, _("Invalid front XML."))
            else:
                manuscript.front_marked_xml = xml_text
                manuscript.updated_by = request.user
                manuscript.save(
                    update_fields=["front_marked_xml", "updated", "updated_by"]
                )
                refresh_assembled_xml(manuscript)
                messages.success(request, _("Marked text saved."))
            return redirect("manuscript_step_front", pk=pk)
        if action == "approve":
            try:
                approve_front(manuscript, user=request.user)
                messages.success(request, _("Front approved."))
                return redirect("manuscript_step_body", pk=pk)
            except WorkflowError as exc:
                messages.error(request, str(exc))

    stored = manuscript.front_marked
    marked = stored if isinstance(stored, dict) else {}
    aligned = align_publication_history(marked, manuscript.front_marked_xml or "")
    if aligned != marked:
        save_front_marked(manuscript, aligned, user=request.user)
    context = _wizard_context(request, manuscript, "front", form)
    context["marked_json"] = json.dumps(manuscript.front_marked or {})
    context["core_infos_json"] = json.dumps(manuscript.front_core_infos or {})
    return render(request, "wagtailadmin/manuscript/step_front.html", context)


@require_admin_access
def step_body(request, pk):
    manuscript = _manuscript_or_404(request, pk)
    form = _lock_source_for_tester(
        request,
        BodyStepForm(
            request.POST or None,
            request.FILES or None,
            initial={"source_text": manuscript.body_source_text},
            reserved_numbers=list(
                manuscript.figure_files.values_list("number", flat=True)
            ),
        ),
    )
    if request.method == "POST":
        action = request.POST.get("action", "")
        if action in ("save_source", "mark"):
            source_ready = False
            if form.is_valid():
                try:
                    body_text, tables, figures = form.extract_text()
                except FormValidationError as exc:
                    if (
                        action == "mark"
                        and not form.cleaned_data.get("docx_file")
                        and (manuscript.body_source_text or "").strip()
                    ):
                        body_text = manuscript.body_source_text
                        tables, figures = None, None
                    else:
                        form.add_error(None, exc)
                        body_text = None
                if body_text is not None:
                    manuscript.body_source_text = body_text
                    if tables is not None:
                        manuscript.body_tables = tables
                    if figures is not None:
                        manuscript.body_figures = figures
                    manuscript.save(
                        update_fields=[
                            "body_source_text",
                            "body_tables",
                            "body_figures",
                            "updated",
                        ]
                    )
                    image_assets = form.cleaned_data.get("image_assets") or {}
                    if image_assets:
                        images_zip = form.cleaned_data.get("images_zip")
                        collection_name = ""
                        if images_zip:
                            collection_name = Path(
                                getattr(images_zip, "name", "") or ""
                            ).stem.strip()
                        if not collection_name:
                            collection_name = (manuscript.title or "").strip()
                        if not collection_name:
                            collection_name = f"manuscript-{manuscript.pk}"
                        save_manuscript_image_assets(
                            manuscript,
                            image_assets,
                            collection_name=collection_name,
                        )
                    source_ready = True
            if action == "save_source" and source_ready:
                messages.success(request, _("Body source saved."))
                return redirect("manuscript_step_body", pk=pk)
            if action == "mark" and source_ready:
                try:
                    enqueue_body(manuscript, user=request.user)
                    messages.success(request, _("Body marking started."))
                except MarkingError as exc:
                    messages.error(request, str(exc))
                return redirect("manuscript_step_body", pk=pk)
        if action == "save_marked_xml":
            xml_text = request.POST.get("body_marked_xml", "")
            try:
                etree.fromstring(xml_text.encode("utf-8"))
            except etree.XMLSyntaxError:
                messages.error(request, _("Invalid body XML."))
            else:
                manuscript.body_marked_xml = xml_text
                manuscript.updated_by = request.user
                manuscript.save(
                    update_fields=["body_marked_xml", "updated", "updated_by"]
                )
                refresh_assembled_xml(manuscript)
                messages.success(request, _("Marked text saved."))
            return redirect("manuscript_step_body", pk=pk)
        if action == "approve":
            try:
                approve_body(manuscript, user=request.user)
                messages.success(request, _("Body approved."))
                return redirect("manuscript_step_back", pk=pk)
            except WorkflowError as exc:
                messages.error(request, str(exc))
        if action == "back":
            open_step(manuscript, ManuscriptStatus.FRONT, user=request.user)
            return redirect("manuscript_step_front", pk=pk)

    context = _wizard_context(request, manuscript, "body", form)
    context["marked_json"] = json.dumps(
        expand_encoded_formulas(json.loads(json.dumps(manuscript.body_marked or {})))
    )
    return render(request, "wagtailadmin/manuscript/step_body.html", context)


@require_admin_access
def step_back(request, pk):
    manuscript = _manuscript_or_404(request, pk)
    form = _lock_source_for_tester(
        request,
        BackStepForm(
            request.POST or None,
            request.FILES or None,
            initial={"source_text": manuscript.references_source_text},
        ),
    )
    if request.method == "POST":
        action = request.POST.get("action", "")
        if action in ("save_source", "mark"):
            source_ready = False
            if form.is_valid():
                try:
                    references_text = form.extract_text()
                except FormValidationError as exc:
                    if (
                        action == "mark"
                        and not form.cleaned_data.get("docx_file")
                        and (manuscript.references_source_text or "").strip()
                    ):
                        references_text = manuscript.references_source_text
                    else:
                        form.add_error(None, exc)
                        references_text = None
                if references_text is not None:
                    manuscript.references_source_text = references_text
                    manuscript.save(update_fields=["references_source_text", "updated"])
                    source_ready = True
            if action == "save_source" and source_ready:
                append_source_references(manuscript, user=request.user)
                messages.success(request, _("References source saved."))
                return redirect("manuscript_step_back", pk=pk)
            if action == "mark" and source_ready:
                try:
                    enqueue_back(manuscript, user=request.user)
                    messages.success(request, _("References marking started."))
                except MarkingError as exc:
                    messages.error(request, str(exc))
                return redirect("manuscript_step_back", pk=pk)
        if action == "save_marked_xml":
            xml_text = request.POST.get("references_marked_xml", "")
            try:
                save_references_marked_xml(manuscript, xml_text, user=request.user)
            except MarkingError as exc:
                messages.error(request, str(exc))
            else:
                messages.success(request, _("Marked text saved."))
            return redirect("manuscript_step_back", pk=pk)
        if action == "approve":
            try:
                approve_back(manuscript, user=request.user)
                if manuscript.role == ManuscriptRole.TRANSLATION:
                    assembled = refresh_assembled_xml(manuscript)
                    if assembled is None:
                        assemble_manuscript_xml(manuscript)
                    manuscript.refresh_from_db()
                    if (
                        manuscript.incorporation_status
                        == IncorporationStatus.INCORPORATED
                    ):
                        messages.success(
                            request,
                            _("Back approved and translation incorporated."),
                        )
                    else:
                        messages.success(request, _("Back approved and XML assembled."))
                    return redirect("manuscript_step_xml", pk=pk)
                assemble_manuscript_xml(manuscript)
                messages.success(request, _("Back approved and XML assembled."))
                return redirect("manuscript_step_validate", pk=pk)
            except (WorkflowError, AssemblyError) as exc:
                messages.error(request, str(exc))
        if action == "back":
            open_step(manuscript, ManuscriptStatus.BODY, user=request.user)
            return redirect("manuscript_step_body", pk=pk)

    references = list(manuscript.references.all().order_by("sort_order"))
    references_marked_xml = ""
    if references:
        references_marked_xml = build_manuscript_ref_list_xml(manuscript)
    context = _wizard_context(request, manuscript, "back", form)
    context["references_marked_xml"] = references_marked_xml
    context["references_json"] = json.dumps(
        [
            {
                "id": ref.pk,
                "mixed_citation": ref.mixed_citation,
                "marked": ref.marked,
                "marked_xml": ref.marked_xml,
            }
            for ref in references
        ]
    )
    return render(request, "wagtailadmin/manuscript/step_back.html", context)


@require_admin_access
def step_validate(request, pk):
    manuscript = _manuscript_or_404(request, pk)
    if manuscript.role == ManuscriptRole.TRANSLATION:
        return redirect("manuscript_step_back", pk=pk)
    if request.method == "POST":
        action = request.POST.get("action", "")
        if action in ("save_assembled_xml", "validate"):
            if "assembled_xml" in request.POST:
                xml_text = request.POST.get("assembled_xml", "")
                stripped = re.sub(r"<!DOCTYPE[^>]+>", "", xml_text, count=1)
                try:
                    etree.fromstring(stripped.encode("utf-8"))
                except etree.XMLSyntaxError:
                    messages.error(request, _("Invalid assembled XML."))
                    return redirect("manuscript_step_validate", pk=pk)
                manuscript.assembled_xml = xml_text
                manuscript.updated_by = request.user
                manuscript.save(
                    update_fields=["assembled_xml", "updated", "updated_by"]
                )
                if action == "save_assembled_xml":
                    messages.success(request, _("Assembled XML saved."))
                    return redirect("manuscript_step_validate", pk=pk)
        if action == "validate":
            try:
                run_manuscript_validation(manuscript, user=request.user)
                messages.success(request, _("Validation completed."))
            except Exception as exc:
                messages.error(request, str(exc))
            if ManuscriptComparison.objects.filter(manuscript=manuscript).exists():
                try:
                    generate_comparison_report(manuscript)
                except ComparisonError as exc:
                    messages.warning(request, str(exc))
            return redirect("manuscript_step_validate", pk=pk)
        if action == "confirm":
            try:
                confirm_validation_review(manuscript, user=request.user)
                mark_ready(manuscript, user=request.user)
                messages.success(request, _("Validation review confirmed."))
                return redirect("manuscript_step_package", pk=pk)
            except (ValidationError, WorkflowError) as exc:
                messages.error(request, str(exc))
            return redirect("manuscript_step_validate", pk=pk)

    summary = validation_summary(manuscript)
    context = _wizard_context(request, manuscript, "validate")
    context["summary"] = summary
    return render(request, "wagtailadmin/manuscript/step_validate.html", context)


@require_admin_access
def step_translation_xml(request, pk):
    manuscript = _manuscript_or_404(request, pk)
    if manuscript.role != ManuscriptRole.TRANSLATION:
        return redirect("manuscript_step_validate", pk=pk)
    context = _wizard_context(request, manuscript, "xml")
    return render(request, "wagtailadmin/manuscript/step_translation_xml.html", context)


@require_admin_access
def step_package(request, pk):
    manuscript = _manuscript_or_404(request, pk)
    if manuscript.role == ManuscriptRole.TRANSLATION:
        return redirect("manuscript_step_back", pk=pk)
    if request.method == "POST":
        action = request.POST.get("action", "")
        if action == "build":
            include_pdf = request.POST.get("include_pdf") == "on"
            try:
                build_sps_zip(manuscript, include_pdf=include_pdf)
                messages.success(request, _("SPS package built."))
            except AssemblyError as exc:
                messages.error(request, str(exc))
            return redirect("manuscript_step_package", pk=pk)
    context = _wizard_context(request, manuscript, "package")
    context["publisher_enabled"] = bool(scielo_preview_base_url())
    return render(request, "wagtailadmin/manuscript/step_package.html", context)


@require_admin_access
@require_GET
@xframe_options_sameorigin
def preview_part(request, pk, part):
    manuscript = _manuscript_or_404(request, pk)
    if part not in ("front", "body", "back", "article"):
        return HttpResponse(status=404)
    figure_urls = figure_urls_for_manuscript(manuscript)
    try:
        article_xml = preview_article_xml(manuscript, part)
        html_content = apply_figure_urls(
            render_article_preview_packtools(
                article_xml,
                language=manuscript.language,
            ),
            figure_urls,
            xml_text=article_xml,
        )
    except ManuscriptPreviewError as exc:
        html_content = format_html(
            "<p class='alert alert-danger'>{}</p>",
            str(exc),
        )
    return render(
        request,
        "manuscript/article_preview_frame.html",
        {
            "manuscript": manuscript,
            "preview_html": html_content,
            "part": part,
        },
    )


@require_admin_access
@require_GET
@xframe_options_sameorigin
def preview_pdf(request, pk):
    manuscript = _manuscript_or_404(request, pk)
    document = manuscript.generated_pdf
    handle = None
    if document is not None and document.file:
        try:
            handle = document.file.open("rb")
        except OSError:
            handle = None
    if handle is None:
        return HttpResponse(
            format_html("<p class='alert alert-info'>{}</p>", _("PDF is not ready.")),
            content_type="text/html; charset=utf-8",
        )
    name = Path(document.file.name).name or "article.pdf"
    response = FileResponse(handle, content_type="application/pdf")
    response["Content-Disposition"] = content_disposition_header(False, name)
    return response


@require_admin_access
@require_http_methods(["POST"])
def api_save_front(request, pk):
    manuscript = _manuscript_or_404(request, pk)
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except json.JSONDecodeError:
        return JsonResponse({"error": _("Invalid JSON")}, status=400)
    marked = payload.get("marked")
    try:
        save_front_marked(manuscript, marked, user=request.user)
    except MarkingError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse(
        {
            "marked": manuscript.front_marked,
            "marked_xml": manuscript.front_marked_xml,
            "preview_url": reverse("manuscript_preview_part", args=[pk, "front"]),
        }
    )


@require_admin_access
@require_http_methods(["POST"])
def api_save_body(request, pk):
    manuscript = _manuscript_or_404(request, pk)
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except json.JSONDecodeError:
        return JsonResponse({"error": _("Invalid JSON")}, status=400)
    marked = payload.get("marked")
    try:
        save_body_marked(manuscript, marked, user=request.user)
    except MarkingError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse(
        {
            "marked": manuscript.body_marked,
            "marked_xml": manuscript.body_marked_xml,
            "preview_url": reverse("manuscript_preview_part", args=[pk, "body"]),
        }
    )


@require_admin_access
@require_http_methods(["POST"])
def api_save_back(request, pk):
    manuscript = _manuscript_or_404(request, pk)
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except json.JSONDecodeError:
        return JsonResponse({"error": _("Invalid JSON")}, status=400)
    references = payload.get("references") or []
    try:
        save_references_from_payload(manuscript, references, user=request.user)
    except MarkingError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    refs = list(manuscript.references.all().order_by("sort_order"))
    return JsonResponse(
        {
            "references": [
                {
                    "id": ref.pk,
                    "mixed_citation": ref.mixed_citation,
                    "marked": ref.marked,
                    "marked_xml": ref.marked_xml,
                }
                for ref in refs
            ],
            "preview_url": reverse("manuscript_preview_part", args=[pk, "back"]),
        }
    )


@require_admin_access
@require_GET
def api_marking_status(request, pk):
    manuscript = _manuscript_or_404(request, pk)
    return JsonResponse(marking_status_payload(manuscript))


@require_admin_access
@require_POST
def api_remark_reference(request, pk, ref_pk):
    manuscript = _manuscript_or_404(request, pk)
    if is_tester(request.user):
        ref = get_object_or_404(manuscript.references, pk=ref_pk)
        citation = " ".join(words(ref.mixed_citation))
        source = " ".join(words(manuscript.references_source_text))
        if not citation or citation not in source:
            return JsonResponse(
                {"error": _("Only references from the DOCX can be marked.")},
                status=403,
            )
    try:
        ref = mark_single_reference(manuscript, ref_pk, user=request.user)
    except MarkingError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse(
        {
            "id": ref.pk,
            "mixed_citation": ref.mixed_citation,
            "marked": ref.marked,
            "marked_xml": ref.marked_xml,
        }
    )


@require_admin_access
@require_POST
def api_add_figure(request, pk):
    manuscript = _manuscript_or_404(request, pk)
    uploads = request.FILES.getlist("files[]") or request.FILES.getlist("images")
    images_zip = request.FILES.get("images_zip")
    if not uploads and not images_zip and request.FILES:
        uploads = [next(iter(request.FILES.values()))]
    image_files = []
    for item in uploads:
        name = (getattr(item, "name", "") or "").lower()
        if name.endswith(".zip") and images_zip is None:
            images_zip = item
        else:
            image_files.append(item)
    if not image_files and not images_zip:
        return JsonResponse(
            {"success": False, "error_message": str(_("No image files provided."))},
            status=400,
        )
    reserved = list(manuscript.figure_files.values_list("number", flat=True))
    try:
        assets = collect_image_assets(
            images=image_files,
            images_zip=images_zip,
            allow_any_filename=True,
            reserved_numbers=reserved,
        )
    except BodyImageError as exc:
        return JsonResponse(
            {"success": False, "error_message": str(exc)},
            status=400,
        )
    if not assets:
        return JsonResponse(
            {"success": False, "error_message": str(_("No valid images found."))},
            status=400,
        )
    save_manuscript_image_assets(manuscript, assets)
    return JsonResponse(
        {
            "success": True,
            "figures": _serialize_manuscript_figures(manuscript, request=request),
        }
    )


@require_admin_access
@require_POST
def api_update_figure(request, pk, figure_pk):
    manuscript = _manuscript_or_404(request, pk)
    figure_file = get_object_or_404(
        ManuscriptFigureFile, pk=figure_pk, manuscript=manuscript
    )
    is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest" or (
        "application/json" in (request.headers.get("Accept") or "")
    )
    identifier = request.POST.get("href") or request.POST.get("identifier") or ""
    if not identifier and request.body:
        try:
            payload = json.loads(request.body.decode("utf-8"))
        except json.JSONDecodeError:
            payload = {}
        if isinstance(payload, dict):
            identifier = payload.get("href") or payload.get("identifier") or ""
    try:
        rename_manuscript_figure(manuscript, figure_file, identifier)
    except BodyImageError as exc:
        if not is_ajax:
            messages.error(request, str(exc))
            return redirect("manuscript_step_body", pk=pk)
        return JsonResponse(
            {"success": False, "error_message": str(exc)},
            status=400,
        )
    figure_file.refresh_from_db()
    if not is_ajax:
        messages.success(request, _("Image updated."))
        return redirect("manuscript_step_body", pk=pk)
    return JsonResponse(
        {
            "success": True,
            "figure_id": figure_file.pk,
            "number": figure_file.number,
            "href": figure_file.href,
            "figures": _serialize_manuscript_figures(manuscript, request=request),
        }
    )


@require_admin_access
@require_POST
def api_delete_figure(request, pk, figure_pk):
    manuscript = _manuscript_or_404(request, pk)
    figure_file = get_object_or_404(
        ManuscriptFigureFile, pk=figure_pk, manuscript=manuscript
    )
    is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest" or (
        "application/json" in (request.headers.get("Accept") or "")
    )
    delete_manuscript_figure(manuscript, figure_file)
    if not is_ajax:
        return redirect("manuscript_step_body", pk=pk)
    return JsonResponse(
        {
            "success": True,
            "figure_id": figure_pk,
            "figures": _serialize_manuscript_figures(manuscript, request=request),
        }
    )


@require_admin_access
@require_POST
def api_publish(request, pk):
    manuscript = _manuscript_or_404(request, pk)
    publisher = get_publisher()
    try:
        publication = publisher.publish(manuscript)
    except Exception as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse(
        {
            "status": publication.status,
            "preview_url": publication.preview_url,
            "external_id": publication.external_id,
        }
    )


@require_admin_access
@require_http_methods(["GET", "POST"])
def translations(request, pk):
    _deny_tester(request)
    original = _original_or_404(request, pk)
    if request.method == "GET":
        return redirect("manuscript_step_front", pk=original.pk)
    upload = request.FILES.get("file")
    language = request.POST.get("language") or ""
    ajax = _is_ajax(request)
    if not upload:
        message = str(_("Only .docx files are accepted."))
        if ajax:
            return _ajax_error(message)
        messages.error(request, message)
        return redirect("manuscript_step_front", pk=original.pk)
    try:
        validate_docx_file(upload)
        translation = mark_translation_docx(original, language, upload)
    except (FormValidationError, ManuscriptIntakeError) as exc:
        message = _error_text(exc)
        if ajax:
            return _ajax_error(message)
        messages.error(request, message)
        return redirect("manuscript_step_front", pk=original.pk)
    if request.user.is_authenticated:
        translation.updated_by = request.user
        translation.save(update_fields=["updated_by", "updated"])
    step_url = reverse("manuscript_step_front", args=[translation.pk])
    if ajax:
        return JsonResponse(
            {
                "success": True,
                "language": translation.language,
                "step_url": step_url,
            },
            status=201,
        )
    messages.success(request, _("Tradução adicionada."))
    return redirect(step_url)


@require_admin_access
@require_POST
def translation_incorporate(request, pk, translation_pk):
    _deny_tester(request)
    original = _original_or_404(request, pk)
    translation = get_object_or_404(original.translations, pk=translation_pk)
    step = _posted_step(request)
    translation.incorporate_requested = True
    if request.user.is_authenticated:
        translation.updated_by = request.user
    translation.save(update_fields=["incorporate_requested", "updated_by", "updated"])
    original_xml = (original.assembled_xml or "").strip()
    translation_xml = (translation.assembled_xml or "").strip()
    if (
        translation.incorporation_status != IncorporationStatus.INCORPORATED
        and original_xml
        and translation_xml
    ):
        try:
            incorporate_translation(translation, user=request.user)
        except AssemblyError as exc:
            messages.error(request, _error_text(exc))
            return redirect(_step_url(translation, step))
        messages.success(request, _("Tradução incorporada."))
        return redirect(_step_url(translation, step))
    messages.success(request, _("Incorporação solicitada."))
    return redirect(_step_url(translation, step))


@require_admin_access
@require_POST
def translation_withdraw(request, pk, translation_pk):
    _deny_tester(request)
    original = _original_or_404(request, pk)
    translation = get_object_or_404(original.translations, pk=translation_pk)
    step = _posted_step(request)
    try:
        withdraw_translation(translation, user=request.user)
    except AssemblyError as exc:
        messages.error(request, _error_text(exc))
        return redirect(_step_url(translation, step))
    messages.success(request, _("Tradução retirada."))
    return redirect(_step_url(translation, step))


@require_admin_access
@require_POST
def translation_remove(request, pk, translation_pk):
    _deny_tester(request)
    original = _original_or_404(request, pk)
    translation = get_object_or_404(original.translations, pk=translation_pk)
    step = _posted_step(request)
    if translation.incorporation_status == IncorporationStatus.INCORPORATED:
        try:
            withdraw_translation(translation, user=request.user)
        except AssemblyError as exc:
            messages.error(request, _error_text(exc))
            return redirect(_step_url(translation, step))
    translation.delete()
    messages.success(request, _("Tradução removida."))
    return redirect(_step_url(original, step))


@require_admin_access
@require_http_methods(["GET", "POST"])
def step_comparison(request, pk):
    manuscript = _manuscript_or_404(request, pk)
    comparison = get_object_or_404(ManuscriptComparison, manuscript=manuscript)
    if request.method == "POST":
        try:
            generate_comparison_report(manuscript)
            messages.success(request, _("Comparison report generated."))
        except ComparisonError as exc:
            messages.error(request, str(exc))
        return redirect("manuscript_step_comparison", pk=pk)
    context = _wizard_context(request, manuscript, "comparison")
    context["comparison"] = comparison
    context["report"] = comparison.report or {}
    context["diff_text"] = "\n".join(
        (context["report"].get("diff") or {}).get("lines") or []
    )
    return render(request, "wagtailadmin/manuscript/step_comparison.html", context)


@require_admin_access
@require_GET
def comparison_download(request, pk):
    manuscript = _manuscript_or_404(request, pk)
    comparison = get_object_or_404(ManuscriptComparison, manuscript=manuscript)
    if not comparison.report:
        raise Http404
    payload = {
        "manuscript_id": manuscript.pk,
        "title": manuscript.title,
        "reference_xml_name": comparison.reference_xml_name,
        "docx_similarity": comparison.docx_similarity,
        "report_generated_at": comparison.report_generated_at.isoformat()
        if comparison.report_generated_at
        else None,
        "report": comparison.report,
    }
    response = JsonResponse(payload, json_dumps_params={"ensure_ascii": False})
    response["Content-Disposition"] = content_disposition_header(
        True, f"comparison-{manuscript.pk}.json"
    )
    return response
