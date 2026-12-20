from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import domain, services
from ..database import get_db
from ..deps import OrgContext, get_current_user, get_org_ctx, require, staff
from ..errors import DomainError, not_found
from ..models import Membership, Organization, SlaPolicy, User
from ..schemas import MemberAdd, MemberOut, MemberUpdate, OrgCreate, OrgOut, OrgUpdate, SlaPolicyRow

router = APIRouter(prefix="/api/orgs", tags=["organizations"])


def _org_out(org: Organization, role: str) -> OrgOut:
    return OrgOut(id=org.id, name=org.name, slug=org.slug, role=role)


def _member_out(m: Membership) -> MemberOut:
    return MemberOut(user=m.user, role=m.role, company=m.company, joined_at=m.created_at)


@router.get("", response_model=list[OrgOut])
def my_orgs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(Organization, Membership.role)
        .join(Membership, Membership.org_id == Organization.id)
        .where(Membership.user_id == user.id)
        .order_by(Organization.name)
    ).all()
    return [_org_out(org, role) for org, role in rows]


@router.post("", response_model=OrgOut, status_code=201)
def create_org(payload: OrgCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if payload.slug:
        slug = payload.slug.lower()
        if not domain.SLUG_RE.match(slug):
            raise DomainError(422, "invalid_slug", "Slug: 3-60 lowercase letters, digits or dashes")
        if db.scalar(select(Organization).where(Organization.slug == slug)):
            raise DomainError(409, "slug_taken", "That URL is already taken")
    else:
        base = domain.slugify(payload.name)
        if len(base) < 3:
            base = f"{base}-org"
        slug, n = base, 2
        while db.scalar(select(Organization).where(Organization.slug == slug)):
            slug, n = f"{base}-{n}", n + 1

    org = Organization(name=payload.name.strip(), slug=slug)
    db.add(org)
    db.flush()
    db.add(Membership(org_id=org.id, user_id=user.id, role="admin"))
    services.create_counters(db, org.id)
    db.commit()
    return _org_out(org, "admin")


@router.get("/{slug}", response_model=OrgOut)
def get_org(ctx: OrgContext = Depends(get_org_ctx)):
    return _org_out(ctx.org, ctx.role)


@router.patch("/{slug}", response_model=OrgOut)
def rename_org(payload: OrgUpdate, ctx: OrgContext = Depends(require("admin")), db: Session = Depends(get_db)):
    ctx.org.name = payload.name.strip()
    db.commit()
    return _org_out(ctx.org, ctx.role)


# ---------- members ----------
@router.get("/{slug}/members", response_model=list[MemberOut])
def list_members(ctx: OrgContext = Depends(staff), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Membership).join(Membership.user).where(Membership.org_id == ctx.org.id).order_by(User.name)
    ).unique()
    return [_member_out(m) for m in rows]


@router.post("/{slug}/members", response_model=MemberOut, status_code=201)
def add_member(payload: MemberAdd, ctx: OrgContext = Depends(require("admin")), db: Session = Depends(get_db)):
    if payload.role not in domain.ROLES:
        raise DomainError(422, "invalid_role", f"Role must be one of: {', '.join(domain.ROLES)}")
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None:
        raise DomainError(404, "user_not_found", "No account with that email yet. Ask them to sign up first.")
    if services.get_membership(db, ctx.org.id, user.id):
        raise DomainError(409, "already_member", f"{user.name} is already a member")
    company = (payload.company or "").strip() or None if payload.role == "customer" else None
    m = Membership(org_id=ctx.org.id, user_id=user.id, role=payload.role, company=company)
    db.add(m)
    db.commit()
    db.refresh(m)
    return _member_out(m)


@router.patch("/{slug}/members/{user_id}", response_model=MemberOut)
def change_role(
    user_id: int, payload: MemberUpdate, ctx: OrgContext = Depends(require("admin")), db: Session = Depends(get_db)
):
    if payload.role not in domain.ROLES:
        raise DomainError(422, "invalid_role", f"Role must be one of: {', '.join(domain.ROLES)}")
    m = services.get_membership(db, ctx.org.id, user_id)
    if m is None:
        raise not_found("Member")
    if m.role == "admin" and payload.role != "admin" and services.admin_count(db, ctx.org.id) == 1:
        raise DomainError(409, "last_admin", "An organization needs at least one admin")
    if payload.role in ("viewer", "customer") and m.role in ("admin", "agent"):
        # Viewers and customers can't own work, so hand their open items back to the queue.
        services.unassign_owner(db, ctx.org.id, m.user, ctx.user)
    if payload.role == "customer":
        services.remove_from_org_teams(db, ctx.org.id, m.user_id)
        m.company = (payload.company or "").strip() or m.company
    else:
        m.company = None
    m.role = payload.role
    db.commit()
    return _member_out(m)


@router.delete("/{slug}/members/{user_id}", status_code=204)
def remove_member(user_id: int, ctx: OrgContext = Depends(get_org_ctx), db: Session = Depends(get_db)):
    if user_id != ctx.user.id and ctx.role != "admin":
        raise DomainError(403, "forbidden", "Only admins can remove other members")
    m = services.get_membership(db, ctx.org.id, user_id)
    if m is None:
        raise not_found("Member")
    if m.role == "admin" and services.admin_count(db, ctx.org.id) == 1:
        raise DomainError(409, "last_admin", "An organization needs at least one admin")
    services.unassign_owner(db, ctx.org.id, m.user, ctx.user)
    services.remove_from_org_teams(db, ctx.org.id, user_id)
    db.delete(m)
    db.commit()


# ---------- SLA policy ----------
@router.get("/{slug}/sla", response_model=list[SlaPolicyRow])
def get_sla(ctx: OrgContext = Depends(staff), db: Session = Depends(get_db)):
    policy = services.sla_policy(db, ctx.org.id)
    return [SlaPolicyRow(priority=p, response_minutes=policy[p][0], resolution_minutes=policy[p][1]) for p in domain.PRIORITIES]


@router.put("/{slug}/sla", response_model=list[SlaPolicyRow])
def set_sla(rows: list[SlaPolicyRow], ctx: OrgContext = Depends(require("admin")), db: Session = Depends(get_db)):
    for row in rows:
        if row.priority not in domain.PRIORITIES:
            raise DomainError(422, "invalid_priority", f"Unknown priority '{row.priority}'")
        if row.resolution_minutes < row.response_minutes:
            raise DomainError(422, "invalid_sla", f"{row.priority}: resolution target must be at least the response target")
        existing = db.get(SlaPolicy, (ctx.org.id, row.priority))
        if existing:
            existing.response_minutes, existing.resolution_minutes = row.response_minutes, row.resolution_minutes
        else:
            db.add(SlaPolicy(org_id=ctx.org.id, priority=row.priority,
                             response_minutes=row.response_minutes, resolution_minutes=row.resolution_minutes))
    db.commit()
    return get_sla(ctx, db)
