import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, json } from '../lib/api'
import { niceDate, formatMoney, type Doc } from '../lib/finance'

export type Obligation = { id: string; name: string; category: string; due: string; amount: string | null; currency: string;
  recurrence: string; lead_days: number | null; document_id: string | null; active: boolean; revision: number }
const blank = { name: '', category: 'emi', due: '', amount: '', currency: 'INR', recurrence: 'once',
  lead_days: '7', document_id: '', active: true }
const kinds = ['emi', 'loan', 'insurance', 'maturity', 'recurring', 'other']
export function Obligations() {
  const [rows, setRows] = useState<Obligation[]>([])
  const [docs, setDocs] = useState<Doc[]>([])
  const [events, setEvents] = useState<(Obligation & { occurrence: string; status: string })[]>([])
  const [nearby, setNearby] = useState<(Obligation & { occurrence: string; status: string })[]>([])
  const [suggestions, setSuggestions] = useState<Partial<Obligation>[]>([])
  const [history, setHistory] = useState<{ action: string; created_at: string }[]>([])
  const [draft, setDraft] = useState<typeof blank | null>(null)
  const [id, setId] = useState('')
  const [error, setError] = useState('')
  const [month, setMonth] = useState(() => new Date().toISOString().slice(0, 7))
  const start = month + '-01'
  const end = new Date(Date.UTC(Number(month.slice(0, 4)), Number(month.slice(5)), 0)).toISOString().slice(0, 10)
  async function load() {
    try {
      const offset = (days: number) => new Date(Date.now() + days * 86400000).toISOString().slice(0, 10)
      const [r, d, s, h, e, near] = await Promise.all([api<Obligation[]>('/obligations'), api<Doc[]>('/documents'),
        api<Partial<Obligation>[]>('/obligations/suggestions'), api<typeof history>('/obligations/history'),
        api<typeof events>('/obligations/calendar?start=' + start + '&end=' + end),
        api<typeof events>('/obligations/calendar?start=' + offset(-30) + '&end=' + offset(30))])
      setRows(r); setDocs(d); setSuggestions(s); setHistory(h); setEvents(e); setNearby(near); setError('')
    } catch (e) { setError((e as Error).message) }
  }
  useEffect(() => { void load() }, [month])
  function edit(r?: Obligation) {
    setId(r?.id || '')
    setDraft(r ? { ...r, amount: r.amount || '', lead_days: r.lead_days == null ? '' : String(r.lead_days),
      document_id: r.document_id || '' } : { ...blank })
  }
  async function save(e: FormEvent) {
    e.preventDefault()
    if (!draft) return
    try {
      const { name, category, due, amount, currency, recurrence, lead_days, document_id, active } = draft
      await api('/obligations' + (id ? '/' + id : ''), json(id ? 'PUT' : 'POST', { name, category, due,
        amount: amount || null, currency, recurrence, lead_days: lead_days === '' ? null : Number(lead_days),
        document_id: document_id || null, active }))
      setDraft(null); await load()
    } catch (e) { setError((e as Error).message) }
  }
  const today = new Date().toISOString().slice(0, 10)
  return <>
    <div className="page-heading"><div><div className="eyebrow">FINANCIAL CONTINUITY</div><h1>Obligation monitor</h1>
      <p>Track deadlines and reminders. Payment status remains unconfirmed.</p></div>
      <button className="primary-button" onClick={() => edit()}>Add obligation</button></div>
    {error && <p role="alert" className="form-error">{error}</p>}
    <section className="panel"><div className="panel-heading calendar-heading"><h2>Obligation calendar</h2>
      <input type="month" aria-label="Calendar month" value={month} onChange={e => e.target.value && setMonth(e.target.value)}/></div>
      <div className="calendar-grid">{['Sun','Mon','Tue','Wed','Thu','Fri','Sat'].map(d => <small key={d}>{d}</small>)}
      {Array.from({ length: new Date(start + 'T00:00:00Z').getUTCDay() }, (_, i) => <div key={'blank'+i}/>)}
      {Array.from({ length: Number(end.slice(-2)) }, (_, i) => {
        const day = month + '-' + String(i + 1).padStart(2, '0')
        return <div className="calendar-day" key={day}><b>{i + 1}</b>{events.filter(v => v.occurrence === day).map(v =>
          <button key={v.id} className={day < today ? 'overdue' : 'upcoming'} onClick={() => edit(rows.find(r => r.id === v.id))}>{v.name}</button>)}</div>
      })}</div>
      <div className="calendar-agenda">
        {events.length ? events.map(v => <button className="record-row" key={v.id + v.occurrence}
          onClick={() => edit(rows.find(r => r.id === v.id))}>
          <span>{niceDate(v.occurrence)}</span><strong>{v.name}</strong><small>{v.status}</small>
        </button>) : <p className="empty-inline">No obligations this month.</p>}
      </div>
    </section>
    <section className="panel record-panel"><h2>Overdue and upcoming</h2><p>Within 30 days of today · UTC dates</p>
      {nearby.map(r => <div className="record-row" key={r.id+r.occurrence}><span className="grow">{r.name} · {r.occurrence}</span>
        <strong>{r.status === 'overdue' ? 'Overdue' : 'Upcoming'}</strong></div>)}
      {!nearby.length && <p className="empty-inline">No deadlines in this range.</p>}</section>
    <section className="panel record-panel"><h2>Scheduled obligations</h2>
      {rows.map(r => <div className="record-row" key={r.id}><div className="row-text grow"><strong>{r.name}</strong>
        <small>{r.category} · {niceDate(r.due)} · {r.recurrence} · {r.active ? r.due < today ? 'Past first due date' : 'Upcoming' : 'Inactive'}</small>
        <small>{r.document_id ? <Link className="text-link" to={'/vault?document=' + r.document_id}>Source: {docs.find(d => d.id === r.document_id)?.filename || 'Document'}</Link> : 'Manual entry'}</small></div>
        <b>{formatMoney(r.amount, r.currency)}</b><button className="secondary-button" onClick={() => edit(r)}>Edit</button>
        <button className="icon-link" aria-label="Delete" onClick={async () => { if (window.confirm('Delete obligation?')) {
          try { await api('/obligations/' + r.id, { method: 'DELETE' }); await load() } catch (e) { setError((e as Error).message) }
        } }}>×</button></div>)}
      {!rows.length && <p className="empty-inline">No obligations yet.</p>}
    </section>
    {!!suggestions.length && <section className="panel record-panel"><h2>Document suggestions</h2><p>Review each date before adding a reminder.</p>
      {suggestions.map((s, i) => <div className="record-row" key={i}><span className="grow">{s.name} · {s.category} · {s.due}</span>
        <button className="secondary-button" onClick={() => { setId(''); setDraft({ ...blank, name: s.name || '',
          category: s.category || 'other', due: s.due || '', amount: String(s.amount ?? ''),
          currency: s.currency || '', document_id: s.document_id || '' }) }}>Review</button></div>)}</section>}
    <section className="panel record-panel"><h2>Change history</h2>{history.map((h, i) => <div className="record-row" key={i}>{h.action} · {niceDate(h.created_at)}</div>)}</section>
    {draft && <div className="modal-overlay"><div className="modal-card"><h2>{id ? 'Edit' : 'Add'} obligation</h2>
      <form className="field-grid" onSubmit={save}>
        <label>Name<input required value={draft.name} onChange={e => setDraft({ ...draft, name: e.target.value })}/></label>
        <label>Category<select value={draft.category} onChange={e => setDraft({ ...draft, category: e.target.value })}>{kinds.map(k => <option key={k}>{k}</option>)}</select></label>
        <label>Due date<input type="date" required value={draft.due} onChange={e => setDraft({ ...draft, due: e.target.value })}/></label>
        <label>Amount<input type="number" min="0" step=".01" value={draft.amount} onChange={e => setDraft({ ...draft, amount: e.target.value })}/></label>
        <label>Currency<select required value={draft.currency} onChange={e => setDraft({ ...draft, currency: e.target.value })}><option value="">Select</option>{['USD','INR','EUR','GBP','CAD','AUD'].map(c => <option key={c}>{c}</option>)}</select></label>
        <label>Recurrence<select value={draft.recurrence} onChange={e => setDraft({ ...draft, recurrence: e.target.value })}>{['once','monthly','quarterly','yearly'].map(c => <option key={c}>{c}</option>)}</select></label>
        <label>Reminder days before<input type="number" min="0" max="90" value={draft.lead_days} onChange={e => setDraft({ ...draft, lead_days: e.target.value })} placeholder="Off"/></label>
        <label>Source document<select value={draft.document_id} onChange={e => setDraft({ ...draft, document_id: e.target.value })}><option value="">Manual</option>{docs.map(d => <option key={d.id} value={d.id}>{d.filename}</option>)}</select></label>
        <label className="check-label"><input type="checkbox" checked={draft.active} onChange={e => setDraft({ ...draft, active: e.target.checked })}/> Active</label>
        <div className="modal-actions full-field"><button type="button" className="secondary-button" onClick={() => setDraft(null)}>Cancel</button><button className="primary-button">Save</button></div>
      </form></div></div>}
  </>
}
