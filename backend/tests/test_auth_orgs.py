def test_register_login_me(client, signup):
    alice = signup("Alice")
    assert alice.get("/api/auth/me").json()["email"] == "alice@example.com"

    r = client.post("/api/auth/login", json={"email": "ALICE@example.com", "password": "password123"})
    assert r.status_code == 200
    r = client.post("/api/auth/login", json={"email": "alice@example.com", "password": "wrong-pass"})
    assert r.status_code == 401 and r.json()["code"] == "bad_credentials"

    r = client.post("/api/auth/register", json={"email": "alice@example.com", "name": "A", "password": "password123"})
    assert r.status_code == 409


def test_requires_auth(client):
    assert client.get("/api/orgs").status_code == 401


def test_create_org_auto_slug_and_role(signup):
    alice = signup("Alice")
    r1 = alice.post("/api/orgs", {"name": "Acme Inc"})
    r2 = alice.post("/api/orgs", {"name": "Acme Inc"})
    assert r1.json()["slug"] == "acme-inc" and r2.json()["slug"] == "acme-inc-2"
    assert r1.json()["role"] == "admin"
    assert {o["slug"] for o in alice.get("/api/orgs").json()} == {"acme-inc", "acme-inc-2"}


def test_tenant_isolation(org, signup):
    """Someone outside the org can't see it, its items, or link into it."""
    mallory = signup("Mallory")
    mallory.post("/api/orgs", {"name": "Evil Corp", "slug": "evil"})
    org["alice"].post("/api/orgs/acme/items", {"type": "ticket", "title": "Secret"})

    assert mallory.get("/api/orgs/acme").status_code == 404
    assert mallory.get("/api/orgs/acme/items").status_code == 404
    assert mallory.get("/api/orgs/acme/items/TKT-1").status_code == 404

    # Same key in another org is a different item; cross-org linking is impossible.
    mallory.post("/api/orgs/evil/items", {"type": "issue", "title": "Mine"})
    r = mallory.post("/api/orgs/evil/items/ISS-1/links", {"target_key": "TKT-1"})
    assert r.status_code == 404


def test_member_management_rules(org):
    alice, bob = org["alice"], org["bob"]
    # Non-admins can't add members
    assert bob.post("/api/orgs/acme/members", {"email": "dave@example.com"}).status_code == 403
    # Unknown email
    r = alice.post("/api/orgs/acme/members", {"email": "nobody@example.com"})
    assert r.status_code == 404 and r.json()["code"] == "user_not_found"
    # Last admin can't be demoted or removed
    alice_id = alice.user["id"]
    assert alice.patch(f"/api/orgs/acme/members/{alice_id}", {"role": "agent"}).json()["code"] == "last_admin"
    assert alice.delete(f"/api/orgs/acme/members/{alice_id}").json()["code"] == "last_admin"
    # Members can leave
    assert bob.delete(f"/api/orgs/acme/members/{bob.user['id']}").status_code == 204
    assert bob.get("/api/orgs/acme").status_code == 404


def test_viewer_is_read_only(org):
    dave = org["dave"]
    assert dave.get("/api/orgs/acme/items").status_code == 200
    r = dave.post("/api/orgs/acme/items", {"type": "ticket", "title": "Nope"})
    assert r.status_code == 403 and r.json()["code"] == "forbidden"
