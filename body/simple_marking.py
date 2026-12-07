import logging

from body.exceptions import (
    BodyLlamaDisabledError,
    BodyLlamaMisconfiguredError,
    BodyLlamaUnavailableError,
)
from body.providers import get_provider
from body.simple_prompts import MESSAGES, RESPONSE_FORMAT

logger = logging.getLogger(__name__)

SIMPLE_MAX_TOKENS = 1500


def mark_simple_body(body_text):
    """Pede ao modelo o roteiro do documento simples e devolve o JSON bruto."""
    try:
        marker = get_provider(MESSAGES, RESPONSE_FORMAT, max_tokens=SIMPLE_MAX_TOKENS)
        output = marker.run(str(body_text or ""))
        if str(output.get("done_reason") or "") == "length":
            logger.warning("Simple body Llama outline truncated")
            return ""
        for item in output.get("choices") or []:
            return item.get("message", {}).get("content", "") or ""
        return ""
    except (
        BodyLlamaDisabledError,
        BodyLlamaMisconfiguredError,
        BodyLlamaUnavailableError,
    ):
        raise
    except Exception as exc:
        logger.exception("Unexpected error marking simple body")
        raise BodyLlamaUnavailableError(
            "Body Llama returned an unexpected error"
        ) from exc
