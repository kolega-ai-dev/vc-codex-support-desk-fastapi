from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from .database import Base, engine, settings
from .models import (
    APIKey,
    Attachment,
    AttachmentCategory,
    AuditLog,
    Category,
    CustomerOrg,
    Escalation,
    EscalationStatus,
    KBArticle,
    KBStatus,
    Notification,
    Priority,
    Queue,
    Role,
    SLA,
    Team,
    Ticket,
    TicketMessage,
    TicketStatus,
    User,
    WebhookEndpoint,
    due_dates_for,
    now_utc,
)
from .security import hash_password


DEMO_PASSWORD = "Password123!"


def reset_database() -> None:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    for path in Path(settings.upload_dir).glob("*"):
        if path.is_file():
            path.unlink()


def seed() -> None:
    reset_database()
    with Session(engine) as db:
        demo_hash = hash_password(DEMO_PASSWORD)
        teams = [
            Team(name="Platform Support", description="API, auth, and platform incidents"),
            Team(name="Billing Support", description="Invoices, subscriptions, and account changes"),
            Team(name="Success Operations", description="Customer workflow and how-to support"),
        ]
        db.add_all(teams)
        db.flush()
        queues = [Queue(name=f"{team.name} Queue", team_id=team.id) for team in teams]
        db.add_all(queues)
        categories = [
            Category(name="Login and Access", default_priority=Priority.high),
            Category(name="Billing Question", default_priority=Priority.normal),
            Category(name="Bug Report", default_priority=Priority.high),
            Category(name="Feature Request", default_priority=Priority.low),
            Category(name="Data Export", default_priority=Priority.normal),
        ]
        db.add_all(categories)
        slas = [
            SLA(name="Low priority SLA", priority=Priority.low, first_response_minutes=24 * 60, resolution_minutes=7 * 24 * 60),
            SLA(name="Normal priority SLA", priority=Priority.normal, first_response_minutes=8 * 60, resolution_minutes=3 * 24 * 60),
            SLA(name="High priority SLA", priority=Priority.high, first_response_minutes=2 * 60, resolution_minutes=24 * 60),
            SLA(name="Urgent priority SLA", priority=Priority.urgent, first_response_minutes=30, resolution_minutes=4 * 60),
        ]
        db.add_all(slas)
        db.flush()

        orgs = []
        for idx in range(10):
            org = CustomerOrg(
                name=f"Acme Client {idx + 1}",
                domain=f"client{idx + 1}.example.com",
                plan=["Starter", "Business", "Enterprise"][idx % 3],
                billing_contact=f"billing{idx + 1}@client{idx + 1}.example.com",
                pii_region=["US", "EU", "UK"][idx % 3],
            )
            orgs.append(org)
        db.add_all(orgs)
        db.flush()

        users: list[User] = [
            User(email="admin@supportdesk.example.com", full_name="Avery Admin", hashed_password=demo_hash, role=Role.support_admin, team_id=teams[0].id),
            User(email="agent@supportdesk.example.com", full_name="Sam Agent", hashed_password=demo_hash, role=Role.support_agent, team_id=teams[0].id),
            User(email="lead@supportdesk.example.com", full_name="Taylor Lead", hashed_password=demo_hash, role=Role.team_lead, team_id=teams[0].id),
            User(email="customer@supportdesk.example.com", full_name="Casey Customer", hashed_password=demo_hash, role=Role.customer_user, customer_org_id=orgs[0].id),
        ]
        for i in range(9):
            users.append(User(email=f"agent{i+2}@supportdesk.example.com", full_name=f"Support Agent {i+2}", hashed_password=demo_hash, role=Role.support_agent if i < 7 else Role.team_lead, team_id=teams[i % len(teams)].id))
        for org in orgs:
            for c in range(3):
                users.append(User(email=f"user{c+1}@{org.domain}", full_name=f"{org.name} Contact {c+1}", hashed_password=demo_hash, role=Role.customer_user, customer_org_id=org.id))
        db.add_all(users)
        db.flush()

        staff_by_team = {}
        for team in teams:
            staff_by_team[team.id] = [u for u in users if u.team_id == team.id and u.role in {Role.support_agent, Role.team_lead}]

        statuses = list(TicketStatus)
        priorities = list(Priority)
        tickets: list[Ticket] = []
        for i in range(70):
            org = orgs[i % len(orgs)]
            requester = next(u for u in users if u.customer_org_id == org.id)
            category = categories[i % len(categories)]
            priority = priorities[i % len(priorities)]
            sla = next(s for s in slas if s.priority == priority)
            team = teams[i % len(teams)]
            created = now_utc() - timedelta(hours=i * 5)
            first_due, resolution_due = due_dates_for(sla, created)
            if i % 9 == 0:
                resolution_due = now_utc() - timedelta(hours=2 + i)
            status = statuses[i % len(statuses)]
            if i % 9 == 0:
                status = TicketStatus.open
            assigned_pool = staff_by_team[team.id]
            ticket = Ticket(
                subject=f"{category.name} issue #{i + 1}",
                description=f"Customer reports a realistic support issue containing account context and mock PII reference CUST-{1000+i}.",
                status=status,
                priority=priority,
                customer_org_id=org.id,
                requester_id=requester.id,
                category_id=category.id,
                team_id=team.id,
                queue_id=queues[i % len(queues)].id,
                assigned_agent_id=assigned_pool[i % len(assigned_pool)].id if i % 3 else None,
                sla_id=sla.id,
                first_response_due_at=first_due,
                resolution_due_at=resolution_due,
                first_responded_at=created + timedelta(minutes=45) if i % 2 else None,
                resolved_at=created + timedelta(hours=12) if status in {TicketStatus.resolved, TicketStatus.closed} else None,
                created_at=created,
                updated_at=created + timedelta(hours=1),
            )
            tickets.append(ticket)
        db.add_all(tickets)
        db.flush()

        for i, ticket in enumerate(tickets):
            db.add(TicketMessage(ticket_id=ticket.id, author_id=ticket.requester_id, body=f"Initial customer context for ticket {ticket.id}.", is_internal=False, created_at=ticket.created_at))
            if i % 2 == 0:
                db.add(TicketMessage(ticket_id=ticket.id, author_id=users[1].id, body="Public support reply with troubleshooting steps.", is_internal=False, created_at=ticket.created_at + timedelta(hours=1)))
            if i % 3 == 0:
                db.add(TicketMessage(ticket_id=ticket.id, author_id=users[1].id, body="Internal note: customer has renewal risk and private account details.", is_internal=True, created_at=ticket.created_at + timedelta(hours=2)))

        for i, ticket in enumerate(tickets[:25]):
            filename = f"seed-{ticket.id}-{i}.txt"
            Path(settings.upload_dir, filename).write_text(f"Mock attachment for ticket {ticket.id}; contains synthetic support evidence only.\n", encoding="utf-8")
            db.add(
                Attachment(
                    ticket_id=ticket.id,
                    uploader_id=ticket.requester_id if i % 2 else users[1].id,
                    original_filename=f"support-evidence-{i+1}.txt",
                    stored_filename=filename,
                    content_type="text/plain",
                    category=[AttachmentCategory.screenshot, AttachmentCategory.log_file, AttachmentCategory.contract, AttachmentCategory.other][i % 4],
                    size_bytes=Path(settings.upload_dir, filename).stat().st_size,
                    is_internal=i % 5 == 0,
                    created_at=ticket.created_at + timedelta(minutes=20),
                )
            )

        for i, ticket in enumerate(tickets[:20]):
            ticket.status = TicketStatus.escalated if i % 2 else ticket.status
            db.add(
                Escalation(
                    ticket_id=ticket.id,
                    reason=f"SLA or customer-impact escalation reason with internal operational detail {i+1}.",
                    owner_id=users[2].id,
                    status=list(EscalationStatus)[i % len(EscalationStatus)],
                    resolution="Resolved by specialist review." if i % 5 == 3 else "",
                    created_by_id=users[1].id,
                    created_at=ticket.created_at + timedelta(hours=3),
                )
            )

        for i in range(20):
            db.add(
                KBArticle(
                    title=f"How to resolve support scenario {i + 1}",
                    body="Step-by-step article content for customers and support staff. Drafts may mention internal triage details.",
                    visibility="customer" if i % 4 else "internal",
                    status=[KBStatus.published, KBStatus.draft, KBStatus.in_review, KBStatus.archived][i % 4],
                    author_id=users[1].id,
                    reviewer_id=users[2].id if i % 4 == 0 else None,
                    created_at=now_utc() - timedelta(days=i),
                    updated_at=now_utc() - timedelta(days=i // 2),
                )
            )

        for i, ticket in enumerate(tickets[:50]):
            db.add(AuditLog(actor_id=users[i % len(users)].id, action="ticket_view", entity_type="ticket", entity_id=ticket.id, detail="Seeded access event"))
        db.add(Notification(user_id=users[1].id, title="Queue updated", body="New tickets are waiting in Platform Support."))
        db.add(WebhookEndpoint(name="Local ticket event mock", target_url="http://localhost/mock-webhook", event="ticket.updated", last_payload="{}"))
        db.add(APIKey(name="Seed integration key", key_hash=hash_password("sd_demo_integration_key"), created_by_id=users[0].id))
        db.commit()


if __name__ == "__main__":
    seed()
    print("Seeded Customer Support Desk.")
    print("Demo password for all demo accounts:", DEMO_PASSWORD)
