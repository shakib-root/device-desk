import re
from dataclasses import dataclass

from devdriver import jsonv

REVIEW_CONTEXT = "agent-review"
HOLD = "hold"
TICKET_BRANCH = re.compile(r"^agent/\d+-a\d+$")
SETTLED = frozenset({"success", "failure", "error"})
LIST_FIELDS = "number,title,headRefName,headRefOid,isDraft,isCrossRepository,labels"


@dataclass(frozen=True)
class OpenPull:
    number: int
    title: str
    branch: str
    sha: str
    draft: bool
    from_fork: bool
    labels: frozenset[str]

    @property
    def is_ticket_attempt(self) -> bool:
        return TICKET_BRANCH.match(self.branch) is not None


def from_gh(value: jsonv.JSON) -> OpenPull:
    item = jsonv.obj(value)
    labels = frozenset(
        jsonv.text(jsonv.obj(label).get("name")) for label in jsonv.arr(item.get("labels"))
    )
    return OpenPull(
        number=jsonv.integer(item.get("number")),
        title=jsonv.text(item.get("title")),
        branch=jsonv.text(item.get("headRefName")),
        sha=jsonv.text(item.get("headRefOid")),
        draft=item.get("isDraft") is True,
        from_fork=item.get("isCrossRepository") is True,
        labels=labels,
    )


def awaits_review(pull: OpenPull, review_state: str) -> bool:
    if pull.draft or pull.from_fork or HOLD in pull.labels or pull.is_ticket_attempt:
        return False
    return review_state not in SETTLED


def review_description(blocking: int) -> str:
    if blocking == 0:
        return "No blocking findings"
    return f"{blocking} blocking finding(s); see the review comment"
