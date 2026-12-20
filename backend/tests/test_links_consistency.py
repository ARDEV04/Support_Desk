def new(api, type_, title="x", **extra):
    return api.post("/api/orgs/acme/items", {"type": type_, "title": title, **extra}).json()["key"]


def test_link_both_directions_and_labels(org):
    bob = org["bob"]
    tkt, iss = new(bob, "ticket"), new(bob, "issue")
    r = bob.post(f"/api/orgs/acme/items/{iss}/links", {"target_key": tkt, "link_type": "blocks"})
    assert r.status_code == 201
    assert r.json()["links"][0]["label"] == "blocks" and r.json()["links"][0]["item"]["key"] == tkt

    ticket = bob.get(f"/api/orgs/acme/items/{tkt}").json()
    assert ticket["links"][0]["label"] == "is blocked by" and ticket["links"][0]["direction"] == "incoming"
    assert ticket["open_linked_issues"] == [iss]

    # Both sides get an activity entry
    acts = bob.get(f"/api/orgs/acme/items/{tkt}/activity").json()
    assert any(a["action"] == "link_added" and a["new_value"] == f"is blocked by {iss}" for a in acts)


def test_link_rules(org):
    bob, dave = org["bob"], org["dave"]
    a, b = new(bob, "ticket"), new(bob, "issue")
    url = f"/api/orgs/acme/items/{a}/links"

    assert bob.post(url, {"target_key": a}).json()["code"] == "self_link"
    assert bob.post(url, {"target_key": b, "link_type": "causes"}).json()["code"] == "invalid_link_type"
    assert bob.post(url, {"target_key": "ISS-999"}).status_code == 404
    assert bob.post(url, {"target_key": b}).status_code == 201
    # One link per pair, in either direction -> no duplicates and no A-blocks-B + B-blocks-A
    r = bob.post(f"/api/orgs/acme/items/{b}/links", {"target_key": a, "link_type": "blocks"})
    assert r.status_code == 409 and r.json()["code"] == "already_linked"
    assert dave.post(url, {"target_key": b}).status_code == 403


def test_ticket_cannot_close_with_open_issues(org):
    bob = org["bob"]
    tkt, iss = new(bob, "ticket"), new(bob, "issue")
    bob.post(f"/api/orgs/acme/items/{tkt}/links", {"target_key": iss})
    turl, iurl = f"/api/orgs/acme/items/{tkt}", f"/api/orgs/acme/items/{iss}"

    r = bob.patch(turl, {"status": "resolved"})
    assert r.status_code == 409 and r.json()["code"] == "open_linked_issues" and iss in r.json()["detail"]

    # Finishing the issue notifies the ticket and unblocks it
    for s in ("in_progress", "done"):
        bob.patch(iurl, {"status": s})
    acts = bob.get(f"{turl}/activity").json()
    assert any(a["action"] == "linked_issue_done" and a["new_value"] == iss for a in acts)
    assert bob.patch(turl, {"status": "resolved"}).status_code == 200


def test_force_close_is_recorded(org):
    bob = org["bob"]
    tkt, iss = new(bob, "ticket"), new(bob, "issue")
    bob.post(f"/api/orgs/acme/items/{tkt}/links", {"target_key": iss})
    r = bob.patch(f"/api/orgs/acme/items/{tkt}?force=true", {"status": "closed"})
    assert r.status_code == 200 and r.json()["status"] == "closed"
    acts = bob.get(f"/api/orgs/acme/items/{tkt}/activity").json()
    assert any(a["action"] == "override" for a in acts)


def test_unlink_and_delete_cascade(org):
    alice, bob = org["alice"], org["bob"]
    tkt, iss = new(bob, "ticket"), new(bob, "issue")
    link_id = bob.post(f"/api/orgs/acme/items/{tkt}/links", {"target_key": iss}).json()["links"][0]["id"]
    assert bob.delete(f"/api/orgs/acme/links/{link_id}").status_code == 204
    assert bob.get(f"/api/orgs/acme/items/{tkt}").json()["links"] == []

    bob.post(f"/api/orgs/acme/items/{tkt}/links", {"target_key": iss})
    assert bob.delete(f"/api/orgs/acme/items/{iss}").status_code == 403  # admin only
    assert alice.delete(f"/api/orgs/acme/items/{iss}").status_code == 204
    assert bob.get(f"/api/orgs/acme/items/{tkt}").json()["links"] == []


def test_membership_changes_keep_ownership_consistent(org):
    alice, bob, carol = org["alice"], org["bob"], org["carol"]
    team = alice.post("/api/orgs/acme/teams", {"name": "Payments"}).json()
    for m in (bob, carol):
        alice.post(f"/api/orgs/acme/teams/{team['id']}/members", {"user_id": m.user["id"]})

    k1 = new(bob, "ticket", owner_id=bob.user["id"], team_id=team["id"])
    k2 = new(bob, "issue", owner_id=carol.user["id"])
    k3 = new(bob, "issue", owner_id=carol.user["id"], team_id=team["id"])
    get = lambda k: alice.get(f"/api/orgs/acme/items/{k}").json()  # noqa: E731

    # Leaving a team unassigns the member's items in that team only
    alice.delete(f"/api/orgs/acme/teams/{team['id']}/members/{carol.user['id']}")
    assert get(k3)["owner"] is None and get(k2)["owner"]["name"] == "Carol"

    # Demoting to viewer unassigns everything they own
    alice.patch(f"/api/orgs/acme/members/{carol.user['id']}", {"role": "viewer"})
    assert get(k2)["owner"] is None

    # Removing from the org unassigns and drops team membership
    alice.delete(f"/api/orgs/acme/members/{bob.user['id']}")
    assert get(k1)["owner"] is None
    teams = alice.get("/api/orgs/acme/teams").json()
    assert teams[0]["members"] == []

    # Deleting a team clears it from items
    alice.delete(f"/api/orgs/acme/teams/{team['id']}")
    assert get(k1)["team"] is None
