import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, baseUrl, json } from '../lib/api'
import { useSession } from '../lib/session'
import type { Doc } from '../lib/finance'
import type { Obligation } from './Obligations'

const categories = ['emergency_documents','insurance','loans','assets','investments','obligations','documents']
type Policy = { categories: string[]; document_ids?: string[]; obligation_ids?: string[]; minutes: number; expires_at?: string | null; emergency_only: boolean; active?: boolean }
type Contact = { id: string; name: string; email: string; phone: string; relationship: string; accepted: boolean; active: boolean; policy: Policy }
type Req = { id: string; owner_id: string; contact_id: string; requester_id: string; contact_name?: string; relationship?: string; contact_email?: string; categories: string[]; status: string; minutes: number; expires_at: string | null; evidence: boolean }
type Proof = { password: string; code: string | null }
function label(s: string) { return s.replace(/_/g, ' ').replace(/^./, x => x.toUpperCase()) }
function ProofForm({ children, submit, close }: { children: ReactNode; submit: (p: Proof) => Promise<void>; close: () => void }) {
  const [error, setError] = useState('')
  async function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); const f = new FormData(e.currentTarget)
    try { await submit({ password: String(f.get('password')), code: String(f.get('code') || '') || null }); close() }
    catch (err) { setError((err as Error).message) }
  }
  return <div className="modal-overlay"><div className="modal-card"><form className="field-grid" onSubmit={send}>
    {children}<label>Confirm password<input name="password" type="password" autoComplete="current-password" required/></label>
    <label>Authenticator code if enabled<input name="code" inputMode="numeric" pattern="[0-9]{6}"/></label>
    {error && <p className="form-error full-field">{error}</p>}
    <div className="modal-actions full-field"><button type="button" className="secondary-button" onClick={close}>Cancel</button><button className="primary-button">Confirm</button></div>
  </form></div></div>
}
export function Contacts() {
  const [contacts, setContacts] = useState<Contact[]>([])
  const [docs, setDocs] = useState<Doc[]>([])
  const [obligations, setObligations] = useState<Obligation[]>([])
  const [mode, setMode] = useState<'invite' | 'policy' | 'resend' | null>(null)
  const [selected, setSelected] = useState<Contact | null>(null)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [policy, setPolicy] = useState<Policy>({ categories: [], minutes: 60, emergency_only: true })
  const [info, setInfo] = useState({ name: '', email: '', phone: '', relationship: '' })
  async function load() {
    try {
      const [c,d,o] = await Promise.all([api<Contact[]>('/continuity/contacts'), api<Doc[]>('/documents'), api<Obligation[]>('/obligations')])
      setContacts(c); setDocs(d); setObligations(o)
    } catch (e) { setError((e as Error).message) }
  }
  useEffect(() => { void load() }, [])
  function toggle(key: 'categories' | 'document_ids' | 'obligation_ids', value: string) {
    const list = policy[key] || []
    setPolicy({ ...policy, [key]: list.includes(value) ? list.filter(v => v !== value) : [...list, value] })
  }
  async function confirm(proof: Proof) {
    if (mode === 'invite') {
      const r = await api<{ email_sent: boolean }>('/continuity/contacts', json('POST', { ...info, ...proof }))
      setMessage(r.email_sent ? 'Invitation sent.' : 'Email delivery failed. Use resend.')
    } else if (mode === 'policy' && selected) {
      await api('/continuity/contacts/' + selected.id + '/policy', json('PUT', { ...policy, ...proof,
        expires_at: policy.expires_at ? new Date(policy.expires_at).toISOString() : null }))
      setMessage('Permissions saved. Previous access is invalidated.')
    } else if (mode === 'resend' && selected) {
      const r = await api<{ email_sent: boolean }>('/continuity/contacts/' + selected.id + '/resend', json('POST', proof))
      setMessage(r.email_sent ? 'Invitation resent.' : 'Email delivery failed.')
    }
    await load()
  }
  return <>
    <div className="page-heading"><div><div className="eyebrow">CONTINUITY</div><h1>Trusted contacts</h1><p>Invite verified accounts and control their access individually.</p></div>
      <button className="primary-button" onClick={() => { setInfo({ name:'', email:'', phone:'', relationship:'' }); setMode('invite') }}>Invite contact</button></div>
    {error && <p className="form-error">{error}</p>}{message && <p className="auth-result">{message}</p>}
    <section className="panel">{contacts.length ? contacts.map(c => <div className="record-row" key={c.id}>
      <div className="row-text grow"><strong>{c.name}</strong><small>{c.email} · {c.relationship} · {c.accepted ? c.active ? 'Verified contact' : 'Revoked' : 'Invitation pending'}</small>
        <small>{(c.policy.categories || []).map(label).join(', ') || 'No permissions'}</small></div>
      {!c.accepted && <button className="secondary-button" onClick={() => { setSelected(c); setMode('resend') }}>Resend</button>}
      <button className="secondary-button" onClick={() => { setSelected(c); setPolicy({ ...c.policy, active: c.active }); setMode('policy') }}>Permissions</button>
    </div>) : <p className="empty-inline">No trusted contacts yet.</p>}</section>
    {mode === 'invite' && <ProofForm close={() => setMode(null)} submit={confirm}>
      <h2 className="full-field">Invite a trusted contact</h2>{(['name','email','phone','relationship'] as const).map(k =>
        <label key={k}>{label(k)}<input required type={k === 'email' ? 'email' : 'text'} value={info[k]} onChange={e => setInfo({ ...info, [k]: e.target.value })}/></label>)}
    </ProofForm>}
    {mode === 'resend' && <ProofForm close={() => setMode(null)} submit={confirm}><h2 className="full-field">Resend invitation</h2></ProofForm>}
    {mode === 'policy' && selected && <ProofForm close={() => setMode(null)} submit={confirm}>
      <h2 className="full-field">Permissions for {selected.name}</h2>
      <div className="full-field policy-options">{categories.map(k => <label className="check-label" key={k}><input type="checkbox" checked={policy.categories.includes(k)} onChange={() => toggle('categories', k)}/>{label(k)}</label>)}</div>
      <label>Maximum minutes<input type="number" min="1" max="1440" value={policy.minutes} onChange={e => setPolicy({ ...policy, minutes: Number(e.target.value) })}/></label>
      <label>Permission expiry<input type="datetime-local" value={policy.expires_at ? new Date(new Date(policy.expires_at).getTime() - new Date().getTimezoneOffset()*60000).toISOString().slice(0,16) : ''} onChange={e => setPolicy({ ...policy, expires_at: e.target.value || null })}/></label>
      <label className="check-label"><input type="checkbox" checked={policy.emergency_only} onChange={e => setPolicy({ ...policy, emergency_only: e.target.checked })}/> Emergency only</label>
      <label className="check-label"><input type="checkbox" checked={policy.active !== false} onChange={e => setPolicy({ ...policy, active: e.target.checked })}/> Access enabled</label>
      <div className="full-field policy-options"><strong>Selected documents</strong>{docs.map(d => <label className="check-label" key={d.id}><input type="checkbox" checked={policy.document_ids?.includes(d.id) || false} onChange={() => toggle('document_ids', d.id)}/>{d.filename}</label>)}
        <strong>Selected obligations</strong>{obligations.map(o => <label className="check-label" key={o.id}><input type="checkbox" checked={policy.obligation_ids?.includes(o.id) || false} onChange={() => toggle('obligation_ids', o.id)}/>{o.name}</label>)}</div>
    </ProofForm>}
  </>
}

