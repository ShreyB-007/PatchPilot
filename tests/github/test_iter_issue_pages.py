from unittest.mock import Mock, patch

import pytest
import requests

from patchpilot.github.client import (
    GitHubAPIError,
    GitHubNetworkError,
    GitHubNotFoundError
)


@pytest.mark.parametrize(
    "kwargs, error",
    [
        ({"state": "banana"}, ValueError),
        ({"sort": "random"}, ValueError),
        ({"direction": "sideways"}, ValueError),
        ({"per_page": 0}, ValueError),
        ({"per_page": True}, TypeError),
        ({"since": "not-a-date"}, ValueError),
        ({"since": "2026-12-24T12:00:00"}, ValueError),
        ({"since": 123}, TypeError),
    ],
)
def test_iter_issue_pages_validates_arguments_eagerly(client, kwargs, error):
    with patch.object(client, "_make_request") as mock_request:
        with pytest.raises(error):
            client.iter_issue_pages("pallets", "flask", **kwargs)

    mock_request.assert_not_called()


def test_iter_issue_pages_uses_default_params(client, make_page_response):
    raw_issues = [
        {"number": 1, "title": "First issue"},
        {"number": 2, "title": "Second issue"},
    ]

    response = make_page_response(raw_issues)

    with patch.object(client, "_make_request", return_value=response) as mock_request:
        pages = list(client.iter_issue_pages("pallets", "flask"))

    assert pages == [(1, raw_issues)]

    mock_request.assert_called_once_with(
        "https://api.github.com/repos/pallets/flask/issues",
        params={
            "state": "all",
            "sort": "created",
            "direction": "asc",
            "per_page": 100,
            "page": 1,
        },
    )


def test_iter_issue_pages_follows_pagination(client, make_page_response):
    first_page = [
        {"number": 1, "title": "First issue"},
        {"number": 2, "title": "Second issue"},
    ]

    second_page = [
        {"number": 3, "title": "Third issue"},
    ]

    next_url = "https://api.github.com/repositories/123/issues?page=2"

    response_1 = make_page_response(first_page, next_url)
    response_2 = make_page_response(second_page)

    with patch.object(
        client,
        "_make_request",
        side_effect=[response_1, response_2],
    ) as mock_request:
        pages = list(client.iter_issue_pages("pallets", "flask"))

    assert pages == [
        (1, first_page),
        (2, second_page),
    ]

    assert mock_request.call_count == 2

    mock_request.assert_any_call(
        "https://api.github.com/repos/pallets/flask/issues",
        params={
            "state": "all",
            "sort": "created",
            "direction": "asc",
            "per_page": 100,
            "page": 1,
        },
    )

    mock_request.assert_any_call(next_url, params=None)


def test_iter_issue_pages_resumes_from_start_page(client, make_page_response):
    raw_issues = [{"number": 21, "title": "Resumed issue"}]
    response = make_page_response(raw_issues)

    with patch.object(client, "_make_request", return_value=response) as mock_request:
        pages = list(
            client.iter_issue_pages(
                "pallets",
                "flask",
                start_page=5,
            )
        )

    assert pages == [(5, raw_issues)]

    mock_request.assert_called_once_with(
        "https://api.github.com/repos/pallets/flask/issues",
        params={
            "state": "all",
            "sort": "created",
            "direction": "asc",
            "per_page": 100,
            "page": 5,
        },
    )


def test_iter_issue_pages_preserves_raw_pull_request_data(client, make_page_response):
    raw_issues = [
        {
            "number": 10,
            "title": "A pull request",
            "pull_request": {
                "url": "https://api.github.com/repos/pallets/flask/pulls/10"
            },
        }
    ]

    response = make_page_response(raw_issues)

    with patch.object(client, "_make_request", return_value=response):
        pages = list(client.iter_issue_pages("pallets", "flask"))

    assert pages == [(1, raw_issues)]


def test_iter_issue_pages_fetches_pages_lazily(client, make_page_response):
    first_page = [{"number": 1, "title": "First issue"}]
    second_page = [{"number": 2, "title": "Second issue"}]

    next_url = "https://api.github.com/repositories/123/issues?page=2"

    response_1 = make_page_response(first_page, next_url)
    response_2 = make_page_response(second_page)

    with patch.object(
        client,
        "_make_request",
        side_effect=[response_1, response_2],
    ) as mock_request:

        pages = client.iter_issue_pages("pallets", "flask")

        # Creating the generator must not make a request.
        mock_request.assert_not_called()

        # First next() fetches only the first page.
        assert next(pages) == (1, first_page)
        assert mock_request.call_count == 1

        # Second next() fetches the second page.
        assert next(pages) == (2, second_page)
        assert mock_request.call_count == 2


