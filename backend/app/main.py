from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

from . import domain
from .config import settings
from .errors import DomainError, domain_error_handler
from .routers import assistant, auth, items, orgs, portal, teams

app = FastAPI(
    title="SupportDesk API",
    version="1.0.0",
    description="Org-scoped support management: tickets, issues, links, owners, teams and roles.",
)
app.add_exception_handler(DomainError, domain_error_handler)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(orgs.router)
app.include_router(teams.router)
app.include_router(items.router)
app.include_router(portal.router)
app.include_router(assistant.router)


@app.get("/api/health", tags=["meta"])
def health():
    return {"status": "ok"}


@app.get("/api/meta", tags=["meta"])
def meta():
    """Vocabulary the frontend renders from, so rules live in one place."""
    return {
        "roles": domain.ROLES,
        "priorities": domain.PRIORITIES,
        "statuses": domain.STATUSES,
        "transitions": domain.TRANSITIONS,
        "terminal": {t: sorted(s) for t, s in domain.TERMINAL.items()},
        "link_types": {k: {"outgoing": v[0], "incoming": v[1]} for k, v in domain.LINK_TYPES.items()},
        "prefix": domain.PREFIX,
        "sla_defaults": {p: {"response_minutes": r, "resolution_minutes": x} for p, (r, x) in domain.DEFAULT_SLA.items()},
    }


# Serve the built React app from the same origin (one container, no CORS). Registered last so /api wins.
if settings.static_dir and Path(settings.static_dir, "index.html").exists():
    app.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="web")
