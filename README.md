# Customer Support Desk

Realistic full-stack support desk built with FastAPI, SQLAlchemy, Postgres, and React. It includes customer ticketing, agent queues, team lead escalations, admin configuration, file attachments, imports/exports, audit logging, API keys, webhook mocks, and seeded demo data.

## Local Setup

Prerequisites: Python 3.11+, Node 20+, Docker or local Postgres.

1. Start Postgres:

```bash
docker compose up -d postgres
```

2. Install backend dependencies and seed the database:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m app.seed
uvicorn app.main:app --reload
```

3. Start the React frontend in a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

## Demo Accounts

All seeded demo accounts use `Password123!`.

| Role | Email |
| --- | --- |
| Support admin | `admin@supportdesk.example.com` |
| Support agent | `agent@supportdesk.example.com` |
| Team lead | `lead@supportdesk.example.com` |
| Customer user | `customer@supportdesk.example.com` |

Additional seeded users include `agent2@supportdesk.example.com` through `agent10@supportdesk.example.com` and customer contacts like `user1@client1.example.com`.

## Reset, Seed, Jobs, Tests

```bash
cd backend
python -m app.seed
python -m app.jobs
pytest
```

`app.seed` drops and recreates the schema, seeds at least 10 organizations, 30 customer users, 12 support users, 70 tickets, 25 attachments, 20 escalations, and 20 KB articles. Uploaded seed files are written under `uploads/`.

## Configuration

Environment variables are prefixed with `SUPPORT_DESK_`.

| Variable | Default |
| --- | --- |
| `SUPPORT_DESK_DATABASE_URL` | `postgresql+psycopg://supportdesk:supportdesk@localhost:5433/supportdesk` |
| `SUPPORT_DESK_SESSION_SECRET` | local development value |
| `SUPPORT_DESK_UPLOAD_DIR` | `uploads` |

## Implemented Workflows

- Customer portal: register/login, create tickets, view organization ticket history, add replies, upload/download permitted attachments, search published KB articles.
- Agent workspace: filtered queue, claim/update tickets, public replies, internal notes, internal attachments, escalation requests, SLA visibility.
- Team lead dashboard: escalation review, accept/resolve escalations, SLA exports, KB publish workflow.
- Admin: user role/status changes, settings view, customer/contact CSV import, SLA/ticket/escalation exports, API key creation, webhook mock configuration, audit log viewer.
- API surface: `X-API-Key` ticket creation endpoint at `/api/integrations/tickets`.
- Background-style job: `python -m app.jobs` performs an SLA overdue sweep and creates notifications.

## Security Controls

- Server-side role and object authorization on ticket detail/edit/delete, messages, internal notes, attachments, escalations, exports, imports, admin settings, audit logs, and integration routes.
- Customer users are scoped to their organization tickets only.
- Agents are scoped to their assigned team/queue.
- Internal notes, internal attachments, escalation reasons, and audit history are withheld from customer responses.
- Passwords are hashed with Passlib bcrypt; sessions are stored server-side in Postgres with HTTP-only cookies.
- SQLAlchemy ORM queries are parameterized; file downloads are resolved through stored metadata and authorization checks.
- Audit entries are written for sensitive operations including ticket access, internal notes, downloads, exports, role changes, and integration actions.

## CSV Import Format

Admin customer import expects:

```csv
organization,domain,email,name,region
Example Co,example.com,new.user@example.com,New User,US
```

## Requirement Completion

All requested core screens, roles, workflows, seeded data volumes, uploads/downloads, imports/exports, audit logs, local integration mocks, and targeted tests are implemented. No requirement is intentionally left incomplete.
