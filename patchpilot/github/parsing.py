from patchpilot.schemas import Issue


def is_pull_request(raw: dict) -> bool:
    """True if this raw GitHub API item is a PR rather than an issue."""
    return "pull_request" in raw

def issue_from_api(raw: dict) -> Issue:
    """The conversion function from JSON to python."""
    if is_pull_request(raw):
        raise ValueError(f"#{raw.get('number')} is a pull request, it should not be passed through here.")
    
    body = raw.get("body") or ""

    names = [item["name"] for item in raw.get("labels", [])]

    issue = Issue(
        title=raw["title"],
        html_url=raw["html_url"],
        number=raw["number"],
        labels=names,
        state=raw["state"],
        created_at=raw["created_at"],
        closed_at=raw.get("closed_at"),
        author_association=raw["author_association"],
        body=body,
        state_reason=raw.get("state_reason")
    )

    return issue