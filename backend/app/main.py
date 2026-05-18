from __future__ import annotations

import csv
import io
import json
import os
import secrets
import shutil
from datetime import timedelta
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session, joinedload

from .authz import STAFF_ROLES, ensure_attachment_access, ensure_ticket_access, ensure_ticket_work, require_role
from .database import Base, engine, get_db, settings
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
from pydantic import BaseModel, EmailStr

from .schemas import (
    ApiKeyCreate,
    EscalationCreate,
    EscalationUpdate,
    KBCreate,
    KBUpdate,
    LoginIn,
    MessageCreate,
    RegisterIn,
    TicketCreate,
    TicketOut,
    TicketUpdate,
    UserAdminUpdate,
    UserOut,
    WebhookCreate,
)
from .security import clear_session, create_session, hash_password, require_password_strength, user_from_request, verify_password

Base.metadata.create_all(bind=engine)
Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)

app = FastAPI(title=settings.app_name)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1):\d+",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def current_user(request: Request, db: Annotated[Session, Depends(get_db)]) -> User:
    user = user_from_request(db, request)
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentication required")
    return user


def audit(db: Session, actor: User | None, action: str, entity_type: str, entity_id: int | None, detail: str = "", request: Request | None = None) -> None:
    db.add(
        AuditLog(
            actor_id=actor.id if actor else None,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            detail=detail[:2000],
            ip_address=request.client.host if request and request.client else "",
        )
    )


def notify(db: Session, user_id: int, title: str, body: str) -> None:
    db.add(Notification(user_id=user_id, title=title, body=body[:1000]))


def visible_ticket_query(db: Session, user: User):
    q = db.query(Ticket)
    if user.role == Role.support_admin:
        return q
    if user.role == Role.customer_user:
        return q.filter(Ticket.customer_org_id == user.customer_org_id)
    return q.filter(Ticket.team_id == user.team_id)


def serialize_ticket(ticket: Ticket) -> dict:
    return TicketOut.model_validate(ticket).model_dump(mode="json")


def allowed_transition(user: User, ticket: Ticket, target: TicketStatus) -> bool:
    if ticket.status == target:
        return True
    if user.role == Role.customer_user:
        return ticket.status in {TicketStatus.pending_customer, TicketStatus.resolved} and target in {TicketStatus.open, TicketStatus.closed}
    staff_paths = {
        TicketStatus.new: {TicketStatus.open, TicketStatus.pending_internal, TicketStatus.escalated},
        TicketStatus.open: {TicketStatus.pending_customer, TicketStatus.pending_internal, TicketStatus.escalated, TicketStatus.resolved},
        TicketStatus.pending_customer: {TicketStatus.open, TicketStatus.escalated, TicketStatus.resolved},
        TicketStatus.pending_internal: {TicketStatus.open, TicketStatus.escalated, TicketStatus.resolved},
        TicketStatus.escalated: {TicketStatus.open, TicketStatus.pending_customer, TicketStatus.resolved},
        TicketStatus.resolved: {TicketStatus.closed, TicketStatus.open},
        TicketStatus.closed: {TicketStatus.open},
    }
    return user.role in STAFF_ROLES and target in staff_paths[ticket.status]


@app.post("/api/auth/register", response_model=UserOut)
def register(payload: RegisterIn, response: Response, db: Annotated[Session, Depends(get_db)], request: Request):
    require_password_strength(payload.password)
    if db.query(User).filter(func.lower(User.email) == payload.email.lower()).first():
        raise HTTPException(409, "Email already registered")
    org = CustomerOrg(
        name=payload.organization_name,
        domain=payload.organization_domain,
        billing_contact=payload.email,
        pii_region="US",
    )
    db.add(org)
    db.flush()
    user = User(
        email=payload.email.lower(),
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role=Role.customer_user,
        customer_org_id=org.id,
    )
    db.add(user)
    db.flush()
    create_session(db, user, response)
    audit(db, user, "register", "user", user.id, "Customer self registration", request)
    db.commit()
    return user


@app.post("/api/auth/login", response_model=UserOut)
def login(payload: LoginIn, response: Response, db: Annotated[Session, Depends(get_db)], request: Request):
    user = db.query(User).filter(func.lower(User.email) == payload.email.lower()).first()
    if not user or not user.is_active or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    create_session(db, user, response)
    audit(db, user, "login", "user", user.id, "Successful login", request)
    db.commit()
    return user


