from dataclasses import dataclass

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import get_db
from .domain import ROLE_RANK
from .errors import DomainError, not_found
from .models import Membership, Organization, User
from .security import decode_token

bearer = HTTPBearer(auto_error=False)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if creds is None:
        raise DomainError(401, "unauthenticated", "Not signed in")
    user_id = decode_token(creds.credentials)
    user = db.get(User, user_id) if user_id else None
    if user is None:
        raise DomainError(401, "unauthenticated", "Session expired, please sign in again")
    return user


@dataclass
class OrgContext:
    org: Organization
    membership: Membership
    user: User

    @property
    def role(self) -> str:
        return self.membership.role


def get_org_ctx(
    slug: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrgContext:
    """Resolve the org from the URL and confirm the caller belongs to it.

    Non-members get 404 rather than 403 so org names can't be probed.
    """
    row = db.execute(
        select(Organization, Membership)
        .join(Membership, Membership.org_id == Organization.id)
        .where(Organization.slug == slug, Membership.user_id == user.id)
    ).first()
    if row is None:
        raise not_found("Organization")
    org, membership = row
    return OrgContext(org=org, membership=membership, user=user)


def require(min_role: str):
    def dependency(ctx: OrgContext = Depends(get_org_ctx)) -> OrgContext:
        if ROLE_RANK[ctx.role] < ROLE_RANK[min_role]:
            raise DomainError(403, "forbidden", f"This action needs the '{min_role}' role or higher")
        return ctx

    return dependency


# Staff = admin/agent/viewer. Customers never reach internal endpoints, only /portal.
staff = require("viewer")


def customer_only(ctx: OrgContext = Depends(get_org_ctx)) -> OrgContext:
    if ctx.role != "customer":
        raise DomainError(403, "not_customer", "The portal is for customers; staff use the main app")
    return ctx
