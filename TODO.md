# PatchPilot TODO

## Definition of Success

PatchPilot should:

- Download and persist GitHub repository issues reliably, with resumable ingestion.
- Build a knowledge base from repository issues, documentation, and release information.
- Use FAISS for vector storage and retrieval. FAISS is a required part of the project.
- Load the NLBSE 2024 train/test splits and use them to build and evaluate the classification system.
- Use an ensemble classifier to predict issue categories.
- Retrieve relevant historical issues and supporting repository knowledge.
- Use LangGraph to orchestrate the investigation workflow. LangGraph is a required part of the project.
- Generate structured investigation reports grounded in retrieved evidence.
- Validate report citations and distinguish model predictions from supporting evidence.
- Provide a CLI for ingestion and investigation.
- Support a local LLM for investigation and report generation.
- Benchmark the local model against a hosted model.
- Document the architecture, setup, evaluation, limitations, and benchmark results.

---

## 0. Milestones

| Milestone | Status |
|---|---|
| GitHub API client | Complete |
| Raw snapshot storage | Complete |
| Resumable issue ingestion | Complete |
| Knowledge source collection | Planned |
| NLBSE dataset exploration and loading | Planned |
| Retrieval index: embeddings + FAISS | Planned |
| Ensemble classifier | Planned |
| Classification evaluation | Planned |
| LangGraph investigation workflow | Planned |
| Investigation reports | Planned |
| CLI | Planned |
| Local LLM integration | Planned |
| Hosted-model benchmark | Planned |
| Documentation | Planned |

---

## 1. Completed Work

### GitHub API client

- [x] Implement `GitHubClient`.
- [x] Support authentication through a supplied token or `GITHUB_TOKEN`.
- [x] Retrieve individual issues.
- [x] Retrieve issues in bulk.
- [x] Support issue listing filters and pagination.
- [x] Validate listing arguments.
- [x] Handle pull requests separately from issues.
- [x] Implement typed GitHub exceptions.
- [x] Handle authentication errors, missing resources, API errors, rate limits, network failures, and timeouts.
- [x] Retry eligible server and network failures.
- [x] Implement TTL caching.
- [x] Test cache expiration, LRU eviction, and invalidation.
- [x] Implement lazy page-by-page issue retrieval.
- [x] Support resuming pagination from a specified page.
- [x] Validate iterator arguments eagerly.
- [x] Test empty-page termination and invalid response structures.
- [x] Test that already-received pages remain available when a later request fails.

### Raw snapshot storage

- [x] Implement atomic JSON writes.
- [x] Use temporary files in the destination directory before replacing the target.
- [x] Flush and sync temporary file contents before replacement.
- [x] Clean up temporary files after ordinary failures.
- [x] Implement snapshot directory naming and validation.
- [x] Implement canonical page filenames.
- [x] Implement page read/write operations.
- [x] Implement page listing.
- [x] Detect corrupt snapshots and invalid page structures.
- [x] Implement manifest models and validation.
- [x] Revalidate manifests at the save boundary.
- [x] Implement page verification and iteration.
- [x] Implement guarded snapshot deletion.
- [x] Test storage failure behavior and recovery-related edge cases.

---

## 2. Data Collection and Ingestion

### Stage A: Download

#### Issue snapshots

- [x] Implement the issue ingestion orchestrator.
- [x] Clean up orphaned temporary files before resuming ingestion.
- [x] Create a new in-progress manifest when no manifest exists.
- [x] Resume from `last_completed_page + 1` when an incomplete snapshot exists.
- [x] Refuse to resume when the requested repository or query parameters differ from the existing manifest.
- [x] Verify pages already recorded in the manifest before continuing.
- [x] Persist each page successfully before updating the manifest progress. **The page must be written first, then the manifest updated. Never reverse this order.**
- [x] Mark the manifest complete only after the iterator finishes successfully.
- [x] Record ingestion errors in the manifest and re-raise the original exception.
- [x] Ensure an error while saving failure state does not mask the original ingestion exception.
- [x] Implement `--refresh` behavior as a delete-first operation.
- [x] Require explicit confirmation before deleting an existing complete snapshot.
- [x] Support an explicit confirmation bypass through the orchestrator's `refresh_confirmed` argument.
- [x] Handle an empty repository as a successful ingestion with zero pages.
- [x] Ensure a crash after a page is written but before the manifest is saved is recoverable: resume by fetching and overwriting that page, then updating the manifest.
- [x] Clear a previously recorded `last_error` when a new ingestion attempt successfully resumes.
- [x] Preserve the last successfully checkpointed page when ingestion is interrupted by a process-control exception.

