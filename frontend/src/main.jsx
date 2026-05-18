import React, { useEffect, useMemo, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Activity, AlertTriangle, BookOpen, CheckCircle2, Download, FileText, KeyRound,
  LogOut, MessageSquare, Paperclip, Plus, Search, Send, Settings, Shield, Upload, Users
} from 'lucide-react'
import './styles.css'

const API = import.meta.env.VITE_API_BASE || 'http://localhost:8000'

async function api(path, options = {}) {
  const res = await fetch(`${API}${path}`, {
    credentials: 'include',
    headers: options.body instanceof FormData ? {} : { 'Content-Type': 'application/json' },
    ...options,
  })
  if (!res.ok) {
    let message = 'Request failed'
    try { message = (await res.json()).detail || message } catch {}
    throw new Error(message)
  }
  if (res.headers.get('content-type')?.includes('application/json')) return res.json()
  return res
}

function App() {
  const [user, setUser] = useState(null)
  const [boot, setBoot] = useState(null)
  const [view, setView] = useState('dashboard')
  const [error, setError] = useState('')
  const [toast, setToast] = useState('')

  async function load() {
    try {
      const data = await api('/api/bootstrap')
      setUser(data.user)
      setBoot(data)
    } catch {
      setUser(null)
      setBoot(null)
    }
  }
  useEffect(() => { load() }, [])

  async function logout() {
    await api('/api/auth/logout', { method: 'POST' })
    setUser(null); setView('dashboard')
  }

  if (!user) return <Auth onLogin={load} />

  const nav = [
    ['dashboard', Activity, 'Dashboard'],
    ['tickets', MessageSquare, user.role === 'customer_user' ? 'My Tickets' : 'Agent Queue'],
    ['ticket-new', Plus, 'New Ticket'],
    ['kb', BookOpen, 'Knowledge Base'],
    ...(user.role === 'team_lead' || user.role === 'support_admin' ? [['escalations', AlertTriangle, 'Escalations']] : []),
    ...(user.role === 'support_admin' ? [['admin', Shield, 'Admin'], ['audit', FileText, 'Audit Log']] : []),
  ]

  return (
    <div className="app">
      <aside>
        <div className="brand"><Shield size={24} /> Customer Support Desk</div>
        <div className="who">
          <strong>{user.full_name}</strong>
          <span>{user.role.replace('_', ' ')}</span>
        </div>
        <nav>
          {nav.map(([id, Icon, label]) => (
            <button key={id} className={view === id ? 'active' : ''} onClick={() => setView(id)}>
              <Icon size={18} /> {label}
            </button>
          ))}
        </nav>
        <button className="logout" onClick={logout}><LogOut size={18} /> Log out</button>
      </aside>
      <main>
        {error && <div className="banner error">{error}</div>}
        {toast && <div className="banner ok">{toast}</div>}
        {view === 'dashboard' && <Dashboard user={user} />}
        {view === 'tickets' && <Tickets boot={boot} user={user} setError={setError} setToast={setToast} />}
        {view === 'ticket-new' && <NewTicket boot={boot} done={() => { setToast('Ticket created'); setView('tickets') }} setError={setError} />}
        {view === 'kb' && <KnowledgeBase user={user} setError={setError} setToast={setToast} />}
        {view === 'escalations' && <Escalations setError={setError} setToast={setToast} />}
        {view === 'admin' && <Admin boot={boot} setError={setError} setToast={setToast} />}
        {view === 'audit' && <Audit />}
      </main>
    </div>
  )
}

