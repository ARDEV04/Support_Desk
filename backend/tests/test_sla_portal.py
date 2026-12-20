from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app import domain, services


# ---------- SLA clock (pure function, deterministic "now") ----------
T0 = datetime(2026, 1, 1, 9, 0, tzinfo=timezone.utc)
POLICY = dict(domain.DEFAULT_SLA)  # high: 4h response, 24h resolution


def ticket(**kw):
    base = dict(type="ticket", priority="high", status="open", created_at=T0, closed_at=None,
                first_response_at=None, sla_paused_at=None, sla_paused_seconds=0)
    base.update(kw)
    return SimpleNamespace(**base)


def at(hours):
    return T0 + timedelta(hours=hours)


def test_sla_states_over_time():
    t = ticket()
    assert services.compute_sla(t, POLICY, at(1))["response"]["state"] == "on_track"
    assert services.compute_sla(t, POLICY, at(3.5))["response"]["state"] == "at_risk"  # < 25% of 4h left
    s = services.compute_sla(t, POLICY, at(5))
    assert s["response"]["state"] == "breached" and s["state"] == "breached"
    assert s["response"]["due_at"] == at(4) and s["resolution"]["due_at"] == at(24)


def test_first_response_met_and_late():
    assert services.compute_sla(ticket(first_response_at=at(2)), POLICY, at(10))["response"]["state"] == "met"
    late = services.compute_sla(ticket(first_response_at=at(6)), POLICY, at(10))
    assert late["response"]["state"] == "breached"  # history stays visible


def test_pause_extends_resolution_due():
    t = ticket(first_response_at=at(1), status="awaiting_customer", sla_paused_at=at(2), sla_paused_seconds=0)
    s = services.compute_sla(t, POLICY, at(30))
    assert s["paused"] and s["resolution"]["state"] == "paused"
    assert s["resolution"]["due_at"] == at(24 + 28)  # 28h paused so far pushes the deadline

    # Leaving the paused status banks the paused time
    services.update_sla_pause(t, "in_progress", now=at(12))
    assert t.sla_paused_at is None and t.sla_paused_seconds == 10 * 3600
    assert services.compute_sla(t, POLICY, at(20))["resolution"]["due_at"] == at(34)


def test_resolution_met_when_closed_in_time_and_issues_have_no_sla():
    s = services.compute_sla(ticket(first_response_at=at(1), status="resolved", closed_at=at(20)), POLICY, at(100))
    assert s["state"] == "met" and s["next_due_at"] is None
    assert services.compute_sla(ticket(type="issue"), POLICY, at(1)) is None


# ---------- SLA through the API ----------
def test_policy_api_and_ticket_sla(org):
    alice, bob, dave = org["alice"], org["bob"], org["dave"]
    rows = bob.get("/api/orgs/acme/sla").json()
    assert [r["priority"] for r in rows] == ["urgent", "high", "medium", "low"]
    r = bob.c.put("/api/orgs/acme/sla", json=[{"priority": "urgent", "response_minutes": 30, "resolution_minutes": 120}], headers=bob.h)
    assert r.status_code == 403
    r = alice.c.put("/api/orgs/acme/sla", json=[{"priority": "urgent", "response_minutes": 30, "resolution_minutes": 10}], headers=alice.h)
    assert r.json()["code"] == "invalid_sla"
    r = alice.c.put("/api/orgs/acme/sla", json=[{"priority": "urgent", "response_minutes": 30, "resolution_minutes": 120}], headers=alice.h)
    assert r.json()[0] == {"priority": "urgent", "response_minutes": 30, "resolution_minutes": 120}

    t = bob.post("/api/orgs/acme/items", {"type": "ticket", "title": "Down", "priority": "urgent"}).json()
    assert t["sla"]["response"]["target_minutes"] == 30 and t["sla"]["state"] == "on_track"
    i = bob.post("/api/orgs/acme/items", {"type": "issue", "title": "Fix"}).json()
    assert i["sla"] is None

    # Internal notes and viewers don't count as a first response; an agent's public reply does
    url = f"/api/orgs/acme/items/{t['key']}"
    bob.post(f"{url}/comments", {"body": "looking", "internal": True})
    assert bob.get(url).json()["first_response_at"] is None
    bob.post(f"{url}/comments", {"body": "We're on it"})
    d = bob.get(url).json()
    assert d["first_response_at"] and d["sla"]["response"]["state"] == "met"

    # Waiting on the customer pauses resolution
    bob.patch(url, {"status": "awaiting_customer"})
    assert bob.get(url).json()["sla"]["paused"] is True
    assert dave.get(url).status_code == 200  # viewers read SLA too

    stats = bob.get("/api/orgs/acme/stats").json()
    assert stats["sla_breached"] == 0 and "sla_at_risk" in stats
    assert [x["key"] for x in bob.get("/api/orgs/acme/items", params={"sla": "paused"}).json()["items"]] == [t["key"]]


