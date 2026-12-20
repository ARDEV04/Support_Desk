from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from .. import domain, services
from ..database import get_db
from ..deps import OrgContext, require, staff
from ..errors import DomainError, not_found
from ..models import Activity, Comment, WorkItem, WorkLink, utcnow
from ..schemas import SlaOut
from ..schemas import (
    ActivityOut,
    CommentCreate,
    CommentOut,
    LinkCreate,
    LinkOut,
    StatsOut,
    WorkItemCreate,
    WorkItemDetail,
    WorkItemOut,
    WorkItemPage,
    WorkItemSummary,
    WorkItemUpdate,
)

router = APIRouter(prefix="/api/orgs/{slug}", tags=["work items"])

PRIORITY_ORDER = case(
    {p: i for i, p in enumerate(domain.PRIORITIES)}, value=WorkItem.priority, else_=len(domain.PRIORITIES)
)


def item_out(item: WorkItem, policy: dict) -> WorkItemOut:
    out = WorkItemOut.model_validate(item)
    sla = services.compute_sla(item, policy)
    if sla:
        out.sla = SlaOut.model_validate(sla)
    return out


def _detail(db: Session, item: WorkItem) -> WorkItemDetail:
    links = []
    for link in services.links_of(db, item):
        outgoing = link.source_id == item.id
        other = services.other_side(link, item)
        links.append(
            LinkOut(
                id=link.id,
                link_type=link.link_type,
                direction="outgoing" if outgoing else "incoming",
                label=domain.LINK_TYPES[link.link_type][0 if outgoing else 1],
                item=WorkItemSummary.model_validate(other),
            )
        )
    base = item_out(item, services.sla_policy(db, item.org_id)).model_dump()
    return WorkItemDetail(
        **base,
        links=links,
        allowed_statuses=domain.TRANSITIONS[item.type][item.status],
        open_linked_issues=services.open_linked_issue_keys(db, item) if item.type == "ticket" else [],
    )


