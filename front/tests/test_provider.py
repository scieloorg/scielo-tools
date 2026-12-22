from unittest.mock import MagicMock, patch

import pytest
import requests

from front.exceptions import (
    FrontLlamaDisabledError,
    FrontLlamaMisconfiguredError,
    FrontLlamaUnavailableError,
)
from front.marking import mark_front
from front.providers.http import Provider


@pytest.fixture
def llama_settings(settings):
    settings.FRONT_ENABLED = True
    settings.FRONT_URL = "http://llama.example:11434"
    settings.FRONT_MODEL = "llama3.2:3b"
    settings.FRONT_TIMEOUT = 30
    settings.FRONT_TOKEN = ""
    settings.FRONT_NUM_CTX = 8192
    settings.FRONT_KEEP_ALIVE = "-1"
    return settings


def test_http_provider_requires_url(settings):
    settings.FRONT_ENABLED = True
    settings.FRONT_URL = ""

    with pytest.raises(FrontLlamaMisconfiguredError):
        Provider([], {"type": "json_object"})


def test_http_provider_disabled(settings):
    settings.FRONT_ENABLED = False
    settings.FRONT_URL = "http://llama.example:11434"

    with pytest.raises(FrontLlamaDisabledError):
        Provider([], {"type": "json_object"})


def test_http_provider_chat_success(llama_settings):
    mock_response = MagicMock()
    mock_response.raise_for_status.return_value = None
    mock_response.json.return_value = {
        "message": {"content": '{"titles":[]}'},
    }

    with patch(
        "front.providers.http.requests.post", return_value=mock_response
    ) as post:
        provider = Provider(
            [{"role": "system", "content": "sys"}],
            {"type": "json_object"},
        )
        result = provider.run("Título de teste")

    assert result == {
        "choices": [{"message": {"content": '{"titles":[]}'}}],
    }
    post.assert_called_once()
    args, kwargs = post.call_args
    assert args[0] == "http://llama.example:11434/api/chat"
    assert kwargs["json"]["model"] == "llama3.2:3b"
    assert kwargs["json"]["format"] == "json"
    assert kwargs["json"]["options"]["num_predict"] == 8000
    assert kwargs["json"]["keep_alive"] == -1
    assert kwargs["json"]["think"] is False
    assert kwargs["headers"] == {}


def test_mark_front_stays_on_local_when_scielo_ollama_is_configured(
    llama_settings, settings
):
    settings.REFERENCE_REMOTE_ENABLED = True
    settings.REFERENCE_REMOTE_URL = "http://scielo-ollama.example:11434"
    mock_response = MagicMock()
    mock_response.raise_for_status.return_value = None
    mock_response.json.return_value = {"message": {"content": "{}"}}

    with patch(
        "front.providers.http.requests.post", return_value=mock_response
    ) as post:
        mark_front("Título inédito sobre o experimento")

    assert post.call_count == 1
    assert post.call_args[0][0] == "http://llama.example:11434/api/chat"
    sent = post.call_args.kwargs["json"]["messages"][-1]["content"]
    assert "Título inédito sobre o experimento" in sent
    provider = Provider([], None)
    assert provider.origin == "local"
    assert provider.url == "http://llama.example:11434"


def test_http_provider_unavailable(llama_settings):
    with patch(
        "front.providers.http.requests.post",
        side_effect=requests.ConnectionError("down"),
    ):
        provider = Provider([], {"type": "json_object"})
        with pytest.raises(FrontLlamaUnavailableError):
            provider.run("Título")


def test_http_provider_keep_alive_none_when_empty(llama_settings):
    llama_settings.FRONT_KEEP_ALIVE = None
    provider = Provider([], {"type": "json_object"})
    assert provider.keep_alive is None

    llama_settings.FRONT_KEEP_ALIVE = ""
    provider = Provider([], {"type": "json_object"})
    assert provider.keep_alive is None


def test_http_provider_keep_alive_falls_back_to_string(llama_settings):
    llama_settings.FRONT_KEEP_ALIVE = "5m"
    provider = Provider([], {"type": "json_object"})
    assert provider.keep_alive == "5m"

    llama_settings.FRONT_KEEP_ALIVE = ["5m"]
    provider = Provider([], {"type": "json_object"})
    assert provider.keep_alive == "['5m']"


def test_http_provider_sends_bearer_token_and_omits_keep_alive(llama_settings):
    llama_settings.FRONT_KEEP_ALIVE = None
    llama_settings.FRONT_TOKEN = "local-token"
    mock_response = MagicMock()
    mock_response.raise_for_status.return_value = None
    mock_response.json.return_value = {"message": {"content": "{}"}}

    with patch(
        "front.providers.http.requests.post", return_value=mock_response
    ) as post:
        provider = Provider([], {"type": "json_object"})
        provider.run("Título")

    kwargs = post.call_args.kwargs
    assert "keep_alive" not in kwargs["json"]
    assert kwargs["headers"] == {"Authorization": "Bearer local-token"}


def test_mark_front_returns_empty_when_choices_are_missing(monkeypatch):
    marker = MagicMock()
    marker.run.return_value = {"choices": []}
    monkeypatch.setattr(
        "front.marking.get_provider",
        lambda messages, response_format: marker,
    )
    assert mark_front("Título") == ""


def test_mark_front_reraises_disabled_error(monkeypatch):
    def raise_disabled(messages, response_format):
        raise FrontLlamaDisabledError("Front Llama is disabled.")

    monkeypatch.setattr("front.marking.get_provider", raise_disabled)
    with pytest.raises(FrontLlamaDisabledError):
        mark_front("Título")


def test_mark_front_reraises_misconfigured_error(monkeypatch):
    def raise_misconfigured(messages, response_format):
        raise FrontLlamaMisconfiguredError("FRONT_URL is required.")

    monkeypatch.setattr("front.marking.get_provider", raise_misconfigured)
    with pytest.raises(FrontLlamaMisconfiguredError):
        mark_front("Título")


def test_mark_front_reraises_unavailable_error(monkeypatch):
    marker = MagicMock()
    marker.run.side_effect = FrontLlamaUnavailableError("down")
    monkeypatch.setattr(
        "front.marking.get_provider",
        lambda messages, response_format: marker,
    )
    with pytest.raises(FrontLlamaUnavailableError, match="down"):
        mark_front("Título")


def test_mark_front_wraps_unexpected_error(monkeypatch):
    marker = MagicMock()
    marker.run.side_effect = RuntimeError("boom")
    monkeypatch.setattr(
        "front.marking.get_provider",
        lambda messages, response_format: marker,
    )
    with pytest.raises(FrontLlamaUnavailableError, match="unexpected error"):
        mark_front("Título")
