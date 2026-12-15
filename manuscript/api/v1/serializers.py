from rest_framework import serializers


class TranslationCreateSerializer(serializers.Serializer):
    language = serializers.CharField()
    file = serializers.FileField()


class ManuscriptTranslationSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    language = serializers.CharField()
    incorporation_status = serializers.CharField(allow_null=True)
    subarticle_id = serializers.CharField(allow_null=True)
    status = serializers.CharField()
    marking_error = serializers.CharField(allow_null=True)
    marking_status = serializers.JSONField(required=False)
