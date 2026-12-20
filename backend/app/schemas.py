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
    joined_at: datetime


class MemberAdd(BaseModel):
    email: EmailStr
    role: str = "agent"


class MemberUpdate(BaseModel):
    role: str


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


class CommentOut(ORM):
    id: int
    body: str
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
    tickets_by_status: dict[str, int]
    issues_by_status: dict[str, int]
