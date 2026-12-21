from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from rest_framework.viewsets import GenericViewSet

from manuscript.api.v1.serializers import (
    ManuscriptTranslationSerializer,
    TranslationCreateSerializer,
)
from manuscript.models import Manuscript, manuscripts_for_user
from manuscript.services.assembly import (
    AssemblyError,
    incorporate_translation,
    withdraw_translation,
)
from manuscript.services.intake import ManuscriptIntakeError, mark_translation_docx
from manuscript.services.marking import MarkingError
from manuscript.services.marking_jobs import (
    enqueue_manuscript_marking,
    marking_status_payload,
)
from users.permissions import IsNotTester


def translation_payload(translation, include_marking=False):
    latest = translation.marking_runs.order_by("-pk").first()
    payload = {
        "id": translation.pk,
        "language": translation.language,
        "incorporation_status": translation.incorporation_status,
        "subarticle_id": translation.subarticle_id,
        "status": translation.status,
        "marking_error": latest.error if latest and latest.error else None,
    }
    if include_marking:
        payload["marking_status"] = marking_status_payload(translation)
    return payload


class ManuscriptTranslationViewSet(GenericViewSet):
    permission_classes = [IsAuthenticated, IsNotTester]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    queryset = Manuscript.objects.all()

    def _original(self, request, manuscript_id):
        return get_object_or_404(manuscripts_for_user(request.user), pk=manuscript_id)

    def _translation(self, request, manuscript_id, translation_id):
        original = self._original(request, manuscript_id)
        translation = get_object_or_404(original.translations, pk=translation_id)
        return original, translation

    def list(self, request, manuscript_id=None):
        original = self._original(request, manuscript_id)
        translations = original.translations.prefetch_related("marking_runs").order_by(
            "subarticle_id", "pk"
        )
        payload = [translation_payload(translation) for translation in translations]
        serialized = ManuscriptTranslationSerializer(payload, many=True).data
        return JsonResponse(serialized, safe=False)

    def create(self, request, manuscript_id=None):
        original = self._original(request, manuscript_id)
        serializer = TranslationCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return JsonResponse(serializer.errors, status=400)
        try:
            translation = mark_translation_docx(
                original,
                serializer.validated_data["language"],
                serializer.validated_data["file"],
            )
        except ManuscriptIntakeError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
        if request.user.is_authenticated:
            translation.updated_by = request.user
            translation.save(update_fields=["updated_by", "updated"])
        payload = translation_payload(translation, include_marking=True)
        return JsonResponse(ManuscriptTranslationSerializer(payload).data, status=201)

    def retrieve(self, request, manuscript_id=None, translation_id=None):
        _original, translation = self._translation(
            request, manuscript_id, translation_id
        )
        payload = translation_payload(translation, include_marking=True)
        return JsonResponse(ManuscriptTranslationSerializer(payload).data)

    def mark(self, request, manuscript_id=None, translation_id=None):
        _original, translation = self._translation(
            request, manuscript_id, translation_id
        )
        try:
            enqueue_manuscript_marking(translation, user=request.user)
        except MarkingError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
        payload = translation_payload(translation, include_marking=True)
        return JsonResponse(ManuscriptTranslationSerializer(payload).data)

    def incorporate(self, request, manuscript_id=None, translation_id=None):
        _original, translation = self._translation(
            request, manuscript_id, translation_id
        )
        try:
            incorporate_translation(translation, user=request.user)
        except AssemblyError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
        translation.refresh_from_db()
        payload = translation_payload(translation, include_marking=True)
        return JsonResponse(ManuscriptTranslationSerializer(payload).data)

    def withdraw(self, request, manuscript_id=None, translation_id=None):
        _original, translation = self._translation(
            request, manuscript_id, translation_id
        )
        try:
            withdraw_translation(translation, user=request.user)
        except AssemblyError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
        translation.refresh_from_db()
        payload = translation_payload(translation, include_marking=True)
        return JsonResponse(ManuscriptTranslationSerializer(payload).data)

    def xml(self, request, manuscript_id=None, translation_id=None):
        _original, translation = self._translation(
            request, manuscript_id, translation_id
        )
        return HttpResponse(
            translation.assembled_xml or "",
            content_type="application/xml; charset=utf-8",
        )


class ManuscriptCanonicalXmlView(APIView):
    permission_classes = [IsAuthenticated, IsNotTester]

    def get(self, request, manuscript_id):
        manuscript = get_object_or_404(
            manuscripts_for_user(request.user), pk=manuscript_id
        )
        return HttpResponse(
            manuscript.assembled_xml or "",
            content_type="application/xml; charset=utf-8",
        )
