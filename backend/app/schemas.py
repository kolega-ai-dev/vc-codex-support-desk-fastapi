from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from .models import AttachmentCategory, EscalationStatus, KBStatus, Priority, Role, TicketStatus


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class RegisterIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=160)
    password: str
    organization_name: str = Field(min_length=2, max_length=160)
    organization_domain: str = Field(min_length=2, max_length=160)


class UserOut(BaseModel):
    id: int
    email: EmailStr
    full_name: str
    role: Role
    is_active: bool
    team_id: int | None
    customer_org_id: int | None

    model_config = {"from_attributes": True}


class TicketCreate(BaseModel):
    subject: str = Field(min_length=5, max_length=220)
    description: str = Field(min_length=10)
    category_id: int
    priority: Priority = Priority.normal


class TicketUpdate(BaseModel):
    subject: str | None = Field(default=None, min_length=5, max_length=220)
    priority: Priority | None = None
    status: TicketStatus | None = None
    assigned_agent_id: int | None = None
    team_id: int | None = None
    queue_id: int | None = None


class MessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=8000)
    is_internal: bool = False


class EscalationCreate(BaseModel):
    reason: str = Field(min_length=10, max_length=4000)
    owner_id: int | None = None


class EscalationUpdate(BaseModel):
    status: EscalationStatus
    owner_id: int | None = None
    resolution: str = ""


class KBCreate(BaseModel):
    title: str = Field(min_length=5, max_length=220)
    body: str = Field(min_length=20)
    visibility: str = "customer"


class KBUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=5, max_length=220)
    body: str | None = Field(default=None, min_length=20)
    status: KBStatus | None = None
    visibility: str | None = None


class UserAdminUpdate(BaseModel):
    role: Role | None = None
    is_active: bool | None = None
    team_id: int | None = None
    customer_org_id: int | None = None


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=3, max_length=120)


class WebhookCreate(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    target_url: str = Field(min_length=8, max_length=500)
    event: str = Field(min_length=3, max_length=80)


class TicketOut(BaseModel):
    id: int
    subject: str
    description: str
    status: TicketStatus
    priority: Priority
    customer_org_id: int
    requester_id: int
    category_id: int
    team_id: int
    queue_id: int | None
    assigned_agent_id: int | None
    first_response_due_at: datetime
    resolution_due_at: datetime
    first_responded_at: datetime | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime
    is_overdue: bool

    model_config = {"from_attributes": True}
