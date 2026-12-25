import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from patchpilot.github.parsing import is_pull_request, issue_from_api


FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> dict:
    with open(FIXTURES / name, encoding="utf-8") as f:
        return json.load(f)


def test_normal_issue_parses():
    raw = load_fixture("issue_normal.json")
    issue = issue_from_api(raw)

    assert issue.number == raw["number"]
    assert issue.author_association == raw["author_association"]
    assert issue.body == raw["body"]
    assert issue.html_url == raw["html_url"]
    assert issue.title == raw["title"]
    assert issue.state == raw["state"]

    assert issue.created_at == datetime(2024, 11, 21, 10, 30, 4, tzinfo=timezone.utc)


def test_null_body_becomes_empty_string():
    raw = load_fixture("issue_null_body.json")
    issue = issue_from_api(raw)
    assert issue.body == ""


def test_open_issue_has_no_closed_at():
    raw = load_fixture("issue_open.json")
    assert raw["state"] == "open"
    issue = issue_from_api(raw)
    assert issue.closed_at is None
    assert issue.state_reason is None


def test_pull_request_is_detected():
    raw = load_fixture("issue_pr.json")
    assert is_pull_request(raw) is True
    normal_issue = load_fixture("issue_normal.json")
    assert is_pull_request(normal_issue) is False


def test_parser_refuses_pull_requests():
    raw = load_fixture("issue_pr.json")
    with pytest.raises(ValueError, match="pull request"):
        issue_from_api(raw)


def test_invalid_state_is_rejected():
    raw = load_fixture("issue_normal.json")
    raw["state"] = "banana"
    with pytest.raises(ValidationError, match="state"):
        issue_from_api(raw)


def test_labels_are_extracted_as_names():
    raw = load_fixture("issue_normal.json")
    issue = issue_from_api(raw)
    assert issue.labels == ["question"]


def test_issue_with_no_labels():
    raw = load_fixture("issue_normal.json")
    raw["labels"] = []
    assert issue_from_api(raw).labels == []


def test_multiple_labels_keep_order():
    raw = load_fixture("issue_normal.json")
    raw["labels"] = [{"name": "bug V2"}, {"name": "pending"}]
    assert issue_from_api(raw).labels == ["bug V2", "pending"]


def test_closed_issue_has_closure_info():
    raw = load_fixture("issue_closed.json")
    assert raw["state"] == "closed"
    issue = issue_from_api(raw)

    assert issue.state == "closed"
    assert issue.state_reason == "completed"
    assert issue.closed_at == datetime(2025, 11, 30, 14, 48, 28, tzinfo=timezone.utc)
    assert issue.closed_at is not None
    assert issue.closed_at >= issue.created_at


def test_created_at_is_timezone_aware():
    issue = issue_from_api(load_fixture("issue_normal.json"))
    assert issue.created_at.tzinfo is not None