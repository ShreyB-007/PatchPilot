# PatchPilot Roadmap

## 1. Completed Work

### GitHub Client

- [x] Implement `GitHubClient` for communicating with the GitHub REST API.
- [x] Support authentication through a constructor-provided token or `GITHUB_TOKEN` environment variable.
- [x] Define authentication precedence between constructor arguments and environment variables.
- [x] Configure GitHub API request headers, including API version and authentication.
- [x] Implement individual issue retrieval.
- [x] Implement bulk issue retrieval with pagination.
- [x] Support GitHub issue filters:
  - [x] State (`open`, `closed`, `all`).
  - [x] Labels.
  - [x] Creator.
  - [x] Assignee.
  - [x] Mentioned user.
  - [x] Sorting and direction.
  - [x] `since` timestamp.
  - [x] Configurable `per_page`.
- [x] Validate supported query parameters and their input types.
- [x] Handle timezone-aware ISO 8601 timestamps.
- [x] Detect and skip pull requests when retrieving issues.
- [x] Implement a custom exception hierarchy:
  - [x] `GitHubError`.
  - [x] `GitHubAPIError`.
  - [x] `GitHubRateLimitError`.
  - [x] `GitHubAuthenticationError`.
  - [x] `GitHubPullRequestError`.
  - [x] `GitHubNotFoundError`.
  - [x] `GitHubNetworkError`.
  - [x] `GitHubTimeoutError`.
- [x] Handle HTTP 401, 403, 404, and 429 responses.
- [x] Distinguish primary rate-limit exhaustion from secondary rate-limit responses where possible.
- [x] Implement configurable retry attempts.
- [x] Implement exponential backoff.
- [x] Support numeric `Retry-After` headers.
- [x] Enforce a configurable maximum retry delay.
- [x] Retry appropriate server errors and secondary rate-limit responses.
- [x] Avoid retrying requests when the primary rate limit is exhausted.
- [x] Handle connection errors and request timeouts.
- [x] Raise dedicated exceptions when network retries are exhausted.
- [x] Implement in-memory TTL caching for individual issues.
- [x] Support cache invalidation for individual issues and clearing the entire cache.
- [x] Implement logging for retry attempts and authentication warnings.
- [x] Add automated tests covering parsing, caching, pagination, HTTP errors, retries, and network failures.

### GitHub Issue Parsing

- [x] Convert raw GitHub API issue responses into structured `Issue` objects.
- [x] Detect pull requests in issue API responses.
- [x] Reject pull requests during individual issue parsing.
- [x] Handle null issue bodies.
- [x] Extract label names while preserving their order.
- [x] Handle issues without labels.
- [x] Parse creation and closure timestamps.
- [x] Handle open issues without closure information.
- [x] Validate issue state and structured data using Pydantic.
- [x] Add fixture-based parsing tests.

### In-Memory Cache

- [x] Implement TTL-based expiration.
- [x] Implement least-recently-used (LRU) eviction.
- [x] Update LRU position when entries are accessed.
- [x] Update LRU position when existing entries are overwritten.
- [x] Remove expired entries during cache operations.
- [x] Validate TTL input types and values.
- [x] Add tests for expiration, deletion, clearing, validation, and eviction.

---

## 2. Persistent Storage and Ingestion

### Raw Snapshot Storage

- [ ] Create a dedicated storage module independent of `GitHubClient`.
- [ ] Implement persistent storage of raw GitHub API responses.
- [ ] Organize snapshots by repository.
- [ ] Store paginated API responses separately.
- [ ] Introduce a `manifest.json` to track snapshot metadata and ingestion progress.
- [ ] Track completed pages and the corresponding repository.
- [ ] Implement atomic file writes to prevent partially written snapshots.
- [ ] Validate existing snapshots before reusing them.
- [ ] Detect and handle corrupted snapshot files.
- [ ] Detect incompatible snapshots when ingestion configuration changes.
- [ ] Support resuming interrupted ingestion from the last completed page.
- [ ] Avoid downloading pages that have already been successfully stored.

### Persistent Issue Storage

- [ ] Evaluate SQLite as the initial persistent storage solution.
- [ ] Keep temporary in-memory caching separate from long-term issue storage.
- [ ] Design a storage layer independent of `GitHubClient`.
- [ ] Define database schemas for repositories, issues, and ingestion metadata.
- [ ] Implement insertion and update/upsert operations for ingested issues.
- [ ] Evaluate database indexing and query performance for repositories containing thousands of issues.
- [ ] Consider database migrations and schema-version management.

