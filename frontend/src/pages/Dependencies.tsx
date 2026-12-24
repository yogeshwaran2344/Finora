import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { Network, Pencil, Plus, Trash2, X } from 'lucide-react'
import { api, json } from '../lib/api'

type Kind = 'record' | 'obligation' | 'contact'
type Ref = { kind: Kind; id: string }
type Node = Ref & { name: string; category: string }
type Edge = { id: string; source: Ref; target: Ref; label: string; updated_at: string }
type MapData = { nodes: Node[]; links: Edge[] }
const key = (r: Ref) => `${r.kind}:${r.id}`
const ref = (s: string): Ref => { const [kind, id] = s.split(':'); return { kind: kind as Kind, id } }
const human = (s: string) => s.replace(/_/g, ' ')

export function Dependencies() {
  const [data, setData] = useState<MapData | null>(null)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState('')
  const [page, setPage] = useState(0)
  const [editor, setEditor] = useState<{ id?: string; source: string; target: string; label: string } | null>(null)
  const [busy, setBusy] = useState(false)
  async function load() {
    try {
      const result = await api<MapData>('/dependencies')
      setData(result); setError('')
      setSelected(old => result.nodes.some(n => key(n) === old) ? old : result.nodes[0] ? key(result.nodes[0]) : '')
    } catch (e) { setError((e as Error).message) }
  }
  useEffect(() => { void load() }, [])
  const nodes = data?.nodes || [], links = data?.links || []
  const byKey = new Map(nodes.map(n => [key(n), n]))
  const related = links.filter(l => key(l.source) === selected || key(l.target) === selected)
  const neighbors = [...new Set(related.map(l => key(l.source) === selected ? key(l.target) : key(l.source)))].filter(k => byKey.has(k))
  const visible = neighbors.slice(page * 8, page * 8 + 8)
  const points = visible.map((k, i) => ({ k, x: 300 + 195 * Math.cos(2 * Math.PI * i / visible.length - Math.PI / 2),
    y: 220 + 150 * Math.sin(2 * Math.PI * i / visible.length - Math.PI / 2) }))
  function select(k: string) { setSelected(k); setPage(0) }
  async function save(e: FormEvent) {
    e.preventDefault(); if (!editor) return
    setBusy(true); setError('')
    try {
      await api('/dependencies' + (editor.id ? '/' + editor.id : ''), json(editor.id ? 'PUT' : 'POST',
        { source: ref(editor.source), target: ref(editor.target), label: editor.label }))
      select(editor.source); setEditor(null); await load()
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  async function remove(id: string) {
    if (!window.confirm('Delete this relationship? The underlying records will remain.')) return
    try { await api('/dependencies/' + id, { method: 'DELETE' }); setPage(0); await load() }
    catch (e) { setError((e as Error).message) }
  }
  function edit(link?: Edge) {
    setError('')
    setEditor(link ? { id: link.id, source: key(link.source), target: key(link.target), label: link.label } :
      { source: selected || (nodes[0] ? key(nodes[0]) : ''), target: '', label: '' })
  }
  return <>
    <div className="page-heading"><div><div className="eyebrow">WORKSPACE</div><h1>Financial dependencies</h1>
      <p>Map how your recorded finances, obligations and trusted contacts relate.</p></div>
      <button className="primary-button" disabled={nodes.length < 2} onClick={() => edit()}><Plus size={16}/> Add relationship</button></div>
    {error && <div className="form-error" role="alert">{error}</div>}
    {!data && !error && <div className="empty-inline" role="status">Loading dependencies…</div>}
    {data && !nodes.length && <section className="panel"><h2>No items to connect yet</h2>
      <p>Add records, obligations or contacts to build your map.</p><div className="welcome-actions">
        <Link className="secondary-button" to="/passport">Financial passport</Link><Link className="secondary-button" to="/obligations">Obligations</Link>
        <Link className="secondary-button" to="/contacts">Trusted contacts</Link></div></section>}
    {!!nodes.length && <section className="panel dependency-panel"><div className="panel-heading"><div><h2>Relationship map</h2>
      <p>Select an item to explore its recorded connections.</p></div><Network size={20}/></div>
      <label className="dependency-select">Selected item<select value={selected} onChange={e => select(e.target.value)}>
        {nodes.map(n => <option key={key(n)} value={key(n)}>{n.name} · {human(n.category)} · {n.kind}</option>)}</select></label>
      <svg className="dependency-graph" viewBox="0 0 600 440" aria-label="Selected item and connected items">
        {points.map(p => <line key={p.k} x1="300" y1="220" x2={p.x} y2={p.y} stroke="currentColor" strokeOpacity=".32" strokeWidth="2"/>)}
        {[{ k: selected, x: 300, y: 220 }, ...points].filter(p => byKey.has(p.k)).map(p => {
          const n = byKey.get(p.k)!
          return <g key={p.k} role="button" tabIndex={0} aria-label={'Select ' + n.name} onClick={() => select(p.k)}
            onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(p.k) } }}>
            <circle cx={p.x} cy={p.y} r={p.k === selected ? 29 : 20} fill={p.k === selected ? '#147c68' : '#52768b'}/>
            <text x={p.x} y={p.y + (p.k === selected ? 46 : 36)} textAnchor="middle">{n.name.length > 20 ? n.name.slice(0, 19) + '…' : n.name}</text>
          </g>
        })}
      </svg>
      {neighbors.length > 8 && <div className="modal-actions"><button className="secondary-button" disabled={!page} onClick={() => setPage(page - 1)}>Previous</button>
        <span>Page {page + 1} of {Math.ceil(neighbors.length / 8)}</span><button className="secondary-button" disabled={(page + 1) * 8 >= neighbors.length} onClick={() => setPage(page + 1)}>Next</button></div>}
      <h3>Connections</h3>{related.length ? related.map(l => <div className="record-row" key={l.id}>
        <div className="row-text grow"><strong>{byKey.get(key(l.source))?.name} → {byKey.get(key(l.target))?.name}</strong><small>{l.label}</small></div>
        <button className="icon-link" aria-label="Edit relationship" onClick={() => edit(l)}><Pencil size={16}/></button>
        <button className="icon-link" aria-label="Delete relationship" onClick={() => void remove(l.id)}><Trash2 size={16}/></button>
      </div>) : <p className="empty-inline">This item has no recorded connections.</p>}
    </section>}
    {editor && <div className="modal-overlay"><div className="modal-card" role="dialog" aria-modal="true" aria-label="Relationship editor">
      <div className="modal-heading"><h2>{editor.id ? 'Edit' : 'Add'} relationship</h2><button className="icon-link" aria-label="Close" onClick={() => setEditor(null)}><X size={16}/></button></div>
      <form className="field-grid" onSubmit={save}>
        {(['source', 'target'] as const).map(side => <label key={side}>{side === 'source' ? 'From' : 'To'}<select required value={editor[side]}
          onChange={e => setEditor({ ...editor, [side]: e.target.value })}><option value="">Select item</option>
          {nodes.map(n => <option key={key(n)} value={key(n)}>{n.name} · {human(n.category)} · {n.kind}</option>)}</select></label>)}
        <label className="full-field">Relationship description<input required minLength={2} maxLength={80} placeholder="e.g. funds repayment"
          value={editor.label} onChange={e => setEditor({ ...editor, label: e.target.value })}/></label>
        {error && <p role="alert" className="form-error full-field">{error}</p>}
        <div className="modal-actions full-field"><button type="button" className="secondary-button" onClick={() => setEditor(null)}>Cancel</button>
          <button className="primary-button" disabled={busy || !editor.target || editor.source === editor.target}>Save relationship</button></div>
      </form></div></div>}
  </>
}
