def make_team(admin, name, members):
    team = admin.post("/api/orgs/acme/teams", {"name": name}).json()
    for m in members:
        admin.post(f"/api/orgs/acme/teams/{team['id']}/members", {"user_id": m.user["id"]})
    return team


def test_per_org_numbering(org, signup):
    alice = org["alice"]
    keys = [alice.post("/api/orgs/acme/items", {"type": t, "title": f"x{i}"}).json()["key"]
            for i, t in enumerate(["ticket", "ticket", "issue", "ticket", "issue"])]
    assert keys == ["TKT-1", "TKT-2", "ISS-1", "TKT-3", "ISS-2"]

    # A different org starts its own sequence
    alice.post("/api/orgs", {"name": "Other", "slug": "other"})
    assert alice.post("/api/orgs/other/items", {"type": "ticket", "title": "y"}).json()["key"] == "TKT-1"

    # Numbers are never reused after delete
    assert alice.delete("/api/orgs/acme/items/TKT-3").status_code == 204
    assert alice.post("/api/orgs/acme/items", {"type": "ticket", "title": "z"}).json()["key"] == "TKT-4"


def test_create_defaults_and_validation(org):
    bob = org["bob"]
    r = bob.post("/api/orgs/acme/items", {"type": "ticket", "title": "Login broken", "customer": "Initech"})
    body = r.json()
    assert r.status_code == 201
    assert body["status"] == "open" and body["priority"] == "medium"
    assert body["reporter"]["name"] == "Bob" and body["customer"] == "Initech"
    assert "in_progress" in body["allowed_statuses"]

    bad = [
        ({"type": "bug", "title": "x"}, "invalid_type"),
        ({"type": "ticket", "title": "x", "priority": "p9"}, "invalid_priority"),
        ({"type": "issue", "title": "x", "customer": "Initech"}, "customer_on_issue"),
        ({"type": "ticket", "title": "x", "owner_id": org["dave"].user["id"]}, "owner_is_viewer"),
    ]
    for payload, code in bad:
        r = bob.post("/api/orgs/acme/items", payload)
        assert r.status_code == 422 and r.json()["code"] == code, (payload, r.text)


def test_owner_must_be_org_member(org, signup):
    outsider = signup("Eve")
    r = org["bob"].post("/api/orgs/acme/items", {"type": "ticket", "title": "x", "owner_id": outsider.user["id"]})
    assert r.json()["code"] == "owner_not_member"


def test_owner_must_be_in_team(org):
    alice, bob, carol = org["alice"], org["bob"], org["carol"]
    payments = make_team(alice, "Payments", [bob])
    platform = make_team(alice, "Platform", [carol])

    r = bob.post("/api/orgs/acme/items",
                 {"type": "issue", "title": "x", "team_id": payments["id"], "owner_id": carol.user["id"]})
    assert r.json()["code"] == "owner_not_in_team"

    item = bob.post("/api/orgs/acme/items",
                    {"type": "issue", "title": "x", "team_id": payments["id"], "owner_id": bob.user["id"]}).json()
    url = f"/api/orgs/acme/items/{item['key']}"
    # Moving team alone would orphan the owner -> rejected
    assert bob.patch(url, {"team_id": platform["id"]}).json()["code"] == "owner_not_in_team"
    # Moving team together with a valid owner works
    r = bob.patch(url, {"team_id": platform["id"], "owner_id": carol.user["id"]})
    assert r.status_code == 200 and r.json()["owner"]["name"] == "Carol"
    # Teams from another org are invisible
    assert bob.patch(url, {"team_id": 9999}).status_code == 404


def test_status_transitions_and_closed_at(org):
    bob = org["bob"]
    key = bob.post("/api/orgs/acme/items", {"type": "issue", "title": "x"}).json()["key"]
    url = f"/api/orgs/acme/items/{key}"

    r = bob.patch(url, {"status": "in_review"})  # backlog -> in_review is not allowed
    assert r.status_code == 422 and r.json()["code"] == "invalid_transition"
    r = bob.patch(url, {"status": "shipped"})
    assert r.json()["code"] == "invalid_status"

    for s in ("todo", "in_progress", "done"):
        r = bob.patch(url, {"status": s})
        assert r.status_code == 200, r.text
    assert r.json()["closed_at"] is not None
    r = bob.patch(url, {"status": "in_progress"})  # reopen
    assert r.json()["closed_at"] is None


def test_activity_trail(org):
    alice, bob = org["alice"], org["bob"]
    key = bob.post("/api/orgs/acme/items", {"type": "ticket", "title": "x"}).json()["key"]
    url = f"/api/orgs/acme/items/{key}"
    bob.patch(url, {"priority": "urgent", "owner_id": bob.user["id"], "status": "in_progress"})
    bob.post(f"{url}/comments", {"body": "Looking into it"})

    acts = alice.get(f"{url}/activity").json()
    summary = [(a["action"], a["field"], a["old_value"], a["new_value"]) for a in acts]
    assert ("created", None, None, key) in summary
    assert ("field_changed", "priority", "medium", "urgent") in summary
    assert ("field_changed", "owner", None, "Bob") in summary
    assert ("status_changed", "status", "open", "in_progress") in summary
    assert ("commented", None, None, "public") in summary
    assert ("first_response", None, None, None) in summary
    assert all(a["actor"]["name"] == "Bob" for a in acts)


def test_list_filters_and_search(org):
    bob = org["bob"]
    bob.post("/api/orgs/acme/items", {"type": "ticket", "title": "Refund failed", "priority": "urgent",
                                      "owner_id": bob.user["id"]})
    bob.post("/api/orgs/acme/items", {"type": "ticket", "title": "Password reset", "priority": "low"})
    bob.post("/api/orgs/acme/items", {"type": "issue", "title": "Refund service timeout"})

    def keys(**params):
        return [i["key"] for i in bob.get("/api/orgs/acme/items", params=params).json()["items"]]

    assert set(keys(type="ticket")) == {"TKT-1", "TKT-2"}
    assert set(keys(q="refund")) == {"TKT-1", "ISS-1"}
    assert keys(q="tkt-2") == ["TKT-2"]
    assert keys(owner="me") == ["TKT-1"]
    assert set(keys(owner="none")) == {"TKT-2", "ISS-1"}
    assert keys(sort="priority", type="ticket") == ["TKT-1", "TKT-2"]
    assert keys(priority="low,medium", type="ticket") == ["TKT-2"]

    stats = bob.get("/api/orgs/acme/stats").json()
    assert stats["open_tickets"] == 2 and stats["open_issues"] == 1
    assert stats["my_open"] == 1 and stats["unassigned_open"] == 2 and stats["urgent_open"] == 1


def test_comments_permissions(org):
    alice, bob, carol = org["alice"], org["bob"], org["carol"]
    key = bob.post("/api/orgs/acme/items", {"type": "ticket", "title": "x"}).json()["key"]
    c = bob.post(f"/api/orgs/acme/items/{key}/comments", {"body": "hi"}).json()
    assert carol.delete(f"/api/orgs/acme/comments/{c['id']}").status_code == 403
    assert alice.delete(f"/api/orgs/acme/comments/{c['id']}").status_code == 204