**Remaining interface work:**
- [ ] Implement CLI confirmation handling and the `--yes` flag.

#### Additional knowledge sources

- [ ] Plan and implement documentation downloads separately from issue ingestion.
- [ ] Plan and implement release information downloads separately from issue ingestion.
- [ ] Consider downloading pull-request changed-file lists as an optional source, after the core sources work.

**Scope boundary:** The v0.1 issue ingestion orchestrator covers issues only. A manifest with `status="complete"` means that issue ingestion is complete. It does not mean that documentation or release information has also been downloaded. Those sources will have separate, simpler download and tracking mechanisms designed when they are implemented.

### Stage B: Build the retrieval index

- [ ] Partition downloaded data by source and repository.
- [ ] Clean and normalize text while preserving useful metadata.
- [ ] Chunk documents and issue content appropriately.
- [ ] Generate embeddings.
- [ ] Build a FAISS index.
- [ ] Persist the FAISS index and associated metadata.
- [ ] Record the embedding model name and embedding dimension in an index manifest.
- [ ] Refuse to query an index when the query-time embedding model or dimension does not match the index manifest.
- [ ] Record the index build date and source snapshot information.
- [ ] Make index rebuilding repeatable and deterministic where practical.

---

## 3. Dataset Exploration and Classification

### NLBSE 2024 dataset

- [ ] Load the NLBSE 2024 train/test splits.
- [ ] Use the predefined splits. Do not create synthetic data or invent a new split for the main evaluation.
- [ ] Explore the dataset before training:
  - [ ] Inspect class balance.
  - [ ] Inspect text-length distributions.
  - [ ] Investigate potential label noise.
  - [ ] Identify template boilerplate and repetitive text.
  - [ ] Check for duplicate or near-duplicate examples across train and test splits.
- [ ] Document relevant dataset characteristics and any data-quality concerns.

### Ensemble classifier

- [ ] Establish a baseline classifier.
- [ ] Train the selected classifier components using the NLBSE training split.
- [ ] Implement the ensemble prediction mechanism.
- [ ] Keep training and test data strictly separated.
- [ ] Evaluate the ensemble on the predefined test split.
- [ ] Compare individual models against the ensemble.
- [ ] Inspect class-wise performance and confusion patterns.
- [ ] Evaluate how well the model generalizes to repositories outside the training dataset.
- [ ] Account for potential differences between the balanced benchmark dataset and real-world repository issue distributions.
- [ ] Keep classification confidence separate from retrieved evidence.

---

## 4. Retrieval and Evaluation

### Retrieval implementation

- [ ] Implement embedding generation and FAISS querying.
- [ ] Retrieve relevant historical issues and supporting repository knowledge.
- [ ] Preserve source metadata for every retrieved result.
- [ ] Support filtering by repository, source type, and relevant metadata.
- [ ] At query time, exclude the issue currently being investigated and exclude any information created after that issue.
- [ ] Ensure the investigated issue cannot retrieve itself, even when it is already present in the index.
- [ ] Ensure future issues, documents, or other knowledge cannot leak into an investigation of an older issue.
- [ ] Use low classification confidence as a reason to broaden retrieval, not as a reason to change the predicted label automatically.

### Retrieval evaluation

- [ ] Evaluate retrieval relevance and ranking quality.
- [ ] Use a temporal holdout so evaluation queries retrieve only information available at the query's point in time.
- [ ] Prevent self-retrieval when evaluating.
- [ ] Prevent future-information leakage during evaluation.
- [ ] Test low-confidence retrieval expansion.
- [ ] Test source metadata preservation and citation traceability.
- [ ] Inspect retrieval results manually to identify irrelevant matches and ranking problems.

---

## 5. Architecture and Workflow

**Post-v0.1. Do not start until a v0.1 milestone needs it.**

### GitHub client improvements

- [ ] Consider retrying secondary rate-limit responses returned as HTTP 403.
- [ ] Investigate abuse-detection responses and retry behavior.
- [ ] Consider configurable API base URLs.
- [ ] Revisit logging and observability.
- [ ] Revisit whether `fetch_all_issues()` should use the page iterator internally.
- [ ] Review other client improvements only when they support a concrete project requirement.

