import pytest
import requests
from unittest.mock import Mock, patch

from patchpilot.github.client import (
    GitHubClient,
    GitHubAPIError,
    GitHubAuthenticationError,
    GitHubRateLimitError,
)


def create_response(status_code, headers=None):
    response = Mock(spec=requests.Response)
    response.status_code = status_code
    response.headers = headers or {}

    if status_code >= 400:
        response.raise_for_status.side_effect = requests.exceptions.HTTPError(
            f"{status_code} Client Error"
        )

    return response


def test_authentication_error():
    client = GitHubClient()
    response = create_response(401)
    with pytest.raises(GitHubAuthenticationError, match="authentication failed"):
        client._handle_response(response)


def test_not_found_error():
    client = GitHubClient()
    response = create_response(404)
    with pytest.raises(GitHubAPIError, match="not found"):
        client._handle_response(response)


def test_primary_rate_limit_error():
    client = GitHubClient()
    response = create_response(
        403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1800000000"}
    )
    with pytest.raises(GitHubRateLimitError, match="rate limit exceeded"):
        client._handle_response(response)


def test_too_many_requests_error():
    client = GitHubClient()
    response = create_response(429)
    with pytest.raises(GitHubRateLimitError, match="rate limit exceeded"):
        client._handle_response(response)


def test_forbidden_without_rate_limit_is_general_api_error():
    client = GitHubClient()
    response = create_response(
        403, {"X-RateLimit-Remaining": "100"}
    )
    with pytest.raises(GitHubAPIError, match="GitHub API request forbidden"):
        client._handle_response(response)


def test_internal_server_error():
    client = GitHubClient()
    response = create_response(500)
    with pytest.raises(GitHubAPIError, match="GitHub API request failed"):
        client._handle_response(response)


def test_service_unavailable_error():
    client = GitHubClient()
    response = create_response(503)
    with pytest.raises(GitHubAPIError, match="GitHub API request failed"):
        client._handle_response(response)


def test_403_error_extracts_github_message():
    client = GitHubClient()

    response = Mock()
    response.status_code = 403
    response.headers = {}
    response.json.return_value = {
        "message": "Resource not accessible by integration"
    }

    with pytest.raises(GitHubAPIError, match="Resource not accessible by integration"):
        client._handle_response(response)


def test_403_error_handles_missing_message():
    client = GitHubClient()

    response = Mock()
    response.status_code = 403
    response.headers = {}
    response.json.return_value = {}

    with pytest.raises(GitHubAPIError, match="Insufficient permissions or access denied"):
        client._handle_response(response)


def test_403_error_handles_invalid_json():
    client = GitHubClient()

    response = Mock()
    response.status_code = 403
    response.headers = {}
    response.json.side_effect = ValueError("Invalid JSON")

    with pytest.raises(GitHubAPIError, match="Insufficient permissions or access denied"):
        client._handle_response(response)


def test_rate_limit_error_shows_readable_reset_time():
    client = GitHubClient()

    with patch("patchpilot.github.client.time.time", return_value=1000):
        reset_timestamp = 1000 + 720

        response = Mock(
            status_code=403,
            headers={
                "X-RateLimit-Remaining": "0",
                "X-RateLimit-Reset": str(reset_timestamp),
            },
        )

        with pytest.raises(GitHubRateLimitError) as exc_info:
            client._handle_response(response)

    assert "Rate limit resets in approximately 12 minutes" in str(exc_info.value)


def test_rate_limit_error_handles_invalid_reset_timestamp():
    client = GitHubClient()

    response = Mock(
        status_code=403,
        headers={
            "X-RateLimit-Remaining": "0",
            "X-RateLimit-Reset": "invalid",
        },
    )

    with pytest.raises(GitHubRateLimitError) as exc_info:
        client._handle_response(response)

    assert "Reset timestamp: invalid" in str(exc_info.value)