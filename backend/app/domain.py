"""Business vocabulary and rules shared by the API, tests and the frontend (/api/meta)."""

import re

ROLES = ("admin", "agent", "viewer", "customer")
# Customers sit below viewers: they never reach internal endpoints, only the portal.
ROLE_RANK = {"customer": -1, "viewer": 0, "agent": 1, "admin": 2}
STAFF_ROLES = ("admin", "agent", "viewer")

ITEM_TYPES = ("ticket", "issue")
PREFIX = {"ticket": "TKT", "issue": "ISS"}
PREFIX_TO_TYPE = {v: k for k, v in PREFIX.items()}

PRIORITIES = ("urgent", "high", "medium", "low")

STATUSES = {
    "ticket": ["open", "in_progress", "awaiting_customer", "resolved", "closed"],
    "issue": ["backlog", "todo", "in_progress", "in_review", "done", "cancelled"],
}
INITIAL_STATUS = {"ticket": "open", "issue": "backlog"}
TERMINAL = {"ticket": {"resolved", "closed"}, "issue": {"done", "cancelled"}}

# Allowed next statuses. Keeps every item's lifecycle predictable.
TRANSITIONS = {
    "ticket": {
        "open": ["in_progress", "awaiting_customer", "resolved", "closed"],
        "in_progress": ["open", "awaiting_customer", "resolved", "closed"],
        "awaiting_customer": ["in_progress", "resolved", "closed"],
        "resolved": ["closed", "open", "in_progress"],
        "closed": ["open"],
    },
    "issue": {
        "backlog": ["todo", "in_progress", "cancelled"],
        "todo": ["backlog", "in_progress", "cancelled"],
        "in_progress": ["todo", "in_review", "done", "cancelled"],
        "in_review": ["in_progress", "done"],
        "done": ["in_progress"],
        "cancelled": ["backlog"],
    },
}

# link_type -> (label from source side, label from target side)
LINK_TYPES = {
    "relates_to": ("relates to", "relates to"),
    "blocks": ("blocks", "is blocked by"),
    "duplicates": ("duplicates", "is duplicated by"),
}

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,58}[a-z0-9]$")
KEY_RE = re.compile(r"^(TKT|ISS)-(\d+)$", re.IGNORECASE)


def make_key(item_type: str, number: int) -> str:
    return f"{PREFIX[item_type]}-{number}"


def parse_key(key: str) -> tuple[str, int] | None:
    m = KEY_RE.match(key.strip())
    if not m:
        return None
    return PREFIX_TO_TYPE[m.group(1).upper()], int(m.group(2))


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (slug or "org")[:50]


# ---------- SLA ----------
# Default targets in minutes per priority: (first response, resolution).
DEFAULT_SLA = {
    "urgent": (60, 4 * 60),
    "high": (4 * 60, 24 * 60),
    "medium": (8 * 60, 3 * 24 * 60),
    "low": (24 * 60, 7 * 24 * 60),
}
AT_RISK_FRACTION = 0.25  # "at risk" once less than 25% of the target time is left
PAUSED_STATUS = "awaiting_customer"  # the resolution clock stops while we wait on the customer