### Caching improvements

- [ ] Revisit cache behavior and configuration if real usage exposes a need.
- [ ] Consider persistent caching only if the current TTL cache becomes insufficient.

### Architecture improvements

- [ ] Revisit multi-repository support.
- [ ] Consider concurrent ingestion only if it becomes necessary.
- [ ] Keep raw downloaded data separate from derived data such as embeddings and indexes.
- [ ] Document architectural decisions as they are made.

---

## 6. LangGraph Investigation Workflow

- [ ] Define the investigation state and its schema.
- [ ] Build the workflow using LangGraph.
- [ ] Implement nodes for:
  - [ ] Issue loading and preprocessing.
  - [ ] Classification.
  - [ ] Retrieval.
  - [ ] Confidence assessment.
  - [ ] Retrieval expansion when confidence is low.
  - [ ] Evidence synthesis.
  - [ ] Report generation.
  - [ ] Citation validation.
- [ ] Define conditional edges and workflow transitions.
- [ ] Handle missing data, retrieval failures, model failures, and invalid outputs.
- [ ] Keep classification predictions distinct from retrieved evidence.
- [ ] Test node behavior and end-to-end workflow execution.

---

## 7. Investigation Reports

- [ ] Define a structured report schema.
- [ ] Include the issue summary and predicted category.
- [ ] Include classification confidence.
- [ ] Include relevant retrieved issues and repository documentation.
- [ ] Include evidence supporting the investigation.
- [ ] Include traceable citations or source references.
- [ ] Include the knowledge-base/index build date.
- [ ] Validate that cited sources actually exist in the retrieved evidence.
- [ ] Prevent unsupported claims from being presented as established facts.
- [ ] Distinguish model-generated conclusions from directly supported evidence.
- [ ] Test report structure, citation validity, and failure handling.

---

## 8. CLI

- [ ] Implement an ingestion command.
- [ ] Support repository selection and issue query parameters.
- [ ] Support resuming incomplete ingestion.
- [ ] Support refreshing snapshots with confirmation.
- [ ] Implement an investigation command.
- [ ] Allow users to identify the issue to investigate.
- [ ] Display classification and investigation results.
- [ ] Provide useful progress and error messages.
- [ ] Ensure failed operations return an appropriate non-zero exit status.

---

## 9. Local LLM and Benchmarking

### Local LLM

- [ ] Select a local model that can run within available hardware constraints.
- [ ] Integrate it into the investigation and report-generation workflow.
- [ ] Evaluate output quality and reliability.
- [ ] Document model requirements and setup.

### Hosted-model benchmark

- [ ] Select a hosted model for comparison.
- [ ] Use the same investigation inputs and retrieved evidence where possible.
- [ ] Compare factual grounding, citation validity, completeness, and usefulness.
- [ ] Compare latency and cost.
- [ ] Document the benchmark methodology and results.

---

## 10. Testing

### GitHub client

- [x] Test pagination and starting-page behavior.
- [x] Test lazy fetching.
- [x] Test eager argument validation.
- [x] Test empty-page termination.
- [x] Test invalid page response structures.
- [x] Test preservation of already-received pages after network failure.
- [x] Test preservation of already-received pages after HTTP failure.
- [x] Implement a shared JSON-decoding helper that converts malformed response JSON into `GitHubAPIError`, preserving the original decoding exception as the cause.
- [x] Use the helper in both `fetch_issue()` and `_iter_issue_pages()`.
- [x] Test malformed JSON handling in `fetch_issue()`.
- [x] Test malformed JSON handling in `_iter_issue_pages()`.
- [ ] Test secondary rate-limit HTTP 403 retry behavior. **Post-v0.1**, alongside the corresponding client feature.

### Storage

- [x] Test atomic JSON writes and overwrites.
- [x] Test temporary-file cleanup.
- [x] Test preservation of existing data after write failures.
- [x] Test Unicode handling.
- [x] Test manifest validation and corruption handling.
- [x] Test snapshot path and page filename validation.
- [x] Test missing and corrupt pages.
- [x] Test page listing and canonical filenames.
- [x] Test temporary-file cleanup.
- [x] Test page verification and iteration.
- [x] Test guarded snapshot deletion.

### Ingestion