### Ingestion Pipeline

- [ ] Introduce an ingestion component that coordinates GitHub API retrieval and persistent storage.
- [ ] Keep `GitHubClient` focused on communicating with the GitHub API.
- [ ] Implement incremental issue ingestion using GitHub's `since` parameter.
- [ ] Track the last successful ingestion timestamp for each repository.
- [ ] Avoid downloading unchanged issues during subsequent ingestion runs.
- [ ] Record partial and interrupted ingestion runs.
- [ ] Recover interrupted ingestion operations using stored snapshots and checkpoints.
- [ ] Ensure repeated ingestion runs do not create duplicate issue records.
- [ ] Define synchronization rules between snapshots, persistent storage, and the in-memory cache.

---

## 3. GitHub Client Improvements

These are refinements rather than blockers for the current implementation.

### Rate Limits and Retry Behaviour

- [ ] Improve detection of secondary rate limits returned through HTTP 403 responses.
- [ ] Handle `Retry-After` headers on applicable HTTP 403 responses.
- [ ] Support HTTP-date formats in `Retry-After` headers.
- [ ] Introduce randomized jitter into exponential backoff.
- [ ] Expose rate-limit information, including remaining requests and reset time.
- [ ] Consider proactive rate-limit monitoring before large ingestion operations.
- [ ] Evaluate whether retry behaviour should be configurable through a dedicated retry policy.

### Request and Response Reliability

- [ ] Handle additional `requests.exceptions.RequestException` subclasses.
- [ ] Introduce dedicated exceptions for malformed JSON responses.
- [ ] Validate response structures before passing API data to the parsing layer.
- [ ] Handle unexpected response types and missing fields.
- [ ] Handle unexpected response content types.
- [ ] Handle incomplete or inconsistent API responses.
- [ ] Ensure malformed responses do not silently corrupt ingestion results.
- [ ] Evaluate configurable connection and read timeouts.
- [ ] Consider separate timeout configurations for individual requests and large ingestion operations.

### Session and Resource Management

- [ ] Add a `close()` method to `GitHubClient`.
- [ ] Implement context-manager support using `__enter__()` and `__exit__()`.
- [ ] Ensure HTTP sessions are closed reliably when operations finish or fail.
- [ ] Evaluate session reuse across multiple ingestion operations.
- [ ] Consider connection-pooling configuration for large-scale ingestion.
- [ ] Evaluate thread safety when multiple workers share a `GitHubClient` instance.

### Repository and Resource Validation

- [ ] Implement repository verification before large ingestion operations.
- [ ] Distinguish inaccessible repositories from nonexistent resources where possible.
- [ ] Account for GitHub's intentional use of HTTP 404 responses for inaccessible private repositories.
- [ ] Consider caching repository verification results.
- [ ] Consider validating repository owner and repository names before making requests.
- [ ] Improve error messages for invalid repository references and inaccessible resources.
- [ ] Consider separate exceptions for repository-not-found and issue-not-found cases.

### Logging and Observability

- [ ] Introduce configurable logging levels.
- [ ] Add debug logs for outgoing requests and pagination activity.
- [ ] Record request duration and response status codes.
- [ ] Introduce structured logging for easier debugging and monitoring.
- [ ] Avoid logging authentication headers, tokens, or other sensitive information.
- [ ] Consider exposing request statistics through the `GitHubClient` interface.
- [ ] Evaluate metrics such as total requests, successful requests, failed requests, and retries.

### API Efficiency and Scalability

- [ ] Investigate conditional requests using ETags and `If-None-Match`.
- [ ] Investigate conditional requests using `If-Modified-Since`.
- [ ] Implement support for HTTP 304 Not Modified responses where applicable.
- [ ] Evaluate GitHub API response compression.
- [ ] Evaluate GitHub GraphQL API support for operations that benefit from retrieving multiple resources efficiently.
- [ ] Compare REST and GraphQL approaches for large-scale issue ingestion.
- [ ] Evaluate concurrent issue retrieval while respecting GitHub rate limits.
- [ ] Consider configurable concurrency limits for ingestion workers.

### API Client Configuration

- [ ] Introduce a dedicated configuration model for `GitHubClient`.
- [ ] Support configurable API base URLs for GitHub Enterprise.
- [ ] Separate authentication, networking, retry, and caching configuration.
- [ ] Document all public configuration parameters and their defaults.

