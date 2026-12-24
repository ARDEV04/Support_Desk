"""What the assistant can see and do.

Reads are always scoped to the caller's organization. Writes are never run by the model: they are
stored as pending actions and only executed after the person approves them, through the same
route functions (and therefore the same business rules) that the UI uses.
"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import domain, services
from ..deps import OrgContext
from ..errors import DomainError
from ..models import Comment, Membership, WorkItem
from ..routers import items as item_routes
from ..schemas import CommentCreate, LinkCreate, WorkItemCreate, WorkItemUpdate
from .search import rank

LIMIT = 8


def _spec(name: str, description: str, props: dict, required: list[str] | None = None) -> dict:
    return {"name": name, "description": description,
            "parameters": {"type": "object", "properties": props, "required": required or [],
                           "additionalProperties": False}}


S = {"type": "string"}
KEY = {"type": "string", "description": "Item key such as TKT-3 or ISS-1"}
TYPE = {"type": "string", "enum": list(domain.ITEM_TYPES)}
PRIORITY = {"type": "string", "enum": list(domain.PRIORITIES)}

READ_TOOLS = [
    _spec("search_items", "List or search tickets and issues. Closed items are hidden unless include_closed.",
          {"query": S, "type": TYPE, "priority": PRIORITY,
           "sla": {"type": "string", "enum": ["breached", "at_risk"]},
           "owner": {"type": "string", "description": "'me' or 'none'"},
           "include_closed": {"type": "boolean"}}),
    _spec("get_item", "Full detail of one ticket or issue, with comments and links.", {"key": KEY}, ["key"]),
    _spec("desk_stats", "Counts of open work and SLA problems.", {}),
]

WRITE_TOOLS = [
    _spec("add_comment", "Reply to the customer (internal=false) or leave a staff-only note (internal=true).",
          {"key": KEY, "body": S, "internal": {"type": "boolean"}}, ["key", "body", "internal"]),
    _spec("set_status", "Move an item to another status.", {"key": KEY, "status": S}, ["key", "status"]),
    _spec("set_priority", "Change priority.", {"key": KEY, "priority": PRIORITY}, ["key", "priority"]),
    _spec("assign_owner", "Assign an owner by name or email.", {"key": KEY, "owner": S}, ["key", "owner"]),
    _spec("create_item", "Create a ticket or issue.",
          {"type": TYPE, "title": S, "description": S, "priority": PRIORITY}, ["type", "title"]),
    _spec("link_items", "Link two items.",
          {"key": KEY, "target_key": KEY, "link_type": {"type": "string", "enum": list(domain.LINK_TYPES)}},
          ["key", "target_key"]),
]

SPECS = {t["name"]: t for t in READ_TOOLS + WRITE_TOOLS}
WRITES = {t["name"] for t in WRITE_TOOLS}


def specs_for(role: str) -> list[dict]:
    can_write = domain.ROLE_RANK[role] >= domain.ROLE_RANK["agent"]
    return READ_TOOLS + (WRITE_TOOLS if can_write else [])


def check_args(name: str, args: dict[str, Any]) -> str | None:
    """Minimal JSON-schema check: known keys, required keys, types and enums."""
    schema = SPECS[name]["parameters"]
    for key in schema["required"]:
        if args.get(key) in (None, ""):
            return f"'{key}' is required"
    for key, value in args.items():
        prop = schema["properties"].get(key)
        if prop is None:
            return f"unknown argument '{key}'"
        kind = bool if prop["type"] == "boolean" else str
        if not isinstance(value, kind):
            return f"'{key}' must be a {prop['type']}"
        if "enum" in prop and value not in prop["enum"]:
            return f"'{key}' must be one of: {', '.join(prop['enum'])}"
    return None


# ---------- reads ----------
def _row(item: WorkItem, policy: dict) -> dict:
    sla = services.compute_sla(item, policy)
    return {"key": item.key, "title": item.title, "status": item.status, "priority": item.priority,
            "owner": item.owner.name if item.owner else None, "customer": item.customer,
            "sla": sla["state"] if sla else None}


def search_items(db: Session, ctx: OrgContext, query: str = "", type: str | None = None,
                 priority: str | None = None, sla: str | None = None, owner: str | None = None,
                 include_closed: bool = False) -> dict:
    stmt = select(WorkItem).where(WorkItem.org_id == ctx.org.id).order_by(WorkItem.updated_at.desc(), WorkItem.id.desc())
    if type:
        stmt = stmt.where(WorkItem.type == type)
    if priority:
        stmt = stmt.where(WorkItem.priority == priority)
    if owner == "me":
        stmt = stmt.where(WorkItem.owner_id == ctx.user.id)
    elif owner == "none":
        stmt = stmt.where(WorkItem.owner_id.is_(None))
    rows = list(db.scalars(stmt).unique())
    if not include_closed:
        rows = [r for r in rows if r.status not in domain.TERMINAL[r.type]]
    if query.strip() and rows:
        ids = [r.id for r in rows]
        notes: dict[int, list[str]] = {}
        for c in db.scalars(select(Comment).where(Comment.work_item_id.in_(ids))).unique():
            notes.setdefault(c.work_item_id, []).append(c.body)
        docs = [" ".join([r.title, r.title, r.description, r.customer or "", *notes.get(r.id, [])]) for r in rows]
        rows = [rows[i] for i in rank(query, docs)]
    policy = services.sla_policy(db, ctx.org.id)
    out = [_row(r, policy) for r in rows]
    if sla:
        out = [r for r in out if r["sla"] == sla]
    return {"total": len(out), "items": out[:LIMIT]}


def get_item(db: Session, ctx: OrgContext, key: str) -> dict:
    item = services.get_item(db, ctx.org.id, key)
    comments = db.scalars(select(Comment).where(Comment.work_item_id == item.id)
                          .order_by(Comment.created_at, Comment.id)).unique()
    return {
        **_row(item, services.sla_policy(db, ctx.org.id)),
        "description": item.description[:2000],
        "allowed_statuses": domain.TRANSITIONS[item.type][item.status],
        "links": [services.describe_link(link, item) for link in services.links_of(db, item)],
        "comments": [{"author": c.author.name if c.author else None, "internal": c.internal, "body": c.body[:1000]}
                     for c in list(comments)[-10:]],
    }


def desk_stats(db: Session, ctx: OrgContext) -> dict:
    s = item_routes.stats(ctx=ctx, db=db)
    return {k: getattr(s, k) for k in
            ("open_tickets", "open_issues", "unassigned_open", "my_open", "urgent_open", "sla_breached", "sla_at_risk")}


def run_read(db: Session, ctx: OrgContext, name: str, args: dict) -> dict:
    return {"search_items": search_items, "get_item": get_item, "desk_stats": desk_stats}[name](db, ctx, **args)


# ---------- writes ----------
def _find_member(db: Session, ctx: OrgContext, who: str) -> Membership:
    needle = who.strip().lower()
    members = [m for m in db.scalars(select(Membership).where(Membership.org_id == ctx.org.id)).unique()
               if m.role in ("admin", "agent")]
    exact = [m for m in members if needle in (m.user.email.lower(), m.user.name.lower())]
    found = exact or [m for m in members if needle in m.user.name.lower().split()]
    if len(found) != 1:
        names = ", ".join(sorted(m.user.name for m in members))
        raise DomainError(422, "unknown_owner", f"'{who}' doesn't match exactly one person who can own work. Choose from: {names}")
    return found[0]


def _words(status: str) -> str:
    return status.replace("_", " ")


def describe_write(db: Session, ctx: OrgContext, name: str, args: dict) -> str:
    """Validate a proposed write without performing it, and say what it would do."""
    if domain.ROLE_RANK[ctx.role] < domain.ROLE_RANK["agent"]:
        raise DomainError(403, "forbidden", "Your role is read-only, so I can't change anything")
    try:
        if name == "create_item":
            WorkItemCreate(**args)
        elif name == "add_comment":
            CommentCreate(body=args["body"].strip(), internal=args["internal"])
    except ValidationError as exc:
        raise DomainError(422, "invalid_input", "That text is empty or too long") from exc
    if name == "create_item":
        return f"Create {args['type']} \"{args['title']}\" ({args.get('priority', 'medium')} priority)"
    item = services.get_item(db, ctx.org.id, args["key"])
    if name == "add_comment":
        internal = args["internal"] or item.type == "issue"
        kind = "Add an internal note to" if internal else "Send this reply to the customer on"
        return f"{kind} {item.key}: \"{args['body']}\""
    if name == "set_status":
        allowed = domain.TRANSITIONS[item.type][item.status]
        if args["status"] not in allowed:
            raise DomainError(422, "invalid_transition",
                              f"{item.key} is {_words(item.status)}; it can only move to: {', '.join(map(_words, allowed))}")
        return f"Move {item.key} from {_words(item.status)} to {_words(args['status'])}"
    if name == "set_priority":
        if args["priority"] == item.priority:
            raise DomainError(422, "no_change", f"{item.key} is already {item.priority} priority")
        return f"Change {item.key} priority from {item.priority} to {args['priority']}"
    if name == "assign_owner":
        member = _find_member(db, ctx, args["owner"])
        services.ensure_owner_in_team(member.user, item.team)
        if item.owner_id == member.user_id:
            raise DomainError(422, "no_change", f"{item.key} is already assigned to {member.user.name}")
        return f"Assign {item.key} to {member.user.name}"
    if name == "link_items":
        target = services.get_item(db, ctx.org.id, args["target_key"])
        label = domain.LINK_TYPES[args.get("link_type", "relates_to")][0]
        return f"Link {item.key} ({label}) {target.key}"
    raise DomainError(422, "unknown_tool", "Unknown action")


def run_write(db: Session, ctx: OrgContext, name: str, args: dict) -> str:
    """Execute an approved write. Role and rules are checked again because things may have changed."""
    describe_write(db, ctx, name, args)
    if name == "create_item":
        made = item_routes.create_item(WorkItemCreate(**args), ctx=ctx, db=db)
        return f"Created {made.key}"
    key = args["key"]
    if name == "add_comment":
        item_routes.add_comment(key, CommentCreate(body=args["body"], internal=args["internal"]), ctx=ctx, db=db)
        return f"Added to {key.upper()}"
    if name == "link_items":
        body = LinkCreate(target_key=args["target_key"], link_type=args.get("link_type", "relates_to"))
        item_routes.add_link(key, body, ctx=ctx, db=db)
        return f"Linked {key.upper()} and {args['target_key'].upper()}"
    if name == "set_status":
        patch = WorkItemUpdate(status=args["status"])
    elif name == "set_priority":
        patch = WorkItemUpdate(priority=args["priority"])
    else:
        patch = WorkItemUpdate(owner_id=_find_member(db, ctx, args["owner"]).user_id)
    item_routes.update_item(key, patch, force=False, ctx=ctx, db=db)
    return f"Updated {key.upper()}"
