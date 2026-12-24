import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, baseUrl, json } from '../lib/api'
import { useSession } from '../lib/session'
import type { Doc, RecordData } from '../lib/finance'
import type { Obligation } from './Obligations'

type Contact = { id: string; name: string; accepted: boolean; active: boolean }
type Grant = { id: string; owner_id: string; requester_id: string; reviewer_id: string; active: boolean; expires_at: string }
type Case = { id: string; grant_id: string; owner_id: string; requester_id: string; reviewer_id: string; event: string; statement: string;
  status: string; evidence_ids: string[]; expires_at: string }
type Task = { id: string; title: string; assignee_id: string; status: string; evidence_ids: string[] }
type Institution = { id: string; record_id: string; name: string; website: string; phone: string }
type Audit = { action: string; actor_id: string; resource: string; created_at: string }
type SummaryData = { records: {id: string; name: string; category: string; amount: string | null; currency: string; label: string}[];
  documents: {id: string; name: string}[]; obligations: {name: string; due: string; amount: string | null; currency: string}[];
  nominees: {value: string; page: number; label: string}[]; notice: string }
type GuidanceData = { source: string; guidance: { asset_summary: string; liability_summary: string; insurance_checklist: string[];
  document_checklist: string[]; action_plan: string[] }; institution_contacts: {name: string; website: string; phone: string}[]; disclaimer: string }
const label = (s: string) => s.replace(/_/g, ' ')

