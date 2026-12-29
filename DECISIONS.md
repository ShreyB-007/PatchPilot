# PatchPilot – Architecture & Engineering Decisions

This document records important architectural, technical, and implementation decisions made during the development of PatchPilot.

Its purpose is to explain not just what the project does, but why particular approaches were chosen, what alternatives were considered, and what trade-offs those decisions introduce.

Decisions may evolve as the project grows. When a decision is changed, its reasoning should be updated rather than silently discarded.

---

## 1. Project Architecture

### 1.1 Separate responsibilities into independent packages

**Decision:** Organize the project into separate packages for GitHub communication, storage, and ingestion orchestration.

**Reason:**
Each component has a distinct responsibility:
- `github`: Communicates with the GitHub API and retrieves issue data.
- `storage`: Handles snapshots, manifests, page files, and atomic writes.
- `ingestion`: Coordinates GitHub retrieval and local persistence.

This prevents API communication, filesystem operations, and workflow coordination from becoming tightly coupled.

**Trade-off:** Slightly more files and abstractions, but improved maintainability, testability, and separation of concerns.

### 1.2 Keep the orchestrator independent of the user interface

**Decision:** The ingestion orchestrator must not use `input()`, print interactive messages, or request user confirmation.

**Reason:**
The orchestrator is a library-level component. It should work independently of whether PatchPilot is eventually operated through a CLI, GUI, or scheduler.

Interactive confirmation belongs to the interface layer.

**Trade-off:** The interface must handle confirmation and pass the appropriate arguments to the orchestrator.

### 1.3 Separate ingestion from knowledge-base construction

**Decision:** Treat downloading repository data and building the knowledge base as separate stages.

**Reason:**
Downloading and persisting GitHub data should not depend on embeddings, vector databases, classification models, or RAG.

This allows:
- Reusing previously downloaded data.
- Rebuilding indexes without repeatedly calling GitHub.
- Changing embedding models without downloading everything again.
- Testing ingestion independently of machine-learning components.

**Trade-off:** Requires maintaining a clear boundary between raw snapshots and derived knowledge-base artifacts.

---

## 2. GitHub Client

### 2.1 Use a dedicated GitHub client

**Decision:** Encapsulate GitHub API communication inside `GitHubClient`.

**Reason:**
Centralizes authentication, HTTP requests, pagination, retries, response handling, and error translation.

Other components should not need to know the details of how GitHub API requests are constructed.

### 2.2 Use a TTL cache

**Decision:** Implement a time-to-live cache using monotonic time.

**Reason:**
Repeated requests for the same resource can reuse cached responses while avoiding unnecessary API calls.

Monotonic time is used because it measures elapsed time independently of system clock adjustments.

**Trade-off:** Cached data can become temporarily stale. Cache expiration limits this problem.

### 2.3 Handle API failures through custom exceptions

**Decision:** Use a structured exception hierarchy instead of exposing raw HTTP or Requests exceptions throughout the application.

**Reason:**
Different API failures require different handling strategies.

Examples include:
- Authentication failures.
- Rate-limit exhaustion.
- Missing resources.
- Network failures.
- Timeouts.
- Unexpected API responses.

**Trade-off:** Requires translating underlying exceptions into project-specific exceptions, but gives higher-level components predictable error handling.

### 2.4 Retry transient failures selectively

**Decision:** Implement retries for appropriate transient failures rather than retrying every failed request.

**Reason:**
Network errors, timeouts, and certain server failures may resolve on subsequent attempts. Authentication failures and other permanent errors generally will not.

**Trade-off:** Retrying increases request latency and can consume additional API quota. Retry behaviour must remain bounded.

### 2.5 Implement lazy pagination

**Decision:** Use `iter_issue_pages()` to retrieve pages incrementally rather than downloading every page into memory first.

**Reason:**
Repositories can contain large numbers of issues. Incremental retrieval allows each page to be persisted before the next one is requested.

**Trade-off:** The caller must handle iteration and possible failures partway through the download.

### 2.6 Validate arguments before making requests

**Decision:** Validate listing parameters before beginning pagination.

**Reason:**
Invalid arguments should fail immediately rather than producing partially completed downloads or unnecessary API requests.

The public pagination method performs eager validation before returning its internal generator.

---

## 3. Storage Architecture

### 3.1 Use filesystem-based snapshots

**Decision:** Store downloaded repository data as local JSON snapshots.

**Reason:**
JSON is human-readable, portable, easy to inspect, and sufficient for the initial ingestion stage.

It also allows the raw data to remain independent of the future retrieval and classification systems.

**Trade-off:** JSON is not particularly storage-efficient for large datasets. A different storage format may become appropriate later.

### 3.2 Use a repository-specific directory structure

