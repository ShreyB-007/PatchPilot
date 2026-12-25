from unittest.mock import Mock, patch
import pytest
import requests

from patchpilot.github.client import (
    GitHubClient,
    GitHubTimeoutError,
    GitHubNetworkError,
    GitHubRateLimitError
)


@pytest.fixture
def client():
    return GitHubClient(token="fake-token")


def test_calculate_backoff_uses_default_factor(client):
    assert client._calculate_backoff(1) == 1
    assert client._calculate_backoff(2) == 2
    assert client._calculate_backoff(3) == 4


def test_calculate_backoff_uses_custom_factor():
    client = GitHubClient(token="fake-token", backoff_factor=2)

    assert client._calculate_backoff(1) == 2
    assert client._calculate_backoff(2) == 4
    assert client._calculate_backoff(3) == 8


def test_calculate_backoff_supports_fractional_factor():
    client = GitHubClient(token="fake-token", backoff_factor=0.5)

    assert client._calculate_backoff(1) == 0.5
    assert client._calculate_backoff(2) == 1
    assert client._calculate_backoff(3) == 2


def test_make_request_retries_on_500():
    client = GitHubClient(token="fake-token", max_retries=2)

    responses = [
        Mock(status_code=500, headers={}),
        Mock(status_code=500, headers={}),
        Mock(status_code=200, headers={})
    ]

    with patch.object(client.session, "get", side_effect=responses) as mock_get:
        with patch("patchpilot.github.client.time.sleep") as mock_sleep:
            response = client._make_request("https://api.github.com/test")

    assert response.status_code == 200
    assert mock_get.call_count == 3
    assert mock_sleep.call_count == 2


def test_make_request_retries_on_503():
    client = GitHubClient(token="fake-token", max_retries=1)

    responses = [
        Mock(status_code=503, headers={}),
        Mock(status_code=200, headers={})
    ]

    with patch.object(client.session, "get", side_effect=responses) as mock_get:
        with patch("patchpilot.github.client.time.sleep") as mock_sleep:
            response = client._make_request("https://api.github.com/test")

    assert response.status_code == 200
    assert mock_get.call_count == 2
    mock_sleep.assert_called_once_with(1)


def test_make_request_stops_after_max_retries():
    client = GitHubClient(token="fake-token", max_retries=2)

    responses = [
        Mock(status_code=500, headers={}),
        Mock(status_code=500, headers={}),
        Mock(status_code=500, headers={})
    ]

    with patch.object(client.session, "get", side_effect=responses) as mock_get:
        with patch("patchpilot.github.client.time.sleep") as mock_sleep:
            response = client._make_request("https://api.github.com/test")

    assert response.status_code == 500
    assert mock_get.call_count == 3
    assert mock_sleep.call_count == 2


def test_make_request_does_not_retry_4xx():
    client = GitHubClient(token="fake-token", max_retries=3)

    response_404 = Mock(status_code=404)

    with patch.object(client.session, "get", return_value=response_404) as mock_get:
        with patch("patchpilot.github.client.time.sleep") as mock_sleep:
            response = client._make_request("https://api.github.com/test")

    assert response.status_code == 404
    mock_get.assert_called_once()
    mock_sleep.assert_not_called()


def test_make_request_returns_success_after_retry():
    client = GitHubClient(token="fake-token", max_retries=3)

    responses = [
        Mock(status_code=500, headers={}),
        Mock(status_code=502, headers={}),
        Mock(status_code=200, headers={})
    ]

    with patch.object(client.session, "get", side_effect=responses) as mock_get:
        with patch("patchpilot.github.client.time.sleep") as mock_sleep:
            response = client._make_request("https://api.github.com/test")

    assert response.status_code == 200
    assert mock_get.call_count == 3
    assert mock_sleep.call_count == 2


def test_make_request_retries_after_timeout():
    client = GitHubClient(token="fake-token", max_retries=2)

    responses = [
        requests.exceptions.Timeout(),
        Mock(status_code=200)
    ]

    with patch.object(client.session, "get", side_effect=responses) as mock_get:
        with patch("patchpilot.github.client.time.sleep") as mock_sleep:
            response = client._make_request("https://api.github.com/test")

    assert response.status_code == 200
    assert mock_get.call_count == 2
    mock_sleep.assert_called_once_with(1)


def test_make_request_retries_after_connection_error():
    client = GitHubClient(token="fake-token", max_retries=2)

    responses = [
        requests.exceptions.ConnectionError(),
        Mock(status_code=200)
    ]

    with patch.object(client.session, "get", side_effect=responses) as mock_get:
        with patch("patchpilot.github.client.time.sleep") as mock_sleep:
            response = client._make_request("https://api.github.com/test")

    assert response.status_code == 200
    assert mock_get.call_count == 2
    mock_sleep.assert_called_once_with(1)


