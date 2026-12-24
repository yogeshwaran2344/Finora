import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ArrowLeft, ArrowRight, BookOpen, CheckCircle2, FileText, LockKeyhole, RotateCcw, ShieldCheck, UsersRound } from 'lucide-react'
import { BrandMark } from '../components/Brand'
import { api, baseUrl, json } from '../lib/api'
import { useSession, type User } from '../lib/session'
import { formatMoney, human, type RecordData, type Doc } from '../lib/finance'
import type { Obligation } from './Obligations'

type RequestRow = { id: string; status: string; categories: string[]; expires_at: string | null }
type CaseRow = { id: string; status: string }
type State = { identity: 'owner' | 'contact'; expires_at: string; requests: RequestRow[]; cases: CaseRow[] }
type Summary = { records: {id:string; name:string; category:string; amount:string|null; currency:string}[];
  obligations: {name:string; due:string; amount:string|null; currency:string}[]; nominees: {value:string; page:number}[];
  documents: {id:string; name:string}[]; notice:string }
type Guide = { source:string; guidance: {asset_summary:string; liability_summary:string; insurance_checklist:string[];
  document_checklist:string[]; action_plan:string[]}; institution_contacts:{name:string; website:string; phone:string}[]; disclaimer:string }
const tour = [
  ['The continuity gap', 'A trusted person may need financial information during an emergency. FINORA organizes it in advance and controls who can see it.'],
  ['A financial passport', 'Bank accounts, loans, insurance and investments form a user-declared inventory. Values are not live bank balances.'],
  ['Document intelligence', 'A document can suggest structured fields with page references. The owner reviews corrections before saving. This demo uses a simulated extraction.'],
  ['Financial dependencies', 'An EMI can point to a loan agreement and an insurance renewal to a policy. Reminders never imply a payment was made.'],
  ['Trusted contacts', 'Maya has two accepted contacts with different permissions. Arjun can request insurance and selected obligations.'],
  ['Minimum necessary access', 'A QR identifies a request destination. The backend checks membership and scope, then waits for an owner decision.'],
  ['Two continuity paths', 'Temporary access expires or can be revoked. Long-term cases require evidence and manual review. Neither establishes legal authority.'],
]
const tabs = ['Tour', 'Temporary emergency', 'Long-term continuity'] as const
type Tab = typeof tabs[number]
const categories = ['insurance','obligations','investments','assets','documents','loans']