# ---------- list & stats ----------
@router.get("/items", response_model=WorkItemPage)
def list_items(
    ctx: OrgContext = Depends(staff),
    db: Session = Depends(get_db),
    type: str | None = None,
    status: str | None = Query(None, description="Comma-separated statuses"),
    state: str | None = Query(None, pattern="^(open|closed)$"),
    priority: str | None = Query(None, description="Comma-separated priorities"),
    owner: str | None = Query(None, description="'me', 'none' or a user id"),
    team_id: int | None = None,
    q: str | None = None,
    sla: str | None = Query(None, description="Comma-separated SLA states: breached, at_risk, on_track, paused, met"),
    sort: str = Query("updated", pattern="^(updated|created|priority|sla)$"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    stmt = select(WorkItem).where(WorkItem.org_id == ctx.org.id)
    if type:
        stmt = stmt.where(WorkItem.type == type)
    if status:
        stmt = stmt.where(WorkItem.status.in_(status.split(",")))
    if state:
        terminal = list(domain.TERMINAL["ticket"] | domain.TERMINAL["issue"])
        stmt = stmt.where(WorkItem.status.in_(terminal) if state == "closed" else WorkItem.status.not_in(terminal))
    if priority:
        stmt = stmt.where(WorkItem.priority.in_(priority.split(",")))
    if owner == "me":
        stmt = stmt.where(WorkItem.owner_id == ctx.user.id)
    elif owner == "none":
        stmt = stmt.where(WorkItem.owner_id.is_(None))
    elif owner and owner.isdigit():
        stmt = stmt.where(WorkItem.owner_id == int(owner))
    if team_id:
        stmt = stmt.where(WorkItem.team_id == team_id)
    if q and q.strip():
        parsed = domain.parse_key(q)
        if parsed:
            stmt = stmt.where(WorkItem.type == parsed[0], WorkItem.number == parsed[1])
        else:
            stmt = stmt.where(WorkItem.title.ilike(f"%{q.strip()}%"))

    policy = services.sla_policy(db, ctx.org.id)
    if sla or sort == "sla":
        # SLA state depends on the clock, so it is computed in Python rather than SQL.
        stmt = stmt.where(WorkItem.type == "ticket")
        outs = [item_out(r, policy) for r in db.scalars(stmt).unique().all()]
        if sla:
            wanted = set(sla.split(","))
            outs = [o for o in outs if o.sla and o.sla.state in wanted]
        far = utcnow().replace(year=9999)
        outs.sort(key=lambda o: (services.SLA_STATE_ORDER.index(o.sla.state), o.sla.next_due_at or far) if o.sla else (9, far))
        return WorkItemPage(items=outs[offset:offset + limit], total=len(outs))

    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    order = {
        "updated": [WorkItem.updated_at.desc()],
        "created": [WorkItem.created_at.desc()],
        "priority": [PRIORITY_ORDER, WorkItem.updated_at.desc()],
    }[sort]
    rows = db.scalars(stmt.order_by(*order, WorkItem.id.desc()).limit(limit).offset(offset)).unique().all()
    return WorkItemPage(items=[item_out(r, policy) for r in rows], total=total or 0)


@router.get("/stats", response_model=StatsOut)
def stats(ctx: OrgContext = Depends(staff), db: Session = Depends(get_db)):
    rows = db.execute(
        select(WorkItem.type, WorkItem.status, func.count())
        .where(WorkItem.org_id == ctx.org.id)
        .group_by(WorkItem.type, WorkItem.status)
    ).all()
    by = {t: {s: 0 for s in domain.STATUSES[t]} for t in domain.ITEM_TYPES}
    for t, s, n in rows:
        by[t][s] = n

    terminal = list(domain.TERMINAL["ticket"] | domain.TERMINAL["issue"])
    open_q = select(func.count()).where(WorkItem.org_id == ctx.org.id, WorkItem.status.not_in(terminal))
    policy = services.sla_policy(db, ctx.org.id)
    open_tickets = db.scalars(
        select(WorkItem).where(WorkItem.org_id == ctx.org.id, WorkItem.type == "ticket",
                               WorkItem.status.not_in(list(domain.TERMINAL["ticket"])))
    ).unique().all()
    sla_states = [services.compute_sla(t, policy)["state"] for t in open_tickets]
    return StatsOut(
        sla_breached=sla_states.count("breached"),
        sla_at_risk=sla_states.count("at_risk"),
        open_tickets=sum(n for s, n in by["ticket"].items() if s not in domain.TERMINAL["ticket"]),
        open_issues=sum(n for s, n in by["issue"].items() if s not in domain.TERMINAL["issue"]),
        unassigned_open=db.scalar(open_q.where(WorkItem.owner_id.is_(None))) or 0,
        my_open=db.scalar(open_q.where(WorkItem.owner_id == ctx.user.id)) or 0,
        urgent_open=db.scalar(open_q.where(WorkItem.priority == "urgent")) or 0,
        tickets_by_status=by["ticket"],
        issues_by_status=by["issue"],
    )


# ---------- create / read / update / delete ----------
@router.post("/items", response_model=WorkItemDetail, status_code=201)
def create_item(payload: WorkItemCreate, ctx: OrgContext = Depends(require("agent")), db: Session = Depends(get_db)):
    if payload.type not in domain.ITEM_TYPES:
        raise DomainError(422, "invalid_type", "Type must be 'ticket' or 'issue'")
    services.validate_priority(payload.priority)
    if payload.customer and payload.type != "ticket":
        raise DomainError(422, "customer_on_issue", "Only tickets have a customer")

    team = services.get_team(db, ctx.org.id, payload.team_id) if payload.team_id else None
    owner = services.validate_owner(db, ctx.org.id, payload.owner_id) if payload.owner_id else None
    services.ensure_owner_in_team(owner, team)

    item = WorkItem(
        org_id=ctx.org.id,
        type=payload.type,
        number=services.next_number(db, ctx.org.id, payload.type),
        title=payload.title.strip(),
        description=payload.description,
        status=domain.INITIAL_STATUS[payload.type],
        priority=payload.priority,
        customer=(payload.customer or "").strip() or None,
        owner=owner,
        team=team,
        reporter=ctx.user,
    )
    db.add(item)
    db.flush()
    services.log(db, item, ctx.user, "created", None, None, item.key)
    db.commit()
    return _detail(db, item)


@router.get("/items/{key}", response_model=WorkItemDetail)
def get_item(key: str, ctx: OrgContext = Depends(staff), db: Session = Depends(get_db)):
    return _detail(db, services.get_item(db, ctx.org.id, key))


@router.patch("/items/{key}", response_model=WorkItemDetail)
def update_item(
    key: str,
    payload: WorkItemUpdate,
    force: bool = Query(False, description="Override the open-linked-issues check when closing a ticket"),
    ctx: OrgContext = Depends(require("agent")),
    db: Session = Depends(get_db),
):
    item = services.get_item(db, ctx.org.id, key)
    sent = payload.model_fields_set
    actor = ctx.user

    if "title" in sent and payload.title and payload.title.strip() != item.title:
        services.log(db, item, actor, "field_changed", "title", item.title, payload.title.strip())
        item.title = payload.title.strip()
    if "description" in sent and payload.description is not None and payload.description != item.description:
        services.log(db, item, actor, "field_changed", "description")
        item.description = payload.description
    if "priority" in sent and payload.priority and payload.priority != item.priority:
        services.validate_priority(payload.priority)
        services.log(db, item, actor, "field_changed", "priority", item.priority, payload.priority)
        item.priority = payload.priority
    if "customer" in sent:
        customer = (payload.customer or "").strip() or None
        if customer and item.type != "ticket":
            raise DomainError(422, "customer_on_issue", "Only tickets have a customer")
        if customer != item.customer:
            services.log(db, item, actor, "field_changed", "customer", item.customer, customer)
            item.customer = customer

    team_changed = "team_id" in sent and payload.team_id != item.team_id
    owner_changed = "owner_id" in sent and payload.owner_id != item.owner_id
    if team_changed or owner_changed:
        if team_changed:
            new_team = services.get_team(db, ctx.org.id, payload.team_id) if payload.team_id else None
        else:
            new_team = item.team
        if owner_changed:
            new_owner = services.validate_owner(db, ctx.org.id, payload.owner_id) if payload.owner_id else None
        else:
            new_owner = item.owner
        services.ensure_owner_in_team(new_owner, new_team)
        if team_changed:
            services.log(
                db, item, actor, "field_changed", "team",
                item.team.name if item.team else None, new_team.name if new_team else None,
            )
            item.team = new_team
        if owner_changed:
            services.log(
                db, item, actor, "field_changed", "owner",
                item.owner.name if item.owner else None, new_owner.name if new_owner else None,
            )
            item.owner = new_owner

    if "status" in sent and payload.status:
        services.change_status(db, item, payload.status, actor, force=force)

    item.updated_at = utcnow()
    db.commit()
    return _detail(db, item)


@router.delete("/items/{key}", status_code=204)
def delete_item(key: str, ctx: OrgContext = Depends(require("admin")), db: Session = Depends(get_db)):
    item = services.get_item(db, ctx.org.id, key)
    db.delete(item)  # links, comments and activity cascade via foreign keys
    db.commit()


# ---------- links ----------
@router.post("/items/{key}/links", response_model=WorkItemDetail, status_code=201)
def add_link(
    key: str, payload: LinkCreate, ctx: OrgContext = Depends(require("agent")), db: Session = Depends(get_db)
):
    item = services.get_item(db, ctx.org.id, key)
    if payload.link_type not in domain.LINK_TYPES:
        raise DomainError(422, "invalid_link_type", f"Link type must be one of: {', '.join(domain.LINK_TYPES)}")
    # Looked up inside the same org: items from other orgs simply don't exist here.
    target = services.get_item(db, ctx.org.id, payload.target_key)
    if target.id == item.id:
        raise DomainError(422, "self_link", "An item can't be linked to itself")
    existing = db.scalar(
        select(WorkLink).where(
            or_(
                (WorkLink.source_id == item.id) & (WorkLink.target_id == target.id),
                (WorkLink.source_id == target.id) & (WorkLink.target_id == item.id),
            )
        )
    )
    if existing:
        raise DomainError(
            409, "already_linked",
            f"{item.key} is already linked to {target.key} ({services.describe_link(existing, item)}). "
            "Remove that link first.",
        )
    link = WorkLink(org_id=ctx.org.id, source=item, target=target, link_type=payload.link_type, created_by_id=ctx.user.id)
    db.add(link)
    db.flush()
    services.log(db, item, ctx.user, "link_added", None, None, services.describe_link(link, item))
    services.log(db, target, ctx.user, "link_added", None, None, services.describe_link(link, target))
    item.updated_at = target.updated_at = utcnow()
    db.commit()
    return _detail(db, item)


@router.delete("/links/{link_id}", status_code=204)
def remove_link(link_id: int, ctx: OrgContext = Depends(require("agent")), db: Session = Depends(get_db)):
    link = db.get(WorkLink, link_id)
    if link is None or link.org_id != ctx.org.id:
        raise not_found("Link")
    for side in (link.source, link.target):
        services.log(db, side, ctx.user, "link_removed", None, services.describe_link(link, side), None)
        side.updated_at = utcnow()
    db.delete(link)
    db.commit()


# ---------- comments & activity ----------
@router.get("/items/{key}/comments", response_model=list[CommentOut])
def list_comments(key: str, ctx: OrgContext = Depends(staff), db: Session = Depends(get_db)):
    item = services.get_item(db, ctx.org.id, key)
    return db.scalars(
        select(Comment).where(Comment.work_item_id == item.id).order_by(Comment.created_at, Comment.id)
    ).unique().all()


@router.post("/items/{key}/comments", response_model=CommentOut, status_code=201)
def add_comment(
    key: str, payload: CommentCreate, ctx: OrgContext = Depends(require("agent")), db: Session = Depends(get_db)
):
    item = services.get_item(db, ctx.org.id, key)
    internal = payload.internal or item.type == "issue"  # issues are never customer-visible
    comment = Comment(work_item_id=item.id, author=ctx.user, body=payload.body.strip(), internal=internal)
    db.add(comment)
    services.log(db, item, ctx.user, "commented", None, None, "internal" if internal else "public")
    if services.record_first_response(item, ctx.role, internal):
        services.log(db, item, ctx.user, "first_response")
    item.updated_at = utcnow()
    db.commit()
    db.refresh(comment)
    return comment


@router.delete("/comments/{comment_id}", status_code=204)
def delete_comment(comment_id: int, ctx: OrgContext = Depends(staff), db: Session = Depends(get_db)):
    comment = db.get(Comment, comment_id)
    item = db.get(WorkItem, comment.work_item_id) if comment else None
    if comment is None or item is None or item.org_id != ctx.org.id:
        raise not_found("Comment")
    if comment.author_id != ctx.user.id and ctx.role != "admin":
        raise DomainError(403, "forbidden", "You can only delete your own comments")
    db.delete(comment)
    db.commit()


@router.get("/items/{key}/activity", response_model=list[ActivityOut])
def list_activity(key: str, ctx: OrgContext = Depends(staff), db: Session = Depends(get_db)):
    item = services.get_item(db, ctx.org.id, key)
    return db.scalars(
        select(Activity).where(Activity.work_item_id == item.id).order_by(Activity.created_at, Activity.id)
    ).unique().all()
