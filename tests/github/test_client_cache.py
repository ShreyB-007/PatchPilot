from unittest.mock import Mock, patch
from datetime import datetime, timezone

import requests
import pytest

from patchpilot.github.client import GitHubClient
from patchpilot.schemas import Issue


def make_issue(number: int, title: str = "Test issue") -> Issue:
    return Issue(
        title=title,
        html_url=f"https://github.com/pallets/flask/issues/{number}",
        number=number,
        labels=["bug"],
        state="open",
        created_at=datetime.now(timezone.utc),
        closed_at=None,
        author_association="CONTRIBUTOR",
        body="Test issue body",
        state_reason=None
    )


def test_fetch_issue_uses_cache():
    client = GitHubClient()

    issue = make_issue(100)

    response = Mock(spec=requests.Response)
    response.status_code = 200
    response.headers = {}
    response.json.return_value = {"number": 100}

    with patch.object(
        client,
        "_make_request",
        return_value=response
    ) as mock_requests:
        
        with patch(
            "patchpilot.github.client.issue_from_api",
            return_value = issue
        ):
            first_result = client.fetch_issue("pallets", "flask", 100)
            second_result = client.fetch_issue("pallets", "flask", 100)

    assert first_result == second_result
    assert first_result is not second_result
    assert first_result is not issue
    assert second_result is not issue

    mock_requests.assert_called_once()


def test_fetch_issue_refreshes_expired_cache():
    client = GitHubClient(cache_ttl=1)

    issue = make_issue(100)

    response = Mock(spec=requests.Response)
    response.status_code = 200
    response.headers = {}
    response.json.return_value = {"number": 100}

    with patch("patchpilot.github.cache.time.monotonic") as mock_time:
        mock_time.return_value = 100

        with patch.object(
            client,
            "_make_request",
            return_value=response
        ) as mock_request:

            with patch(
                "patchpilot.github.client.issue_from_api",
                return_value=issue
            ):
                first_result = client.fetch_issue("pallets", "flask", 100)

                mock_time.return_value = 102

                second_result = client.fetch_issue("pallets", "flask", 100)

    assert first_result.number == 100
    assert second_result.number == 100

    assert mock_request.call_count == 2


def test_different_issues_use_separate_cache_entries():
    client = GitHubClient()

    issue_100 = make_issue(100, "Issue 100")
    issue_200 = make_issue(200, "Issue 200")

    response = Mock(spec=requests.Response)
    response.status_code = 200
    response.headers = {}
    response.json.return_value = {"number": 100}

    with patch.object(
        client,
        "_make_request",
        return_value=response
    ) as mock_request:

        with patch(
            "patchpilot.github.client.issue_from_api",
            side_effect=[issue_100, issue_200]
        ):
            first_result = client.fetch_issue("pallets", "flask", 100)
            second_result = client.fetch_issue("pallets", "flask", 200)

    assert first_result == issue_100
    assert second_result == issue_200

    assert first_result is not issue_100
    assert second_result is not issue_200

    assert mock_request.call_count == 2


def test_different_repositories_use_separate_cache_entries():
    client = GitHubClient()

    flask_issue = make_issue(100, "Flask issue")
    werkzeug_issue = make_issue(100, "Werkzeug issue")

    response = Mock(spec=requests.Response)
    response.status_code = 200
    response.headers = {}
    response.json.return_value = {"number": 100}

    with patch.object(
        client,
        "_make_request",
        return_value=response
    ) as mock_request:

        with patch(
            "patchpilot.github.client.issue_from_api",
            side_effect=[flask_issue, werkzeug_issue]
        ):
            first_result = client.fetch_issue("pallets", "flask", 100)
            second_result = client.fetch_issue("pallets", "werkzeug", 100)

    assert first_result == flask_issue
    assert second_result == werkzeug_issue

    assert first_result is not flask_issue
    assert second_result is not werkzeug_issue

    assert mock_request.call_count == 2


def test_invalidate_issue_removes_cached_entry():
    client = GitHubClient()

    issue = Mock(spec=Issue)
    cache_key = ("pallets", "flask", 100)

    client.cache.set(cache_key, issue)

    client.invalidate_issue("pallets", "flask", 100)

    assert client.cache.get(cache_key) is None


def test_invalidated_issue_is_fetched_again():
    client = GitHubClient()

    first_issue = make_issue(100, "First version")
    second_issue = make_issue(100, "Second version")

    response = Mock(spec=requests.Response)
    response.status_code = 200
    response.headers = {}
    response.json.return_value = {"number": 100}

    with patch.object(
        client,
        "_make_request",
        return_value=response
    ) as mock_request:

        with patch(
            "patchpilot.github.client.issue_from_api",
            side_effect=[first_issue, second_issue]
        ):
            first_result = client.fetch_issue("pallets", "flask", 100)

            client.invalidate_issue("pallets", "flask", 100)

            second_result = client.fetch_issue("pallets", "flask", 100)

    assert first_result == first_issue
    assert second_result == second_issue

    assert first_result is not first_issue
    assert second_result is not second_issue

    assert mock_request.call_count == 2


def test_clear_cache_removes_all_entries():
    client = GitHubClient()

    client.cache.set(("pallets", "flask", 100), Mock(spec=Issue))
    client.cache.set(("pallets", "werkzeug", 200), Mock(spec=Issue))

    client.clear_cache()

    assert client.cache.get(("pallets", "flask", 100)) is None
    assert client.cache.get(("pallets", "werkzeug", 200)) is None


def test_client_uses_default_cache_maxsize():
    client = GitHubClient()

    assert client.cache.maxsize == 1000


def test_client_rejects_invalid_cache_maxsize():
    with pytest.raises(ValueError):
        GitHubClient(cache_maxsize=0)


def test_accepts_custom_cache_maxsize():
    client = GitHubClient(cache_maxsize=2)

    client.cache.set(("pallets", "flask", 100), "A")
    client.cache.set(("pallets", "flask", 200), "B")
    client.cache.set(("pallets", "flask", 300), "C")

    assert client.cache.get(("pallets", "flask", 100)) is None
    assert client.cache.get(("pallets", "flask", 200)) == "B"
    assert client.cache.get(("pallets", "flask", 300)) == "C"


def test_modifying_returned_issue_does_not_modify_cached_issue():
    client = GitHubClient()

    issue = make_issue(100)

    response = Mock(spec=requests.Response)
    response.status_code = 200
    response.headers = {}
    response.json.return_value = {"number": 100}

    with patch.object(
        client,
        "_make_request",
        return_value=response
    ) as mock_request:

        with patch(
            "patchpilot.github.client.issue_from_api",
            return_value=issue
        ):
            first_result = client.fetch_issue("pallets", "flask", 100)

            first_result.labels.append("hacked")
            first_result.title = "Modified title"

            second_result = client.fetch_issue("pallets", "flask", 100)

    assert "hacked" not in second_result.labels
    assert second_result.title == "Test issue"

    assert first_result is not second_result
    mock_request.assert_called_once()