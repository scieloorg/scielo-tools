import logging

import requests
from django.conf import settings
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

logger = logging.getLogger(__name__)


class RetryableError(Exception):
    pass


class NonRetryableError(Exception):
    pass


@retry(
    retry=retry_if_exception_type(RetryableError),
    wait=wait_exponential(multiplier=1, min=1, max=5),
    stop=stop_after_attempt(5),
)
def fetch_data(url, headers=None, json=False, timeout=None, verify=False, params=None):
    if timeout is None:
        timeout = settings.FETCH_DATA_TIMEOUT
    try:
        response = requests.get(
            url,
            headers=headers,
            params=params,
            timeout=timeout,
            verify=verify,
        )
    except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
        logger.error("Error fetching the content: %s, retry..., error: %s", url, exc)
        raise RetryableError(exc) from exc
    except (
        requests.exceptions.InvalidSchema,
        requests.exceptions.MissingSchema,
        requests.exceptions.InvalidURL,
    ) as exc:
        logger.error(
            "Error fetching the content: %s, not retryable..., error: %s",
            url,
            exc,
        )
        raise NonRetryableError(exc) from exc
    try:
        response.raise_for_status()
    except requests.HTTPError as exc:
        status_code = exc.response.status_code
        if 400 <= status_code < 500:
            logger.error(
                "Error fetching the content: %s, not retryable..., error: %s",
                url,
                exc,
            )
            raise NonRetryableError(exc) from exc
        if 500 <= status_code < 600:
            raise RetryableError(exc) from exc
        logger.error("Error fetching the content: %s, error: %s", url, exc)
        raise
    if json:
        return response.json()
    return response.content
