from django.contrib import messages
from django.db.models import Prefetch
from django.http import HttpResponseRedirect
from django.templatetags.static import static
from django.urls import include, path, reverse
from django.utils.html import format_html, format_html_join
from django.utils.translation import gettext_lazy as _
from wagtail import hooks
from wagtail.admin.menu import Menu, MenuItem, SubmenuMenuItem
from wagtail.admin.navigation import get_site_for_user
from wagtail.admin.site_summary import SummaryItem
from wagtail.admin.ui.tables import Column
from wagtail.admin.widgets.button import Button, HeaderButton
from wagtail.snippets.models import register_snippet
from wagtail.snippets.views.snippets import (
    CreateView,
    DeleteView,
    EditView,
    IndexView,
    SnippetViewSet,
)

from config.menu import get_menu_order
from manuscript.document_groups import document_group_for
from manuscript.forms import (
    ManuscriptAdminForm,
    ManuscriptCreateForm,
    SimpleDocumentAdminForm,
)
from manuscript.journeys import JOURNEYS
from manuscript.models import (
    ArticleType,
    Manuscript,
    ManuscriptStatus,
    OriginalLanguage,
    SimpleDocument,
    manuscripts_for_user,
    simple_documents_for_user,
)
from manuscript.services.intake import (
    ManuscriptIntakeError,
    mark_docx_into_manuscript,
)
from manuscript.services.marking_jobs import marking_status_payload
from manuscript.services.workflow import current_step_url_name
from manuscript.views import article_type_mosaic, chosen_article_type


class ManuscriptCreateView(CreateView):
    template_name = "wagtailadmin/manuscript/create.html"
    form_class_for_group = ManuscriptCreateForm

    def get_form_class(self):
        return self.form_class_for_group

    def get_template_names(self):
        if self.request.method == "GET" and chosen_article_type(self.request) is None:
            return ["wagtailadmin/manuscript/choose_type.html"]
        return [type(self).template_name]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        chosen = chosen_article_type(self.request)
        if self.request.method != "GET" or chosen is not None:
            return context
        context["article_types"] = article_type_mosaic(self.request)
        return context

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        chosen = chosen_article_type(self.request)
        if chosen is not None:
            form.fields["article_type"].choices = [(chosen.code, str(chosen))]
            form.fields["article_type"].initial = chosen.code
        return form

    def get_bound_panel(self, form):
        return None

    def form_valid(self, form):
        manuscript = form.save(commit=False)
        manuscript.document_group = document_group_for(
            form.cleaned_data.get("article_type")
        )
        manuscript.creator = self.request.user
        manuscript.updated_by = self.request.user
        manuscript.status = ManuscriptStatus.DRAFT
        docx = form.cleaned_data.get("source_docx")
        created = True
        if docx:
            try:
                manuscript, extracted, created = mark_docx_into_manuscript(
                    manuscript, docx, user=self.request.user
                )
            except ManuscriptIntakeError as exc:
                messages.error(self.request, str(exc))
                return self.form_invalid(form)
            for warning in extracted.get("errors") or []:
                messages.warning(self.request, warning)
        else:
            manuscript.save()

        if created:
            messages.success(
                self.request,
                _("Documento “%(title)s” criado.") % {"title": manuscript.title},
            )
        else:
            messages.success(
                self.request,
                _("Documento “%(title)s” remarcado.") % {"title": manuscript.title},
            )
        return HttpResponseRedirect(
            reverse("manuscript_step_front", args=[manuscript.pk])
        )


class ManuscriptOwnerQuerysetMixin:
    def get_queryset(self):
        return manuscripts_for_user(self.request.user)


class ManuscriptEditView(ManuscriptOwnerQuerysetMixin, EditView):
    pass


class ManuscriptDeleteView(ManuscriptOwnerQuerysetMixin, DeleteView):
    pass


class SimpleDocumentCreateView(CreateView):
    def dispatch(self, request, *args, **kwargs):
        return HttpResponseRedirect(
            reverse("wagtailsnippets_manuscript_manuscript:add")
        )


class SimpleDocumentOwnerQuerysetMixin:
    def get_queryset(self):
        return simple_documents_for_user(self.request.user)


class SimpleDocumentEditView(SimpleDocumentOwnerQuerysetMixin, EditView):
    pass


class SimpleDocumentDeleteView(SimpleDocumentOwnerQuerysetMixin, DeleteView):
    pass