**Decision:** Store each repository in a directory named:

`owner__repo`

For example:

`pallets__flask`

**Reason:**
GitHub owner names can't contain underscores, so owner__repo is always unambiguously splittable.

The double underscore provides an explicit separator between the owner and repository components.

Repository names are normalized to lowercase when constructing snapshot paths.

**Trade-off:** This is a filesystem naming convention, not a universal identifier format. Validation is required to prevent unsafe paths.

### 3.3 Store issues in individual page files

**Decision:** Store each retrieved API page separately:

```text
pallets__flask/
├── manifest.json
└── pages/
    ├── page_0001.json
    ├── page_0002.json
    └── page_0003.json
```

**Reason:**
Individual page files allow:
- Incremental persistence.
- Easier inspection.
- Resuming interrupted downloads.
- Replacing individual pages without rewriting the entire dataset.

**Trade-off:** Produces more filesystem entries than storing everything in a single JSON file.

### 3.4 Use canonical page filenames

**Decision:** Accept only canonical page filenames such as `page_0001.json`.

**Reason:**
Files such as `page_1.json`, `page_01.json`, and `page_0000.json` should not silently be treated as valid pages.

A consistent naming convention makes page discovery and verification predictable.

### 3.5 Use atomic JSON writes

**Decision:** Implement `write_json_atomic()` using a temporary file followed by `os.replace()`.

**Implementation:**
1. Create the destination directory if necessary.
2. Write JSON to a temporary file in the destination directory.
3. Flush the file.
4. Call `os.fsync()` on the file.
5. Replace the destination using `os.replace()`.
6. Clean up any remaining temporary file.

**Reason:**
Directly overwriting a JSON file risks leaving partially written data if serialization or writing fails.

Writing to a temporary file first protects the previous valid file until the replacement is ready.

Using the same directory also ensures the replacement occurs on the same filesystem.

**Trade-off:** Requires temporary-file management and introduces additional filesystem operations. File-level atomic replacement does not by itself guarantee full power-loss durability of directory metadata on every filesystem.

### 3.6 Maintain a manifest

**Decision:** Every snapshot uses a `manifest.json` file containing metadata about the ingestion process.

The manifest records:
- Schema version.
- Repository owner and name.
- Request parameters.
- Ingestion status.
- Start and completion timestamps.
- Last completed page.
- Last recorded error.

**Reason:**
The manifest acts as the snapshot's metadata and recovery checkpoint.

It allows PatchPilot to determine whether a snapshot is new, incomplete, or already complete.

**Trade-off:** The manifest introduces another file that must remain consistent with the actual page files.

### 3.7 Validate manifest data

**Decision:** Use Pydantic models for `Manifest` and `RequestParams`.

**Reason:**
Pydantic provides structured validation for fields, types, allowed values, and cross-field constraints.

Examples include:
- Valid ingestion states.
- Valid pagination parameters.
- Timezone-aware timestamps.
- Consistency between completion status and completion timestamp.
- Non-negative page pointers.

**Trade-off:** Adds a dependency and requires explicit validation when persisting mutable manifest objects.

### 3.8 Validate manifests at storage boundaries

**Decision:** Revalidate manifest data before saving it.

**Reason:**
A manifest can be modified after construction. Validating it at the persistence boundary prevents invalid state from being written to disk.

**Trade-off:** Introduces a small amount of repeated validation work, which is negligible compared with the reliability benefit.

### 3.9 Preserve raw API responses during ingestion

**Decision:** Store GitHub API pages as raw JSON without parsing individual issue items during ingestion. Parsing and normalization happen later, when building the knowledge base and retrieval index.

**Reason:**
A malformed or unexpected item should not prevent an otherwise valid API page from being downloaded and persisted. Separating retrieval from parsing also allows parsing logic to evolve without requiring another GitHub download.

**Trade-off:** Malformed records may remain in raw snapshots and must be detected and handled during index construction.

---

## 4. Ingestion and Recovery

### 4.1 Use resumable ingestion

**Decision:** Resume incomplete ingestion from the last successfully checkpointed page.

**Reason:**
Large repository downloads can be interrupted by network failures, rate limits, process termination, or user intervention.

Restarting from page one every time would waste API requests and time.

**Trade-off:** Requires maintaining reliable checkpoint metadata and handling partially completed operations.

### 4.2 Persist page data before advancing the manifest

**Decision:** Always write the page before updating `last_completed_page`.

**Order:**

1. Retrieve a page.
2. Persist the page.
3. Update the manifest pointer.
4. Persist the manifest.

**Reason:**
The manifest pointer represents the last page safely persisted to storage.

If the process terminates between steps 2 and 4, the page exists but the pointer remains unchanged. The next run downloads that page again and safely overwrites it.