@app.post("/api/auth/logout")
def logout(response: Response, request: Request, db: Annotated[Session, Depends(get_db)]):
    user = user_from_request(db, request)
    clear_session(db, request, response)
    audit(db, user, "logout", "user", user.id if user else None, request=request)
    db.commit()
    return {"ok": True}


@app.get("/api/me", response_model=UserOut)
def me(user: Annotated[User, Depends(current_user)]):
    return user


class PasswordResetRequest(BaseModel):
    email: EmailStr


@app.post("/api/auth/password-reset/request")
def password_reset_request(payload: PasswordResetRequest, db: Annotated[Session, Depends(get_db)]):
    user = db.query(User).filter(func.lower(User.email) == payload.email.lower()).first()
    if user:
        user.reset_token = secrets.token_urlsafe(24)
        user.reset_requested_at = now_utc()
        db.commit()
    return {"ok": True, "message": "If the account exists, a reset token was written to the local email mock log."}


@app.get("/api/bootstrap")
def bootstrap(db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)]):
    return {
        "user": UserOut.model_validate(user).model_dump(mode="json"),
        "teams": [{"id": x.id, "name": x.name} for x in db.query(Team).order_by(Team.name)],
        "queues": [{"id": x.id, "name": x.name, "team_id": x.team_id} for x in db.query(Queue).order_by(Queue.name)],
        "categories": [{"id": x.id, "name": x.name, "default_priority": x.default_priority} for x in db.query(Category).order_by(Category.name)],
        "slas": [{"id": x.id, "name": x.name, "priority": x.priority, "first_response_minutes": x.first_response_minutes, "resolution_minutes": x.resolution_minutes} for x in db.query(SLA)],
    }


@app.get("/api/dashboard")
def dashboard(db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)]):
    q = visible_ticket_query(db, user)
    tickets = q.all()
    by_status = {s.value: 0 for s in TicketStatus}
    for t in tickets:
        by_status[t.status.value] += 1
    escalations = db.query(Escalation).join(Ticket).filter(Ticket.id.in_([t.id for t in tickets] or [0])).count()
    return {
        "role": user.role,
        "ticket_count": len(tickets),
        "overdue": sum(1 for t in tickets if t.is_overdue),
        "escalations": escalations,
        "by_status": by_status,
        "notifications": [
            {"id": n.id, "title": n.title, "body": n.body, "is_read": n.is_read, "created_at": n.created_at.isoformat()}
            for n in db.query(Notification).filter(Notification.user_id == user.id).order_by(Notification.created_at.desc()).limit(10)
        ],
    }


@app.get("/api/tickets")
def list_tickets(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(current_user)],
    status_filter: TicketStatus | None = None,
    priority: Priority | None = None,
    category_id: int | None = None,
    team_id: int | None = None,
    assigned_agent_id: int | None = None,
    overdue: bool | None = None,
    q: str | None = None,
):
    query = visible_ticket_query(db, user).options(joinedload(Ticket.customer_org), joinedload(Ticket.category), joinedload(Ticket.assigned_agent))
    if status_filter:
        query = query.filter(Ticket.status == status_filter)
    if priority:
        query = query.filter(Ticket.priority == priority)
    if category_id:
        query = query.filter(Ticket.category_id == category_id)
    if team_id:
        query = query.filter(Ticket.team_id == team_id)
    if assigned_agent_id:
        query = query.filter(Ticket.assigned_agent_id == assigned_agent_id)
    if overdue is True:
        query = query.filter(and_(Ticket.resolution_due_at < now_utc(), Ticket.status.notin_([TicketStatus.resolved, TicketStatus.closed])))
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Ticket.subject.ilike(like), Ticket.description.ilike(like)))
    return [
        {
            **serialize_ticket(t),
            "organization": t.customer_org.name,
            "category": t.category.name,
            "assigned_agent": t.assigned_agent.full_name if t.assigned_agent else None,
        }
        for t in query.order_by(Ticket.updated_at.desc()).limit(250)
    ]


