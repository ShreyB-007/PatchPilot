import pytest
from unittest.mock import create_autospec

from patchpilot.github.client import GitHubClient


@pytest.fixture
def client():
    client = create_autospec(GitHubClient, instance=True)
    client.iter_issue_pages.return_value = iter([])
    return client