function Auth({ onLogin }) {
  const [mode, setMode] = useState('login')
  const [form, setForm] = useState({ email: 'admin@supportdesk.example.com', password: 'Password123!', full_name: '', organization_name: '', organization_domain: '' })
  const [error, setError] = useState('')
  const submit = async e => {
    e.preventDefault(); setError('')
    try {
      await api(mode === 'login' ? '/api/auth/login' : '/api/auth/register', { method: 'POST', body: JSON.stringify(form) })
      onLogin()
    } catch (err) { setError(err.message) }
  }
  const demo = ['admin@supportdesk.example.com', 'agent@supportdesk.example.com', 'lead@supportdesk.example.com', 'customer@supportdesk.example.com']
  return (
    <div className="auth">
      <section>
        <h1>Customer Support Desk</h1>
        <p>Secure support operations for tickets, SLAs, escalations, attachments, and customer knowledge.</p>
        <form onSubmit={submit}>
          <div className="segmented">
            <button type="button" className={mode === 'login' ? 'active' : ''} onClick={() => setMode('login')}>Login</button>
            <button type="button" className={mode === 'register' ? 'active' : ''} onClick={() => setMode('register')}>Register</button>
          </div>
          {error && <div className="banner error">{error}</div>}
          {mode === 'register' && <>
            <input placeholder="Full name" value={form.full_name} onChange={e => setForm({ ...form, full_name: e.target.value })} />
            <input placeholder="Organization" value={form.organization_name} onChange={e => setForm({ ...form, organization_name: e.target.value })} />
            <input placeholder="Organization domain" value={form.organization_domain} onChange={e => setForm({ ...form, organization_domain: e.target.value })} />
          </>}
          <input placeholder="Email" value={form.email} onChange={e => setForm({ ...form, email: e.target.value })} />
          <input type="password" placeholder="Password" value={form.password} onChange={e => setForm({ ...form, password: e.target.value })} />
          <button className="primary">Continue</button>
        </form>
        <div className="demo">{demo.map(email => <button key={email} onClick={() => setForm({ ...form, email, password: 'Password123!' })}>{email}</button>)}</div>
      </section>
    </div>
  )
}

function Dashboard({ user }) {
  const [data, setData] = useState(null)
  useEffect(() => { api('/api/dashboard').then(setData) }, [])
  if (!data) return <Empty text="Loading dashboard" />
  const title = user.role === 'customer_user' ? 'Customer Portal' : user.role === 'team_lead' ? 'Team Lead Dashboard' : user.role === 'support_admin' ? 'Admin Operations' : 'Agent Workspace'
  return (
    <>
      <Header title={title} subtitle="Live queue, SLA, escalation, and notification summary." />
      <div className="metrics">
        <Metric label="Tickets" value={data.ticket_count} />
        <Metric label="Overdue SLA" value={data.overdue} danger={data.overdue > 0} />
        <Metric label="Escalations" value={data.escalations} />
      </div>
      <div className="grid two">
        <section className="panel">
          <h2>Status mix</h2>
          {Object.entries(data.by_status).map(([k, v]) => <div className="row" key={k}><span>{k}</span><strong>{v}</strong></div>)}
        </section>
        <section className="panel">
          <h2>Notifications</h2>
          {data.notifications.length ? data.notifications.map(n => <div className="note" key={n.id}><strong>{n.title}</strong><p>{n.body}</p></div>) : <Empty text="No unread workflow notifications" />}
        </section>
      </div>
    </>
  )
}

