# SupportDesk

A multi-tenant support management platform in the spirit of DevRev: customer **tickets**, engineering **issues**, **links** between them, **owners**, **teams** and **roles**, all scoped to an **organization**. The server enforces the consistency rules, so the data can't drift into a broken state.

**Live:** https://supportdesk-hsu4.onrender.com · demo logins below (the free instance may take ~50s to wake up)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/ARDEV04/Support_Desk)

**Stack:** FastAPI · SQLAlchemy 2 · Alembic · PostgreSQL · React 18 + TypeScript · TanStack Query · Vite · Docker · GitHub Actions

![Overview with SLA alerts](docs/overview.png)

![Customer portal](docs/portal.png)

---

## Features

| Area | What you get |
|---|---|
| Organizations | Create orgs, switch between them, and isolate all data per org (other orgs' items can't be seen or linked) |
| Members & roles | `admin` manages people/teams and can delete; `agent` creates, edits, links and owns work; `viewer` has read-only access; `customer` uses the portal only |
| Teams | Route items to a team. If an item has a team, its owner must belong to that team |
| Tickets | Customer-facing requests: `open → in_progress → awaiting_customer → resolved → closed`, plus a customer field |
| Issues | Engineering work: `backlog → todo → in_progress → in_review → done / cancelled` |
| Keys | Per-org, per-type numbering (`TKT-1`, `ISS-1`…), never reused, safe under concurrent creates |
| Links | `relates to`, `blocks / is blocked by` and `duplicates / is duplicated by`, readable from both sides |
| Activity | Append-only audit trail of every change, who made it and when, plus comments |
| SLA timers | Per-org policy by priority. **First response** stops on an agent's public reply. **Resolution** stops on resolve/close and pauses while the ticket waits on the customer |
| SLA alerts | Breached and at-risk (<25% time left) tickets on the overview, a dedicated alerts view with a sidebar badge, SLA badges in lists, and countdowns on each ticket |
| Customer portal | `customer` role, tied to a company. Customers raise requests and follow their own tickets only. A customer reply resumes a paused ticket or reopens a resolved one |
| Internal notes | Agents choose **Reply to customer** or **Internal note**. Notes never reach the portal |
| Assistant | A chat button on every staff page that answers from the desk's data and prepares changes for your approval ([details](#assistant)) |
| Views | Overview dashboard, filterable lists (status, priority, owner, team, SLA state, search by title or key), "My work" |

## Assistant

Staff get a round chat button in the bottom corner. It can search tickets and issues (BM25 over titles, descriptions and comments), open one with its comments and links, and report desk stats. It can also prepare a reply or internal note, a status, priority or owner change, a new item, or a link.

* **Nothing changes without approval.** A change is stored as a pending action and shown with Approve and Cancel. Only the person who asked can approve it, once, within 30 minutes.
* **Same rules as the UI.** Approved actions run through the same route functions, and the role is checked again at that moment. Viewers can ask but not change; customers have no access.
* **Scoped to the organization.** Every lookup is filtered by the caller's org.
* **Ticket text is untrusted.** The model is told not to follow instructions inside it, and even if it did, it could only queue an action for you to read.
* **Bounded.** At most 6 model steps per message, repeated calls are stopped, and each user is rate limited.

**Two modes.** With `LLM_API_KEY` and `LLM_MODEL` set (any OpenAI-compatible API, `LLM_BASE_URL` to change provider), it understands free-form requests, and ticket text is sent to that provider. Without them, or if the provider fails, it runs in **command mode**, which understands fixed phrasings such as `breached tickets`, `show TKT-1`, `reply to TKT-1: …` or `assign TKT-1 to Meera`.

Registration is open, so set a spending limit on the API key before using it on a public deployment.