def test_iter_issue_pages_stops_on_empty_page(client, make_page_response):
    first_page = [{"number": 1, "title": "First issue"}]
    next_url = "https://api.github.com/repositories/123/issues?page=2"

    response_1 = make_page_response(first_page, next_url)
    response_2 = make_page_response([])

    with patch.object(
        client,
        "_make_request",
        side_effect=[response_1, response_2],
    ) as mock_request:
        pages = list(client.iter_issue_pages("pallets", "flask"))

    assert pages == [(1, first_page)]
    assert mock_request.call_count == 2


def test_iter_issue_pages_preserves_received_pages_on_failure(client, make_page_response):
    first_page = [{"number": 1, "title": "First issue"}]
    next_url = "https://api.github.com/repositories/123/issues?page=2"

    response_1 = make_page_response(first_page, next_url)

    received_pages = []

    with patch.object(
        client,
        "_make_request",
        side_effect=[response_1, GitHubNetworkError("boom")],
    ) as mock_request:

        with pytest.raises(GitHubNetworkError):
            for page in client.iter_issue_pages("pallets", "flask"):
                received_pages.append(page)

    assert received_pages == [(1, first_page)]
    assert mock_request.call_count == 2


def test_iter_issue_pages_preserves_received_pages_on_http_error(client, make_page_response):
    first_page = [{"number": 1, "title": "First issue"}]
    next_url = "https://api.github.com/repositories/123/issues?page=2"

    response_1 = make_page_response(first_page, next_url)

    response_2 = Mock(spec=requests.Response)
    response_2.status_code = 404
    response_2.headers = {}

    received_pages = []

    with patch.object(
        client.session,
        "get",
        side_effect=[response_1, response_2],
    ) as mock_get:

        with pytest.raises(GitHubNotFoundError):
            for page in client.iter_issue_pages("pallets", "flask"):
                received_pages.append(page)

    assert received_pages == [(1, first_page)]
    assert mock_get.call_count == 2


def test_iter_issue_pages_rejects_non_list_response(client, make_page_response):
    response = make_page_response({"number": 1})

    with patch.object(
        client,
        "_make_request",
        return_value=response,
    ):
        with pytest.raises(GitHubAPIError):
            list(client.iter_issue_pages("pallets", "flask"))


def test_iter_issue_pages_only_sends_params_on_first_request(client, make_page_response):
    first_page = [{"number": 1, "title": "First issue"}]
    second_page = [{"number": 2, "title": "Second issue"}]

    next_url = "https://api.github.com/repositories/123/issues?page=2"

    response_1 = make_page_response(first_page, next_url)
    response_2 = make_page_response(second_page)

    since = "2026-12-01T10:30:00Z"

    with patch.object(
        client,
        "_make_request",
        side_effect=[response_1, response_2],
    ) as mock_request:
        pages = list(
            client.iter_issue_pages(
                "pallets",
                "flask",
                since=since,
            )
        )

    assert len(pages) == 2

    first_call_params = mock_request.call_args_list[0].kwargs["params"]
    second_call_params = mock_request.call_args_list[1].kwargs["params"]

    assert first_call_params["since"] == since
    assert second_call_params is None


def test_iter_issue_pages_passes_custom_parameters(client, make_page_response):
    response = make_page_response([])

    with patch.object(
        client,
        "_make_request",
        return_value=response,
    ) as mock_request:
        list(
            client.iter_issue_pages(
                "pallets",
                "flask",
                state="closed",
                sort="updated",
                direction="desc",
                per_page=50,
            )
        )

    mock_request.assert_called_once()

    params = mock_request.call_args.kwargs["params"]

    assert params["state"] == "closed"
    assert params["sort"] == "updated"
    assert params["direction"] == "desc"
    assert params["per_page"] == 50


@pytest.mark.parametrize(
    "start_page, expected_exception",
    [
        (0, ValueError),
        (-1, ValueError),
        (1.5, TypeError),
        (True, TypeError),
    ],
)
def test_iter_issue_pages_validates_start_page_eagerly(
    client, start_page, expected_exception
):
    with pytest.raises(expected_exception):
        client.iter_issue_pages(
            "pallets",
            "flask",
            start_page=start_page,
        )


def test_iter_issue_pages_raises_api_error_for_invalid_json_on_later_page(client, make_page_response):
    first_page = [{"number": 1, "title": "First issue"}]

    response_1 = make_page_response(
        first_page,
        "https://api.github.com/repositories/123/issues?page=2",
    )

    response_2 = make_page_response([])

    response_2.json.side_effect = requests.exceptions.JSONDecodeError(
        "Invalid JSON",
        "",
        0,
    )

    received_pages = []

    with patch.object(
        client,
        "_make_request",
        side_effect=[response_1, response_2],
    ):
        with pytest.raises(GitHubAPIError):
            for page in client.iter_issue_pages("pallets", "flask"):
                received_pages.append(page)

    assert received_pages == [(1, first_page)]