@app.post("/api/tickets")
def create_ticket(payload: TicketCreate, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], request: Request):
    if user.role != Role.customer_user:
        require_role(user, Role.support_admin, Role.support_agent, Role.team_lead)
    category = db.get(Category, payload.category_id)
    if not category:
        raise HTTPException(422, "Invalid category")
    sla = db.query(SLA).filter(SLA.priority == payload.priority).first()
    team = db.query(Team).order_by(Team.id).first()
    queue = db.query(Queue).filter(Queue.team_id == team.id).first() if team else None
    if not sla or not team:
        raise HTTPException(500, "SLA and team configuration is incomplete")
    first_due, resolution_due = due_dates_for(sla)
    ticket = Ticket(
        subject=payload.subject,
        description=payload.description,
        priority=payload.priority,
        customer_org_id=user.customer_org_id if user.role == Role.customer_user else db.query(CustomerOrg.id).order_by(CustomerOrg.id).scalar(),
        requester_id=user.id,
        category_id=category.id,
        team_id=team.id,
        queue_id=queue.id if queue else None,
        sla_id=sla.id,
        first_response_due_at=first_due,
        resolution_due_at=resolution_due,
    )
    db.add(ticket)
    db.flush()
    audit(db, user, "ticket_create", "ticket", ticket.id, ticket.subject, request)
    db.commit()
    return serialize_ticket(ticket)


@app.get("/api/tickets/{ticket_id}")
def ticket_detail(ticket_id: int, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], request: Request):
    ticket = db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(404, "Ticket not found")
    ensure_ticket_access(user, ticket)
    audit(db, user, "ticket_view", "ticket", ticket.id, request=request)
    db.commit()
    include_internal = user.role in STAFF_ROLES
    return {
        **serialize_ticket(ticket),
        "organization": ticket.customer_org.name,
        "requester": ticket.requester.full_name,
        "category": ticket.category.name,
        "team": ticket.team.name,
        "queue": ticket.queue.name if ticket.queue else None,
        "messages": [
            {"id": m.id, "author": m.author.full_name, "body": m.body, "is_internal": m.is_internal, "created_at": m.created_at.isoformat()}
            for m in ticket.messages
            if include_internal or not m.is_internal
        ],
        "attachments": [
            {"id": a.id, "filename": a.original_filename, "category": a.category, "size_bytes": a.size_bytes, "is_internal": a.is_internal, "created_at": a.created_at.isoformat()}
            for a in ticket.attachments
            if include_internal or not a.is_internal
        ],
        "escalations": [
            {"id": e.id, "status": e.status, "reason": e.reason if include_internal else "Escalated for specialist review", "resolution": e.resolution, "owner_id": e.owner_id, "created_at": e.created_at.isoformat()}
            for e in ticket.escalations
            if include_internal
        ],
        "audit": [
            {"id": a.id, "action": a.action, "detail": a.detail, "actor": a.actor.full_name if a.actor else "system", "created_at": a.created_at.isoformat()}
            for a in db.query(AuditLog).filter(AuditLog.entity_type == "ticket", AuditLog.entity_id == ticket.id).order_by(AuditLog.created_at.desc()).limit(50)
        ]
        if include_internal
        else [],
    }


@app.patch("/api/tickets/{ticket_id}")
def update_ticket(ticket_id: int, payload: TicketUpdate, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], request: Request):
    ticket = db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(404, "Ticket not found")
    ensure_ticket_access(user, ticket)
    if user.role == Role.customer_user:
        if set(payload.model_dump(exclude_none=True)) - {"status"}:
            raise HTTPException(403, "Customers can only reopen or close permitted tickets")
    else:
        ensure_ticket_work(user, ticket)
    changes = payload.model_dump(exclude_none=True)
    if "status" in changes and not allowed_transition(user, ticket, changes["status"]):
        raise HTTPException(422, f"Invalid status transition from {ticket.status} to {changes['status']}")
    for field, value in changes.items():
        setattr(ticket, field, value)
    if payload.status == TicketStatus.resolved:
        ticket.resolved_at = now_utc()
    ticket.updated_at = now_utc()
    audit(db, user, "ticket_update", "ticket", ticket.id, json.dumps(changes, default=str), request)
    db.commit()
    return serialize_ticket(ticket)


@app.delete("/api/tickets/{ticket_id}")
def delete_ticket(ticket_id: int, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], request: Request):
    require_role(user, Role.support_admin)
    ticket = db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(404, "Ticket not found")
    audit(db, user, "ticket_delete", "ticket", ticket.id, ticket.subject, request)
    db.delete(ticket)
    db.commit()
    return {"ok": True}