The opposite ordering could advance the pointer before the corresponding page exists, creating a missing-page problem.

**Trade-off:** A page may be downloaded more than once after an interruption. This is preferable to silently skipping data.

### 4.3 Treat the manifest pointer as the recovery authority

**Decision:** Use `last_completed_page` to determine where resumed pagination begins.

**Reason:**
The pointer records what the ingestion process has successfully committed.

If an uncheckpointed page exists on disk, it is not considered completed and may be downloaded again.

**Trade-off:** Recovery can involve redundant downloads, but remains predictable.

### 4.4 Verify existing pages before resuming

**Decision:** Verify that all pages up to the manifest's completed-page pointer exist and are valid before continuing.

**Reason:**
A manifest claiming that page 5 is complete is not trustworthy if page 3 is missing or corrupt.

Verification catches inconsistencies before new ingestion begins.

**Trade-off:** Requires reading and checking existing page files during resume.

### 4.5 Clean up temporary files

**Decision:** Remove stale `.tmp` files when beginning ingestion.

**Reason:**
Temporary files can remain after interrupted atomic writes.

They should not be mistaken for completed page files or interfere with snapshot inspection.

**Trade-off:** Cleanup must be restricted to the relevant snapshot directory so unrelated files remain untouched.

### 4.6 Refresh means replacing the existing snapshot

**Decision:** An explicit refresh starts a clean ingestion rather than continuing from existing pages.

**Reason:**
Refresh may be requested because the existing data is outdated, incomplete, or corrupted.

Reusing old pages could produce a mixture of data from different ingestion runs.

**Confirmation rules:**
- No existing snapshot: no confirmation required.
- Incomplete snapshot: no confirmation required.
- Corrupt manifest: no confirmation required because its completion state cannot be established.
- Completed snapshot: explicit confirmation required.

The orchestrator does not prompt the user. The interface layer handles confirmation.

**Trade-off:** Refresh deletes the existing snapshot before downloading its replacement. If the new download fails, the old snapshot is no longer available.

### 4.7 Catch ordinary exceptions, not BaseException

**Decision:** Catch `Exception` when recording ingestion failures, rather than catching `BaseException`.

**Reason:**
`KeyboardInterrupt` and `SystemExit` represent process-control events and should propagate naturally.

For example, when a user presses Ctrl+C, the last successfully persisted checkpoint should remain available without recording the interruption as an ordinary ingestion failure.

**Recovery behaviour:**
- Ordinary exception: record the error and attempt to save the manifest.
- KeyboardInterrupt: propagate while preserving the last successful checkpoint.
- Process termination before checkpoint persistence: re-download the uncheckpointed page on the next run.

**Trade-off:** A process-control exception may leave the manifest without a recorded error, but the persisted checkpoint remains authoritative.

### 4.8 Use custom storage exceptions

**Decision:** Distinguish storage-related failures through a common `StorageError` hierarchy.

Current exceptions include:
- `ManifestCorruptError`
- `SnapshotCorruptError`
- `SnapshotMismatchError`
- `RefreshConfirmationRequiredError`
- `UnsafeSnapshotDeletionError`

**Reason:**
The interface layer should be able to distinguish corrupted data, incompatible snapshots, and operations requiring user confirmation without broadly catching `ValueError`.

**Trade-off:** Requires maintaining a small project-specific exception hierarchy.

### 4.9 Make completed ingestion idempotent

**Decision:** If a valid snapshot already has `status="complete"` and no refresh is requested, return the existing snapshot without downloading its issues again.

**Reason:**
Repeated ingestion requests should not generate unnecessary GitHub API calls or overwrite a valid completed snapshot.

Before returning, the orchestrator verifies the recorded pages and checks that the requested repository and query parameters match the existing manifest.

**Trade-off:** A completed snapshot does not automatically receive newer issues. Users must explicitly request a refresh to download a new snapshot.

### 4.10 Clear previous errors when resuming ingestion

**Decision:** Clear `last_error` when a new ingestion attempt begins.

**Reason:**
An error recorded during a previous attempt should not remain in the manifest after a subsequent attempt has successfully recovered and continued.

The current attempt should record its own failure if one occurs.

**Trade-off:** The manifest retains only the most recent relevant ingestion error, not a history of every failed attempt.

### 4.11 Keep refresh confirmation outside the orchestrator

**Decision:** The orchestrator accepts a `refresh_confirmed` argument rather than prompting the user.

**Reason:**
Confirmation is an interface concern. The same ingestion logic should work from a CLI, GUI, scheduler, or another Python component.

The orchestrator refuses to replace an existing completed snapshot unless explicit confirmation is provided.

A future CLI may expose this behavior through an interactive prompt and a `--yes` flag.

**Trade-off:** Every interface that exposes refresh must correctly implement the confirmation behavior.

