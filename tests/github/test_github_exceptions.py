from patchpilot.github.client import (
    GitHubError,
    GitHubAPIError,
    GitHubNetworkError,
    GitHubTimeoutError
)


def test_all_github_errors_inherit_from_github_error():
    assert issubclass(GitHubAPIError, GitHubError)
    assert issubclass(GitHubNetworkError, GitHubError)


def test_timeout_error_inherits_from_network_error():
    assert issubclass(GitHubTimeoutError, GitHubNetworkError)


def test_api_errors_are_not_network_errors():
    assert not issubclass(GitHubAPIError, GitHubNetworkError)


def test_network_errors_are_not_api_errors():
    assert not issubclass(GitHubNetworkError, GitHubAPIError)