- [x] Test fresh ingestion.
- [x] Test resuming an incomplete snapshot.
- [x] Test refusing mismatched query parameters.
- [x] Test detecting corrupt existing pages.
- [x] Test that page persistence happens before manifest progress is updated.
- [x] Test recovery after a crash between writing a page and saving the manifest, including overwriting the page on resume.
- [x] Test that an empty repository completes successfully with zero pages.
- [x] Test that a completed snapshot is not downloaded again without refresh.
- [x] Test refresh confirmation and the confirmed refresh bypass.
- [x] Test that an ingestion failure is recorded and propagated.
- [x] Test that a failure while saving error state does not hide the original exception.
- [x] Test recovery when a previous ingestion error exists.
- [x] Test interruption through process-control exceptions and preservation of the last successful checkpoint.
- [x] Test that an unexpected page number is rejected.

### Classification

- [ ] Test dataset loading and predefined split usage.
- [ ] Test dataset exploration outputs and data-quality checks.
- [ ] Test for train/test duplicates and near-duplicates.
- [ ] Test that training does not access test data.
- [ ] Test individual classifiers and ensemble predictions.
- [ ] Evaluate class-wise metrics and confusion patterns.
- [ ] Test generalization to repositories outside the training dataset.

### Retrieval

- [ ] Test embedding generation and FAISS indexing.
- [ ] Test index persistence and reload.
- [ ] Test embedding model name and dimension validation.
- [ ] Test that querying with a mismatched embedding model is rejected.
- [ ] Test relevance and ranking behavior.
- [ ] Test temporal holdout behavior.
- [ ] Test exclusion of the investigated issue at query time.
- [ ] Test exclusion of information created after the investigated issue.
- [ ] Test that evaluation queries cannot retrieve themselves.
- [ ] Test that future information cannot leak into evaluation.
- [ ] Test low-confidence retrieval expansion.
- [ ] Test source metadata and citation traceability.

### LangGraph and reports

- [ ] Test individual workflow nodes.
- [ ] Test conditional transitions.
- [ ] Test low-confidence routing.
- [ ] Test failure handling.
- [ ] Test end-to-end investigation.
- [ ] Test report schema validation.
- [ ] Test citation validation.
- [ ] Test that unsupported claims are not presented as evidence-backed conclusions.

---

## 11. Documentation

### README

- [ ] Explain what PatchPilot does and the problem it addresses.
- [ ] Document installation and environment setup.
- [ ] Explain GitHub token configuration.
- [ ] Document ingestion and investigation CLI usage.
- [ ] Explain the architecture and workflow.
- [ ] Explain the dataset and classification approach.
- [ ] Explain embeddings, FAISS, and retrieval.
- [ ] Explain LangGraph's role in the investigation workflow.
- [ ] Document model setup and requirements.
- [ ] Include evaluation methodology and results.
- [ ] Include local-versus-hosted model benchmark results.
- [ ] Document known limitations.

### Known limitations for the README

- [ ] `--refresh` uses delete-first behavior. If the refresh fails after deletion, the previous complete snapshot may be permanently lost.
- [ ] Only one writer per repository snapshot is supported.
- [ ] Only public GitHub.com repositories are supported; GitHub Enterprise Managed Users are not supported.
- [ ] The knowledge base is built from snapshots. Reports should display the index build date.
- [ ] Downloaded documentation represents the version available at download time, not necessarily the version that existed when an issue was created.
- [ ] The classifier is trained on balanced data from other repositories, so real-world repository class distributions may differ.

---

## 12. Implementation Follow-ups

- [ ] Revisit `fetch_all_issues()` after the ingestion orchestrator is implemented.
- [ ] Preserve source metadata throughout downloading, indexing, retrieval, and report generation.
- [ ] Keep raw snapshots separate from derived artifacts.
- [ ] Document important implementation decisions and their trade-offs.
- [ ] Prefer tests that verify observable behavior and failure modes, not implementation details.
- [ ] Keep the v0.1 scope focused on a reliable end-to-end issue investigation workflow.

---

## 13. Explicitly Out of Scope

Do not add these to v0.1 unless a concrete requirement makes them necessary:

- Concurrent writers for the same repository snapshot.
- Distributed ingestion.
- Redis or other distributed caching infrastructure.
- A separate relational database for raw issues.
- GitHub Enterprise Managed Users support.
- Production-scale deployment infrastructure.
- Advanced multi-repository analytics.
- Premature optimization for large-scale ingestion.