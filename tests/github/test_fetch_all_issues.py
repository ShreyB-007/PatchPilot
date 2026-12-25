from unittest.mock import Mock, patch

import pytest
import requests

from patchpilot.github.client import GitHubAPIError


def test_fetch_all_issues_uses_default_parameters(client):
    response = Mock(spec=requests.Response)
    response.status_code = 200
    response.json.return_value = []
    response.links = {}

    with patch.object(client, "_make_request", return_value=response) as mock_request:
        client.fetch_all_issues("pallets", "flask")

    mock_request.assert_called_once_with(
        "https://api.github.com/repos/pallets/flask/issues",
        params={
            "state": "all",
            "sort": "created",
            "direction": "desc",
            "per_page": 100
        }
    )


def test_fetch_all_issues_accepts_custom_filters(client):
    response = Mock(spec=requests.Response)
    response.status_code = 200
    response.json.return_value = []
    response.links = {}

    with patch.object(client, "_make_request", return_value=response) as mock_request:
        client.fetch_all_issues(
            "pallets",
            "flask",
            state="open",
            labels=["bug", "enhancement"],
            creator="octocat",
            assignee="none",
            mentioned="someuser",
            sort="updated",
            direction="asc",
            per_page=50
        )

    mock_request.assert_called_once_with(
        "https://api.github.com/repos/pallets/flask/issues",
        params={
            "state": "open",
            "labels": "bug,enhancement",
            "creator": "octocat",
            "assignee": "none",
            "mentioned": "someuser",
            "sort": "updated",
            "direction": "asc",
            "per_page": 50
        }
    )


def test_fetch_all_issues_rejects_invalid_state(client):
    with patch.object(client, "_make_request") as mock_request:
        with pytest.raises(ValueError, match="state must be"):
            client.fetch_all_issues("pallets", "flask", state="pending")

        mock_request.assert_not_called()


def test_fetch_all_issues_rejects_invalid_sort(client):
    with patch.object(client, "_make_request") as mock_request:
        with pytest.raises(ValueError, match="sort must be"):
            client.fetch_all_issues("pallets", "flask", sort="random")

        mock_request.assert_not_called()


def test_fetch_all_issues_rejects_invalid_per_page(client):
    with patch.object(client, "_make_request") as mock_request:
        with pytest.raises(ValueError, match="per_page must be"):
            client.fetch_all_issues("pallets", "flask", per_page=200)

        mock_request.assert_not_called()


def test_fetch_all_issues_rejects_non_string_labels(client):
    with patch.object(client, "_make_request") as mock_request:
        with pytest.raises(TypeError, match="labels must contain only strings"):
            client.fetch_all_issues("pallets", "flask", labels=["bug", 123]) # type: ignore[arg-type]

        mock_request.assert_not_called()


def test_fetch_all_issues_rejects_non_integer_per_page(client):
    with patch.object(client, "_make_request") as mock_request:
        with pytest.raises(TypeError, match="per_page must be an integer"):
            client.fetch_all_issues("pallets", "flask", per_page=10.5) # type: ignore[arg-type]

        mock_request.assert_not_called()


def test_fetch_all_issues_rejects_True_per_page(client):
    with patch.object(client, "_make_request") as mock_request:
        with pytest.raises(TypeError, match="per_page must be an integer"):
            client.fetch_all_issues("pallets", "flask", per_page=True)

        mock_request.assert_not_called()


def test_fetch_all_issues_rejects_string_labels(client):
    with patch.object(client, "_make_request") as mock_request:
        with pytest.raises(TypeError, match="labels must be a list"):
            client.fetch_all_issues("pallets", "flask", labels="bug") # type: ignore[arg-type]

        mock_request.assert_not_called()


def test_fetch_all_issues_rejects_tuple_labels(client):
    with patch.object(client, "_make_request") as mock_request:
        with pytest.raises(TypeError, match="labels must be a list"):
            client.fetch_all_issues("pallets", "flask", labels=("bug", "enhancement")) # type: ignore[arg-type]

        mock_request.assert_not_called()

def test_fetch_all_issues_rejects_invalid_timestamp_since(client):
    with patch.object(client, "_make_request") as mock_request:
        with pytest.raises(ValueError, match="since must be a valid ISO 8601 timestamp"):
            client.fetch_all_issues("pallets", "flask", since="not-a-date")

        mock_request.assert_not_called()


def test_fetch_all_issues_rejects_invalid_timezone_information_since(client):
    with patch.object(client, "_make_request") as mock_request:
        with pytest.raises(ValueError, match="since must include timezone information"):
            client.fetch_all_issues("pallets", "flask", since="2026-12-01T10:30:00")

        mock_request.assert_not_called()


def test_fetch_all_issues_rejects_integer_since(client):
    with patch.object(client, "_make_request") as mock_request:
        with pytest.raises(TypeError, match="since must be a string"):
            client.fetch_all_issues("pallets", "flask", since=12345) # type: ignore[arg-type]

        mock_request.assert_not_called()


def test_fetch_all_issues_accepts_valid_since(client):
    response = Mock(spec=requests.Response)
    response.status_code = 200
    response.json.return_value = []
    response.links = {}

    with patch.object(client, "_make_request", return_value=response) as mock_request:
        client.fetch_all_issues(
            "pallets",
            "flask",
            state="open",
            labels=["bug", "enhancement"],
            creator="octocat",
            assignee="none",
            mentioned="someuser",
            sort="updated",
            direction="asc",
            since="2026-12-01T10:30:00Z",
            per_page=50
        )

    mock_request.assert_called_once_with(
        "https://api.github.com/repos/pallets/flask/issues",
        params={
            "state": "open",
            "labels": "bug,enhancement",
            "creator": "octocat",
            "assignee": "none",
            "mentioned": "someuser",
            "sort": "updated",
            "direction": "asc",
            "since": "2026-12-01T10:30:00Z",
            "per_page": 50
        }
    )


def test_fetch_all_issues_rejects_non_list_response(client, make_page_response):
    response = make_page_response({"number": 1})

    with patch.object(client, "_make_request", return_value=response):
        with pytest.raises(GitHubAPIError, match="unexpected JSON structure"):
            client.fetch_all_issues("pallets", "flask")