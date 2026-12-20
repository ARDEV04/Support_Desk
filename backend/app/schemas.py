from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- auth ----------
class UserOut(ORM):
    id: int
    email: str
    name: str


class RegisterIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=72)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=72)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ---------- orgs & members ----------
class OrgCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    slug: str | None = Field(default=None, max_length=60)


class OrgUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class OrgOut(BaseModel):
    id: int
    name: str
    slug: str
    role: str


class MemberOut(BaseModel):
    user: UserOut
    role: str
    company: str | None = None
    joined_at: datetime


class MemberAdd(BaseModel):
    email: EmailStr
    role: str = "agent"
    company: str | None = Field(default=None, max_length=200)


class MemberUpdate(BaseModel):
    role: str
    company: str | None = Field(default=None, max_length=200)


# ---------- teams ----------
class TeamCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=2000)


class TeamUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=2000)


class TeamMemberAdd(BaseModel):
    user_id: int


class TeamRef(ORM):
    id: int
    name: str


class TeamOut(ORM):
    id: int
    name: str
    description: str
    members: list[UserOut]


# ---------- work items ----------
class WorkItemCreate(BaseModel):
    type: str
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=20000)
    priority: str = "medium"
    owner_id: int | None = None
    team_id: int | None = None
    customer: str | None = Field(default=None, max_length=200)


class WorkItemUpdate(BaseModel):
    """Only fields that are sent are changed; sending null clears owner/team/customer."""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=20000)
    status: str | None = None
    priority: str | None = None
    owner_id: int | None = None
    team_id: int | None = None
    customer: str | None = Field(default=None, max_length=200)


class SlaClockOut(BaseModel):
    due_at: datetime
    met_at: datetime | None
    state: str  # on_track | at_risk | breached | paused | met
    target_minutes: int


class SlaOut(BaseModel):
    state: str
    paused: bool
    next_due_at: datetime | None
    response: SlaClockOut
    resolution: SlaClockOut


class SlaPolicyRow(BaseModel):
    priority: str
    response_minutes: int = Field(gt=0, le=60 * 24 * 90)
    resolution_minutes: int = Field(gt=0, le=60 * 24 * 365)


class WorkItemOut(ORM):
    id: int
    key: str
    type: str
    number: int
    title: str
    description: str
    status: str
    priority: str
    customer: str | None
    owner: UserOut | None
    team: TeamRef | None
    reporter: UserOut | None
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None
    first_response_at: datetime | None = None
    sla: SlaOut | None = None


class WorkItemSummary(ORM):
    key: str
    type: str
    title: str
    status: str
    priority: str
    owner: UserOut | None


class LinkOut(BaseModel):
    id: int
    link_type: str
    direction: str  # "outgoing" (this item is the source) or "incoming"
    label: str  # e.g. "blocks" / "is blocked by", read from this item's point of view
    item: WorkItemSummary


class WorkItemDetail(WorkItemOut):
    links: list[LinkOut]
    allowed_statuses: list[str]
    open_linked_issues: list[str]


class WorkItemPage(BaseModel):
    items: list[WorkItemOut]
    total: int


class LinkCreate(BaseModel):
    target_key: str
    link_type: str = "relates_to"


class CommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=10000)
    internal: bool = False


class CommentOut(ORM):
    id: int
    body: str
    internal: bool = False
    author: UserOut | None
    created_at: datetime


class ActivityOut(ORM):
    id: int
    action: str
    field: str | None
    old_value: str | None
    new_value: str | None
    actor: UserOut | None
    created_at: datetime


class StatsOut(BaseModel):
    open_tickets: int
    open_issues: int
    unassigned_open: int
    my_open: int
    urgent_open: int
    sla_breached: int = 0
    sla_at_risk: int = 0
    tickets_by_status: dict[str, int]
    issues_by_status: dict[str, int]


# ---------- customer portal ----------
class PortalTicketCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=20000)
    priority: str = "medium"


class PortalReply(BaseModel):
    body: str = Field(min_length=1, max_length=10000)


class PortalTicketOut(BaseModel):
    key: str
    title: str
    description: str
    status: str
    priority: str
    agent_name: str | None
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None


class PortalEvent(BaseModel):
    kind: str  # "comment" | "status"
    author_name: str
    from_staff: bool
    body: str | None = None
    old_status: str | None = None
    new_status: str | None = None
    created_at: datetime


class PortalTicketDetail(PortalTicketOut):
    timeline: list[PortalEvent]
    can_reply: bool
    can_close: bool