def test_make_request_raises_timeout_after_max_retries():
    client = GitHubClient(token="fake-token", max_retries=2)

    with patch.object(
        client.session,
        "get",
        side_effect=requests.exceptions.Timeout()
    ) as mock_get:

        with patch("patchpilot.github.client.time.sleep") as mock_sleep:
            with pytest.raises(GitHubTimeoutError):
                client._make_request("https://api.github.com/test")

    assert mock_get.call_count == 3
    assert mock_sleep.call_count == 2


def test_make_request_raises_connection_error_after_max_retries():
    client = GitHubClient(token="fake-token", max_retries=2)

    with patch.object(
        client.session,
        "get",
        side_effect=requests.exceptions.ConnectionError()
    ) as mock_get:

        with patch("patchpilot.github.client.time.sleep") as mock_sleep:
            with pytest.raises(GitHubNetworkError):
                client._make_request("https://api.github.com/test")

    assert mock_get.call_count == 3
    assert mock_sleep.call_count == 2


def test_get_retry_delay_uses_retry_after(client):
    response = Mock()
    response.headers = {"Retry-After": "30"}

    delay = client._get_retry_delay(response, 1)

    assert delay == 30.0


def test_get_retry_delay_supports_fractional_seconds(client):
    response = Mock()
    response.headers = {"Retry-After": "2.5"}

    delay = client._get_retry_delay(response, 1)

    assert delay == 2.5


def test_get_retry_delay_falls_back_when_header_missing():
    client = GitHubClient(token="fake-token", backoff_factor=2)

    response = Mock()
    response.headers = {}

    delay = client._get_retry_delay(response, 2)

    assert delay == 4


def test_get_retry_delay_falls_back_when_header_invalid():
    client = GitHubClient(token="fake-token", backoff_factor=2)

    response = Mock()
    response.headers = {"Retry-After": "invalid"}

    delay = client._get_retry_delay(response, 2)

    assert delay == 4


def test_make_request_respects_retry_after_on_503():
    client = GitHubClient(token="fake-token", max_retries=1)

    response_503 = Mock(status_code=503)
    response_503.headers = {"Retry-After": "5"}

    response_200 = Mock(status_code=200)

    with patch.object(
        client.session,
        "get",
        side_effect=[response_503, response_200]
    ) as mock_get:
        with patch("patchpilot.github.client.time.sleep") as mock_sleep:
            response = client._make_request("https://api.github.com/test")

    assert response.status_code == 200
    assert mock_get.call_count == 2
    mock_sleep.assert_called_once_with(5.0)


def test_make_request_retries_on_429():
    client = GitHubClient(token="fake-token", max_retries=1)

    response_429 = Mock(status_code=429)
    response_429.headers = {"Retry-After": "10"}

    response_200 = Mock(status_code=200)

    with patch.object(
        client.session,
        "get",
        side_effect=[response_429, response_200]
    ) as mock_get:
        with patch("patchpilot.github.client.time.sleep") as mock_sleep:
            response = client._make_request("https://api.github.com/test")

    assert response.status_code == 200
    assert mock_get.call_count == 2
    mock_sleep.assert_called_once_with(10.0)


def test_get_retry_delay_accepts_delay_within_limit():
    client = GitHubClient(token="fake-token", max_retry_after=60)

    response = Mock()
    response.headers = {"Retry-After": "30"}

    assert client._get_retry_delay(response, 1) == 30.0


def test_get_retry_delay_rejects_delay_exceeding_limit():
    client = GitHubClient(token="fake-token", max_retry_after=60)

    response = Mock()
    response.headers = {"Retry-After": "120"}

    with pytest.raises(GitHubRateLimitError, match="exceeds the configured maximum"):
        client._get_retry_delay(response, 1)


def test_get_retry_delay_accepts_delay_at_limit():
    client = GitHubClient(token="fake-token", max_retry_after=60)

    response = Mock()
    response.headers = {"Retry-After": "60"}

    assert client._get_retry_delay(response, 1) == 60.0


def test_get_retry_delay_respects_custom_limit():
    client = GitHubClient(token="fake-token", max_retry_after=120)

    response = Mock()
    response.headers = {"Retry-After": "100"}

    assert client._get_retry_delay(response, 1) == 100.0


def test_make_request_does_not_retry_when_primary_rate_limit_is_exhausted():
    client = GitHubClient(token="fake-token", max_retries=3)

    response = Mock(
        status_code=429,
        headers={
            "X-RateLimit-Remaining": "0",
            "X-RateLimit-Reset": "1765000000",
        },
    )

    with patch.object(
        client.session, "get", return_value=response
    ) as mock_get:
        with patch("patchpilot.github.client.time.sleep") as mock_sleep:
            result = client._make_request(
                "https://api.github.com/repos/test/repo/issues"
            )

    assert result == response
    mock_get.assert_called_once()
    mock_sleep.assert_not_called()