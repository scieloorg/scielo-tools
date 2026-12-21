from django.urls import path

from manuscript import journeys, views

urlpatterns = [
    path("journeys/", journeys.journey_index, name="manuscript_journeys"),
    path(
        "journeys/<slug:slug>/",
        journeys.journey_detail,
        name="manuscript_journey_detail",
    ),
    path(
        "journeys/<slug:slug>/zip/",
        journeys.journey_zip,
        name="manuscript_journey_zip",
    ),
    path(
        "journeys/sample/<path:name>",
        journeys.journey_sample,
        name="manuscript_journey_sample",
    ),
    path("bulk-upload/", views.bulk_upload, name="manuscript_bulk_upload"),
    path("<int:pk>/front/", views.step_front, name="manuscript_step_front"),
    path("<int:pk>/body/", views.step_body, name="manuscript_step_body"),
    path("<int:pk>/back/", views.step_back, name="manuscript_step_back"),
    path("<int:pk>/xml/", views.step_translation_xml, name="manuscript_step_xml"),
    path("<int:pk>/validate/", views.step_validate, name="manuscript_step_validate"),
    path("<int:pk>/package/", views.step_package, name="manuscript_step_package"),
    path(
        "<int:pk>/comparison/",
        views.step_comparison,
        name="manuscript_step_comparison",
    ),
    path(
        "<int:pk>/comparison/download/",
        views.comparison_download,
        name="manuscript_comparison_download",
    ),
    path("<int:pk>/translations/", views.translations, name="manuscript_translations"),
    path(
        "<int:pk>/translations/<int:translation_pk>/incorporate/",
        views.translation_incorporate,
        name="manuscript_translation_incorporate",
    ),
    path(
        "<int:pk>/translations/<int:translation_pk>/withdraw/",
        views.translation_withdraw,
        name="manuscript_translation_withdraw",
    ),
    path(
        "<int:pk>/translations/<int:translation_pk>/remove/",
        views.translation_remove,
        name="manuscript_translation_remove",
    ),
    path(
        "<int:pk>/preview/pdf/",
        views.preview_pdf,
        name="manuscript_preview_pdf",
    ),
    path(
        "<int:pk>/preview/<str:part>/",
        views.preview_part,
        name="manuscript_preview_part",
    ),
    path(
        "<int:pk>/api/marking-status/",
        views.api_marking_status,
        name="manuscript_api_marking_status",
    ),
    path("<int:pk>/api/front/", views.api_save_front, name="manuscript_api_save_front"),
    path("<int:pk>/api/body/", views.api_save_body, name="manuscript_api_save_body"),
    path("<int:pk>/api/back/", views.api_save_back, name="manuscript_api_save_back"),
    path(
        "<int:pk>/api/references/<int:ref_pk>/remark/",
        views.api_remark_reference,
        name="manuscript_api_remark_reference",
    ),
    path(
        "<int:pk>/api/figures/add/",
        views.api_add_figure,
        name="manuscript_api_add_figure",
    ),
    path(
        "<int:pk>/api/figures/<int:figure_pk>/update/",
        views.api_update_figure,
        name="manuscript_api_update_figure",
    ),
    path(
        "<int:pk>/api/figures/<int:figure_pk>/delete/",
        views.api_delete_figure,
        name="manuscript_api_delete_figure",
    ),
    path("<int:pk>/api/publish/", views.api_publish, name="manuscript_api_publish"),
]