class ManuscriptIndexView(IndexView):
    def get_documents_for_user(self):
        return manuscripts_for_user(self.request.user)

    def get_base_queryset(self):
        return (
            self.get_documents_for_user()
            .select_related("source_document", "validation", "sps_package", "creator")
            .prefetch_related(
                "marking_runs",
                "references",
                Prefetch(
                    "translations",
                    queryset=Manuscript.objects.order_by("subarticle_id", "pk"),
                ),
            )
        )

    def get_header_buttons(self):
        buttons = list(super().get_header_buttons())
        if self.permission_policy.user_has_permission(self.request.user, "add"):
            buttons.append(
                HeaderButton(
                    _("Bulk upload"),
                    url=reverse("manuscript_bulk_upload"),
                    icon_name="upload",
                    priority=20,
                )
            )
        return buttons


class ManuscriptWorkflowColumn(Column):
    def get_value(self, instance):
        url_name = current_step_url_name(instance)
        url = reverse(url_name, args=[instance.pk])
        label = instance.get_status_display()
        return format_html('<a href="{}">{}</a>', url, label)


class ManuscriptProgressColumn(Column):
    def get_value(self, instance):
        overall = marking_status_payload(instance)["overall"]
        percent = overall["percent"]
        status = overall["status"]
        active = status in ("pending", "running")
        status_class = ""
        if active:
            status_class = " is-running"
        elif status == "error":
            status_class = " is-error"
        elif status == "done" or percent == 100:
            status_class = " is-complete"
        status_url = reverse("manuscript_api_marking_status", args=[instance.pk])
        return format_html(
            '<div class="manuscript-list-progress{}" '
            'data-manuscript-list-progress="{}" '
            'data-marking-status-url="{}" '
            'data-marking-active="{}">'
            '<span class="manuscript-list-progress__bar" role="progressbar" '
            'aria-valuemin="0" aria-valuemax="100" aria-valuenow="{}">'
            '<span class="manuscript-list-progress__fill" style="width: {}%"></span>'
            "</span>"
            '<span class="manuscript-list-progress__percent">{}%</span>'
            "</div>",
            status_class,
            instance.pk,
            status_url,
            "true" if active else "false",
            percent,
            percent,
            percent,
        )


class ManuscriptCreatorColumn(Column):
    def get_value(self, instance):
        creator = instance.creator
        if creator is None:
            return "-"
        label = (creator.name or "").strip() or creator.get_full_name().strip()
        return label or creator.get_username()


class ManuscriptTranslationsColumn(Column):
    def get_value(self, instance):
        links = []
        for translation in instance.translations.all():
            code = (translation.language or "").strip().upper()
            if not code:
                continue
            links.append(
                (reverse("manuscript_step_front", args=[translation.pk]), code)
            )
        if not links:
            return ""
        return format_html_join(", ", '<a href="{}">{}</a>', links)


class ManuscriptSourceDocumentColumn(Column):
    def get_value(self, instance):
        doc = super().get_value(instance)
        if not doc:
            return "-"
        try:
            url = doc.url
        except Exception:
            url = doc.file.url
        return format_html('<a href="{}" target="_blank">{}</a>', url, doc.title)


class CatalogCodeColumn(Column):
    def __init__(self, name, catalog_model, **kwargs):
        super().__init__(name, **kwargs)
        self.catalog_model = catalog_model

    def get_value(self, instance):
        code = (super().get_value(instance) or "").strip()
        if not code:
            return "-"
        match = self.catalog_model.objects.filter(code=code).first()
        if match:
            return str(match)
        return code


class ArticleTypeViewSet(SnippetViewSet):
    model = ArticleType
    icon = "list-ul"
    menu_label = _("Article types")
    list_display = ("code", "name", "sort_order")
    search_fields = ("code", "name")
    ordering = ("sort_order", "code")
    add_to_admin_menu = False
    copy_view_enabled = False


register_snippet(ArticleTypeViewSet)


class OriginalLanguageViewSet(SnippetViewSet):
    model = OriginalLanguage
    icon = "list-ul"
    menu_label = _("Original languages")
    list_display = ("code", "name", "sort_order")
    search_fields = ("code", "name")
    ordering = ("sort_order", "code")
    add_to_admin_menu = False
    copy_view_enabled = False