### 4.12 Handle finalization failures without falsely marking completion

**Decision:** If saving the completed manifest fails, restore the in-memory manifest to an incomplete state and attempt to persist the failure information.

**Reason:**
Successful retrieval of all pages does not guarantee that the snapshot has been successfully finalized.

The manifest must not claim completion when the completion state could not be safely persisted.

**Trade-off:** Finalization may require an additional manifest write. If that write also fails, the previously persisted manifest remains the recovery authority.

---

## 5. Testing Strategy

### 5.1 Test components independently

**Decision:** Maintain separate test modules for GitHub communication, storage, and ingestion.

**Reason:**
Each package has distinct responsibilities and should be testable without relying on the behaviour of every other component.

### 5.2 Use mocked external API communication

**Decision:** Mock GitHub API interactions during unit tests.

**Reason:**
Tests should not depend on internet connectivity, GitHub availability, authentication tokens, or API rate limits.

**Trade-off:** Mocks cannot fully reproduce real API behaviour, so integration testing against GitHub remains useful.

### 5.3 Test failure paths explicitly

**Decision:** Include tests for malformed responses, network failures, invalid manifests, interrupted writes, and failed checkpoints.

**Reason:**
Reliability depends heavily on how the application behaves when operations fail.

Testing only successful execution would leave important recovery behaviour unverified.

### 5.4 Perform mutation testing manually

**Decision:** Deliberately modify or remove implementation behaviour and verify that relevant tests fail.

**Reason:**
A passing test suite does not necessarily prove that tests protect the intended behaviour. Mutation testing checks whether tests actually detect regressions in important functionality.

Examples include:
- Removing refresh confirmation checks.
- Removing page verification.
- Removing page-order validation.
- Removing manifest checkpoint updates.
- Removing completion-state updates.

**Trade-off:** Manual mutations require temporarily modifying and restoring implementation code. Mutation checks are performed selectively on critical behaviour rather than on every test run.

### 5.5 Test recovery separately from ordinary failure handling

**Decision:** Distinguish between:
- An ordinary exception where the error handler executes.
- A simulated process termination where the error handler never executes.
- A KeyboardInterrupt where the exception propagates naturally.

**Reason:**
These scenarios have different recovery semantics and should not be represented by one generic failure test.

---

## 6. Future Architectural Decisions

The following are planned areas where decisions will need to be documented as implementation progresses.

### 6.1 Knowledge-base construction

The knowledge base will be built separately from raw issue ingestion.

Important decisions to document:
- How issue data is normalized.
- Which fields become searchable documents.
- How documents are chunked.
- How duplicate issues and updates are handled.
- How metadata is retained.

### 6.2 Vector database

**Current direction:** FAISS is a required project component.

Decisions still to document:
- Index type.
- Similarity metric.
- Embedding model.
- Embedding dimensions.
- Metadata storage strategy.
- Index persistence and rebuilding.
- Handling embedding-model changes.

### 6.3 Retrieval-Augmented Generation

The project will use RAG to retrieve relevant historical issues and provide contextual information for investigations.

Decisions still to document:
- Retrieval strategy.
- Number of retrieved documents.
- Similarity thresholds.
- Metadata filtering.
- Context construction.
- Prevention of test-data leakage and self-retrieval.

### 6.4 Ensemble classification

The project will explore ensemble learning for issue classification.

Decisions still to document:
- Individual classifiers.
- Feature representations.
- Voting or combination strategy.
- Model evaluation metrics.
- Training and validation methodology.

### 6.5 LangGraph orchestration

LangGraph will coordinate the investigation workflow.

Decisions still to document:
- Graph state representation.
- Node responsibilities.
- Conditional transitions.
- Retry and failure handling.
- Human-in-the-loop behaviour.
- Tool invocation strategy.

### 6.6 Local versus hosted models

The project will compare local and hosted language models.

Decisions still to document:
- Selected models.
- Hardware requirements.
- Inference latency.
- Resource consumption.
- Output quality.
- Cost comparisons.

### 6.7 Reporting and CLI

The project will eventually expose its functionality through a CLI and structured investigation reports.

Decisions still to document:
- CLI command structure.
- Configuration management.
- Output formats.
- Error presentation.
- Progress reporting.
- Logging conventions.

---

## 7. Updating This Document

Add an entry whenever a decision meaningfully affects:

- Architecture.
- Data integrity.
- Reliability.
- Performance.
- Security.
- Maintainability.
- Model selection.
- Future extensibility.

Avoid documenting trivial implementation details that are already obvious from the source code.

When changing an existing decision, explain:
1. What the previous decision was.
2. Why it is being changed.
3. What the replacement approach is.
4. What trade-offs the new approach introduces.