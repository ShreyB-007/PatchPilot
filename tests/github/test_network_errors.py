import requests
import pytest
from unittest.mock import Mock, patch

from patchpilot.github.client import (
    GitHubTimeoutError,
    GitHubNetworkError
)


def test_request_timeout(client):
    with patch.object(client.session, "get", side_effect=requests.exceptions.Timeout):
        with patch("patchpilot.github.client.time.sleep") as mock_sleep:
            with pytest.raises(GitHubTimeoutError, match="request to GitHub timed out"):
                client.fetch_issue("pallets", "flask", 1)

    assert mock_sleep.call_count == 3


def test_connection_error(client):
    with patch.object(client.session, "get", side_effect=requests.exceptions.ConnectionError):
        with patch("patchpilot.github.client.time.sleep") as mock_sleep:
            with pytest.raises(GitHubNetworkError, match="Unable to connect to GitHub"):
                client.fetch_issue("pallets", "flask", 1)

    assert mock_sleep.call_count == 3


def test_make_request_retries_after_chunked_encoding_error(client):
    response = Mock(spec=requests.Response)
    response.status_code = 200

    with patch.object(
        client.session,
        "get",
        side_effect=[
            requests.exceptions.ChunkedEncodingError("Connection interrupted"),
            response,
        ],
    ) as mock_get, patch("patchpilot.github.client.time.sleep") as mock_sleep:

        result = client._make_request("https://api.github.com/test")

    assert result is response
    assert mock_get.call_count == 2
    mock_sleep.assert_called_once()


def test_make_request_raises_network_error_after_request_exception_retries(client):
    with patch.object(
        client.session,
        "get",
        side_effect=requests.exceptions.ChunkedEncodingError(
            "Connection interrupted"
        ),
    ) as mock_get, patch("patchpilot.github.client.time.sleep") as mock_sleep:

        with pytest.raises(GitHubNetworkError) as exc_info:
            client._make_request("https://api.github.com/test")

    assert mock_get.call_count == client.max_retries + 1
    assert mock_sleep.call_count == client.max_retries
    assert isinstance(
        exc_info.value.__cause__,
        requests.exceptions.ChunkedEncodingError,
    )