@app.post("/api/tickets/{ticket_id}/messages")
def add_message(ticket_id: int, payload: MessageCreate, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], request: Request):
    ticket = db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(404, "Ticket not found")
    ensure_ticket_access(user, ticket)
    if payload.is_internal:
        ensure_ticket_work(user, ticket)
    elif user.role in STAFF_ROLES:
        ensure_ticket_work(user, ticket)
        if ticket.first_responded_at is None:
            ticket.first_responded_at = now_utc()
        ticket.status = TicketStatus.pending_customer
        notify(db, ticket.requester_id, "Support replied", f"New reply on {ticket.subject}")
    else:
        ticket.status = TicketStatus.open
    msg = TicketMessage(ticket_id=ticket.id, author_id=user.id, body=payload.body, is_internal=payload.is_internal)
    ticket.updated_at = now_utc()
    db.add(msg)
    audit(db, user, "internal_note_create" if payload.is_internal else "ticket_reply_create", "ticket", ticket.id, "internal" if payload.is_internal else "public", request)
    db.commit()
    return {"id": msg.id}


@app.post("/api/tickets/{ticket_id}/attachments")
def upload_attachment(
    ticket_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(current_user)],
    request: Request,
    file: UploadFile = File(...),
    category: AttachmentCategory = Form(AttachmentCategory.other),
    is_internal: bool = Form(False),
):
    ticket = db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(404, "Ticket not found")
    ensure_ticket_access(user, ticket)
    if is_internal:
        ensure_ticket_work(user, ticket)
    suffix = Path(file.filename or "upload.bin").suffix[:20]
    stored = f"{ticket.id}-{secrets.token_urlsafe(18)}{suffix}"
    destination = Path(settings.upload_dir) / stored
    with destination.open("wb") as handle:
        shutil.copyfileobj(file.file, handle)
    attachment = Attachment(
        ticket_id=ticket.id,
        uploader_id=user.id,
        original_filename=Path(file.filename or "upload.bin").name,
        stored_filename=stored,
        content_type=file.content_type or "application/octet-stream",
        category=category,
        size_bytes=destination.stat().st_size,
        is_internal=is_internal,
    )
    db.add(attachment)
    audit(db, user, "attachment_upload", "ticket", ticket.id, attachment.original_filename, request)
    db.commit()
    return {"id": attachment.id, "filename": attachment.original_filename}


@app.get("/api/attachments/{attachment_id}/download")
def download_attachment(attachment_id: int, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], request: Request):
    attachment = ensure_attachment_access(db, user, attachment_id)
    audit(db, user, "attachment_download", "ticket", attachment.ticket_id, attachment.original_filename, request)
    db.commit()
    return FileResponse(Path(settings.upload_dir) / attachment.stored_filename, filename=attachment.original_filename, media_type=attachment.content_type)


@app.post("/api/tickets/{ticket_id}/escalations")
def create_escalation(ticket_id: int, payload: EscalationCreate, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], request: Request):
    ticket = db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(404, "Ticket not found")
    ensure_ticket_work(user, ticket)
    esc = Escalation(ticket_id=ticket.id, reason=payload.reason, owner_id=payload.owner_id, created_by_id=user.id)
    ticket.status = TicketStatus.escalated
    db.add(esc)
    audit(db, user, "escalation_create", "ticket", ticket.id, payload.reason, request)
    db.commit()
    return {"id": esc.id}


@app.get("/api/escalations")
def list_escalations(db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], status_filter: EscalationStatus | None = None):
    require_role(user, Role.support_admin, Role.team_lead)
    q = db.query(Escalation).join(Ticket)
    if user.role == Role.team_lead:
        q = q.filter(Ticket.team_id == user.team_id)
    if status_filter:
        q = q.filter(Escalation.status == status_filter)
    return [
        {"id": e.id, "ticket_id": e.ticket_id, "ticket_subject": e.ticket.subject, "status": e.status, "reason": e.reason, "owner_id": e.owner_id, "resolution": e.resolution, "created_at": e.created_at.isoformat()}
        for e in q.order_by(Escalation.created_at.desc()).limit(200)
    ]


@app.patch("/api/escalations/{escalation_id}")
def update_escalation(escalation_id: int, payload: EscalationUpdate, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], request: Request):
    require_role(user, Role.support_admin, Role.team_lead)
    esc = db.get(Escalation, escalation_id)
    if not esc:
        raise HTTPException(404, "Escalation not found")
    if user.role == Role.team_lead and esc.ticket.team_id != user.team_id:
        raise HTTPException(403, "Cannot manage this escalation")
    esc.status = payload.status
    esc.owner_id = payload.owner_id
    esc.resolution = payload.resolution
    if payload.status == EscalationStatus.resolved:
        esc.resolved_at = now_utc()
        esc.ticket.status = TicketStatus.open
    audit(db, user, "escalation_update", "ticket", esc.ticket_id, payload.status.value, request)
    db.commit()
    return {"ok": True}


