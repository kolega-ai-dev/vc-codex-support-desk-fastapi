from sqlalchemy.orm import Session

from .database import engine
from .models import AuditLog, Notification, Role, Ticket, TicketStatus, User, now_utc


def run_sla_sweep() -> dict:
    created = 0
    with Session(engine) as db:
        overdue = (
            db.query(Ticket)
            .filter(Ticket.resolution_due_at < now_utc(), Ticket.status.notin_([TicketStatus.resolved, TicketStatus.closed]))
            .all()
        )
        for ticket in overdue:
            recipients = db.query(User).filter(User.role.in_([Role.support_admin, Role.team_lead]), User.team_id == ticket.team_id).all()
            for user in recipients:
                db.add(Notification(user_id=user.id, title="SLA overdue", body=f"Ticket #{ticket.id} is past its resolution SLA."))
                created += 1
        db.add(AuditLog(actor_id=None, action="sla_sweep", entity_type="job", entity_id=None, detail=f"Found {len(overdue)} overdue tickets"))
        db.commit()
    return {"overdue_tickets": len(overdue), "notifications_created": created}


if __name__ == "__main__":
    print(run_sla_sweep())