export function Legacy() {
  const { user } = useSession()
  const [grants, setGrants] = useState<Grant[]>([])
  const [cases, setCases] = useState<Case[]>([])
  const [contacts, setContacts] = useState<Contact[]>([])
  const [docs, setDocs] = useState<Doc[]>([])
  const [records, setRecords] = useState<RecordData[]>([])
  const [obligations, setObligations] = useState<Obligation[]>([])
  const [selected, setSelected] = useState('')
  const [summary, setSummary] = useState<SummaryData | null>(null)
  const [guidance, setGuidance] = useState<GuidanceData | null>(null)
  const [tasks, setTasks] = useState<Task[]>([])
  const [institutions, setInstitutions] = useState<Institution[]>([])
  const [audit, setAudit] = useState<Audit[] | null>(null)
  const [history, setHistory] = useState<Audit[] | null>(null)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [consent, setConsent] = useState(false)
  const [scope, setScope] = useState<{ record_ids: string[]; document_ids: string[]; obligation_ids: string[] }>({ record_ids: [], document_ids: [], obligation_ids: [] })
  async function run(fn: () => Promise<void>) {
    setError(''); setMessage('')
    try { await fn() } catch (e) { setError((e as Error).message) }
  }
  async function load() {
    const [g,c,t,d,r,o,i] = await Promise.all([api<Grant[]>('/legacy/grants'), api<Case[]>('/legacy/cases'),
      api<Contact[]>('/continuity/contacts'), api<Doc[]>('/documents'), api<RecordData[]>('/records'), api<Obligation[]>('/obligations'), api<Institution[]>('/legacy/institutions')])
    setGrants(g); setCases(c); setContacts(t.filter(x => x.accepted && x.active)); setDocs(d); setRecords(r); setObligations(o)
    setInstitutions(i)
  }
  useEffect(() => { void run(load) }, [])
  useEffect(() => {
    if (!selected || (summary == null && guidance == null)) return
    let stopped = false
    async function checkAccess() {
      try {
        const [latest, permissions] = await Promise.all([api<Case[]>('/legacy/cases'), api<Grant[]>('/legacy/grants')])
        if (stopped) return
        const c = latest.find(x => x.id === selected)
        const g = permissions.find(x => x.id === c?.grant_id)
        if (!c || c.status !== 'approved' || !g?.active || new Date(c.expires_at).getTime() <= Date.now()) {
          setSummary(null); setGuidance(null); setTasks([]); setCases(latest); setGrants(permissions)
          setMessage('Continuity access has ended.')
        }
      } catch { if (!stopped) { setSummary(null); setGuidance(null); setTasks([]) } }
    }
    const timer = window.setInterval(() => void checkAccess(), 15000)
    window.addEventListener('focus', checkAccess)
    return () => { stopped = true; window.clearInterval(timer); window.removeEventListener('focus', checkAccess) }
  }, [selected, summary, guidance])
  function toggle(key: keyof typeof scope, id: string) {
    setScope({ ...scope, [key]: scope[key].includes(id) ? scope[key].filter(x => x !== id) : [...scope[key], id] })
  }
  async function submitGrant(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); const f = new FormData(e.currentTarget)
    await run(async () => {
      await api('/legacy/grants', json('POST', { ...scope, requester_contact: f.get('requester'),
        reviewer_contact: f.get('reviewer') || null, expires_at: new Date(String(f.get('expiry'))).toISOString(),
        password: f.get('password'), code: f.get('code') || null }))
      setScope({ record_ids: [], document_ids: [], obligation_ids: [] }); await load(); setMessage('Permission created.')
    })
  }
  async function initiate(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); const f = new FormData(e.currentTarget)
    await run(async () => {
      await api('/legacy/cases', json('POST', { grant_id: f.get('grant'), event: f.get('event'),
        relationship: f.get('relationship'), statement: f.get('statement'), evidence_ids: f.getAll('evidence') }))
      await load(); setMessage('Case submitted for manual review.')
    })
  }
  async function openCase(c: Case) {
    setSelected(c.id); setSummary(null); setGuidance(null); setTasks([]); setHistory(null)
    if (c.status === 'approved' && c.requester_id === user?.id) {
      setSummary(await api('/legacy/cases/' + c.id + '/summary'))
    }
    if (c.status === 'approved') setTasks(await api<Task[]>('/legacy/cases/' + c.id + '/tasks'))
  }
  async function review(e: FormEvent<HTMLFormElement>, cid: string) {
    e.preventDefault(); const f = new FormData(e.currentTarget)
    await run(async () => {
      await api('/legacy/cases/' + cid + '/review', json('POST', { decision: f.get('decision'),
        password: f.get('password'), code: f.get('code') || null, identity_checked: f.has('identity'), evidence_checked: f.has('evidence') }))
      setSummary(null); setGuidance(null); setHistory(null); await load(); setMessage('Review recorded.')
    })
  }
  async function download(path: string) {
    await run(async () => {
      const r = await fetch(baseUrl + path, { credentials: 'include' })
      if (!r.ok) throw new Error('Document unavailable')
      const url = URL.createObjectURL(await r.blob()); const a = document.createElement('a')
      a.href = url; a.download = 'evidence'; a.click(); window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    })
  }
  async function task(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); const f = new FormData(e.currentTarget)
    await run(async () => {
      await api('/legacy/cases/' + selected + '/tasks', json('POST', { title: f.get('title'), assignee_id: f.get('assignee'), document_ids: f.getAll('docs') }))
      setTasks(await api<Task[]>('/legacy/cases/' + selected + '/tasks')); setMessage('Task created.')
    })
  }
  const current = cases.find(c => c.id === selected)
  return <>
    <div className="page-heading"><div><div className="eyebrow">LONG-TERM CONTINUITY</div><h1>Legacy assistant</h1>
      <p>Organize a reviewed continuity case. Temporary emergency access remains separate.</p></div></div>
    {error && <p role="alert" className="form-error">{error}</p>}{message && <p role="status" className="auth-result">{message}</p>}
    {!contacts.length && !grants.length && <section className="panel"><h2>Prepare continuity access</h2>
      <p>To authorize a future request, first invite and verify a trusted contact. An existing requester can use an authorization shared with their account.</p>
      <Link className="secondary-button" to="/contacts">Manage trusted contacts</Link></section>}
    {(contacts.length > 0 || grants.some(g => g.owner_id === user?.id)) && <section className="panel"><h2>Authorize a continuity request</h2><p>Choose verified contacts and specific records in advance. The reviewer must differ from the requester. Changes to selected records or obligations require a new authorization.</p>
      <form className="field-grid" onSubmit={submitGrant}>
        <label>Requester<select name="requester" required><option value="">Select contact</option>{contacts.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
        <label>Reviewer<select name="reviewer"><option value="">Account holder</option>{contacts.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
        <label>Expires<input type="datetime-local" name="expiry" required/></label>
        <div className="full-field policy-options">
          <strong>Permitted records</strong>{records.map(r => <label className="check-label" key={r.id}><input type="checkbox" checked={scope.record_ids.includes(r.id)} onChange={() => toggle('record_ids',r.id)}/>{r.name}</label>)}
          <strong>Permitted documents</strong>{docs.map(d => <label className="check-label" key={d.id}><input type="checkbox" checked={scope.document_ids.includes(d.id)} onChange={() => toggle('document_ids',d.id)}/>{d.filename}</label>)}
          <strong>Permitted obligations</strong>{obligations.map(o => <label className="check-label" key={o.id}><input type="checkbox" checked={scope.obligation_ids.includes(o.id)} onChange={() => toggle('obligation_ids',o.id)}/>{o.name}</label>)}
        </div>
        <label>Password<input type="password" name="password" required/></label><label>Fresh MFA code if enabled<input name="code" pattern="[0-9]{6}"/></label>
        <button className="primary-button">Create authorization</button>
      </form>
      {grants.filter(g => g.owner_id === user?.id).map(g => <div className="record-row" key={g.id}>Authorization · {g.active ? 'Active' : 'Revoked'} · {new Date(g.expires_at).toLocaleDateString()}
        {g.active && <button className="secondary-button" onClick={() => void run(async () => { await api('/legacy/grants/' + g.id, { method: 'DELETE' }); await load(); setMessage('Authorization revoked.') })}>Revoke</button>}</div>)}
    </section>}
    {grants.some(g => g.active && g.requester_id === user?.id) && <section className="panel record-panel"><h2>Initiate a case</h2><p>Upload supporting evidence to your private vault first. Statements require manual review.</p>
      <Link to="/vault" className="text-link">Open document vault</Link>
      <form className="field-grid" onSubmit={initiate}>
        <label>Authorization<select required name="grant"><option value="">Select authorization</option>{grants.filter(g => g.active && g.requester_id === user?.id).map(g => <option key={g.id} value={g.id}>{g.id.slice(0,8)}</option>)}</select></label>
        <label>Reported event<select name="event"><option value="death_reported">Death reported</option><option value="permanent_incapacity_reported">Permanent incapacity reported</option></select></label>
        <label>Relationship and authority<input name="relationship" required minLength={2}/></label>
        <label>Supporting document<select name="evidence" multiple>{docs.map(d => <option key={d.id} value={d.id}>{d.filename}</option>)}</select></label>
        <label className="full-field">Statement<textarea name="statement" required minLength={10}/></label>
        <button className="primary-button">Submit case</button>
      </form></section>}
    <section className="panel record-panel"><h2>Continuity cases</h2>{cases.map(c => <div className="record-row" key={c.id}>
      <div className="row-text grow"><strong>{label(c.event)}</strong><small>{label(c.status)} · {c.id.slice(0,8)}</small></div>
      <button className="secondary-button" onClick={() => void run(() => openCase(c))}>Open case</button></div>)}
      {!cases.length && <p className="empty-inline">No cases available.</p>}</section>
    {current && <section className="panel record-panel"><h2>Case review</h2><p>{current.statement}</p>
      <button className="secondary-button" onClick={() => void run(async () => setHistory(await api<Audit[]>('/legacy/cases/' + current.id + '/history')))}>Verification history</button>
      {history?.map((h,i) => <div className="record-row" key={i}>{label(h.action)} · {new Date(h.created_at).toLocaleString()}</div>)}
      {[current.requester_id,current.reviewer_id].includes(user?.id || '') && current.evidence_ids.map(id => <button className="secondary-button" key={id} onClick={() => void download('/legacy/cases/' + current.id + '/evidence/' + id)}>View evidence {id.slice(0,8)}</button>)}
      {current.requester_id === user?.id && ['pending_review','additional_evidence'].includes(current.status) && <form className="field-grid" onSubmit={e => {
        e.preventDefault(); const f = new FormData(e.currentTarget)
        void run(async () => { await api('/legacy/cases/' + current.id + '/evidence', json('POST', {document_ids: f.getAll('docs')})); await load(); setMessage('Evidence submitted.') })
      }}><label>Additional evidence<select name="docs" multiple required>{docs.map(d => <option key={d.id} value={d.id}>{d.filename}</option>)}</select></label>
        <button className="secondary-button">Submit evidence</button></form>}
      {(current.reviewer_id === user?.id || current.owner_id === user?.id) && <form className="field-grid" onSubmit={e => void review(e, current.id)}>
        <label>Decision<select name="decision">{(current.reviewer_id === user?.id ? ['approved','rejected','additional_evidence','revoked'] : ['revoked']).map(x => <option key={x}>{x}</option>)}</select></label>
        <label>Password<input name="password" type="password" required/></label><label>MFA code if enabled<input name="code" pattern="[0-9]{6}"/></label>
        <label className="check-label"><input name="identity" type="checkbox"/> Identity checked</label>
        <label className="check-label"><input name="evidence" type="checkbox"/> Evidence manually reviewed</label>
        <button className="primary-button">Record decision</button></form>}
      {current.status === 'approved' && current.requester_id === user?.id && <button className="primary-button" onClick={() => void run(async () => setSummary(await api('/legacy/cases/' + current.id + '/summary')))}>Load permitted summary</button>}
      {summary && <div className="disclosure"><h3>Permitted financial records</h3>
        {summary.records.map(r => <div className="record-row" key={r.id}>{r.name} · {label(r.category)} · {r.amount == null ? 'Amount unknown' : r.currency + ' ' + r.amount}</div>)}
        <h3>Obligations</h3>{summary.obligations.map((o,i) => <div className="record-row" key={i}>{o.name} · {o.due} · {o.amount == null ? 'Amount unknown' : o.currency + ' ' + o.amount}</div>)}
        <h3>Recorded nominees</h3>{summary.nominees.map((n,i) => <div key={i}>{n.value} · Page {n.page}</div>)}
        <p>{summary.notice}</p></div>}
      {summary && summary.documents.map(d => <button className="secondary-button" key={d.id}
          onClick={() => void download('/legacy/cases/' + current.id + '/documents/' + d.id)}>{d.name}</button>)}
      {current.status === 'approved' && current.requester_id === user?.id && <>
        <label className="check-label"><input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)}/> Send category counts to OpenAI for guidance</label>
        <button className="secondary-button" onClick={() => void run(async () => setGuidance(await api('/legacy/cases/' + current.id + '/guidance', json('POST', { external_ai_consent: consent }))))}>Generate guidance</button>
        {guidance && <div className="disclosure"><h3>{guidance.source === 'ai_generated' ? 'AI-generated guidance' : 'Template guidance'}</h3>
          <p>{guidance.guidance.asset_summary}</p><p>{guidance.guidance.liability_summary}</p>
          {([['Insurance checklist',guidance.guidance.insurance_checklist],['Documents to check',guidance.guidance.document_checklist],
            ['Action plan',guidance.guidance.action_plan]] as [string,string[]][]).map(([title,items]) => <div key={title}>
              <h3>{title}</h3><ul>{items.map((item,i) => <li key={i}>{item}</li>)}</ul></div>)}
          {guidance.institution_contacts.map((c,i) => <p key={i}>{c.name} · {c.website} · {c.phone} · User entered</p>)}
          <p>{guidance.disclaimer}</p></div>}
      </>}
      {current.status === 'approved' && <form className="field-grid" onSubmit={e => void task(e)}>
        <label>Task title<input name="title" required/></label><label>Assign to<select name="assignee">
          {[...new Set([current.owner_id,current.requester_id,current.reviewer_id])].map(id => <option key={id} value={id}>{id === current.owner_id ? 'Owner' : id === current.requester_id ? 'Requester' : 'Reviewer'}</option>)}</select></label>
        <label>Supporting documents<select name="docs" multiple>{docs.map(d => <option key={d.id} value={d.id}>{d.filename}</option>)}</select></label>
        <button className="primary-button">Create task</button></form>}
      {tasks.map(t => <div className="record-row" key={t.id}><span className="grow">{t.title} · {label(t.status)}</span>
        {t.evidence_ids.map(id => <button className="secondary-button" key={id} onClick={() => void download('/legacy/cases/' + current.id + '/tasks/' + t.id + '/evidence/' + id)}>Evidence</button>)}
        {[current.owner_id,current.reviewer_id,t.assignee_id].includes(user?.id || '') && <>
          <select aria-label="Task progress" value={t.status} onChange={e => { const status = e.target.value; void run(async () => {
            await api('/legacy/cases/' + current.id + '/tasks/' + t.id, json('PUT', { title: t.title, assignee_id: t.assignee_id, status, document_ids: [] }))
            setTasks(await api<Task[]>('/legacy/cases/' + current.id + '/tasks')); setMessage('Task updated.')
          }) }}><option value="open">Open</option><option value="in_progress">In progress</option><option value="completed">Completed</option></select>
          <label className="secondary-button">Attach evidence<input type="file" accept=".pdf,.png,.jpg,.jpeg" hidden onChange={e => {
            const file = e.target.files?.[0]; if (!file) return
            void run(async () => { const form = new FormData(); form.append('file',file)
              const doc = await api<Doc>('/documents', {method:'POST',body:form})
              await api('/legacy/cases/' + current.id + '/tasks/' + t.id, json('PUT', {title:t.title,assignee_id:t.assignee_id,status:t.status,document_ids:[doc.id]}))
              setTasks(await api<Task[]>('/legacy/cases/' + current.id + '/tasks')); setMessage('Evidence attached.') })
          }}/></label>
        </>}</div>)}
    </section>}
    {records.length > 0 && <section className="panel record-panel"><h2>Institution contacts</h2>
      <p>Enter contact details from an official source. These entries remain unverified.</p>
      <form className="field-grid" onSubmit={e => { e.preventDefault(); const f = new FormData(e.currentTarget)
        void run(async () => { await api('/legacy/institutions', json('POST', {record_id:f.get('record'), name:f.get('name'), website:f.get('website'), phone:f.get('phone')})); await load(); setMessage('Contact saved.') })
      }}><label>Record<select required name="record">{records.map(r => <option key={r.id} value={r.id}>{r.name}</option>)}</select></label>
        <label>Institution name<input required name="name"/></label><label>Official HTTPS website<input required type="url" name="website"/></label>
        <label>Phone<input name="phone"/></label><button className="secondary-button">Save contact</button></form>
      {institutions.map(i => <div className="record-row" key={i.id}><span className="grow">{i.name} · {i.phone} · User entered</span>
        <button className="secondary-button" onClick={() => void run(async () => { await api('/legacy/institutions/' + i.id, {method:'DELETE'}); await load(); setMessage('Contact removed.') })}>Remove</button></div>)}
    </section>}
    <section className="panel record-panel"><h2>Security activity</h2>
      <button className="secondary-button" onClick={() => void run(async () => setAudit(await api<Audit[]>('/legacy/audit')))}>View audit history</button>
      {audit?.map((a, i) => <div className="record-row" key={i}>{label(a.action)} · {new Date(a.created_at).toLocaleString()} {a.resource && <small>{a.resource}</small>}</div>)}
    </section>
    <p className="data-note">Guidance is unverified. Nominees are not automatically legal owners. FINORA does not replace probate, succession certificates or institutional KYC, and cannot transfer funds.</p>
  </>
}
