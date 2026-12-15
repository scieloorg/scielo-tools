from django.conf import settings
from django.urls import path
from rest_framework.routers import DefaultRouter, SimpleRouter

from body.api.v1.views import BodyViewSet
from front.api.v1.views import FrontViewSet
from manuscript.api.v1.views import (
    ManuscriptCanonicalXmlView,
    ManuscriptTranslationViewSet,
)
from reference.api.v1.views import ReferenceViewSet

if settings.DEBUG:
    router = DefaultRouter()
else:
    router = SimpleRouter()

router.register("reference", ReferenceViewSet, basename="reference")
router.register("front", FrontViewSet, basename="front")
router.register("body", BodyViewSet, basename="body")

urlpatterns = [
    path(
        "manuscripts/<int:manuscript_id>/translations/",
        ManuscriptTranslationViewSet.as_view({"get": "list", "post": "create"}),
        name="manuscript-translations",
    ),
    path(
        "manuscripts/<int:manuscript_id>/translations/<int:translation_id>/",
        ManuscriptTranslationViewSet.as_view({"get": "retrieve"}),
        name="manuscript-translation-detail",
    ),
    path(
        "manuscripts/<int:manuscript_id>/translations/<int:translation_id>/mark/",
        ManuscriptTranslationViewSet.as_view({"post": "mark"}),
        name="manuscript-translation-mark",
    ),
    path(
        "manuscripts/<int:manuscript_id>/translations/<int:translation_id>/incorporate/",
        ManuscriptTranslationViewSet.as_view({"post": "incorporate"}),
        name="manuscript-translation-incorporate",
    ),
    path(
        "manuscripts/<int:manuscript_id>/translations/<int:translation_id>/withdraw/",
        ManuscriptTranslationViewSet.as_view({"post": "withdraw"}),
        name="manuscript-translation-withdraw",
    ),
    path(
        "manuscripts/<int:manuscript_id>/translations/<int:translation_id>/xml/",
        ManuscriptTranslationViewSet.as_view({"get": "xml"}),
        name="manuscript-translation-xml",
    ),
    path(
        "manuscripts/<int:manuscript_id>/xml/",
        ManuscriptCanonicalXmlView.as_view(),
        name="manuscript-xml",
    ),
    *router.urls,
]
