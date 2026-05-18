from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from .models import Attachment, Role, Ticket, User

STAFF_ROLES = {Role.support_admin, Role.support_agent, Role.team_lead}


def require_role(user: User, *roles: Role) -> None:
    if user.role not in roles:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")


def can_view_ticket(user: User, ticket: Ticket) -> bool:
    if user.role == Role.support_admin:
        return True
    if user.role == Role.customer_user:
        return user.customer_org_id == ticket.customer_org_id
    if user.role == Role.support_agent:
        return user.team_id == ticket.team_id or user.id == ticket.assigned_agent_id
    if user.role == Role.team_lead:
        return user.team_id == ticket.team_id
    return False


def can_work_ticket(user: User, ticket: Ticket) -> bool:
    if user.role == Role.support_admin:
        return True
    if user.role == Role.support_agent:
        return user.team_id == ticket.team_id
    if user.role == Role.team_lead:
        return user.team_id == ticket.team_id
    return False


def ensure_ticket_access(user: User, ticket: Ticket) -> None:
    if not can_view_ticket(user, ticket):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ticket not found")


def ensure_ticket_work(user: User, ticket: Ticket) -> None:
    if not can_work_ticket(user, ticket):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Cannot modify this ticket")


def ensure_attachment_access(db: Session, user: User, attachment_id: int) -> Attachment:
    attachment = db.get(Attachment, attachment_id)
    if not attachment:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attachment not found")
    ensure_ticket_access(user, attachment.ticket)
    if user.role == Role.customer_user and attachment.is_internal:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attachment not found")
    return attachment