function Tickets({ boot, user, setError, setToast }) {
  const [tickets, setTickets] = useState([])
  const [selected, setSelected] = useState(null)
  const [filters, setFilters] = useState({ q: '', overdue: '', status_filter: '', priority: '', category_id: '' })
  const query = useMemo(() => new URLSearchParams(Object.entries(filters).filter(([, v]) => v)).toString(), [filters])
  async function load() {
    try { setTickets(await api(`/api/tickets?${query}`)) } catch (e) { setError(e.message) }
  }
  useEffect(() => { load() }, [query])
  if (selected) return <TicketDetail id={selected} user={user} back={() => { setSelected(null); load() }} setError={setError} setToast={setToast} />
  return (
    <>
      <Header title={user.role === 'customer_user' ? 'Organization Tickets' : 'Workflow Queue'} subtitle="Filter by SLA, status, priority, category, team, and assignment." />
      <div className="toolbar">
        <label><Search size={16} /><input placeholder="Search tickets" value={filters.q} onChange={e => setFilters({ ...filters, q: e.target.value })} /></label>
        <select value={filters.status_filter} onChange={e => setFilters({ ...filters, status_filter: e.target.value })}><option value="">Any status</option>{['new','open','pending_customer','pending_internal','escalated','resolved','closed'].map(x => <option key={x}>{x}</option>)}</select>
        <select value={filters.priority} onChange={e => setFilters({ ...filters, priority: e.target.value })}><option value="">Any priority</option>{['low','normal','high','urgent'].map(x => <option key={x}>{x}</option>)}</select>
        <select value={filters.category_id} onChange={e => setFilters({ ...filters, category_id: e.target.value })}><option value="">Any category</option>{boot.categories.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
        <select value={filters.overdue} onChange={e => setFilters({ ...filters, overdue: e.target.value })}><option value="">SLA any</option><option value="true">Overdue</option></select>
      </div>
      <div className="table">
        <div className="tr head"><span>ID</span><span>Subject</span><span>Status</span><span>Priority</span><span>SLA</span><span>Owner</span></div>
        {tickets.map(t => <button className="tr" key={t.id} onClick={() => setSelected(t.id)}><span>#{t.id}</span><span>{t.subject}<small>{t.organization}</small></span><span>{t.status}</span><span>{t.priority}</span><span className={t.is_overdue ? 'danger' : ''}>{t.is_overdue ? 'Overdue' : 'On track'}</span><span>{t.assigned_agent || 'Unassigned'}</span></button>)}
      </div>
      {!tickets.length && <Empty text="No tickets match the current filters" />}
    </>
  )
}

function TicketDetail({ id, user, back, setError, setToast }) {
  const [ticket, setTicket] = useState(null)
  const [message, setMessage] = useState('')
  const [internal, setInternal] = useState(false)
  const [file, setFile] = useState(null)
  const [escalation, setEscalation] = useState('')
  const staff = user.role !== 'customer_user'
  async function load() { setTicket(await api(`/api/tickets/${id}`)) }
  useEffect(() => { load().catch(e => setError(e.message)) }, [id])
  async function sendMessage(e) {
    e.preventDefault()
    await api(`/api/tickets/${id}/messages`, { method: 'POST', body: JSON.stringify({ body: message, is_internal: internal }) })
    setMessage(''); setToast('Message added'); load()
  }
  async function changeStatus(status) {
    await api(`/api/tickets/${id}`, { method: 'PATCH', body: JSON.stringify({ status }) })
    setToast('Ticket updated'); load()
  }
  async function upload(e) {
    e.preventDefault()
    const fd = new FormData()
    fd.append('file', file); fd.append('category', 'other'); fd.append('is_internal', internal ? 'true' : 'false')
    await api(`/api/tickets/${id}/attachments`, { method: 'POST', body: fd })
    setFile(null); setToast('Attachment uploaded'); load()
  }
  async function escalate(e) {
    e.preventDefault()
    await api(`/api/tickets/${id}/escalations`, { method: 'POST', body: JSON.stringify({ reason: escalation }) })
    setEscalation(''); setToast('Escalation requested'); load()
  }
  if (!ticket) return <Empty text="Loading ticket" />
  return (
    <>
      <button className="link" onClick={back}>Back to queue</button>
      <Header title={`#${ticket.id} ${ticket.subject}`} subtitle={`${ticket.organization} · ${ticket.status} · ${ticket.priority} · ${ticket.is_overdue ? 'SLA overdue' : 'SLA on track'}`} />
      <div className="grid two">
        <section className="panel">
          <h2>Conversation</h2>
          <p>{ticket.description}</p>
          {ticket.messages.map(m => <div className={m.is_internal ? 'note internal' : 'note'} key={m.id}><strong>{m.author}{m.is_internal ? ' · internal' : ''}</strong><p>{m.body}</p></div>)}
          <form className="stack" onSubmit={sendMessage}>
            {staff && <label className="check"><input type="checkbox" checked={internal} onChange={e => setInternal(e.target.checked)} /> Internal note</label>}
            <textarea placeholder="Write a reply or note" value={message} onChange={e => setMessage(e.target.value)} required />
            <button className="primary"><Send size={16} /> Send</button>
          </form>
        </section>
        <section className="panel">
          <h2>Workflow</h2>
          <div className="chips">{['open','pending_customer','pending_internal','resolved','closed'].map(s => <button key={s} onClick={() => changeStatus(s)}>{s}</button>)}</div>
          <h2>Attachments</h2>
          {ticket.attachments.map(a => <a className="file" key={a.id} href={`${API}/api/attachments/${a.id}/download`} target="_blank"><Paperclip size={16} /> {a.filename} {a.is_internal ? '(internal)' : ''}</a>)}
          <form className="stack" onSubmit={upload}>
            <input type="file" onChange={e => setFile(e.target.files[0])} required />
            <button><Upload size={16} /> Upload</button>
          </form>
          {staff && <>
            <h2>Escalation</h2>
            {ticket.escalations.map(e => <div className="note internal" key={e.id}><strong>{e.status}</strong><p>{e.reason}</p></div>)}
            <form className="stack" onSubmit={escalate}>
              <textarea placeholder="Escalation reason" value={escalation} onChange={e => setEscalation(e.target.value)} />
              <button><AlertTriangle size={16} /> Escalate</button>
            </form>
            <h2>Audit History</h2>
            {ticket.audit.map(a => <div className="row" key={a.id}><span>{a.action}</span><small>{a.actor}</small></div>)}
          </>}
        </section>
      </div>
    </>
  )
}

function NewTicket({ boot, done, setError }) {
  const [form, setForm] = useState({ subject: '', description: '', category_id: boot.categories[0]?.id, priority: 'normal' })
  async function submit(e) {
    e.preventDefault()
    try { await api('/api/tickets', { method: 'POST', body: JSON.stringify(form) }); done() } catch (err) { setError(err.message) }
  }
  return (
    <>
      <Header title="Create Ticket" subtitle="Submit a support request with category and SLA priority." />
      <form className="panel form" onSubmit={submit}>
        <input placeholder="Subject" value={form.subject} onChange={e => setForm({ ...form, subject: e.target.value })} />
        <textarea placeholder="Description" value={form.description} onChange={e => setForm({ ...form, description: e.target.value })} />
        <select value={form.category_id} onChange={e => setForm({ ...form, category_id: Number(e.target.value) })}>{boot.categories.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
        <select value={form.priority} onChange={e => setForm({ ...form, priority: e.target.value })}>{['low','normal','high','urgent'].map(p => <option key={p}>{p}</option>)}</select>
        <button className="primary"><Plus size={16} /> Create ticket</button>
      </form>
    </>
  )
}

function KnowledgeBase({ user, setError, setToast }) {
  const staff = user.role !== 'customer_user'
  const [articles, setArticles] = useState([])
  const [q, setQ] = useState('')
  const [form, setForm] = useState({ title: '', body: '' })
  async function load() { setArticles(await api(`/api/kb?q=${encodeURIComponent(q)}&include_drafts=${staff}`)) }
  useEffect(() => { load().catch(e => setError(e.message)) }, [q])
  async function create(e) {
    e.preventDefault()
    await api('/api/kb', { method: 'POST', body: JSON.stringify({ ...form, visibility: 'customer' }) })
    setForm({ title: '', body: '' }); setToast('Article drafted'); load()
  }
  async function publish(id) {
    await api(`/api/kb/${id}`, { method: 'PATCH', body: JSON.stringify({ status: 'published' }) })
    setToast('Article published'); load()
  }
  return (
    <>
      <Header title="Knowledge Base" subtitle={staff ? 'Draft, review, publish, and archive customer-facing articles.' : 'Search published customer support articles.'} />
      <div className="toolbar"><label><Search size={16} /><input placeholder="Search articles" value={q} onChange={e => setQ(e.target.value)} /></label></div>
      {staff && <form className="panel form" onSubmit={create}><input placeholder="Article title" value={form.title} onChange={e => setForm({ ...form, title: e.target.value })} /><textarea placeholder="Article body" value={form.body} onChange={e => setForm({ ...form, body: e.target.value })} /><button><BookOpen size={16} /> Save draft</button></form>}
      <div className="grid two">{articles.map(a => <section className="panel" key={a.id}><h2>{a.title}</h2><small>{a.status} · {a.visibility}</small><p>{a.body}</p>{staff && a.status !== 'published' && <button onClick={() => publish(a.id)}><CheckCircle2 size={16} /> Publish</button>}</section>)}</div>
    </>
  )
}

function Escalations({ setError, setToast }) {
  const [rows, setRows] = useState([])
  async function load() { setRows(await api('/api/escalations')) }
  useEffect(() => { load().catch(e => setError(e.message)) }, [])
  async function update(id, status) {
    await api(`/api/escalations/${id}`, { method: 'PATCH', body: JSON.stringify({ status, resolution: status === 'resolved' ? 'Reviewed and actioned by lead.' : '' }) })
    setToast('Escalation updated'); load()
  }
  return (
    <>
      <Header title="Escalation Dashboard" subtitle="Review SLA exceptions, accept reviews, reassign, and resolve escalations." />
      <div className="table">{rows.map(e => <div className="tr wide" key={e.id}><span>#{e.ticket_id}</span><span>{e.ticket_subject}<small>{e.reason}</small></span><span>{e.status}</span><span><button onClick={() => update(e.id, 'accepted')}>Accept</button><button onClick={() => update(e.id, 'resolved')}>Resolve</button></span></div>)}</div>
    </>
  )
}

function Admin({ boot, setError, setToast }) {
  const [users, setUsers] = useState([])
  const [settings, setSettings] = useState(null)
  const [apiKey, setApiKey] = useState('')
  async function load() {
    setUsers(await api('/api/admin/users'))
    setSettings(await api('/api/admin/settings'))
  }
  useEffect(() => { load().catch(e => setError(e.message)) }, [])
  async function role(id, value) {
    await api(`/api/admin/users/${id}`, { method: 'PATCH', body: JSON.stringify({ role: value }) })
    setToast('User role changed'); load()
  }
  async function createKey() {
    const res = await api('/api/admin/api-keys', { method: 'POST', body: JSON.stringify({ name: 'Local integration key' }) })
    setApiKey(res.key)
  }
  async function uploadImport(e) {
    const fd = new FormData(); fd.append('file', e.target.files[0])
    const res = await api('/api/admin/import/customers', { method: 'POST', body: fd })
    setToast(`Imported ${res.created_contacts} contacts`)
  }
  return (
    <>
      <Header title="Admin Settings" subtitle="Manage users, imports, exports, SLAs, queues, webhook mocks, and API keys." />
      <div className="grid two">
        <section className="panel"><h2><Users size={18} /> Users</h2>{users.map(u => <div className="row" key={u.id}><span>{u.email}<small>{u.full_name}</small></span><select value={u.role} onChange={e => role(u.id, e.target.value)}>{['support_admin','support_agent','team_lead','customer_user'].map(r => <option key={r}>{r}</option>)}</select></div>)}</section>
        <section className="panel"><h2><Settings size={18} /> Operations</h2><label className="file"><Upload size={16} /> Import customers CSV<input type="file" accept=".csv" onChange={uploadImport} hidden /></label><a className="file" href={`${API}/api/reports/export?report=sla&fmt=csv`}><Download size={16} /> Export SLA CSV</a><a className="file" href={`${API}/api/reports/export?report=escalations&fmt=csv`}><Download size={16} /> Export escalations CSV</a><button onClick={createKey}><KeyRound size={16} /> Create API key</button>{apiKey && <code>{apiKey}</code>}{settings && <pre>{JSON.stringify({ teams: settings.teams, queues: settings.queues, webhooks: settings.webhooks }, null, 2)}</pre>}</section>
      </div>
    </>
  )
}

function Audit() {
  const [rows, setRows] = useState([])
  useEffect(() => { api('/api/audit').then(setRows) }, [])
  return (
    <>
      <Header title="Audit Log" subtitle="Ticket access, attachment downloads, exports, role changes, notes, and integration events." />
      <div className="table">{rows.map(a => <div className="tr wide" key={a.id}><span>{a.action}</span><span>{a.entity_type} #{a.entity_id || ''}<small>{a.detail}</small></span><span>{a.actor}</span><span>{new Date(a.created_at).toLocaleString()}</span></div>)}</div>
    </>
  )
}

function Header({ title, subtitle }) { return <header><h1>{title}</h1><p>{subtitle}</p></header> }
function Metric({ label, value, danger }) { return <section className={danger ? 'metric dangerbox' : 'metric'}><span>{label}</span><strong>{value}</strong></section> }
function Empty({ text }) { return <div className="empty">{text}</div> }

createRoot(document.getElementById('root')).render(<App />)
