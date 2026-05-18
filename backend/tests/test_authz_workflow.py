import os
import sys
from pathlib import Path

os.environ["SUPPORT_DESK_DATABASE_URL"] = "sqlite:///./test_supportdesk.db"
os.environ["SUPPORT_DESK_UPLOAD_DIR"] = "test_uploads"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from app.main import app
from app.seed import seed


def login(client, email):
    response = client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
    assert response.status_code == 200, response.text
    return response


def test_customer_scope_and_internal_notes_are_enforced():
    seed()
    admin = TestClient(app)
    login(admin, "admin@supportdesk.example.com")
    all_tickets = admin.get("/api/tickets").json()
    other = next(t for t in all_tickets if t["customer_org_id"] != 1)

    customer = TestClient(app)
    login(customer, "customer@supportdesk.example.com")
    assert customer.get(f"/api/tickets/{other['id']}").status_code == 404

    own = next(t for t in customer.get("/api/tickets").json() if t["customer_org_id"] == 1)
    detail = customer.get(f"/api/tickets/{own['id']}").json()
    assert all(not m["is_internal"] for m in detail["messages"])
    assert detail["audit"] == []


def test_agent_workflow_internal_note_reply_escalation():
    seed()
    client = TestClient(app)
    login(client, "agent@supportdesk.example.com")
    ticket = client.get("/api/tickets").json()[0]
    assert client.post(f"/api/tickets/{ticket['id']}/messages", json={"body": "Internal private triage note", "is_internal": True}).status_code == 200
    assert client.post(f"/api/tickets/{ticket['id']}/messages", json={"body": "Public customer reply", "is_internal": False}).status_code == 200
    assert client.post(f"/api/tickets/{ticket['id']}/escalations", json={"reason": "Needs lead review due to SLA risk"}).status_code == 200
    detail = client.get(f"/api/tickets/{ticket['id']}").json()
    assert any(m["is_internal"] for m in detail["messages"])
    assert detail["status"] == "escalated"


def test_agent_cannot_publish_kb_but_lead_can():
    seed()
    agent = TestClient(app)
    login(agent, "agent@supportdesk.example.com")
    article_id = agent.post("/api/kb", json={"title": "Draft article", "body": "Long enough support article body for review."}).json()["id"]
    assert agent.patch(f"/api/kb/{article_id}", json={"status": "published"}).status_code == 403
    lead = TestClient(app)
    login(lead, "lead@supportdesk.example.com")
    assert lead.patch(f"/api/kb/{article_id}", json={"status": "published"}).status_code == 200
