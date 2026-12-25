import logging
import math
import os
import time
from collections.abc import Iterator
from datetime import datetime
from typing import Any, overload

import requests

from patchpilot.github.cache import TTLCache
from patchpilot.github.parsing import issue_from_api, is_pull_request
from patchpilot.schemas import Issue, IssueFetchResult


logger = logging.getLogger(__name__)


# Defining the errors
class GitHubError(Exception):
    pass

class GitHubAPIError(GitHubError):
    pass

class GitHubRateLimitError(GitHubAPIError):
    pass

class GitHubAuthenticationError(GitHubAPIError):
    pass

class GitHubPullRequestError(GitHubAPIError):
    pass

class GitHubNotFoundError(GitHubAPIError):
    pass

class GitHubNetworkError(GitHubError):
    pass

class GitHubTimeoutError(GitHubNetworkError):
    pass


# Main client that ingests issues
class GitHubClient:

    # Declaring a new session with/without the GitHub Token
    def __init__(self,
                token: str | None = None,
                cache_ttl: int = 300,
                cache_maxsize: int = 1000,
                max_retries: int = 3,
                backoff_factor: int | float = 1,
                max_retry_after: int | float = 60
                ):

        # Input validation
        if type(max_retries) is not int:
            raise TypeError("max_retries must be an integer.")

        if max_retries < 0:
            raise ValueError("max_retries must be greater than or equal to 0.")

        if type(backoff_factor) not in (int, float):
            raise TypeError("backoff_factor must be an integer or float.")

        if not math.isfinite(backoff_factor):
            raise ValueError("backoff_factor must be finite.")

        if backoff_factor <= 0:
            raise ValueError("backoff_factor must be greater than 0.")

        if type(max_retry_after) not in (int, float):
            raise TypeError("max_retry_after must be an integer or float.")

        if not math.isfinite(max_retry_after):
            raise ValueError("max_retry_after must be finite.")

        if max_retry_after <= 0:
            raise ValueError("max_retry_after must be greater than 0.")

        self.max_retries = max_retries
        self.backoff_factor = backoff_factor
        self.max_retry_after = max_retry_after
        self.token = token if token is not None else os.getenv("GITHUB_TOKEN")
        self.cache = TTLCache(ttl=cache_ttl, maxsize=cache_maxsize)

        if not self.token:
            logger.warning("GITHUB_TOKEN not found. Continuing without authentication.")

        self.session = requests.Session()

        headers = {
            "User-Agent": "PatchPilot",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28"
        }

        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        self.session.headers.update(headers)


    # Validating all listing arguments
    @staticmethod
    def _validate_listing_args(
        state: str,
        sort: str,
        direction: str,
        per_page: int,
        since: str | None,
    ) -> None:
        if state not in ("open", "closed", "all"):
            raise ValueError("state must be 'open', 'closed', or 'all'.")

        if sort not in ("created", "updated", "comments"):
            raise ValueError("sort must be 'created', 'updated', or 'comments'.")

        if direction not in ("asc", "desc"):
            raise ValueError("direction must be 'asc' or 'desc'.")

        if type(per_page) is not int:
            raise TypeError("per_page must be an integer.")

        if not 1 <= per_page <= 100:
            raise ValueError("per_page must be between 1 and 100.")

        if since is not None:
            if not isinstance(since, str):
                raise TypeError("since must be a string.")

            try:
                parsed_since = datetime.fromisoformat(
                    since.replace("Z", "+00:00")
                )
            except ValueError:
                raise ValueError("since must be a valid ISO 8601 timestamp.")

            if parsed_since.tzinfo is None or parsed_since.utcoffset() is None:
                raise ValueError("since must include timezone information.")
        

    # Delay based on Retry-After from GitHub
    def _get_retry_delay(self, response, retry_number: int) -> float:
        delay = response.headers.get("Retry-After")

        if delay is not None:
            try:
                delay = float(delay)

            except ValueError:
                delay = None

            if delay is not None:
                if delay > self.max_retry_after:
                    raise GitHubRateLimitError(
                        f"GitHub requested a retry delay of {delay} seconds, "
                        f"which exceeds the configured maximum time of "
                        f"{self.max_retry_after} seconds."
                    )

                if delay >= 0:
                    return delay

        return self._calculate_backoff(retry_number)


    # Backoff calculation
    def _calculate_backoff(self, retry_number: int) -> float:
        return self.backoff_factor * (2 ** (retry_number - 1))


    # Handling HTTP Errors
    def _handle_response(self, response):

        if response.status_code == 401:
            raise GitHubAuthenticationError(
                "GitHub authentication failed. Check whether your GITHUB_TOKEN is valid."
            )

        if response.status_code in (403, 429):
            remaining = response.headers.get("X-RateLimit-Remaining")
            reset = response.headers.get("X-RateLimit-Reset")

            if remaining == "0":
                message = "GitHub primary rate limit exceeded."

                if reset:
                    try:
                        reset_timestamp = float(reset)
                        seconds_until_reset = max(
                            0, reset_timestamp - time.time()
                        )

                        minutes_until_reset = math.ceil(seconds_until_reset / 60)

                        message += (
                            f" Rate limit resets in approximately "
                            f"{minutes_until_reset} minutes."
                        )

                    except (ValueError, TypeError):
                        message += f" Reset timestamp: {reset}"

                if not self.token:
                    message += " Configure GITHUB_TOKEN to increase your rate limit."

                raise GitHubRateLimitError(message)

            if response.status_code == 429:
                raise GitHubRateLimitError(
                    "GitHub API secondary rate limit exceeded."
                )

            if response.status_code == 403:
                try:
                    error_data = response.json()
                    error_message = (
                        error_data.get("message")
                        if isinstance(error_data, dict)
                        else None
                    )

                except (ValueError, AttributeError):
                    error_message = None

                if not error_message:
                    error_message = "Insufficient permissions or access denied."

                raise GitHubAPIError(
                    f"GitHub API request forbidden: {error_message}"
                )

        if response.status_code == 404:
            raise GitHubNotFoundError(
                "The requested GitHub resource was not found "
                "or is inaccessible. It may not exist, or you may "
                "not have permission to access it."
            )

        try:
            response.raise_for_status()
        
        except requests.exceptions.HTTPError as error:
            raise GitHubAPIError(
                f"GitHub API request failed: {error}"
            ) from error


    # Decoding JSON
    @overload
    def _decode_json(
        self,
        response: requests.Response,
        expected_type: type[dict],
    ) -> dict[str, Any]:
        ...

    @overload
    def _decode_json(
        self,
        response: requests.Response,
        expected_type: type[list],
    ) -> list[dict[str, Any]]:
        ...

    def _decode_json(
        self,
        response: requests.Response,
        expected_type: type[dict] | type[list],
    ) -> dict[str, Any] | list[dict[str, Any]]:

        try:
            data = response.json()

        except requests.exceptions.JSONDecodeError as error:
            raise GitHubAPIError(
                f"GitHub returned invalid JSON. "
                f"HTTP status: {response.status_code}, URL: {response.url}"
            ) from error

        if not isinstance(data, expected_type):
            raise GitHubAPIError(
                f"GitHub returned an unexpected JSON structure. "
                f"Expected {expected_type.__name__}. "
                f"HTTP status: {response.status_code}, URL: {response.url}"
            )

        return data

    
    # Handling Network Errors
    def _make_request(self, url, params=None) -> requests.Response:

        for attempt in range(self.max_retries + 1):
            try:
                response = self.session.get(
                    url,
                    params=params,
                    timeout=10
                )

                is_server_error = 500 <= response.status_code < 600
                is_primary_rate_limit_exhausted = (
                    response.status_code == 429
                    and response.headers.get("X-RateLimit-Remaining") == "0"
                )

                if is_server_error or (
                    response.status_code == 429
                    and not is_primary_rate_limit_exhausted
                ):
                    if attempt < self.max_retries:
                        delay = self._get_retry_delay(response, attempt + 1)

                        logger.warning(
                            "GitHub returned HTTP %s. Retrying in %s seconds. "
                            "Attempt %s/%s",
                            response.status_code,
                            delay,
                            attempt + 1,
                            self.max_retries + 1
                        )

                        time.sleep(delay)
                        continue

                return response

            except requests.exceptions.Timeout as error:
                if attempt < self.max_retries:
                    delay = self._calculate_backoff(attempt + 1)

                    logger.warning(
                        "GitHub request timed out. Retrying in %s seconds. "
                        "Attempt %s/%s",
                        delay,
                        attempt + 1,
                        self.max_retries + 1
                    )

                    time.sleep(delay)
                    continue
                raise GitHubTimeoutError(
                    "The request to GitHub timed out. Please try again."
                ) from error

            except requests.exceptions.ConnectionError as error:
                if attempt < self.max_retries:
                    delay = self._calculate_backoff(attempt + 1)

                    logger.warning(
                        "Unable to connect to GitHub. Retrying in %s seconds. "
                        "Attempt %s/%s",
                        delay,
                        attempt + 1,
                        self.max_retries + 1
                    )

                    time.sleep(delay)
                    continue

                raise GitHubNetworkError(
                    "Unable to connect to GitHub. Check your internet connection."
                ) from error

            except requests.exceptions.RequestException as error:
                if attempt < self.max_retries:
                    delay = self._calculate_backoff(attempt + 1)

                    logger.warning(
                        "GitHub request failed due to a network error. "
                        "Retrying in %s seconds. Attempt %s/%s",
                        delay,
                        attempt + 1,
                        self.max_retries + 1
                    )

                    time.sleep(delay)
                    continue

                raise GitHubNetworkError(
                    "GitHub request failed after exhausting all retry attempts."
                ) from error

        raise GitHubNetworkError(
            "GitHub request could not be completed because no retry attempts were made."
        )


    # Pagination loop
    def _iter_issue_pages(
            self,
            url: str,
            params: dict[str, str | int] | None,
            start_page: int
    ) -> Iterator[tuple[int, list[dict[str, Any]]]]:

        page_number = start_page

        while url:
            response = self._make_request(url, params=params)
            self._handle_response(response)

            raw_issues = self._decode_json(response, list)

            if not raw_issues:
                break

            yield page_number, raw_issues

            next_page = response.links.get("next")

            if not next_page:
                break

            url = next_page["url"]

            page_number += 1
            params = None


    # Fetching a single issue
    def fetch_issue(self, owner: str, repo: str, issue_number: int) -> Issue:

        # Caching the results for the current session
        cache_key = (owner.lower(), repo.lower(), issue_number)
        cached_issue = self.cache.get(cache_key)

        if cached_issue is not None:
            return cached_issue.model_copy(deep=True)
        
        url = f"https://api.github.com/repos/{owner}/{repo}/issues/{issue_number}"

        response = self._make_request(url)
        self._handle_response(response)

        raw_issue = self._decode_json(response, dict)

        if is_pull_request(raw_issue):
            raise GitHubPullRequestError(
                f"{issue_number} in {owner}/{repo} is a pull request, not an issue."
            )

        issue = issue_from_api(raw_issue)

        self.cache.set(cache_key, issue)
        return issue.model_copy(deep=True)


    # Fetching issues by numbers
    def fetch_issues_by_numbers(self, owner: str, repo: str, issue_list: list[int]) -> IssueFetchResult:
        
        issues = []
        skipped_pull_requests = []

        for issue_number in issue_list:
            try:
                issue = self.fetch_issue(owner, repo, issue_number)

            except GitHubPullRequestError:
                skipped_pull_requests.append(issue_number)
                continue

            issues.append(issue)

        return IssueFetchResult(
            issues=issues,
            skipped_pull_requests=skipped_pull_requests
        )


    # Fetching issues one page at a time
    def iter_issue_pages(
        self,
        owner: str,
        repo: str,
        *,
        state: str = "all",
        sort: str = "created",
        direction: str = "asc",
        since: str | None = None,
        per_page: int = 100,
        start_page: int = 1,
    ) -> Iterator[tuple[int, list[dict[str, Any]]]]:

        # Validate listing arguments
        self._validate_listing_args(state, sort, direction, per_page, since)

        # Validate starting page
        if type(start_page) is not int:
            raise TypeError("start_page must be an integer.")

        if start_page < 1:
            raise ValueError("start_page must be greater than or equal to 1.")

        url = f"https://api.github.com/repos/{owner}/{repo}/issues"

        params = {
            "state": state,
            "sort": sort,
            "direction": direction,
            "per_page": per_page,
            "page": start_page
        }

        if since is not None:
            params["since"] = since

        return self._iter_issue_pages(url, params, start_page)


    # Fetching all issues at once
    def fetch_all_issues(
            self,
            owner: str,
            repo: str,
            *,
            state: str = "all",
            labels: list[str] | None = None,
            creator: str | None = None,
            assignee: str | None = None,
            mentioned: str | None = None,
            sort: str = "created",
            direction: str = "desc",
            since: str | None = None,
            per_page: int = 100
            ) -> IssueFetchResult:
        
        url = f"https://api.github.com/repos/{owner}/{repo}/issues"

        # Input Validation
        self._validate_listing_args(state, sort, direction, per_page, since)

        params = {
            "state": state,
            "sort": sort,
            "direction": direction,
            "per_page": per_page
        }

        if labels is not None:
            if not isinstance(labels, list):
                raise TypeError("labels must be a list of strings")

            if not all(isinstance(label, str) for label in labels):
                raise TypeError("labels must contain only strings")
            
            params["labels"] = ",".join(labels)

        if creator is not None:
            params["creator"] = creator

        if assignee is not None:
            params["assignee"] = assignee

        if mentioned is not None:
            params["mentioned"] = mentioned

        if since is not None:
            params["since"] = since

        issues = []
        skipped_pull_requests = []

        while url:
            response = self._make_request(url, params=params)
            self._handle_response(response)

            raw_issues = self._decode_json(response, list)

            for raw_issue in raw_issues:
                if is_pull_request(raw_issue):
                    skipped_pull_requests.append(raw_issue["number"])
                    continue

                issues.append(issue_from_api(raw_issue))

            next_page = response.links.get("next")
            url = next_page["url"] if next_page else None
            params = None

        return IssueFetchResult(
            issues=issues,
            skipped_pull_requests=skipped_pull_requests
        )


    # Invalidation of a specific issue from the cache
    def invalidate_issue(self, owner: str, repo: str, issue_number: int):
        cache_key = (owner.lower(), repo.lower(), issue_number)
        self.cache.delete(cache_key)


    # Clearing the entire cache
    def clear_cache(self):
        self.cache.clear()