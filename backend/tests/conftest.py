import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db, make_engine
from app.main import app

# TEST_DATABASE_URL lets CI run the same suite against Postgres.
TEST_DB = os.getenv("TEST_DATABASE_URL", "sqlite://")


@pytest.fixture()
def client():
    kwargs = {"poolclass": StaticPool} if TEST_DB.startswith("sqlite") else {}
    engine = make_engine(TEST_DB, **kwargs)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False)

    def override():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()


class Api:
    """Small helper: one signed-in user talking to the API."""

    def __init__(self, client: TestClient, token: str, user: dict):
        self.c, self.user = client, user
        self.h = {"Authorization": f"Bearer {token}"}

    def get(self, url, **kw):
        return self.c.get(url, headers=self.h, **kw)

    def post(self, url, json=None, **kw):
        return self.c.post(url, json=json, headers=self.h, **kw)

    def patch(self, url, json=None, **kw):
        return self.c.patch(url, json=json, headers=self.h, **kw)

    def delete(self, url, **kw):
        return self.c.delete(url, headers=self.h, **kw)


@pytest.fixture()
def signup(client):
    def _signup(name: str) -> Api:
        email = f"{name.lower()}@example.com"
        r = client.post("/api/auth/register", json={"email": email, "name": name, "password": "password123"})
        assert r.status_code == 201, r.text
        body = r.json()
        return Api(client, body["access_token"], body["user"])

    return _signup


@pytest.fixture()
def org(signup):
    """An org 'acme' with admin Alice, agents Bob and Carol, viewer Dave."""
    alice, bob, carol, dave = (signup(n) for n in ("Alice", "Bob", "Carol", "Dave"))
    assert alice.post("/api/orgs", {"name": "Acme Support", "slug": "acme"}).status_code == 201
    for who, role in ((bob, "agent"), (carol, "agent"), (dave, "viewer")):
        r = alice.post("/api/orgs/acme/members", {"email": who.user["email"], "role": role})
        assert r.status_code == 201, r.text
    return {"alice": alice, "bob": bob, "carol": carol, "dave": dave}