The agent loop is adapted from [ticket-resolution-agent](https://github.com/ARDEV04/ticket-resolution-agent). Code: `backend/app/assistant/`.

## Consistency rules (enforced server-side)

These rules are what make the platform trustworthy. Each one has a test in `backend/tests/`.

1. **Tenant isolation.** Every query is scoped to the caller's org. Non-members get `404`, not `403`, so org names can't be probed. Links and owners can't cross orgs.
2. **Valid owners only.** An owner must be a member of the org, can't be a viewer, and must be on the item's team if it has one.
3. **Membership changes cascade.** Removing someone from the org, demoting them to viewer, or taking them off a team unassigns their open items, and each change is logged.
4. **Lifecycle transitions.** Status can only move along allowed transitions, `closed_at` is set and cleared automatically, and reopening works.
5. **Tickets wait for their issues.** A ticket can't be resolved or closed while a linked issue is still open. Overriding it is explicit (`?force=true`) and recorded in the activity log.
6. **Ripple updates.** When an issue moves to `done`, every linked ticket gets an activity entry, and the UI shows "ready to resolve".
7. **One link per pair.** No self-links and no duplicates in either direction, so A-blocks-B and B-blocks-A can't both exist.
8. **At least one admin.** The last admin can't be demoted or removed.
9. **Customers are walled off.** Customers get `403` on every internal endpoint. In the portal, another customer's ticket returns `404`. Customers can't own work or join teams, and turning someone into a customer unassigns their work.
10. **SLA clocks are derived, not guessed.** Due times are computed from the policy, the pause history and the timestamps, so changing a ticket's priority or the policy immediately moves its deadlines.
11. **Safe numbering.** A per-org counter row is locked with `SELECT … FOR UPDATE` on Postgres, so concurrent creates never collide.

## Architecture

```mermaid
flowchart LR
  UI[React + TS UI] -->|HTTP /api| API[FastAPI routers]
  API --> DEPS[Auth + org context + role check]
  DEPS --> SVC[services.py: business rules]
  SVC --> ORM[SQLAlchemy models]
  ORM --> PG[(PostgreSQL)]
```

* **Typed API client.** The frontend talks to a `Backend` interface (`frontend/src/backend/types.ts`), implemented by `http.ts`.
* **Rules live in one place:** `backend/app/domain.py` + `services.py`, mirrored for display in `frontend/src/rules.ts`. `GET /api/meta` exposes the vocabulary.

### Data model

```mermaid
erDiagram
  ORGANIZATION ||--o{ MEMBERSHIP : has
  USER ||--o{ MEMBERSHIP : joins
  ORGANIZATION ||--o{ TEAM : has
  TEAM ||--o{ TEAM_MEMBER : has
  ORGANIZATION ||--o{ WORK_ITEM : owns
  ORGANIZATION ||--o{ ORG_COUNTER : numbers
  WORK_ITEM }o--|| USER : owner
  WORK_ITEM }o--|| TEAM : team
  WORK_ITEM ||--o{ WORK_LINK : source
  WORK_ITEM ||--o{ WORK_LINK : target
  WORK_ITEM ||--o{ COMMENT : has
  WORK_ITEM ||--o{ ACTIVITY : logs
```

Tickets and issues share one `work_items` table, with `type` + a `(org_id, type, number)` unique key. Linking and listing are therefore uniform, while type-specific statuses stay validated.

## Run it

### Option A: Docker (everything)

```bash
docker compose up --build
docker compose exec app python -m app.seed   # optional demo data
```

Open http://localhost:8000. If you loaded the demo data, sign in as `asha@acme.example.com` / `password123` (admin). Other demo users (same password) are `vikram@`, `meera@`, `rohan@` (agents) and `neha@` (viewer) at `acme.example.com`, plus customers `priya@initech.example.com` and `karan@globex.example.com`, who land in the portal.

### Option B: local development

```bash
# backend (SQLite by default; set DATABASE_URL for Postgres)
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload            # API docs at http://localhost:8000/docs

# frontend (in another terminal)
cd frontend
npm install
npm run dev                               # http://localhost:5173, proxies /api to :8000
```

### Deploy (free tier) on Render

1. Click **Deploy to Render** above (or on render.com: **New → Blueprint**, then pick this repo).
2. `render.yaml` creates a Postgres database and one web service (UI + API in a single container), and generates `JWT_SECRET` for you.
3. Open the service URL. The demo org loads on first boot (`SEED_DEMO=true`). Set it to `false` for a clean install, then register and create your own organization.

The `Dockerfile` builds the UI and serves it from FastAPI. Since there is one origin, no CORS setup is needed. It works on any Docker host (Railway, Fly.io, a VM).

## Tests

```bash
cd backend
pytest -q                                                    # SQLite, fast
TEST_DATABASE_URL=postgresql+psycopg2://user:pass@localhost/test pytest -q   # PostgreSQL
```

There are 59 tests covering the assistant's approval flow and isolation, SLA clocks (deterministic time), the customer portal's isolation, auth, tenant isolation, roles, numbering, transitions, linking rules, the ticket/issue close check, and membership cascades. CI (`.github/workflows/ci.yml`) runs them on SQLite and Postgres, checks that migrations apply, and builds both frontend variants.

## API (selected)

| Method | Path | Role |
|---|---|---|
| POST | `/api/auth/register`, `/api/auth/login` | any |
| GET/POST | `/api/orgs` | signed in |
| GET/POST/PATCH/DELETE | `/api/orgs/{slug}/members[/{user_id}]` | admin (list: any member) |
| GET/POST/PATCH/DELETE | `/api/orgs/{slug}/teams[/{id}]`, `/teams/{id}/members` | admin (list: any member) |
| GET | `/api/orgs/{slug}/items?type=&state=&status=&priority=&owner=me\|none\|id&team_id=&q=&sort=` | member |
| POST | `/api/orgs/{slug}/items` | agent |
| GET/PATCH/DELETE | `/api/orgs/{slug}/items/{KEY}` (`PATCH ?force=true` to override the close check) | member / agent / admin |
| POST | `/api/orgs/{slug}/items/{KEY}/links` · DELETE `/links/{id}` | agent |
| GET/POST | `/api/orgs/{slug}/items/{KEY}/comments` · GET `/activity` | member / agent |
| GET | `/api/orgs/{slug}/stats` (incl. `sla_breached`, `sla_at_risk`) | member |
| GET/PUT | `/api/orgs/{slug}/sla` | member / admin |
| POST | `/api/orgs/{slug}/assistant/chat` · `/assistant/actions/{id}/approve`, `…/reject` | member (approve, reject: agent) |
| GET | `/api/orgs/{slug}/items?sla=breached,at_risk&sort=sla` | member |
| GET/POST | `/api/orgs/{slug}/portal/tickets` · GET `/portal/tickets/{KEY}` · POST `…/comments`, `…/close` | customer |

Errors share one shape, `{"detail": "...", "code": "owner_not_in_team"}`, so the UI can react to specific rules. Full interactive docs are at `/docs`.

## Project layout

```
backend/
  app/
    domain.py      statuses, transitions, link types, key format
    services.py    business rules (validation, cascades, numbering, audit)
    assistant/     chat agent: model adapter, tools, command mode
    deps.py        auth + org context + role guard
    routers/       auth, orgs+members+SLA policy, teams, items+links+comments, portal, assistant
    models.py      SQLAlchemy models with DB-level constraints
    seed.py        demo data loaded through the real API
  alembic/         migrations
  tests/
frontend/
  src/backend/     Backend interface + http and live implementations
  src/pages/       overview, lists, detail, members, teams, auth
render.yaml · docker-compose.yml · Dockerfile · .github/workflows/ci.yml
```

## Ideas for next steps

Email/webhook notifications on SLA breach · business-hours SLA calendars · knowledge base in the portal · full-text search (Postgres `tsvector`) · CSV export · analytics on resolution time.
