from typing import Literal
from datetime import datetime
from pydantic import BaseModel, Field


# Schema to get the issue in the desired format
class Issue(BaseModel):
    title: str                                      # required, must be text
    html_url: str                                   # url to the issue
    number: int                                     # unique number given to every issue in the repo
    labels: list[str] = Field(default_factory=list) # optional: can be missing and contains the label given to the issue
    state: Literal["open", "closed"]                # tells us whether the issue is open or closed
    created_at: datetime                            # tells us the time at which the issue was created to keep a track of them
    closed_at: datetime | None = None               # optional: can be null, tells us when the issue was closed, so that there are no temporal filter issues
    author_association: str                         # evaluation metadata used for slicing results by reporter type
    body: str                                       # description of the issue
    state_reason: str | None = None                 # optional: to give us closure info on the issue


# Schema to get multiple issues sorted based on PR filter
class IssueFetchResult(BaseModel):
    issues: list[Issue]
    skipped_pull_requests: list[int] = Field(default_factory=list)