from unittest.mock import Mock

import pytest
import requests

from patchpilot.github.client import GitHubClient


@pytest.fixture
def client():
    return GitHubClient(token="fake-token")


@pytest.fixture
def make_page_response():
    def _make_page_response(items, next_url=None):
        response = Mock(spec=requests.Response)
        response.status_code = 200
        response.url = "https://api.github.com/repos/pallets/flask/issues"
        response.json.return_value = items
        response.links = (
            {"next": {"url": next_url}}
            if next_url
            else {}
        )

        return response

    return _make_page_response