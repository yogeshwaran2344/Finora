import { useEffect, useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { Plus, Pencil, Trash2, BookOpenText, FileText, X } from 'lucide-react'
import { api, baseUrl, json } from '../lib/api'
import { categories, documentCategories, formatMoney, niceDate, statusLabel, type Category, type RecordData, type Doc } from '../lib/finance'

type Draft = { category: Category | ''; name: string; amount: string; payment_amount: string; currency: string;
  due_date: string; active: boolean; reference_last_four: string; notes: string }
const blank: Draft = { category: 'bank_account', name: '', amount: '', payment_amount: '', currency: 'INR',
  due_date: '', active: true, reference_last_four: '', notes: '' }
const groups: { title: string; categories: Category[] }[] = [
  { title: 'Assets', categories: ['bank_account', 'fixed_deposit', 'other_asset'] },
  { title: 'Liabilities', categories: ['personal_loan', 'home_loan', 'vehicle_loan', 'credit', 'recurring'] },
  { title: 'Insurance', categories: ['health_insurance', 'life_insurance', 'other_insurance'] },
  { title: 'Investments', categories: ['investment', 'mutual_fund', 'other_investment'] },
]
type RouteState = { documentId?: string; draft?: Partial<Draft> }
export function Passport({ obligationsOnly = false }: { obligationsOnly?: boolean }) {
  const location = useLocation()
  const navigate = useNavigate()
  const routeState = (location.state || {}) as RouteState
  const [records, setRecords] = useState<RecordData[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [documents, setDocuments] = useState<Doc[]>([])
  const [editor, setEditor] = useState<{ row?: RecordData; documentId?: string; supportedId?: string; draft: Draft } | null>(
    routeState.documentId ? { documentId: routeState.documentId, draft: { ...blank, ...routeState.draft } } : null)
  const [busy, setBusy] = useState(false)
  async function load() {
    try { setRecords(await api<RecordData[]>('/records')); setError('') }
    catch (e) { setError((e as Error).message) }
    finally { setLoading(false) }
  }
  useEffect(() => {
    void load()
    api<Doc[]>('/documents').then(setDocuments).catch(() => {})
    if (location.state) navigate(location.pathname, { replace: true, state: null })
  }, [])
  function edit(row: RecordData) {
    setEditor({ row, draft: { category: row.category, name: row.name, amount: row.amount || '',
      payment_amount: row.payment_amount || '', currency: row.currency, due_date: row.due_date || '',
      active: row.active, reference_last_four: row.reference_last_four, notes: row.notes } })
  }
  async function save(event: FormEvent) {
    event.preventDefault()
    if (!editor) return
    setBusy(true); setError('')
    const d = editor.draft
    const body = { ...d, amount: d.amount || null, payment_amount: d.payment_amount || null, due_date: d.due_date || null }
    try {
      const path = editor.row ? `/records/${editor.row.id}` : editor.documentId ? `/records/from-document/${editor.documentId}` :
        editor.supportedId ? `/records/supported-by/${editor.supportedId}` : '/records'
      await api(path, json(editor.row ? 'PUT' : 'POST', body)); setEditor(null); await load()
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  async function remove(row: RecordData) {
    if (!window.confirm(`Delete ${row.name}? This cannot be undone.`)) return
    try { await api(`/records/${row.id}`, { method: 'DELETE' }); await load() }
    catch (e) { setError((e as Error).message) }
  }
  async function source(row: RecordData) {
    if (!row.document_id || !row.document_version_id) return
    try {
      const response = await fetch(baseUrl + '/documents/' + row.document_id + '/versions/id/' + row.document_version_id + '/download',
        { credentials: 'include' })
      if (!response.ok) throw new Error('Source version unavailable')
      const url = URL.createObjectURL(await response.blob())
      const link = document.createElement('a'); link.href = url; link.download = 'source-document'; link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (e) { setError((e as Error).message) }
  }
  function change<K extends keyof Draft>(key: K, value: Draft[K]) {
    setEditor(old => old ? { ...old, draft: { ...old.draft, [key]: value } } : old)
  }
  return <>
    <div className="page-heading"><div><div className="eyebrow"><span className="eyebrow-line"/> WORKSPACE</div>
      <h1>{obligationsOnly ? 'Financial obligations' : 'Financial passport'}</h1><p>Manage your declared financial records and their sources.</p></div>
      <button className="primary-button" onClick={() => setEditor({ draft: { ...blank, category: obligationsOnly ? 'personal_loan' : 'bank_account' } })}><Plus size={16}/> Add record</button></div>
    {error && <div role="alert" className="form-error">{error}</div>}
    {loading && <div className="empty-inline">Loading records…</div>}
    {groups.filter(g => !obligationsOnly || g.title === 'Liabilities').map(g => {
      const rows = records.filter(r => g.categories.includes(r.category))
      return <section className="panel record-panel" key={g.title}>
        <div className="panel-heading"><div><h2>{g.title}</h2><p>{rows.length} declared {rows.length === 1 ? 'record' : 'records'}</p></div><BookOpenText size={19} className="muted-icon"/></div>
        {rows.length ? rows.map(r => <div className="record-row" key={r.id}>
          <div className="row-text"><strong>{r.name}</strong><small>{categories[r.category]} · {r.source === 'manual' ? 'User entered' : r.source === 'document_supported' ? 'User confirmed · Document supported' : 'AI extracted · User confirmed'} · Updated {niceDate(r.updated_at)}</small>
            {r.document_version_id && <button className="text-link" onClick={() => void source(r)}><FileText size={13} className="inline"/> Download source version</button>}
            {r.document_id && !r.document_version_id && <Link className="text-link" to="/vault">Historical source version unavailable · Open vault</Link>}
            {!r.document_id && r.source !== 'manual' && <small>Source document unavailable</small>}</div>
          <b className="record-amount">{formatMoney(r.amount, r.currency)}</b>
          <button className="icon-link" aria-label={`Edit ${r.name}`} onClick={() => edit(r)}><Pencil size={15}/></button>
          <button className="icon-link" aria-label={`Delete ${r.name}`} onClick={() => void remove(r)}><Trash2 size={15}/></button>
        </div>) : <div className="empty-inline">No {g.title.toLowerCase()} recorded yet.</div>}
      </section>
    })}
    {!obligationsOnly && <section className="panel record-panel"><div className="panel-heading"><div><h2>Financial documents</h2><p>Files and review status</p></div>
      <Link className="secondary-button" to="/vault"><FileText size={16}/> Open vault</Link></div>
      {documents.length ? documents.map(doc => <div className="record-row" key={doc.id}>
        <span className="list-icon"><FileText size={17}/></span>
        <div className="row-text grow"><strong>{doc.filename}</strong>
          <small>{documentCategories[doc.category]} · Uploaded {niceDate(doc.created_at)} · {statusLabel(doc.status)}</small></div>
        <Link className="text-link" to={`/vault?document=${doc.id}`}>Open</Link>
      </div>) : <div className="empty-inline">No documents uploaded yet.</div>}
      <p className="data-note">User review does not establish institution verification.</p>
    </section>}
    {editor && <div className="modal-overlay"><div className="modal-card" role="dialog" aria-modal="true" aria-label="Financial record">
      <div className="modal-heading"><h2>{editor.row ? 'Edit record' : 'Add financial record'}</h2><button className="icon-link" onClick={() => setEditor(null)} aria-label="Close"><X size={17}/></button></div>
      {editor.documentId && <p className="data-note">Review the values before saving this document-supported record.</p>}
      <form className="field-grid" onSubmit={save}>
        <label>Category<select required value={editor.draft.category} onChange={e => change('category', e.target.value as Category)}>
          <option value="">Select category</option>
          {Object.entries(categories).map(([key, value]) => <option key={key} value={key}>{value}</option>)}</select></label>
        <label>Record name<input required minLength={2} maxLength={160} value={editor.draft.name} onChange={e => change('name', e.target.value)}/></label>
        <label>Value / outstanding balance<input type="number" min="0" step="0.01" value={editor.draft.amount} onChange={e => change('amount', e.target.value)}/></label>
        <label>Currency<select required value={editor.draft.currency} onChange={e => change('currency', e.target.value)}>
          <option value="">Select currency</option>
          {['USD', 'INR', 'EUR', 'GBP', 'CAD', 'AUD'].map(c => <option key={c}>{c}</option>)}</select></label>
        <label>Payment amount<input type="number" min="0" step="0.01" value={editor.draft.payment_amount} onChange={e => change('payment_amount', e.target.value)}/></label>
        <label>Next due date<input type="date" value={editor.draft.due_date} onChange={e => change('due_date', e.target.value)}/></label>
        <label>Reference last 4 (optional)<input maxLength={4} pattern="[A-Za-z0-9]{0,4}" value={editor.draft.reference_last_four} onChange={e => change('reference_last_four', e.target.value)}/></label>
        <label className="check-label"><input type="checkbox" checked={editor.draft.active} onChange={e => change('active', e.target.checked)}/> Active record</label>
        <label className="full-field">Notes<textarea maxLength={1000} value={editor.draft.notes} onChange={e => change('notes', e.target.value)}/></label>
        {!editor.row && !editor.documentId && <label className="full-field">Supporting document (optional)
          <select value={editor.supportedId || ''} onChange={e => setEditor({ ...editor, supportedId: e.target.value || undefined })}>
            <option value="">None · manually entered</option>{documents.map(d => <option key={d.id} value={d.id}>{d.filename}</option>)}
          </select></label>}
        {error && <div className="form-error full-field" role="alert">{error}</div>}
        <div className="modal-actions full-field"><button type="button" className="secondary-button" onClick={() => setEditor(null)}>Cancel</button>
          <button className="primary-button" disabled={busy}>{busy ? 'Saving…' : 'Save record'}</button></div>
      </form>
    </div></div>}
  </>
}
