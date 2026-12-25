from unittest.mock import Mock, patch

import requests
import pytest

from patchpilot.github.client import GitHubAPIError


def test_fetch_issue_raises_github_api_error_for_invalid_json(client):
    response = Mock(spec=requests.Response)
    response.status_code = 200
    response.url = "https://api.github.com/repos/pallets/flask/issues/1"
    response.json.side_effect = requests.exceptions.JSONDecodeError(
        "Invalid JSON",
        "",
        0
    )

    with patch.object(client, "_make_request", return_value=response):
        with pytest.raises(GitHubAPIError) as exc_info:
            client.fetch_issue("pallets", "flask", 1)

    assert isinstance(exc_info.value.__cause__, requests.exceptions.JSONDecodeError)


def test_fetch_issue_rejects_list_response(client):
    response = Mock(spec=requests.Response)
    response.status_code = 200
    response.url = "https://api.github.com/repos/pallets/flask/issues/1"
    response.json.return_value = [{"number": 1}]

    with patch.object(client, "_make_request", return_value=response):
        with pytest.raises(GitHubAPIError, match="unexpected JSON structure"):
            client.fetch_issue("pallets", "flask", 1)