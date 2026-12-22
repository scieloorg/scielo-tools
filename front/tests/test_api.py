import json
from unittest.mock import MagicMock

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from front.data_utils import resolve_front_result
from front.exceptions import FrontLlamaUnavailableError
from front.models import Front

SAMPLE_MARKED = {
    "titles": [{"kind": "main", "text": "Título de teste"}],
    "authors": [
        {
            "given_names": "Ana",
            "surname": "Silva",
            "affiliations": ["aff1"],
        }
    ],
    "affiliations": [
        {
            "id": "aff1",
            "orgname": "Universidade Exemplo",
            "city": "São Paulo",
            "country": "Brasil",
            "country_code": "BR",
        }
    ],
    "abstracts": [{"kind": "main", "title": "Resumo", "text": "Texto do resumo."}],
    "keywords": [{"language": "pt", "keywords": ["ciência", "dados"]}],
    "article_ids": [{"pub_id_type": "doi", "value": "10.1590/example"}],
}


@pytest.mark.django_db
def test_api_marks_front_json(monkeypatch):
    monkeypatch.setattr(
        "front.data_utils.mark_front",
        lambda _text: json.dumps(SAMPLE_MARKED),
    )
    User = get_user_model()
    user = User.objects.create_user(username="frontuser", password="pass")
    client = APIClient()
    client.force_authenticate(user=user)

    response = client.post(
        "/api/v1/front/",
        data=json.dumps(
            {
                "front": "Título de teste\nAna Silva\nDOI: 10.1590/example",
                "type": "json",
                "language": "pt",
            }
        ),
        content_type="application/json",
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["data"]["titles"][0]["text"] == "Título de teste"
    assert payload["data"]["article_ids"][0]["value"] == "10.1590/example"
    assert Front.objects.count() == 1


@pytest.mark.django_db
def test_api_fills_journal_title_and_keywords_from_source_text(monkeypatch):
    monkeypatch.setattr(
        "front.data_utils.mark_front",
        lambda _text: json.dumps(
            {
                "titles": [{"kind": "main", "text": "Título de teste"}],
                "authors": [
                    {"given_names": "Felipe", "surname": "Gonzatti"},
                    {"given_names": "Olga", "surname": "Yano"},
                ],
            }
        ),
    )
    User = get_user_model()
    user = User.objects.create_user(username="fronttextfields", password="pass")
    client = APIClient()
    client.force_authenticate(user=user)
    front = (
        "Biota Neotropica 26(2): e20251870, 2026\n"
        "www.scielo.br/bn\n"
        "Felipe Gonzatti https://orcid.org/0000-0003-1971-0558\n"
        "Olga Yano http://orcid.org/0009-0005-7077-5260\n"
        "Keywords: amazon flora; mosses.\n"
        "Palavras-chave: flora amazônica; musgos."
    )
    response = client.post(
        "/api/v1/front/",
        data=json.dumps(
            {
                "front": front,
                "type": "json",
            }
        ),
        content_type="application/json",
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["journal"]["journal_title"] == "Biota Neotropica"
    assert data["keywords"][0]["keywords"] == ["amazon flora", "mosses"]
    assert data["keywords"][1]["keywords"] == ["flora amazônica", "musgos"]
    assert data["authors"][0]["orcid"] == "0000-0003-1971-0558"
    assert data["authors"][1]["orcid"] == "0009-0005-7077-5260"
    assert data["volume"] == "26"
    assert data["issue"] == "2"
    assert data["elocation_id"] == "e20251870"


@pytest.mark.django_db
def test_api_marks_front_xml(monkeypatch):
    monkeypatch.setattr(
        "front.data_utils.mark_front",
        lambda _text: json.dumps(SAMPLE_MARKED),
    )
    User = get_user_model()
    user = User.objects.create_user(username="frontxml", password="pass")
    client = APIClient()
    client.force_authenticate(user=user)

    response = client.post(
        "/api/v1/front/",
        data=json.dumps({"front": "Título de teste\nAna Silva", "type": "xml"}),
        content_type="application/json",
    )

    assert response.status_code == 200
    xml = response.json()["data"]
    assert xml.strip().startswith("<front")
    assert "<article-meta>" in xml
    assert "<article-title>Título de teste</article-title>" in xml


@pytest.mark.django_db
def test_api_requires_front():
    User = get_user_model()
    user = User.objects.create_user(username="frontempty", password="pass")
    client = APIClient()
    client.force_authenticate(user=user)

    response = client.post(
        "/api/v1/front/",
        data=json.dumps({"type": "json"}),
        content_type="application/json",
    )
    assert response.status_code == 400

    response = client.post(
        "/api/v1/front/",
        data=json.dumps({"front": "   ", "type": "json"}),
        content_type="application/json",
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_api_requires_auth():
    client = APIClient()
    response = client.post(
        "/api/v1/front/",
        data=json.dumps({"front": "Título", "type": "json"}),
        content_type="application/json",
    )
    assert response.status_code in (401, 403)


@pytest.mark.django_db
def test_translation_api_requires_auth():
    client = APIClient()
    response = client.get("/api/v1/manuscripts/1/translations/")
    assert response.status_code in (401, 403)
    response = client.post("/api/v1/manuscripts/1/translations/")
    assert response.status_code in (401, 403)
    response = client.get("/api/v1/manuscripts/1/xml/")
    assert response.status_code in (401, 403)


@pytest.mark.django_db
def test_api_returns_503_without_persisting(monkeypatch):
    def raise_unavailable(_text):
        raise FrontLlamaUnavailableError("Front Llama service unavailable")

    monkeypatch.setattr("front.data_utils.mark_front", raise_unavailable)
    User = get_user_model()
    user = User.objects.create_user(username="frontdown", password="pass")
    client = APIClient()
    client.force_authenticate(user=user)

    response = client.post(
        "/api/v1/front/",
        data=json.dumps({"front": "Título de teste", "type": "json"}),
        content_type="application/json",
    )
    assert response.status_code == 503
    assert "Llama model is not available" in response.json()["error"]
    assert Front.objects.count() == 0


@pytest.mark.django_db
def test_api_reuses_checksum_cache(monkeypatch):
    calls = MagicMock(return_value=json.dumps(SAMPLE_MARKED))
    monkeypatch.setattr("front.data_utils.mark_front", calls)
    User = get_user_model()
    user = User.objects.create_user(username="frontcache", password="pass")
    client = APIClient()
    client.force_authenticate(user=user)

    body = json.dumps({"front": "Título de teste\nAna Silva", "type": "json"})
    first = client.post("/api/v1/front/", data=body, content_type="application/json")
    second = client.post("/api/v1/front/", data=body, content_type="application/json")

    assert first.status_code == 200
    assert second.status_code == 200
    assert calls.call_count == 1
    assert Front.objects.count() == 1


@pytest.mark.django_db
def test_cache_rewrites_xml_without_corresp():
    text = "Título de teste\nAna Silva"
    Front.objects.create(
        source_text=text,
        marked={
            "titles": [{"kind": "main", "text": "Título de teste"}],
            "authors": [
                {
                    "given_names": "Ana",
                    "surname": "Silva",
                    "corresp": True,
                }
            ],
            "author_notes": {"corresp": "Ana Silva, ana@example.com"},
        },
        marked_xml=(
            "<front><article-meta><author-notes>"
            '<corresp id="c01">Ana Silva</corresp>'
            "</author-notes></article-meta></front>"
        ),
    )
    result = resolve_front_result(text, output_type="xml")
    assert "<corresp" not in result["data"]
    record = Front.objects.get()
    assert "<corresp" not in (record.marked_xml or "")
    assert "corresp" not in (record.marked.get("author_notes") or {})


@pytest.mark.django_db
def test_front_saves_normalized_text_longer_than_btree_limit():
    User = get_user_model()
    user = User.objects.create_user(username="frontlong", password="pass")
    long_text = "Título\n" + ("palavra " * 400)
    record = Front.objects.create(
        source_text=long_text,
        marked={"titles": [{"kind": "main", "text": "Título"}]},
        creator=user,
    )
    assert len(record.normalized_text.encode("utf-8")) > 2704
    assert record.checksum
    assert Front.objects.get(checksum=record.checksum).pk == record.pk


@pytest.mark.django_db
def test_front_str_returns_checksum():
    record = Front.objects.create(source_text="Título de teste")
    assert str(record) == record.checksum
