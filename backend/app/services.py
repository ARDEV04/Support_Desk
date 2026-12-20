"""Business rules that keep org data consistent. Routers call these; they never commit."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import domain
from .errors import DomainError, not_found
from .models import Activity, Membership, OrgCounter, SlaPolicy, Team, TeamMember, User, WorkItem, WorkLink, utcnow


# ---------- audit ----------
def log(
    db: Session,
    item: WorkItem,
    actor: User | None,
    action: str,
    field: str | None = None,
    old: str | None = None,
    new: str | None = None,
) -> None:
    db.add(
        Activity(
            org_id=item.org_id,
            work_item_id=item.id,
            actor_id=actor.id if actor else None,
            action=action,
            field=field,
            old_value=(old[:255] if old else old),
            new_value=(new[:255] if new else new),
        )
    )


# ---------- numbering ----------
def create_counters(db: Session, org_id: int) -> None:
    for t in domain.ITEM_TYPES:
        db.add(OrgCounter(org_id=org_id, item_type=t, last_number=0))


def next_number(db: Session, org_id: int, item_type: str) -> int:
    # Row lock (Postgres) serialises concurrent creates so numbers never collide or skip.
    counter = db.execute(
        select(OrgCounter)
        .where(OrgCounter.org_id == org_id, OrgCounter.item_type == item_type)
        .with_for_update()
    ).scalar_one()
    counter.last_number += 1
    return counter.last_number


# ---------- lookups (always scoped to one org) ----------
def get_item(db: Session, org_id: int, key: str) -> WorkItem:
    parsed = domain.parse_key(key)
    item = None
    if parsed:
        item_type, number = parsed
        item = db.scalar(
            select(WorkItem).where(
                WorkItem.org_id == org_id, WorkItem.type == item_type, WorkItem.number == number
            )
        )
    if item is None:
        raise not_found(f"Work item {key}")
    return item


def get_team(db: Session, org_id: int, team_id: int) -> Team:
    team = db.get(Team, team_id)
    if team is None or team.org_id != org_id:
        raise not_found("Team")
    return team


def get_membership(db: Session, org_id: int, user_id: int) -> Membership | None:
    return db.scalar(select(Membership).where(Membership.org_id == org_id, Membership.user_id == user_id))


# ---------- validation ----------
def validate_priority(priority: str) -> None:
    if priority not in domain.PRIORITIES:
        raise DomainError(422, "invalid_priority", f"Priority must be one of: {', '.join(domain.PRIORITIES)}")


def validate_owner(db: Session, org_id: int, owner_id: int) -> User:
    membership = get_membership(db, org_id, owner_id)
    if membership is None:
        raise DomainError(422, "owner_not_member", "The owner must be a member of this organization")
    if membership.role == "viewer":
        raise DomainError(422, "owner_is_viewer", "Viewers can't own work items; make them an agent first")
    if membership.role == "customer":
        raise DomainError(422, "owner_is_customer", "Customers can't own work items")
    return membership.user


def ensure_owner_in_team(owner: User | None, team: Team | None) -> None:
    if owner is not None and team is not None and not team.has_member(owner.id):
        raise DomainError(
            422,
            "owner_not_in_team",
            f"{owner.name} isn't on the {team.name} team. Pick an owner from that team or change the team.",
        )


# ---------- links ----------
def links_of(db: Session, item: WorkItem) -> list[WorkLink]:
    return list(
        db.scalars(
            select(WorkLink)
            .where(or_(WorkLink.source_id == item.id, WorkLink.target_id == item.id))
            .order_by(WorkLink.created_at, WorkLink.id)
        ).unique()
    )


def other_side(link: WorkLink, item: WorkItem) -> WorkItem:
    return link.target if link.source_id == item.id else link.source


def open_linked_issue_keys(db: Session, item: WorkItem) -> list[str]:
    keys = []
    for link in links_of(db, item):
        other = other_side(link, item)
        if other.type == "issue" and other.status not in domain.TERMINAL["issue"]:
            keys.append(other.key)
    return keys


def describe_link(link: WorkLink, item: WorkItem) -> str:
    outgoing = link.source_id == item.id
    label = domain.LINK_TYPES[link.link_type][0 if outgoing else 1]
    return f"{label} {other_side(link, item).key}"


# ---------- status lifecycle ----------
def change_status(db: Session, item: WorkItem, new_status: str, actor: User, force: bool = False) -> None:
    if new_status not in domain.STATUSES[item.type]:
        raise DomainError(422, "invalid_status", f"'{new_status}' isn't a valid {item.type} status")
    if new_status == item.status:
        return
    allowed = domain.TRANSITIONS[item.type][item.status]
    if new_status not in allowed:
        raise DomainError(
            422,
            "invalid_transition",
            f"{item.key} can't move from {item.status} to {new_status}. Allowed: {', '.join(allowed)}",
        )

    if item.type == "ticket" and new_status in domain.TERMINAL["ticket"]:
        open_keys = open_linked_issue_keys(db, item)
        if open_keys and not force:
            raise DomainError(
                409,
                "open_linked_issues",
                f"{item.key} still has open linked issues: {', '.join(open_keys)}. "
                "Finish them first, or confirm to override.",
            )
        if open_keys:
            log(db, item, actor, "override", "status", None, f"closed with open issues: {', '.join(open_keys)}")

    old = item.status
    was_terminal = old in domain.TERMINAL[item.type]
    if item.type == "ticket":
        update_sla_pause(item, new_status)
    item.status = new_status
    if new_status in domain.TERMINAL[item.type]:
        if not was_terminal:
            item.closed_at = utcnow()
    else:
        item.closed_at = None
    log(db, item, actor, "status_changed", "status", old, new_status)

    # Ripple: tell every linked ticket that an issue it depends on is finished.
    if item.type == "issue" and new_status == "done":
        for link in links_of(db, item):
            other = other_side(link, item)
            if other.type == "ticket":
                log(db, other, actor, "linked_issue_done", None, None, item.key)
                other.updated_at = utcnow()


# ---------- membership consistency ----------
def unassign_owner(db: Session, org_id: int, user: User, actor: User, team_id: int | None = None) -> int:
    """Clear `user` as owner of open items in the org (optionally only within one team)."""
    stmt = select(WorkItem).where(WorkItem.org_id == org_id, WorkItem.owner_id == user.id)
    if team_id is not None:
        stmt = stmt.where(WorkItem.team_id == team_id)
    count = 0
    for item in db.scalars(stmt).unique():
        if item.status in domain.TERMINAL[item.type]:
            continue
        item.owner = None
        item.updated_at = utcnow()
        log(db, item, actor, "field_changed", "owner", user.name, None)
        count += 1
    return count


def remove_from_org_teams(db: Session, org_id: int, user_id: int) -> None:
    team_ids = select(Team.id).where(Team.org_id == org_id)
    for tm in db.scalars(select(TeamMember).where(TeamMember.user_id == user_id, TeamMember.team_id.in_(team_ids))):
        db.delete(tm)


def admin_count(db: Session, org_id: int) -> int:
    return len(
        db.scalars(select(Membership.id).where(Membership.org_id == org_id, Membership.role == "admin")).all()
    )


# ---------- SLA ----------
def as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def sla_policy(db: Session, org_id: int) -> dict[str, tuple[int, int]]:
    policy = dict(domain.DEFAULT_SLA)
    for row in db.scalars(select(SlaPolicy).where(SlaPolicy.org_id == org_id)):
        policy[row.priority] = (row.response_minutes, row.resolution_minutes)
    return policy


def update_sla_pause(item: WorkItem, new_status: str, now: datetime | None = None) -> None:
    """The resolution clock stops while a ticket waits on the customer."""
    now = now or utcnow()
    if new_status == domain.PAUSED_STATUS and item.sla_paused_at is None:
        item.sla_paused_at = now
    elif new_status != domain.PAUSED_STATUS and item.sla_paused_at is not None:
        item.sla_paused_seconds = (item.sla_paused_seconds or 0) + int((now - as_utc(item.sla_paused_at)).total_seconds())
        item.sla_paused_at = None


def record_first_response(item: WorkItem, role: str, internal: bool, now: datetime | None = None) -> bool:
    """A public reply from staff stops the first-response clock."""
    if item.type != "ticket" or internal or role not in ("agent", "admin") or item.first_response_at is not None:
        return False
    item.first_response_at = now or utcnow()
    return True


SLA_STATE_ORDER = ["breached", "at_risk", "on_track", "paused", "met"]


def compute_sla(item: WorkItem, policy: dict[str, tuple[int, int]], now: datetime | None = None) -> dict | None:
    """SLA clocks for a ticket: first response and resolution, each with due time and state."""
    if item.type != "ticket":
        return None
    now = now or utcnow()
    response_min, resolution_min = policy.get(item.priority, domain.DEFAULT_SLA["medium"])
    created = as_utc(item.created_at)
    closed = as_utc(item.closed_at) if item.status in domain.TERMINAL["ticket"] else None
    paused_at = as_utc(item.sla_paused_at) if not closed else None

    def clock(due: datetime, done_at: datetime | None, target: int, paused: bool = False) -> dict:
        if done_at is not None:
            state = "met" if done_at <= due else "breached"
        elif paused:
            state = "paused"
        else:
            left = (due - now).total_seconds()
            state = "breached" if left < 0 else "at_risk" if left < target * 60 * domain.AT_RISK_FRACTION else "on_track"
        return {"due_at": due, "met_at": done_at, "state": state, "target_minutes": target}

    first = as_utc(item.first_response_at)
    response = clock(created + timedelta(minutes=response_min), first or closed, response_min)
    paused_seconds = (item.sla_paused_seconds or 0) + ((now - paused_at).total_seconds() if paused_at else 0)
    resolution = clock(
        created + timedelta(minutes=resolution_min, seconds=paused_seconds), closed, resolution_min, paused=bool(paused_at)
    )
    worst = min((response["state"], resolution["state"]), key=SLA_STATE_ORDER.index)
    pending = [c["due_at"] for c in (response, resolution) if c["met_at"] is None and c["state"] != "paused"]
    return {
        "state": worst,
        "paused": bool(paused_at),
        "next_due_at": min(pending) if pending else None,
        "response": response,
        "resolution": resolution,
    }
