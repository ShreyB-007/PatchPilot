import requests
import pytest
from unittest.mock import patch

from patchpilot.github.client import (
    GitHubClient,
    GitHubTimeoutError,
    GitHubNetworkError
)


@pytest.fixture
def client():
    return GitHubClient(token="fake-token")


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