export function Emergency() {
  const { user } = useSession()
  const [memberships, setMemberships] = useState<{ id: string; categories: string[] }[]>([])
  const [regular, setRegular] = useState('')
  const [regularCats, setRegularCats] = useState<string[]>([])
  const [duration, setDuration] = useState(30)
  const [disclosureId, setDisclosureId] = useState('')
  const [viewFile, setViewFile] = useState('')
  const [requests, setRequests] = useState<Req[]>([])
  const [activity, setActivity] = useState<{ action: string; created_at: string }[]>([])
  const [notices, setNotices] = useState<{ message: string }[]>([])
  const [proofAction, setProofAction] = useState<{ title: string; path: string; data?: object } | null>(null)
  const [qr, setQr] = useState('')
  const [qrExpiry, setQrExpiry] = useState<string | null>(null)
  const [disclosure, setDisclosure] = useState<unknown>(null)
  const [error, setError] = useState('')
  async function load() {
    try {
      const [r,a,n] = await Promise.all([api<Req[]>('/continuity/requests'), api<typeof activity>('/continuity/activity'), api<typeof notices>('/continuity/notifications')])
      setRequests(r); setActivity(a); setNotices(n)
      setMemberships(await api('/continuity/memberships'))
    } catch (e) { setError((e as Error).message) }
  }
  async function image() {
    const status = await api<{ active: boolean; expires_at: string | null }>('/continuity/qr/status')
    setQrExpiry(status.expires_at)
    if (!status.active) return
    const res = await fetch(baseUrl + '/continuity/qr/image', { credentials: 'include' })
    if (!res.ok) throw new Error('No active QR')
    if (qr) URL.revokeObjectURL(qr)
    setQr(URL.createObjectURL(await res.blob()))
  }
  useEffect(() => { void load(); void image().catch(() => {}) }, [])
  useEffect(() => {
    if (!disclosureId) return
    const timer = window.setInterval(() => {
      void api('/continuity/requests/' + disclosureId + '/disclosure').catch(() => {
        setDisclosure(null); setDisclosureId(''); setViewFile('')
      })
    }, 15000)
    return () => window.clearInterval(timer)
  }, [disclosureId])
  async function openDocument(id: string) {
    try {
      const res = await fetch(baseUrl + '/continuity/requests/' + disclosureId + '/documents/' + id, { credentials: 'include' })
      if (!res.ok) throw new Error('Document access unavailable')
      if (viewFile) URL.revokeObjectURL(viewFile)
      setViewFile(URL.createObjectURL(await res.blob()))
    } catch (e) { setError((e as Error).message) }
  }
  async function confirm(proof: Proof) {
    if (!proofAction) return
    await api(proofAction.path, json('POST', { ...proofAction.data, ...proof }))
    if (proofAction.path === '/continuity/qr') await image()
    setProofAction(null); await load()
  }
  async function action(path: string, method = 'POST') {
    try { await api(path, json(method, {})); await load() } catch (e) { setError((e as Error).message) }
  }
  return <>
    <div className="page-heading"><div><div className="eyebrow">CONTINUITY</div><h1>Emergency access</h1><p>Review requests and issue time-limited, scoped access.</p></div></div>
    {error && <p className="form-error">{error}</p>}
    <section className="panel"><h2>Emergency QR</h2><p>Contains only a random request link. Codes expire after 90 days. Regeneration revokes prior sessions.</p>
      {qrExpiry && <p>{qr ? 'Expires' : 'Last expiry'} · {new Date(qrExpiry).toLocaleString()}</p>}
      {qr && <div><img className="print-qr" src={qr} width="180" alt="Emergency request QR"/><a className="secondary-button" href={qr} download="finpass-emergency.png">Download</a>
        <button className="secondary-button" onClick={async () => {
          try { const r = await api<{url: string}>('/continuity/qr/link'); await navigator.clipboard.writeText(r.url) }
          catch(e) { setError((e as Error).message) }
        }}>Copy request link</button>
        <button className="secondary-button" onClick={() => window.print()}>Print QR</button>
        <button className="secondary-button" onClick={async () => {
          if (!window.confirm('Revoke QR and all sessions?')) return
          try {
            await api('/continuity/qr', json('DELETE', {}))
            URL.revokeObjectURL(qr); setQr(''); setQrExpiry(null); await load()
          } catch (e) { setError((e as Error).message) }
        }}>Revoke</button></div>}
      <button className="primary-button" onClick={() => setProofAction({ title: 'Generate or regenerate QR', path: '/continuity/qr' })}>Generate QR</button></section>
    <section className="panel record-panel"><h2>Access requests</h2>
      {!requests.length && <p className="empty-inline">No access requests yet. Trusted contacts can open the owner's QR link to request access.</p>}
      {requests.map(r => <div className="record-row" key={r.id}>
      <div className="row-text grow"><strong>{r.categories.map(label).join(', ')}</strong>
        <small>{r.contact_name} · {r.relationship} · {r.contact_email}</small>
        <small>{label(r.status)} · {r.minutes} minutes {r.expires_at && ' · ' + new Date(r.expires_at).toLocaleString()}</small></div>
      {r.requester_id === user?.id && r.status === 'approved' && <button className="secondary-button" onClick={async () => { try { setDisclosure(await api('/continuity/requests/' + r.id + '/disclosure')); setDisclosureId(r.id); setViewFile('') } catch(e) { setError((e as Error).message) } }}>View shared data</button>}
      {r.requester_id === user?.id && r.status === 'additional_evidence' && <button className="secondary-button" onClick={() => void action('/continuity/requests/' + r.id + '/evidence')}>Submit simulated evidence</button>}
      {r.owner_id === user?.id && (r.status === 'pending_verification' ? ['approved','rejected','additional_evidence'] as const :
        r.status === 'additional_evidence' ? ['rejected'] as const : r.status === 'approved' ? ['revoked'] as const : []).map(d => <button key={d} className="secondary-button" onClick={() => setProofAction({
        title: label(d), path: '/continuity/requests/' + r.id + '/decision', data: { decision: d } })}>{label(d)}</button>)}
    </div>)}</section>
    {!!memberships.length && <section className="panel record-panel"><h2>Request permitted access</h2>
      <select value={regular} onChange={e => { setRegular(e.target.value); setRegularCats([]) }}><option value="">Select owner relationship</option>
        {memberships.map(m => <option value={m.id} key={m.id}>Contact {m.id.slice(0,8)}</option>)}</select>
      {memberships.find(m => m.id === regular)?.categories.map(c => <label className="check-label" key={c}><input type="checkbox" checked={regularCats.includes(c)} onChange={() => setRegularCats(regularCats.includes(c) ? regularCats.filter(x => x !== c) : [...regularCats,c])}/>{label(c)}</label>)}
      <label>Minutes<input type="number" min="1" max="1440" value={duration} onChange={e => setDuration(Number(e.target.value))}/></label>
      <button className="primary-button" disabled={!regular || !regularCats.length} onClick={async () => {
        try { await api('/continuity/regular-requests', json('POST', { contact_id: regular, categories: regularCats, minutes: duration })); await load() }
        catch(e) { setError((e as Error).message) }
      }}>Request access</button></section>}
    {disclosure != null && <section className="panel record-panel"><h2>Permitted disclosure</h2>
      <p>Shared information is user-declared. Access ends at the approved expiry.</p>
      {Object.entries(disclosure as Record<string, unknown>).filter(([key]) => !['documents','emergency_documents'].includes(key)).map(([key,value]) =>
        <div className="disclosure" key={key}><h3>{label(key)}</h3>
          {Array.isArray(value) ? value.map((item: {name?: string; category?: string; amount?: string | null; currency?: string; due?: string},i) =>
            <div className="record-row" key={i}>{item.name} · {item.category && label(item.category)} {item.due && ' · Due ' + item.due}
              {' · '}{item.amount == null ? 'Amount unknown' : item.currency + ' ' + item.amount}</div>) :
            Object.entries(value as Record<string, string | null>).map(([currency,amount]) => <div key={currency}>{currency} · {amount ?? 'Unknown'}</div>)}
        </div>)}
      {['documents','emergency_documents'].flatMap(k => ((disclosure as Record<string, {id:string;filename:string}[]>)[k] || []).map(d =>
        <button className="secondary-button" key={k+d.id} onClick={() => void openDocument(d.id)}>{d.filename}</button>))}
      {viewFile && <iframe title="Shared document" src={viewFile} sandbox="" width="100%" height="450"/>}
    </section>}
    <section className="panel record-panel"><h2>Notifications</h2>{!notices.length && <p className="empty-inline">No notifications yet.</p>}{notices.map((n,i) => <div className="record-row" key={i}>{n.message}</div>)}</section>
    <section className="panel record-panel"><h2>Audit history</h2>{!activity.length && <p className="empty-inline">No continuity activity yet.</p>}{activity.map((a,i) => <div className="record-row" key={i}>{a.action} · {new Date(a.created_at).toLocaleString()}</div>)}</section>
    {proofAction && <ProofForm close={() => setProofAction(null)} submit={confirm}><h2 className="full-field">{proofAction.title}</h2>
      <p className="full-field">Decisions require owner verification. Simulation does not establish legal incapacity.</p></ProofForm>}
  </>
}

export function RequestPage({ invite = false }: { invite?: boolean }) {
  const { user, loading } = useSession()
  const navigate = useNavigate()
  const key = invite ? 'finpass-invite' : 'finpass-qr'
  const [token] = useState(() => {
    const value = new URLSearchParams(location.hash.slice(1)).get(invite ? 'token' : 'code')
    if (value) { sessionStorage.setItem(key, value); window.history.replaceState(null, '', location.pathname) }
    return value || sessionStorage.getItem(key) || ''
  })
  const [chosen, setChosen] = useState<string[]>([])
  const [minutes, setMinutes] = useState(30)
  const [evidence, setEvidence] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  async function submit(e: FormEvent) {
    e.preventDefault()
    try {
      await api(invite ? '/continuity/accept' : '/continuity/requests', json('POST', invite ? { token } :
        { code: token, categories: chosen, minutes, simulated_evidence: evidence }))
      sessionStorage.removeItem(key); setMessage(invite ? 'Invitation accepted.' : 'Request submitted for owner review.')
    } catch(e) { setError((e as Error).message) }
  }
  return <main className="auth-shell dashboard-theme feature-request-shell"><div className="auth-card"><h1>{invite ? 'Trusted contact invitation' : 'Emergency access request'}</h1>
    <p>Identity must be verified. A QR scan never grants access.</p>
    {error && <p className="form-error">{error}</p>}
    {message ? <><p className="auth-result">{message}</p><Link to="/emergency">Open emergency workspace</Link></> :
      loading ? <p>Loading…</p> : !token ? <p>Missing or expired request link.</p> : !user ?
        <div className="welcome-actions"><button className="primary-button" onClick={() => navigate('/login')}>Sign in</button>
          <Link className="secondary-button" to="/register">Create account</Link></div> :
        <form onSubmit={submit}>{!invite && <>
          {categories.map(c => <label className="check-label" key={c}><input type="checkbox" checked={chosen.includes(c)} onChange={() => setChosen(chosen.includes(c) ? chosen.filter(x => x !== c) : [...chosen,c])}/>{label(c)}</label>)}
          <label>Minutes<input type="number" min="1" max="1440" value={minutes} onChange={e => setMinutes(Number(e.target.value))}/></label>
          <label className="check-label"><input type="checkbox" checked={evidence} onChange={e => setEvidence(e.target.checked)}/> Submit simulated evidence</label>
        </>}<button className="primary-button" disabled={!invite && !chosen.length}>{invite ? 'Accept invitation' : 'Request access'}</button></form>}
  </div></main>
}