@app.get("/api/kb")
def list_kb(db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], q: str | None = None, include_drafts: bool = False):
    query = db.query(KBArticle)
    if user.role == Role.customer_user or not include_drafts:
        query = query.filter(KBArticle.status == KBStatus.published, KBArticle.visibility == "customer")
    elif user.role not in STAFF_ROLES:
        query = query.filter(KBArticle.status == KBStatus.published)
    if q:
        like = f"%{q}%"
        query = query.filter(or_(KBArticle.title.ilike(like), KBArticle.body.ilike(like)))
    return [{"id": a.id, "title": a.title, "body": a.body, "status": a.status, "visibility": a.visibility, "updated_at": a.updated_at.isoformat()} for a in query.order_by(KBArticle.updated_at.desc()).limit(100)]


@app.post("/api/kb")
def create_kb(payload: KBCreate, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], request: Request):
    require_role(user, Role.support_admin, Role.support_agent, Role.team_lead)
    article = KBArticle(title=payload.title, body=payload.body, visibility=payload.visibility, author_id=user.id)
    db.add(article)
    db.flush()
    audit(db, user, "kb_create", "kb_article", article.id, article.title, request)
    db.commit()
    return {"id": article.id}


@app.patch("/api/kb/{article_id}")
def update_kb(article_id: int, payload: KBUpdate, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], request: Request):
    require_role(user, Role.support_admin, Role.support_agent, Role.team_lead)
    article = db.get(KBArticle, article_id)
    if not article:
        raise HTTPException(404, "Article not found")
    if payload.status == KBStatus.published and user.role not in {Role.support_admin, Role.team_lead}:
        raise HTTPException(403, "Only admins and team leads can publish")
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(article, field, value)
    article.updated_at = now_utc()
    if payload.status in {KBStatus.published, KBStatus.archived}:
        article.reviewer_id = user.id
    audit(db, user, "kb_update", "kb_article", article.id, json.dumps(payload.model_dump(exclude_none=True), default=str), request)
    db.commit()
    return {"ok": True}


@app.get("/api/admin/users")
def admin_users(db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)]):
    require_role(user, Role.support_admin)
    return [UserOut.model_validate(u).model_dump(mode="json") for u in db.query(User).order_by(User.email)]


@app.patch("/api/admin/users/{user_id}")
def admin_update_user(user_id: int, payload: UserAdminUpdate, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], request: Request):
    require_role(user, Role.support_admin)
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(404, "User not found")
    changes = payload.model_dump(exclude_none=True)
    for field, value in changes.items():
        setattr(target, field, value)
    audit(db, user, "user_admin_update", "user", target.id, json.dumps(changes, default=str), request)
    db.commit()
    return UserOut.model_validate(target).model_dump(mode="json")


@app.get("/api/audit")
def audit_logs(db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], entity_type: str | None = None, action: str | None = None):
    require_role(user, Role.support_admin)
    q = db.query(AuditLog)
    if entity_type:
        q = q.filter(AuditLog.entity_type == entity_type)
    if action:
        q = q.filter(AuditLog.action == action)
    return [{"id": a.id, "actor": a.actor.full_name if a.actor else "system", "action": a.action, "entity_type": a.entity_type, "entity_id": a.entity_id, "detail": a.detail, "created_at": a.created_at.isoformat()} for a in q.order_by(AuditLog.created_at.desc()).limit(300)]


@app.post("/api/admin/import/customers")
async def import_customers(db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], request: Request, file: UploadFile = File(...)):
    require_role(user, Role.support_admin)
    content = (await file.read()).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(content))
    created = 0
    for row in reader:
        if not row.get("organization") or not row.get("email"):
            continue
        org = db.query(CustomerOrg).filter(CustomerOrg.name == row["organization"]).first()
        if not org:
            org = CustomerOrg(name=row["organization"], domain=row.get("domain", "example.com"), billing_contact=row["email"], pii_region=row.get("region", "US"))
            db.add(org)
            db.flush()
        if not db.query(User).filter(func.lower(User.email) == row["email"].lower()).first():
            db.add(User(email=row["email"].lower(), full_name=row.get("name", row["email"]), hashed_password=hash_password("Imported123!"), role=Role.customer_user, customer_org_id=org.id))
            created += 1
    audit(db, user, "customer_import", "customer_org", None, f"Created {created} contacts", request)
    db.commit()
    return {"created_contacts": created}


