import { useEffect, useState, type DragEvent, type FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { UploadCloud, FileText, Download, Trash2, X, Sparkles, ArrowRight } from 'lucide-react'
import { api, baseUrl, json } from '../lib/api'
import { documentCategories, human, niceDate, statusLabel, type Doc, type Extraction, type Category } from '../lib/finance'

function uploadFile(file: File, category: string, consent: boolean, progress: (n: number) => void): Promise<Doc> {
  return new Promise((resolve, reject) => {
    const form = new FormData()
    form.append('file', file); form.append('category', category); form.append('consent', String(consent))
    const xhr = new XMLHttpRequest()
    xhr.open('POST', baseUrl + '/documents'); xhr.withCredentials = true
    xhr.upload.onprogress = e => { if (e.lengthComputable) progress(Math.round(e.loaded / e.total * 100)) }
    xhr.onerror = () => reject(new Error('Cannot reach the API'))
    xhr.onload = () => {
      let body
      try { body = JSON.parse(xhr.responseText) } catch { reject(new Error('Invalid server response')); return }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as Doc)
      else reject(new Error(body.detail || 'Upload failed'))
    }
    xhr.send(form)
  })
}
function extractionOf(doc: Doc): Extraction | null {
  if (!doc.extraction) return null
  return 'reviewed' in doc.extraction ? doc.extraction.reviewed : doc.extraction
}
const mappedCategory: Record<string, Category | ''> = {
  bank: 'bank_account', loan: '', health_insurance: 'health_insurance',
  life_insurance: 'life_insurance', insurance: 'other_insurance', fixed_deposit: 'fixed_deposit',
  mutual_fund: 'mutual_fund', investment: 'investment', recurring: 'recurring',
}
export function Vault() {
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const [docs, setDocs] = useState<Doc[]>([])
  const [loading, setLoading] = useState(true)
  const [file, setFile] = useState<File | null>(null)
  const [category, setCategory] = useState('other')
  const [consent, setConsent] = useState(false)
  const [progress, setProgress] = useState<number | null>(null)
  const [error, setError] = useState('')
  const [drag, setDrag] = useState(false)
  const [review, setReview] = useState<{ doc: Doc; data: Extraction } | null>(null)
  const [busy, setBusy] = useState(false)
  const [versionDoc, setVersionDoc] = useState<Doc | null>(null)
  const [versions, setVersions] = useState<{ version: number; sha256: string; status: string; source: string }[]>([])
  async function load() {
    try { setDocs(await api<Doc[]>('/documents')) } catch (e) { setError((e as Error).message) }
    finally { setLoading(false) }
  }
  useEffect(() => { void load() }, [])
  useEffect(() => {
    if (!docs.some(d => ['queued', 'processing'].includes(d.status))) return
    const timer = window.setInterval(() => void load(), 3000)
    return () => window.clearInterval(timer)
  }, [docs])
  useEffect(() => {
    const id = params.get('document')
    const doc = docs.find(d => d.id === id)
    if (doc) {
      const data = extractionOf(doc)
      if (data) setReview({ doc, data: structuredClone(data) })
      setParams({}, { replace: true })
    }
  }, [docs, params, setParams])
  function choose(f?: File) {
    setError('')
    if (f && (f.size > 10 * 1024 * 1024 || !['application/pdf', 'image/png', 'image/jpeg'].includes(f.type))) {
      setError('Choose a PDF, PNG or JPEG up to 10 MB.'); return
    }
    setFile(f || null)
  }
  function drop(e: DragEvent) { e.preventDefault(); setDrag(false); choose(e.dataTransfer.files[0]) }
  async function send() {
    if (!file) return
    setError(''); setProgress(0)
    try { await uploadFile(file, category, consent, setProgress); setFile(null); setConsent(false); await load() }
    catch (e) { setError((e as Error).message) } finally { setProgress(null) }
  }
  async function download(doc: Doc) {
    try {
      const response = await fetch(baseUrl + '/documents/' + doc.id + '/download', { credentials: 'include' })
      if (!response.ok) throw new Error('Download failed')
      const url = URL.createObjectURL(await response.blob())
      const a = document.createElement('a'); a.href = url; a.download = doc.filename; a.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (e) { setError((e as Error).message) }
  }
  async function remove(doc: Doc) {
    if (!window.confirm('Delete this original document? Linked records will remain.')) return
    try { await api('/documents/' + doc.id, { method: 'DELETE' }); await load() }
    catch (e) { setError((e as Error).message) }
  }
  async function extract(doc: Doc) {
    if (!window.confirm('Send this document’s extracted text to OpenAI for financial extraction?')) return
    const form = new FormData(); form.append('consent', 'true')
    try { await api('/documents/' + doc.id + '/extract', { method: 'POST', body: form }); await load() }
    catch (e) { setError((e as Error).message) }
  }
  async function showVersions(doc: Doc) {
    try {
      const rows = await api<typeof versions>('/documents/' + doc.id + '/versions')
      setVersions(rows); setVersionDoc(doc)
    } catch (e) { setError((e as Error).message) }
  }
  async function addVersion(file?: File) {
    if (!file || !versionDoc) return
    const form = new FormData(); form.append('file', file)
    try {
      await api('/documents/' + versionDoc.id + '/versions', { method: 'POST', body: form })
      await showVersions(versionDoc); await load()
    } catch (e) { setError((e as Error).message) }
  }
  async function downloadVersion(version: number) {
    if (!versionDoc) return
    try {
      const response = await fetch(baseUrl + '/documents/' + versionDoc.id + '/versions/' + version + '/download', { credentials: 'include' })
      if (!response.ok) throw new Error('Version unavailable or integrity check failed')
      const url = URL.createObjectURL(await response.blob())
      const a = document.createElement('a'); a.href = url; a.download = versionDoc.filename; a.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (e) { setError((e as Error).message) }
  }
  async function saveReview(e: FormEvent) {
    e.preventDefault()
    if (!review) return
    setBusy(true); setError('')
    try {
      const saved = review.doc.status === 'user_reviewed' ? review.doc :
        await api<Doc>('/documents/' + review.doc.id + '/review', json('PATCH', review.data))
      const data = extractionOf(saved)!
      const field = (key: string) => data.fields.find(f => f.key === key)?.value || ''
      const name = ['bank_name', 'lender', 'insurer', 'fund_name', 'institution', 'payee', 'description'].map(field).find(Boolean) || ''
      const amountKey: Record<string, string> = { bank: 'closing_balance', loan: 'outstanding_balance',
        health_insurance: 'coverage_amount', life_insurance: 'coverage_amount', insurance: 'coverage_amount',
        fixed_deposit: 'principal_amount', mutual_fund: 'value', investment: 'value', recurring: 'amount' }
      const amount = field(amountKey[data.category] || '')
      const loanTypes: Record<string, Category> = { 'personal loan': 'personal_loan', 'home loan': 'home_loan',
        mortgage: 'home_loan', 'vehicle loan': 'vehicle_loan', 'car loan': 'vehicle_loan' }
      const payment = field(data.category === 'loan' ? 'emi_amount' :
        ['health_insurance', 'life_insurance', 'insurance'].includes(data.category) ? 'premium' : '')
      const due = field('renewal_date') || field('repayment_date') || field('maturity_date') || field('due_date')
      setReview(null); await load()
      if (data.category in mappedCategory) {
        navigate('/passport', { state: { documentId: saved.id, draft: {
          category: data.category === 'loan' ? loanTypes[field('loan_type').trim().toLowerCase()] || '' : mappedCategory[data.category], name: name.slice(0, 160),
          amount: /^\d+(\.\d{1,2})?$/.test(amount) ? amount : '',
          payment_amount: /^\d+(\.\d{1,2})?$/.test(payment) ? payment : '',
          currency: ['USD', 'INR', 'EUR', 'GBP', 'CAD', 'AUD'].includes(field('currency')) ? field('currency') : '',
          reference_last_four: field('account_last_four') || field('policy_last_four'),
          due_date: /^\d{4}-\d{2}-\d{2}$/.test(due) ? due : '',
        } } })
      }
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  return <>
    <div className="page-heading"><div><div className="eyebrow"><span className="eyebrow-line"/> WORKSPACE</div><h1>Document vault</h1>
      <p>Upload private documents and review extracted information.</p></div></div>
    {error && <div className="form-error" role="alert">{error}</div>}
    <section className="panel upload-panel">
      <div className="panel-heading"><div><h2>Upload a document</h2><p>PDF, PNG or JPEG · Up to 10 MB · 30 PDF pages</p></div></div>
      <label className={`drop-zone ${drag ? 'drag-active' : ''}`} onDragOver={e => { e.preventDefault(); setDrag(true) }}
        onDragLeave={() => setDrag(false)} onDrop={drop}>
        <span className="feature-icon"><UploadCloud size={24}/></span>
        <strong>{file ? file.name : 'Drag and drop your document'}</strong><span>{file ? 'Select another file' : 'or browse files from your device'}</span>
        <input type="file" accept=".pdf,.png,.jpg,.jpeg" onChange={e => choose(e.target.files?.[0])}/>
      </label>
      <div className="upload-options"><label>Document category<select value={category} onChange={e => setCategory(e.target.value)}>
        {Object.entries(documentCategories).map(([k, v]) => <option value={k} key={k}>{v}</option>)}</select></label>
        <button className="primary-button" disabled={!file || progress !== null} onClick={() => void send()}>
          <UploadCloud size={16}/> {progress !== null ? `Uploading ${progress}%` : 'Upload document'}</button></div>
      <label className="check-label consent-label"><input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)}/>
        I consent to sending this document’s extracted text to OpenAI for financial extraction.</label>
      {progress !== null && <progress value={progress} max={100}/>}
    </section>
    <section className="panel record-panel"><div className="panel-heading"><div><h2>Document history</h2><p>Private files and review status</p></div></div>
      {loading ? <div role="status" className="empty-inline">Loading documents…</div> : docs.length ? docs.map(doc => <div className="record-row" key={doc.id}>
        <span className="list-icon"><FileText size={18}/></span>
        <div className="row-text grow"><strong>{doc.filename}</strong><small>{documentCategories[doc.category]} · {niceDate(doc.created_at)} · {statusLabel(doc.status)}</small></div>
        {doc.status === 'needs_review' && <button className="secondary-button" onClick={() => {
          const data = extractionOf(doc); if (data) setReview({ doc, data: structuredClone(data) })
        }}><Sparkles size={15}/> Review</button>}
        {doc.status === 'user_reviewed' && <button className="secondary-button" onClick={() => {
          const data = extractionOf(doc); if (data) setReview({ doc, data: structuredClone(data) })
        }}>View reviewed</button>}
        {['awaiting_extraction', 'processing_failed'].includes(doc.status) && <button className="secondary-button" onClick={() => void extract(doc)}>Extract</button>}
        <button className="secondary-button" onClick={() => void showVersions(doc)}>Versions</button>
        <button className="icon-link" aria-label="Download document" onClick={() => void download(doc)}><Download size={15}/></button>
        <button className="icon-link" aria-label="Delete document" onClick={() => void remove(doc)}><Trash2 size={15}/></button>
      </div>) : <div className="empty-inline">No documents uploaded yet.</div>}
    </section>
    {versionDoc && <div className="modal-overlay"><div className="modal-card" role="dialog" aria-modal="true">
      <div className="modal-heading"><h2>Version history</h2><button className="icon-link" onClick={() => setVersionDoc(null)} aria-label="Close"><X size={16}/></button></div>
      <p>{versionDoc.filename}</p>
      {versions.map(v => <div className="record-row" key={v.version}><div className="row-text grow"><strong>Version {v.version} · {human(v.status)}</strong>
        <small style={{ overflowWrap: 'anywhere' }}>SHA-256 {v.sha256}</small><small>{human(v.source)}</small></div>
        <button className="secondary-button" onClick={() => void downloadVersion(v.version)}>Download</button></div>)}
      <label className="field-grid">Upload replacement version<input type="file" accept=".pdf,.png,.jpg,.jpeg" onChange={e => void addVersion(e.target.files?.[0])}/></label>
      <p className="data-note">Previous versions remain in history. The replacement requires a new review.</p>
    </div></div>}
    {review && <div className="modal-overlay"><div className="modal-card" role="dialog" aria-modal="true" aria-label="Review extraction">
      <div className="modal-heading"><h2>Review extracted information</h2><button className="icon-link" onClick={() => setReview(null)} aria-label="Close"><X size={17}/></button></div>
      <p className="data-note">Check each value against the source page. Model confidence is uncalibrated. A text match only confirms the value appears on that page.</p>
      <form className="field-grid" onSubmit={saveReview}>
        <label className="full-field">Detected category<input value={documentCategories[review.data.category]} readOnly/></label>
        {review.data.fields.map((f, i) => <div className="review-field full-field" key={f.key}>
          <label>{human(f.key)}<input value={f.value || ''} readOnly={review.doc.status === 'user_reviewed'} maxLength={500} placeholder="Not found" onChange={e => {
            const fields = review.data.fields.map((v, j) => j === i ? { ...v, value: e.target.value || null,
              page: e.target.value ? v.page : null, confidence: null, text_match: null } : v)
            setReview({ ...review, data: { ...review.data, fields } })
          }}/></label>
          <label>Page<input type="number" min="1" max="30" required={!!f.value} readOnly={review.doc.status === 'user_reviewed'} value={f.page || ''} onChange={e => {
            const fields = review.data.fields.map((v, j) => j === i ? { ...v, page: Number(e.target.value) || null, confidence: null, text_match: null } : v)
            setReview({ ...review, data: { ...review.data, fields } })
          }}/></label><small>{f.confidence === null ? 'No model estimate' : `${Math.round(f.confidence * 100)}% model estimate`}
            {f.text_match === true ? ' · Text found on page' : f.text_match === false ? ' · Text match needs review' : ''}</small>
        </div>)}
        {error && <div className="form-error full-field">{error}</div>}
        <div className="modal-actions full-field"><button type="button" className="secondary-button" onClick={() => setReview(null)}>Cancel</button>
          <button className="primary-button" disabled={busy}>{review.doc.status === 'user_reviewed' ? 'Create passport record' : 'Confirm review'} <ArrowRight size={16}/></button></div>
      </form>
    </div></div>}
  </>
}
