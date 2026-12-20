from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import services
from ..database import get_db
from ..deps import OrgContext, require, staff
from ..errors import DomainError
from ..models import Team, TeamMember
from ..schemas import TeamCreate, TeamMemberAdd, TeamOut, TeamUpdate

router = APIRouter(prefix="/api/orgs/{slug}/teams", tags=["teams"])


def _team_out(team: Team) -> TeamOut:
    return TeamOut(
        id=team.id,
        name=team.name,
        description=team.description,
        members=sorted((m.user for m in team.members), key=lambda u: u.name.lower()),
    )


def _ensure_unique_name(db: Session, org_id: int, name: str, exclude_id: int | None = None) -> None:
    clash = db.scalar(select(Team).where(Team.org_id == org_id, Team.name == name))
    if clash and clash.id != exclude_id:
        raise DomainError(409, "team_exists", f"A team named '{name}' already exists")


@router.get("", response_model=list[TeamOut])
def list_teams(ctx: OrgContext = Depends(staff), db: Session = Depends(get_db)):
    teams = db.scalars(select(Team).where(Team.org_id == ctx.org.id).order_by(Team.name)).unique()
    return [_team_out(t) for t in teams]


@router.post("", response_model=TeamOut, status_code=201)
def create_team(payload: TeamCreate, ctx: OrgContext = Depends(require("admin")), db: Session = Depends(get_db)):
    name = payload.name.strip()
    _ensure_unique_name(db, ctx.org.id, name)
    team = Team(org_id=ctx.org.id, name=name, description=payload.description)
    db.add(team)
    db.commit()
    db.refresh(team)
    return _team_out(team)


@router.patch("/{team_id}", response_model=TeamOut)
def update_team(
    team_id: int, payload: TeamUpdate, ctx: OrgContext = Depends(require("admin")), db: Session = Depends(get_db)
):
    team = services.get_team(db, ctx.org.id, team_id)
    if payload.name is not None:
        name = payload.name.strip()
        _ensure_unique_name(db, ctx.org.id, name, exclude_id=team.id)
        team.name = name
    if payload.description is not None:
        team.description = payload.description
    db.commit()
    db.refresh(team)
    return _team_out(team)


@router.delete("/{team_id}", status_code=204)
def delete_team(team_id: int, ctx: OrgContext = Depends(require("admin")), db: Session = Depends(get_db)):
    team = services.get_team(db, ctx.org.id, team_id)
    db.delete(team)  # work_items.team_id is SET NULL by the foreign key
    db.commit()


@router.post("/{team_id}/members", response_model=TeamOut, status_code=201)
def add_team_member(
    team_id: int, payload: TeamMemberAdd, ctx: OrgContext = Depends(require("admin")), db: Session = Depends(get_db)
):
    team = services.get_team(db, ctx.org.id, team_id)
    membership = services.get_membership(db, ctx.org.id, payload.user_id)
    if membership is None:
        raise DomainError(422, "not_org_member", "Only members of this organization can join its teams")
    if membership.role == "customer":
        raise DomainError(422, "customer_in_team", "Customers can't join internal teams")
    if not team.has_member(payload.user_id):
        team.members.append(TeamMember(team_id=team.id, user_id=payload.user_id))
        db.commit()
        db.refresh(team)
    return _team_out(team)


@router.delete("/{team_id}/members/{user_id}", response_model=TeamOut)
def remove_team_member(
    team_id: int, user_id: int, ctx: OrgContext = Depends(require("admin")), db: Session = Depends(get_db)
):
    team = services.get_team(db, ctx.org.id, team_id)
    tm = next((m for m in team.members if m.user_id == user_id), None)
    if tm is not None:
        # Owner must stay inside the item's team: unassign their open items in this team.
        services.unassign_owner(db, ctx.org.id, tm.user, ctx.user, team_id=team.id)
        team.members.remove(tm)
        db.commit()
        db.refresh(team)
    return _team_out(team)