# ---------- customer portal ----------
def add_customer(org, signup, name, company):
    c = signup(name)
    r = org["alice"].post("/api/orgs/acme/members", {"email": c.user["email"], "role": "customer", "company": company})
    assert r.status_code == 201 and r.json()["company"] == company
    return c


def test_customer_portal_flow(org, signup):
    alice, bob = org["alice"], org["bob"]
    priya = add_customer(org, signup, "Priya", "Initech")
    ravi = add_customer(org, signup, "Ravi", "Globex")

    r = priya.post("/api/orgs/acme/portal/tickets", {"title": "Can't export invoices", "description": "500 error", "priority": "high"})
    assert r.status_code == 201
    key = r.json()["key"]
    assert r.json()["status"] == "open"

    # Staff see it as a normal ticket with the customer's company filled in
    t = bob.get(f"/api/orgs/acme/items/{key}").json()
    assert t["customer"] == "Initech" and t["reporter"]["name"] == "Priya" and t["sla"] is not None

    # Agent replies publicly + adds an internal note; customer sees only the public reply
    bob.post(f"/api/orgs/acme/items/{key}/comments", {"body": "Can you share a screenshot?"})
    bob.post(f"/api/orgs/acme/items/{key}/comments", {"body": "Probably the PDF worker again", "internal": True})
    bob.patch(f"/api/orgs/acme/items/{key}", {"status": "awaiting_customer", "owner_id": bob.user["id"]})
    d = priya.get(f"/api/orgs/acme/portal/tickets/{key}").json()
    bodies = [e["body"] for e in d["timeline"] if e["kind"] == "comment"]
    assert bodies == ["Can you share a screenshot?"]
    assert d["agent_name"] == "Bob" and d["status"] == "awaiting_customer"
    assert any(e["kind"] == "status" and e["new_status"] == "awaiting_customer" for e in d["timeline"])

    # Customer replies -> ticket goes back to in_progress and the clock resumes
    d = priya.post(f"/api/orgs/acme/portal/tickets/{key}/comments", {"body": "Attached!"}).json()
    assert d["status"] == "in_progress"
    assert bob.get(f"/api/orgs/acme/items/{key}").json()["sla"]["paused"] is False

    # Resolved, then customer replies -> reopened; then customer closes it
    bob.patch(f"/api/orgs/acme/items/{key}", {"status": "resolved"})
    assert priya.post(f"/api/orgs/acme/portal/tickets/{key}/comments", {"body": "Still broken"}).json()["status"] == "open"
    assert priya.post(f"/api/orgs/acme/portal/tickets/{key}/close").json()["status"] == "closed"
    r = priya.post(f"/api/orgs/acme/portal/tickets/{key}/comments", {"body": "one more"})
    assert r.status_code == 409

    # Isolation: other customers can't see it; customers can't use internal endpoints
    assert ravi.get(f"/api/orgs/acme/portal/tickets/{key}").status_code == 404
    assert ravi.get("/api/orgs/acme/portal/tickets").json() == []
    for url in ("/api/orgs/acme/items", f"/api/orgs/acme/items/{key}", "/api/orgs/acme/members",
                "/api/orgs/acme/teams", "/api/orgs/acme/stats", "/api/orgs/acme/sla"):
        assert priya.get(url).status_code == 403, url
    assert priya.post("/api/orgs/acme/items", {"type": "ticket", "title": "x"}).status_code == 403
    # Staff can't use the portal endpoints
    assert alice.get("/api/orgs/acme/portal/tickets").json()["code"] == "not_customer"


def test_customers_cannot_own_or_join_teams(org, signup):
    alice, bob = org["alice"], org["bob"]
    priya = add_customer(org, signup, "Priya", "Initech")
    r = bob.post("/api/orgs/acme/items", {"type": "ticket", "title": "x", "owner_id": priya.user["id"]})
    assert r.json()["code"] == "owner_is_customer"
    team = alice.post("/api/orgs/acme/teams", {"name": "Payments"}).json()
    r = alice.post(f"/api/orgs/acme/teams/{team['id']}/members", {"user_id": priya.user["id"]})
    assert r.json()["code"] == "customer_in_team"

    # Turning an agent into a customer unassigns their work and removes them from teams
    alice.post(f"/api/orgs/acme/teams/{team['id']}/members", {"user_id": bob.user["id"]})
    key = bob.post("/api/orgs/acme/items", {"type": "ticket", "title": "y", "owner_id": bob.user["id"]}).json()["key"]
    alice.patch(f"/api/orgs/acme/members/{bob.user['id']}", {"role": "customer", "company": "Bob Ltd"})
    assert alice.get(f"/api/orgs/acme/items/{key}").json()["owner"] is None
    assert alice.get("/api/orgs/acme/teams").json()[0]["members"] == []
