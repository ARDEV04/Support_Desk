"""Load demo data through the real API, so every rule and activity entry applies.

    python -m app.seed            # idempotent: skips if the demo users exist
"""

from fastapi.testclient import TestClient

from .main import app

PASSWORD = "password123"
PEOPLE = [
    ("Asha Rao", "asha@acme.example.com", "admin"),
    ("Vikram Shah", "vikram@acme.example.com", "agent"),
    ("Meera Iyer", "meera@acme.example.com", "agent"),
    ("Rohan Das", "rohan@acme.example.com", "agent"),
    ("Neha Kapoor", "neha@acme.example.com", "viewer"),
    ("Priya Nair", "priya@initech.example.com", "customer"),
    ("Karan Mehta", "karan@globex.example.com", "customer"),
]
COMPANIES = {"priya@initech.example.com": "Initech", "karan@globex.example.com": "Globex"}


def main() -> None:
    c = TestClient(app)
    tokens = {}
    for name, email, _ in PEOPLE:
        r = c.post("/api/auth/register", json={"email": email, "name": name, "password": PASSWORD})
        if r.status_code == 409:
            print("Demo data already present, skipping.")
            return
        r.raise_for_status()
        tokens[email] = (r.json()["access_token"], r.json()["user"]["id"])

    def as_(email):
        h = {"Authorization": f"Bearer {tokens[email][0]}"}

        def call(method, url, json=None):
            r = c.request(method, f"/api/orgs/acme{url}", json=json, headers=h)
            r.raise_for_status()
            return r.json() if r.content else None

        return call

    uid = {email: tokens[email][1] for email in tokens}
    asha = as_("asha@acme.example.com")
    c.post("/api/orgs", json={"name": "Acme Cloud", "slug": "acme"},
           headers={"Authorization": f"Bearer {tokens['asha@acme.example.com'][0]}"}).raise_for_status()
    for _, email, role in PEOPLE[1:]:
        asha("POST", "/members", {"email": email, "role": role, "company": COMPANIES.get(email)})

    payments = asha("POST", "/teams", {"name": "Payments", "description": "Billing, refunds and invoices"})
    platform = asha("POST", "/teams", {"name": "Platform", "description": "Auth, infra and APIs"})
    for email in ("vikram@acme.example.com", "meera@acme.example.com"):
        asha("POST", f"/teams/{payments['id']}/members", {"user_id": uid[email]})
    for email in ("rohan@acme.example.com", "meera@acme.example.com"):
        asha("POST", f"/teams/{platform['id']}/members", {"user_id": uid[email]})

    vikram, meera, rohan = as_("vikram@acme.example.com"), as_("meera@acme.example.com"), as_("rohan@acme.example.com")
    P, PL = payments["id"], platform["id"]

    t1 = vikram("POST", "/items", {"type": "ticket", "title": "Customer charged twice for annual plan",
                                   "description": "Two identical charges on 14 Dec. Customer wants a refund.",
                                   "priority": "urgent", "customer": "Initech", "team_id": P,
                                   "owner_id": uid["vikram@acme.example.com"]})["key"]
    t2 = meera("POST", "/items", {"type": "ticket", "title": "Invoice PDF shows wrong GST number",
                                  "priority": "high", "customer": "Globex", "team_id": P})["key"]
    t3 = rohan("POST", "/items", {"type": "ticket", "title": "SSO login loops back to sign-in page",
                                  "description": "Happens only with Okta, since yesterday's release.",
                                  "priority": "urgent", "customer": "Umbrella Corp", "team_id": PL,
                                  "owner_id": uid["rohan@acme.example.com"]})["key"]
    t4 = rohan("POST", "/items", {"type": "ticket", "title": "How do I export audit logs?",
                                  "priority": "low", "customer": "Hooli"})["key"]
    t5 = meera("POST", "/items", {"type": "ticket", "title": "SSO users see blank dashboard after login",
                                  "priority": "high", "customer": "Stark Industries", "team_id": PL})["key"]

    i1 = vikram("POST", "/items", {"type": "issue", "title": "Payment webhook retried without idempotency key",
                                   "priority": "urgent", "team_id": P, "owner_id": uid["meera@acme.example.com"]})["key"]
    i2 = rohan("POST", "/items", {"type": "issue", "title": "OIDC callback drops state param behind proxy",
                                  "priority": "urgent", "team_id": PL, "owner_id": uid["rohan@acme.example.com"]})["key"]
    i3 = meera("POST", "/items", {"type": "issue", "title": "GST number read from stale tenant cache",
                                  "priority": "medium", "team_id": P})["key"]
    i4 = rohan("POST", "/items", {"type": "issue", "title": "Add audit-log CSV export to settings",
                                  "priority": "low", "team_id": PL})["key"]

    vikram("POST", f"/items/{i1}/links", {"target_key": t1, "link_type": "blocks"})
    rohan("POST", f"/items/{i2}/links", {"target_key": t3, "link_type": "blocks"})
    rohan("POST", f"/items/{i2}/links", {"target_key": t5, "link_type": "relates_to"})
    meera("POST", f"/items/{t5}/links", {"target_key": t3, "link_type": "duplicates"})
    meera("POST", f"/items/{i3}/links", {"target_key": t2, "link_type": "blocks"})
    rohan("POST", f"/items/{t4}/links", {"target_key": i4, "link_type": "relates_to"})

    vikram("PATCH", f"/items/{t1}", {"status": "in_progress"})
    meera("PATCH", f"/items/{i1}", {"status": "in_progress"})
    rohan("PATCH", f"/items/{i2}", {"status": "in_progress"})
    rohan("PATCH", f"/items/{i2}", {"status": "in_review"})
    rohan("PATCH", f"/items/{t3}", {"status": "awaiting_customer"})
    meera("PATCH", f"/items/{i3}", {"status": "todo"})
    for s in ("in_progress", "done"):
        meera("PATCH", f"/items/{i3}", {"status": s})
    meera("PATCH", f"/items/{t2}", {"owner_id": uid["meera@acme.example.com"], "status": "resolved"})

    vikram("POST", f"/items/{t1}/comments", {"body": "Confirmed in Stripe: duplicate charge from a webhook retry."})
    meera("POST", f"/items/{i1}/comments", {"body": "Fix: dedupe on event id before creating the charge."})
    rohan("POST", f"/items/{t3}/comments", {"body": "Asked the customer for a HAR file to confirm the redirect."})

    # Customers raise requests through the portal; an agent replies and waits on one of them.
    priya, karan = as_("priya@initech.example.com"), as_("karan@globex.example.com")
    p1 = priya("POST", "/portal/tickets", {"title": "Bulk invoice export times out", "priority": "high",
                                           "description": "Exporting more than 500 invoices fails after 30 seconds."})["key"]
    k1 = karan("POST", "/portal/tickets", {"title": "Need SAML SSO for our new subsidiary", "priority": "medium"})["key"]
    vikram("POST", f"/items/{p1}/comments", {"body": "Thanks Priya, which date range were you exporting?"})
    vikram("POST", f"/items/{p1}/comments", {"body": "Likely the PDF worker queue again.", "internal": True})
    vikram("PATCH", f"/items/{p1}", {"status": "awaiting_customer", "owner_id": uid["vikram@acme.example.com"], "team_id": P})

    # Age some tickets so the SLA views have breaches and near-misses to show.
    _backdate({t3: 5, t5: 3.6, k1: 7.2, t4: 30})

    print("Demo data loaded. Sign in as asha@acme.example.com (admin) with password", PASSWORD)


def _backdate(hours_by_key: dict[str, float]) -> None:
    from datetime import timedelta

    from sqlalchemy import select

    from . import domain
    from .database import SessionLocal
    from .models import Activity, WorkItem, utcnow

    with SessionLocal() as db:
        org_items = db.scalars(select(WorkItem)).unique().all()
        for item in org_items:
            hours = hours_by_key.get(item.key)
            if hours is None or item.type != "ticket":
                continue
            shift = timedelta(hours=hours)
            item.created_at = utcnow() - shift
            for a in db.scalars(select(Activity).where(Activity.work_item_id == item.id, Activity.action == "created")):
                a.created_at = item.created_at
        db.commit()
    _ = domain


if __name__ == "__main__":
    main()
