"""Customer portal: customers see and act on only the tickets they raised.

Internal notes, linked issues, teams and other customers' tickets never appear here.
"""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import domain, services
from ..database import get_db
from ..deps import OrgContext, customer_only
from ..errors import DomainError, not_found
from ..models import Activity, Comment, WorkItem, utcnow
from ..schemas import PortalEvent, PortalReply, PortalTicketCreate, PortalTicketDetail, PortalTicketOut

router = APIRouter(prefix="/api/orgs/{slug}/portal", tags=["customer portal"])


def _own_ticket(db: Session, ctx: OrgContext, key: str) -> WorkItem:
    item = services.get_item(db, ctx.org.id, key)
    if item.type != "ticket" or item.reporter_id != ctx.user.id:
        raise not_found(f"Request {key}")  # same answer as a missing one: no probing
    return item


def _out(item: WorkItem) -> dict:
    return dict(
        key=item.key, title=item.title, description=item.description, status=item.status,
        priority=item.priority, agent_name=item.owner.name if item.owner else None,
        created_at=item.created_at, updated_at=item.updated_at, closed_at=item.closed_at,
    )


@router.get("/tickets", response_model=list[PortalTicketOut])
def my_tickets(ctx: OrgContext = Depends(customer_only), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(WorkItem)
        .where(WorkItem.org_id == ctx.org.id, WorkItem.type == "ticket", WorkItem.reporter_id == ctx.user.id)
        .order_by(WorkItem.updated_at.desc())
    ).unique()
    return [PortalTicketOut(**_out(i)) for i in rows]


@router.post("/tickets", response_model=PortalTicketDetail, status_code=201)
def raise_ticket(payload: PortalTicketCreate, ctx: OrgContext = Depends(customer_only), db: Session = Depends(get_db)):
    services.validate_priority(payload.priority)
    item = WorkItem(
        org_id=ctx.org.id,
        type="ticket",
        number=services.next_number(db, ctx.org.id, "ticket"),
        title=payload.title.strip(),
        description=payload.description,
        status=domain.INITIAL_STATUS["ticket"],
        priority=payload.priority,
        customer=ctx.membership.company or ctx.user.name,
        reporter=ctx.user,
    )
    db.add(item)
    db.flush()
    services.log(db, item, ctx.user, "created", None, None, item.key)
    db.commit()
    return get_ticket(item.key, ctx, db)


@router.get("/tickets/{key}", response_model=PortalTicketDetail)
def get_ticket(key: str, ctx: OrgContext = Depends(customer_only), db: Session = Depends(get_db)):
    item = _own_ticket(db, ctx, key)
    staff_ids = {
        uid for uid, role in db.execute(
            select(services.Membership.user_id, services.Membership.role).where(services.Membership.org_id == ctx.org.id)
        ) if role != "customer"
    }
    events: list[PortalEvent] = []
    for c in db.scalars(
        select(Comment).where(Comment.work_item_id == item.id, Comment.internal.is_(False)).order_by(Comment.created_at)
    ).unique():
        events.append(PortalEvent(
            kind="comment", author_name=c.author.name if c.author else "Support", from_staff=c.author_id in staff_ids,
            body=c.body, created_at=c.created_at,
        ))
    for a in db.scalars(
        select(Activity).where(Activity.work_item_id == item.id, Activity.action == "status_changed").order_by(Activity.created_at)
    ).unique():
        events.append(PortalEvent(
            kind="status", author_name=a.actor.name if a.actor else "Support", from_staff=a.actor_id in staff_ids,
            old_status=a.old_value, new_status=a.new_value, created_at=a.created_at,
        ))
    events.sort(key=lambda e: services.as_utc(e.created_at))
    return PortalTicketDetail(
        **_out(item), timeline=events,
        can_reply=item.status != "closed",
        can_close=item.status != "closed",
    )


@router.post("/tickets/{key}/comments", response_model=PortalTicketDetail, status_code=201)
def reply(key: str, payload: PortalReply, ctx: OrgContext = Depends(customer_only), db: Session = Depends(get_db)):
    item = _own_ticket(db, ctx, key)
    if item.status == "closed":
        raise DomainError(409, "ticket_closed", "This request is closed. Please raise a new one.")
    db.add(Comment(work_item_id=item.id, author=ctx.user, body=payload.body.strip(), internal=False))
    services.log(db, item, ctx.user, "customer_replied")
    # A customer reply hands the ball back to the team: resume the clock, or reopen.
    if item.status == "awaiting_customer":
        services.change_status(db, item, "in_progress", ctx.user)
    elif item.status == "resolved":
        services.change_status(db, item, "open", ctx.user)
    item.updated_at = utcnow()
    db.commit()
    return get_ticket(key, ctx, db)


@router.post("/tickets/{key}/close", response_model=PortalTicketDetail)
def close(key: str, ctx: OrgContext = Depends(customer_only), db: Session = Depends(get_db)):
    item = _own_ticket(db, ctx, key)
    if item.status != "closed":
        # The customer is satisfied; their call overrides open engineering follow-ups.
        services.change_status(db, item, "closed", ctx.user, force=True)
        item.updated_at = utcnow()
        db.commit()
    return get_ticket(key, ctx, db)