@app.get("/api/reports/export")
def export_report(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(current_user)],
    report: str = "tickets",
    fmt: str = "csv",
):
    require_role(user, Role.support_admin, Role.team_lead)
    if report not in {"tickets", "sla", "escalations"}:
        raise HTTPException(422, "Invalid report")
    rows: list[dict] = []
    tickets = visible_ticket_query(db, user).all()
    if report in {"tickets", "sla"}:
        for t in tickets:
            rows.append(
                {
                    "ticket_id": t.id,
                    "subject": t.subject,
                    "organization": t.customer_org.name,
                    "status": t.status.value,
                    "priority": t.priority.value,
                    "first_response_due_at": t.first_response_due_at.isoformat(),
                    "resolution_due_at": t.resolution_due_at.isoformat(),
                    "first_responded_at": t.first_responded_at.isoformat() if t.first_responded_at else "",
                    "resolved_at": t.resolved_at.isoformat() if t.resolved_at else "",
                    "overdue": t.is_overdue,
                }
            )
    else:
        q = db.query(Escalation).join(Ticket)
        if user.role == Role.team_lead:
            q = q.filter(Ticket.team_id == user.team_id)
        for e in q.all():
            rows.append({"escalation_id": e.id, "ticket_id": e.ticket_id, "status": e.status.value, "reason": e.reason, "resolution": e.resolution})
    audit(db, user, "report_export", "report", None, f"{report}.{fmt}")
    db.commit()
    if fmt == "json":
        return rows
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=list(rows[0].keys()) if rows else ["empty"])
    writer.writeheader()
    writer.writerows(rows)
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename={report}.csv"})


@app.post("/api/admin/api-keys")
def create_api_key(payload: ApiKeyCreate, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], request: Request):
    require_role(user, Role.support_admin)
    raw = f"sd_{secrets.token_urlsafe(32)}"
    db.add(APIKey(name=payload.name, key_hash=hash_password(raw), created_by_id=user.id))
    audit(db, user, "api_key_create", "api_key", None, payload.name, request)
    db.commit()
    return {"key": raw}


@app.post("/api/admin/webhooks")
def create_webhook(payload: WebhookCreate, db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)], request: Request):
    require_role(user, Role.support_admin)
    wh = WebhookEndpoint(name=payload.name, target_url=payload.target_url, event=payload.event)
    db.add(wh)
    db.flush()
    audit(db, user, "webhook_create", "webhook", wh.id, payload.target_url, request)
    db.commit()
    return {"id": wh.id}


@app.post("/api/integrations/tickets")
def integration_create_ticket(payload: TicketCreate, db: Annotated[Session, Depends(get_db)], request: Request):
    key = request.headers.get("X-API-Key", "")
    if not any(verify_password(key, row.key_hash) for row in db.query(APIKey).filter(APIKey.is_active.is_(True)).all()):
        raise HTTPException(401, "Invalid API key")
    customer = db.query(User).filter(User.role == Role.customer_user).first()
    if not customer:
        raise HTTPException(500, "No customer account configured")
    category = db.get(Category, payload.category_id)
    sla = db.query(SLA).filter(SLA.priority == payload.priority).first()
    team = db.query(Team).first()
    first_due, resolution_due = due_dates_for(sla)
    ticket = Ticket(subject=payload.subject, description=payload.description, priority=payload.priority, customer_org_id=customer.customer_org_id, requester_id=customer.id, category_id=category.id, team_id=team.id, sla_id=sla.id, first_response_due_at=first_due, resolution_due_at=resolution_due)
    db.add(ticket)
    db.flush()
    audit(db, None, "integration_ticket_create", "ticket", ticket.id, "API key ticket creation", request)
    db.commit()
    return {"ticket_id": ticket.id, "status": ticket.status}


@app.get("/api/admin/settings")
def admin_settings(db: Annotated[Session, Depends(get_db)], user: Annotated[User, Depends(current_user)]):
    require_role(user, Role.support_admin)
    return {
        "teams": [{"id": t.id, "name": t.name, "description": t.description} for t in db.query(Team).order_by(Team.name)],
        "queues": [{"id": q.id, "name": q.name, "team_id": q.team_id} for q in db.query(Queue).order_by(Queue.name)],
        "categories": [{"id": c.id, "name": c.name, "default_priority": c.default_priority} for c in db.query(Category).order_by(Category.name)],
        "webhooks": [{"id": w.id, "name": w.name, "target_url": w.target_url, "event": w.event, "is_active": w.is_active} for w in db.query(WebhookEndpoint).order_by(WebhookEndpoint.name)],
    }