---

## 4. Caching Improvements

### Cache Implementation Refinements

- [ ] Evaluate a sentinel-based approach to distinguish cached `None` values from cache misses.
- [ ] Investigate more efficient expiration cleanup strategies for larger cache capacities.
- [ ] Consider making `TTLCache` generic using Python type variables.
- [ ] Evaluate whether cache operations require thread synchronization.
- [ ] Introduce cache statistics for monitoring hits, misses, evictions, and expirations.
- [ ] Evaluate alternative cache implementations if PatchPilot eventually requires distributed execution.

### Advanced Caching Strategies

- [ ] Investigate weighted caching based on approximate memory consumption rather than entry count alone.
- [ ] Consider repository-aware cache allocation to prevent large repositories from dominating the cache.
- [ ] Consider per-repository cache quotas or configurable allocation limits.
- [ ] Evaluate whether different issue states should have different TTL values.
- [ ] Consider different TTL values based on issue activity or update frequency.
- [ ] Benchmark cache performance and memory consumption across repositories of different sizes.
- [ ] Evaluate cache behaviour during concurrent issue updates and retrievals.

### Bulk Retrieval Caching

- [ ] Evaluate caching complete `IssueFetchResult` objects for repeated identical queries.
- [ ] Design cache keys that account for repository owner, repository name, and every relevant query parameter.
- [ ] Support caching different combinations of filters.
- [ ] Normalize filter combinations when generating cache keys to avoid duplicate entries for logically identical queries.
- [ ] Evaluate whether pagination settings should be part of cache identity.
- [ ] Consider partial-page caching instead of caching the entire result.
- [ ] Evaluate selective caching based on result size.
- [ ] Introduce configurable bulk-retrieval caching options, such as `populate_cache=False`.
- [ ] Ensure cache invalidation accounts for changes in previously cached filtered results.
- [ ] Avoid polluting the frequently accessed individual-issue cache during large bulk fetches.

### Cache Invalidation and Synchronization

- [ ] Consider repository-level cache invalidation.
- [ ] Consider automatic invalidation when an issue is updated through PatchPilot.
- [ ] Consider invalidating cached issues when repository metadata changes.
- [ ] Define synchronization rules between the in-memory cache and persistent storage.

---

## 5. Project Architecture and Multi-Repository Support

- [ ] Design the project to support multiple repositories in a single workflow.
- [ ] Keep repository-specific ingestion state and metadata isolated.
- [ ] Ensure cache keys, persistent storage, and ingestion checkpoints are repository-aware.
- [ ] Define how multiple repositories will be configured and selected by users.
- [ ] Define clear interfaces between the GitHub client, ingestion pipeline, storage layer, and downstream processing components.
- [ ] Ensure components can be tested independently.
- [ ] Document the overall architecture and data flow.

---

## 6. Testing and Reliability

### GitHub Client

- [x] Add tests for retry and backoff behaviour.
- [x] Add tests for primary rate-limit exhaustion.
- [x] Add tests for HTTP authentication, permission, and not-found errors.
- [x] Add tests for network errors and timeouts.
- [x] Add tests for pagination and issue filtering.
- [x] Add tests for TTL and LRU cache behaviour.
- [x] Add tests for issue parsing and validation.

### Remaining Tests

- [ ] Add tests for secondary rate-limit handling through HTTP 403 responses.
- [ ] Add tests for malformed JSON responses.
- [ ] Add tests for unexpected API response structures.
- [ ] Add tests for session cleanup and context-manager behaviour.
- [ ] Add tests for interrupted pagination and snapshot recovery.
- [ ] Add integration tests against a controlled GitHub test repository.
- [ ] Introduce performance benchmarks for large repositories.
- [ ] Evaluate property-based testing for input validation and parsing.
- [ ] Test behaviour under concurrent requests.
- [ ] Add end-to-end tests covering retrieval, parsing, ingestion, and persistence.

---

## 7. Future Project-Level Improvements

- [ ] Evaluate Redis or another external cache if multi-process or distributed execution becomes necessary.
- [ ] Explore scalable ingestion strategies for repositories with large issue histories.
- [ ] Evaluate alternative persistent storage solutions if SQLite becomes a bottleneck.
- [ ] Document installation, configuration, and usage.
- [ ] Prepare architecture diagrams and technical documentation.
- [ ] Add a complete demonstration workflow using one or more public GitHub repositories.
- [ ] Evaluate deployment options for a usable PatchPilot application.