export function DemoExperience() {
  const { user, setUser, loading } = useSession()
  const [tab, setTab] = useState<Tab>('Tour')
  const [step, setStep] = useState(0)
  const [state, setState] = useState<State | null>(null)
  const [records, setRecords] = useState<RecordData[]>([])
  const [docs, setDocs] = useState<Doc[]>([])
  const [obligations, setObligations] = useState<Obligation[]>([])
  const [selected, setSelected] = useState<string[]>(['insurance','obligations'])
  const [scenario, setScenario] = useState<'hospitalization'|'accident'>('hospitalization')
  const [disclosure, setDisclosure] = useState<Record<string, unknown> | null>(null)
  const [summary, setSummary] = useState<Summary | null>(null)
  const [guide, setGuide] = useState<Guide | null>(null)
  const [audit, setAudit] = useState<{action:string; created_at:string}[]>([])
  const [qr, setQr] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const scanStarted = useRef(false)
  const active = !!user?.is_demo
  const owner = state?.identity === 'owner'
  const request = state?.requests[0]
  const continuityCase = state?.cases[0]
  function clearDisclosure() { setDisclosure(null); setSummary(null); setGuide(null); setAudit([]) }
  async function refresh() {
    const s = await api<State>('/demo/state'); setState(s)
    if (s.identity === 'owner') {
      const [r,d,o] = await Promise.all([api<RecordData[]>('/records'),api<Doc[]>('/documents'),api<Obligation[]>('/obligations')])
      setRecords(r); setDocs(d); setObligations(o)
    } else { setRecords([]); setDocs([]); setObligations([]) }
  }
  useEffect(() => {
    if (!active) { setState(null); return }
    void refresh().catch(e => setError(e.message))
  }, [user?.id, active])
  useEffect(() => {
    const code = new URLSearchParams(window.location.hash.slice(1)).get('scan')
    if (!code || scanStarted.current) return
    scanStarted.current = true
    setTab('Temporary emergency')
    void api<{user:User}>('/demo/scan', json('POST',{code})).then(r => {
      window.history.replaceState(null,'','/demo'); setUser(r.user); setNotice('Demo QR opened as Arjun. No access has been granted.')
    }).catch(e => setError(e.message))
  }, [])
  useEffect(() => {
    if (!active || !owner || tab !== 'Temporary emergency') { setQr(''); return }
    let url = '', stopped = false
    void fetch(baseUrl + '/demo/qr', {credentials:'include'}).then(async r => {
      if (!r.ok || stopped) return
      url = URL.createObjectURL(await r.blob()); if (!stopped) setQr(url)
    }).catch(() => {})
    return () => { stopped = true; if (url) URL.revokeObjectURL(url) }
  }, [active, owner, tab, user?.id, state?.requests.length])
  useEffect(() => {
    if (!active || (!disclosure && !summary)) return
    const timer = window.setInterval(() => {
      void api<State>('/demo/state').then(s => {
        setState(s)
        if ((disclosure && s.requests[0]?.status !== 'approved') || (summary && s.cases[0]?.status !== 'approved')) clearDisclosure()
      }).catch(() => clearDisclosure())
    }, 5000)
    return () => window.clearInterval(timer)
  }, [active, disclosure, summary])
  async function run(fn: () => Promise<void>) {
    setBusy(true); setError(''); setNotice('')
    try { await fn() } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  async function enter(path: string, body: object = {}) {
    const r = await api<{user:User}>(path, json('POST',body))
    clearDisclosure(); setState(null); setUser(r.user)
  }
  async function action(name: string, id?: string) {
    await api('/demo/actions', json('POST',{action:name,id,categories:selected,scenario}))
    clearDisclosure(); await refresh(); setNotice('Action recorded.')
  }
  async function switchTo(identity: 'owner'|'contact') {
    await enter('/demo/identity',{identity}); setNotice('Demo identity switched.')
  }
  async function openQr() {
    const {code} = await api<{code:string}>('/demo/qr-link')
    await enter('/demo/scan',{code}); setNotice('QR opened as Arjun. Submit a request for owner review.')
  }
  async function exit() {
    await api('/demo/exit', json('POST',{}))
    clearDisclosure(); setState(null)
    const r = await fetch(baseUrl + '/auth/me',{credentials:'include'})
    setUser(r.ok ? await r.json() : null); setNotice('Demo workspace closed.')
  }
  const button = (text: string, fn: () => Promise<void>, kind = 'secondary-button') =>
    <button className={kind} disabled={busy} onClick={() => void run(fn)}>{text}</button>
  const switchOwner = button('Switch to Maya · Owner', () => switchTo('owner'))
  const switchContact = button('Switch to Arjun · Contact', () => switchTo('contact'))
  const status = (text: string) => <span className="demo-status"><span/>{human(text)}</span>
  const section = (title: string, text: string, children: ReactNode) =>
    <section className="panel demo-panel"><h2>{title}</h2><p>{text}</p>{children}</section>
  return <div className="demo-shell dashboard-theme">
    <header className="demo-header"><Link className="welcome-brand" to="/welcome"><BrandMark/> FINORA</Link>
      <span className="demo-badge"><ShieldCheck size={15}/> Synthetic demo</span>
      <Link className="text-link" to="/welcome"><ArrowLeft size={15}/> Product home</Link></header>
    <main className="demo-content">
      <div className="eyebrow">INTERACTIVE PRODUCT EXPERIENCE</div>
      <h1>Financial continuity, in action.</h1>
      <p className="demo-lead">Organize financial information and share only what trusted people are authorized to see.</p>
      <div className="demo-notice"><LockKeyhole size={17}/> All people, documents and events are synthetic. No bank connection or money movement.</div>
      {!active && !loading && <div className="demo-start">
        <div><strong>Explore without an account</strong><p>Start a private, two-identity workspace with prepared synthetic records.</p></div>
        {button('Start interactive demo', () => enter('/demo/start'), 'primary-button')}
      </div>}
      {active && <div className="demo-identity"><div><small>Current demo identity</small><strong>{user?.full_name} · {owner ? 'Passport owner' : 'Trusted contact'}</strong></div>
        {owner ? switchContact : switchOwner}
        {button('Reset demo', async () => { await enter('/demo/reset'); setStep(0); setTab('Tour'); setNotice('Synthetic workspace reset.') })}
        {button('End demo', exit)}</div>}
      <nav className="demo-tabs" aria-label="Demo scenarios">{tabs.map(t =>
        <button key={t} className={tab === t ? 'selected' : ''} onClick={() => {setTab(t); clearDisclosure(); setError(''); setNotice('')}}>{t}</button>)}</nav>
      {error && <p className="form-error" role="alert">{error}</p>}
      {notice && <p className="auth-result" role="status">{notice}</p>}
      {tab === 'Tour' && section('Guided product tour', 'Seven short steps through the continuity journey.', <>
        <div className="demo-step"><span>STEP {step+1} OF {tour.length}</span><h3>{tour[step][0]}</h3><p>{tour[step][1]}</p></div>
        <div className="demo-progress">{tour.map((_,i) => <button key={i} aria-label={'Tour step '+(i+1)} className={i <= step ? 'filled' : ''} onClick={() => setStep(i)}/>)}</div>
        <div className="demo-actions"><button className="secondary-button" disabled={!step} onClick={() => setStep(step-1)}><ArrowLeft size={16}/> Back</button>
          {step < tour.length-1 ? <button className="primary-button" onClick={() => setStep(step+1)}>Next <ArrowRight size={16}/></button> :
            <button className="primary-button" onClick={() => setTab('Temporary emergency')}>Explore scenarios <ArrowRight size={16}/></button>}</div>
      </>)}
      {tab !== 'Tour' && !active && section('Start the workspace first', 'The guided scenarios use isolated synthetic accounts and real authorization checks.',
        button('Start interactive demo', () => enter('/demo/start'), 'primary-button'))}
      {active && state && tab === 'Temporary emergency' && <>
        {section('Temporary emergency', 'Choose a simulated event. A QR opens a request flow and never proves incapacity.', <>
          <label className="demo-select">Scenario<select value={scenario} onChange={e => setScenario(e.target.value as typeof scenario)}>
            <option value="hospitalization">Medical hospitalization</option><option value="accident">Accident-related emergency</option></select></label>
          {owner ? <div className="demo-actions">{qr && <img src={qr} width="150" height="150" alt="Synthetic emergency QR"/>}
            {qr && button('Open QR as Arjun', openQr)}{button('Revoke QR', () => action('revoke_qr'))}
            {button('Revoke Arjun permissions', () => action('revoke_contact'))}</div> :
            <div className="demo-options"><strong>Select information to request</strong>{categories.map(c => <label className="check-label" key={c}>
              <input type="checkbox" checked={selected.includes(c)} onChange={() => setSelected(selected.includes(c) ? selected.filter(x=>x!==c) : [...selected,c])}/>
              {human(c)} {['insurance','obligations'].includes(c) ? '· permitted' : '· outside permission'}</label>)}
              {button('Submit request', () => action('request'), 'primary-button')}</div>}
        </>)}
        {request && section('Authorization decision', 'The owner reviews the requested categories. The backend rechecks scope, expiry and revocation on every disclosure.', <>
          {status(request.status)}<p>Requested {request.categories.map(human).join(', ')}</p>
          {owner && request.status === 'pending_verification' && <div className="demo-actions">
            {button('Approve', () => action('approve',request.id),'primary-button')}{button('Reject', () => action('reject',request.id))}
            {button('Request more evidence', () => action('more_evidence',request.id))}</div>}
          {owner && request.status === 'approved' && <div className="demo-actions">
            {button('Expire session now', () => action('expire',request.id))}{button('Revoke access', () => action('revoke',request.id))}</div>}
          {!owner && request.status === 'additional_evidence' && button('Submit simulated evidence', () => action('submit_evidence',request.id))}
          {!owner && request.status === 'approved' && button('View permitted information', async () => {
            setDisclosure(await api('/continuity/requests/'+request.id+'/disclosure'))
          },'primary-button')}
          {!owner && request.status !== 'approved' && <p>No financial information is available for this request.</p>}
        </>)}
        {disclosure && section('Minimum necessary disclosure', 'Only approved categories appear below. Full bank statements and investments remain private unless separately authorized.', <>
          {Object.entries(disclosure).map(([key,value]) => <div className="demo-step" key={key}><h3>{human(key)}</h3>
            {Array.isArray(value) ? value.map((v,i) => <div key={i}>{v.name} · {v.amount == null ? 'Amount unknown' : v.currency+' '+v.amount} {v.due && '· '+v.due}</div>) :
              <p>Summary available</p>}</div>)}
          <h3>Emergency checklist</h3><ul><li>Review the permitted information.</li><li>Confirm upcoming obligations with the institution.</li>
            <li>Contact the owner or authorized representative for further steps.</li></ul>
        </>)}
        {section('Authorization audit', 'A record of actions in this synthetic workspace.', <>
          {button('View audit history', async () => setAudit(await api('/demo/audit')))}
          {audit.map((a,i) => <div className="record-row" key={i}>{human(a.action)} · {new Date(a.created_at).toLocaleString()}</div>)}
        </>)}
      </>}
      {active && state && tab === 'Long-term continuity' && section('Long-term continuity case', 'A separate process with identity, supporting evidence and manual review.', <>
        {!continuityCase && !owner && button('Submit continuity request', () => action('legacy_start'),'primary-button')}
        {continuityCase && <>{status(continuityCase.status)}<div className="demo-actions">
          {owner && continuityCase.status === 'pending_review' && button('Request additional evidence', () => action('legacy_more',continuityCase.id))}
          {!owner && continuityCase.status === 'additional_evidence' && button('Submit synthetic evidence', () => action('legacy_evidence',continuityCase.id))}
          {owner && continuityCase.status === 'pending_review' && button('Confirm manual demo review', () => action('legacy_approve',continuityCase.id),'primary-button')}
          {!owner && continuityCase.status === 'approved' && <>
            {button('View continuity summary', async () => setSummary(await api('/legacy/cases/'+continuityCase.id+'/summary')),'primary-button')}
            {button('Generate action checklist', async () => setGuide(await api('/demo/actions',json('POST',{action:'guidance',id:continuityCase.id}))))}</>}
        </div></>}
        {summary && <div className="demo-step"><h3>Authorized financial summary</h3>
          {summary.records.map(r => <div className="record-row" key={r.id}>{r.name} · {human(r.category)} · {formatMoney(r.amount,r.currency)}</div>)}
          <h3>Upcoming obligations</h3>{summary.obligations.map((o,i) => <div className="record-row" key={i}>{o.name} · {o.due} · {formatMoney(o.amount,o.currency)}</div>)}
          <h3>Recorded nominees</h3>{summary.nominees.map((n,i) => <p key={i}>{n.value} · Page {n.page}</p>)}<p>{summary.notice}</p></div>}
        {guide && <div className="demo-step"><h3>Administrative checklist</h3>
          <p>{guide.guidance.asset_summary}</p><p>{guide.guidance.liability_summary}</p>
          <ul>{[...guide.guidance.insurance_checklist,...guide.guidance.document_checklist,...guide.guidance.action_plan].map((x,i) => <li key={i}>{x}</li>)}</ul>
          {guide.institution_contacts.map((c,i) => <p key={i}>{c.name} · Synthetic contact · {c.phone}</p>)}<p>{guide.disclaimer}</p></div>}
      </>)}
      {active && owner && section('Owner workspace snapshot', 'Synthetic, user-declared records and documents from Maya’s private vault.', <>
        <div className="demo-snapshot">{records.map(r => <div key={r.id}><FileText size={16}/><strong>{r.name}</strong><span>{formatMoney(r.amount,r.currency)}</span></div>)}</div>
        <p><UsersRound size={15}/> Arjun · Insurance and obligations　 Leena · Asset summaries</p>
        {obligations.map(o => <div className="record-row" key={o.id}>{o.name} · {o.due}</div>)}
        {docs.find(d => d.status === 'needs_review') && <div className="demo-actions"><p>Simulated extraction reads 18,400.00. The statement shows 18,450.00.</p>
          {button('Review and correct synthetic extraction', () => action('review_document'))}</div>}
      </>)}
      <footer className="demo-footer"><BookOpen size={16}/> FINORA does not establish inheritance rights or replace probate, succession, nomination or institutional procedures.
        <Link to="/preview">Static dashboard preview</Link></footer>
    </main>
  </div>
}