register_snippet(OriginalLanguageViewSet)


class ManuscriptViewSet(SnippetViewSet):
    model = Manuscript
    index_view_class = ManuscriptIndexView
    edit_view_class = ManuscriptEditView
    delete_view_class = ManuscriptDeleteView
    add_view_class = ManuscriptCreateView
    icon = "manuscript"
    menu_name = "manuscript"
    menu_label = _("Documentos")
    menu_icon = "manuscript"
    menu_order = get_menu_order("manuscript")
    add_to_admin_menu = True
    list_display = (
        "title",
        ManuscriptCreatorColumn("creator", label=_("Creator")),
        ManuscriptWorkflowColumn("status", label=_("Status")),
        ManuscriptProgressColumn("progress", label=_("Progress")),
        ManuscriptSourceDocumentColumn("source_document", label=_("Source DOCX")),
        CatalogCodeColumn("article_type", ArticleType, label=_("Article type")),
        CatalogCodeColumn("language", OriginalLanguage, label=_("Original language")),
        ManuscriptTranslationsColumn("translations", label=_("Translations")),
        "updated",
    )
    list_filter = ("status",)
    search_fields = ("title",)
    copy_view_enabled = False


register_snippet(ManuscriptViewSet)

Manuscript.base_form_class = ManuscriptAdminForm


class SimpleDocumentIndexView(IndexView):
    def dispatch(self, request, *args, **kwargs):
        return HttpResponseRedirect(
            reverse("wagtailsnippets_manuscript_manuscript:list")
        )


class SimpleDocumentViewSet(SnippetViewSet):
    model = SimpleDocument
    index_view_class = SimpleDocumentIndexView
    edit_view_class = SimpleDocumentEditView
    delete_view_class = SimpleDocumentDeleteView
    add_view_class = SimpleDocumentCreateView
    icon = "doc-full"
    add_to_admin_menu = False
    copy_view_enabled = False


register_snippet(SimpleDocumentViewSet)

SimpleDocument.base_form_class = SimpleDocumentAdminForm


class ManuscriptsSummaryItem(SummaryItem):
    order = 100
    template_name = "manuscript/home/site_summary_manuscripts.html"

    def get_context_data(self, parent_context):
        site_name = get_site_for_user(self.request.user)["site_name"]
        return {
            "total_manuscripts": manuscripts_for_user(self.request.user).count(),
            "site_name": site_name,
        }

    def is_shown(self):
        return self.request.user.has_perm(
            "manuscript.view_manuscript"
        ) or self.request.user.has_perm("manuscript.change_manuscript")


@hooks.register("construct_homepage_summary_items")
def add_manuscripts_summary_item(request, items):
    items.append(ManuscriptsSummaryItem(request))


@hooks.register("register_icons")
def register_manuscript_icons(icons):
    return icons + ["wagtailadmin/icons/manuscript.svg"]


@hooks.register("insert_global_admin_css")
def manuscript_admin_css():
    return format_html(
        '<link rel="stylesheet" href="{}">',
        static("manuscript/css/wizard.css"),
    )


@hooks.register("insert_global_admin_js")
def manuscript_admin_js():
    return format_html(
        '<script src="{}" defer></script>',
        static("manuscript/js/wizard.js"),
    )


@hooks.register("register_admin_menu_item")
def register_journeys_menu_item():
    menu = Menu(
        items=[
            MenuItem(
                _("Exemplo %(number)s") % {"number": index},
                reverse("manuscript_journey_detail", args=[journey["slug"]]),
                name=f"journey-{journey['slug']}",
                order=index,
            )
            for index, journey in enumerate(JOURNEYS, start=1)
        ]
    )
    return SubmenuMenuItem(
        _("Exemplos de marcação"),
        menu,
        name="journeys",
        icon_name="folder-open-inverse",
        order=get_menu_order("journeys"),
    )


@hooks.register("register_admin_urls")
def register_manuscript_admin_urls():
    return [
        path("manuscript/", include("manuscript.urls")),
    ]


@hooks.register("register_snippet_listing_buttons")
def manuscript_listing_buttons(snippet, user, next_url=None):
    if not isinstance(snippet, Manuscript):
        return
    url_name = current_step_url_name(snippet)
    yield Button(
        _("Continue marking"),
        reverse(url_name, args=[snippet.pk]),
        icon_name="manuscript",
        priority=10,
    )
