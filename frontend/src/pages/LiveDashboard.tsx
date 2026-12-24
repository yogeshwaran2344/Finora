import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Landmark, ReceiptText, ShieldCheck, BookOpenText, ArrowRight, ArrowUpRight, FileText, Umbrella, Scale, Wallet } from 'lucide-react'
import { DashboardSeal } from '../components/DashboardSeal'
import { api } from '../lib/api'
import { categories, formatMoney, niceDate, statusLabel, type Category, type Summary } from '../lib/finance'

const colors = ['#c6ac7a', '#799582', '#9eab8e', '#a88869', '#697b73', '#d0bd98']
function Allocation({ values, currency }: { values: Record<string, number>; currency: string }) {
  const items = Object.entries(values).filter(([, n]) => n > 0)
  const total = items.reduce((s, [, n]) => s + n, 0)
  let offset = 0
  const circumference = 2 * Math.PI * 69
  if (!total) return <div className="empty-inline">Add an asset to see its allocation here.</div>
  return <div className="allocation-body">
    <div className="donut"><svg viewBox="0 0 180 180" role="img" aria-label="Declared asset allocation">
      {items.map(([name, n], i) => {
        const length = n / total * circumference
        const start = offset; offset += length
        return <circle key={name} cx="90" cy="90" r="69" fill="none" stroke={colors[i % colors.length]} strokeWidth="25"
          strokeDasharray={`${Math.max(0, length - 3)} ${circumference - Math.max(0, length - 3)}`} strokeDashoffset={-start} transform="rotate(-90 90 90)"/>
      })}</svg><div className="donut-center"><small>Total assets</small><strong>{formatMoney(total, currency)}</strong></div></div>
    <div className="legend">{items.map(([name, n], i) => <div key={name} className="legend-row"><span className="legend-dot" style={{ background: colors[i % colors.length] }}/>
      <span>{categories[name as Category] || name}</span><b>{Math.round(n / total * 100)}%</b></div>)}</div>
  </div>
}
export function LiveDashboard() {
  const [data, setData] = useState<Summary | null>(null)
  const [error, setError] = useState('')
  const [currency, setCurrency] = useState('INR')
  const load = useCallback(async () => {
    setError('')
    try {
      const d = await api<Summary>('/records/summary/dashboard')
      setData(d); setCurrency(d.currencies.INR ? 'INR' : Object.keys(d.currencies)[0] || 'INR')
    } catch (e) { setError((e as Error).message) }
  }, [])
  useEffect(() => { void load() }, [load])
  const group = data?.currencies[currency]
  const upcoming = [...(data?.monitor_upcoming || []), ...(data?.upcoming || []).filter(r =>
    !data?.monitor_upcoming?.some(o => o.name.toLowerCase() === r.name.toLowerCase() && o.due_date === r.due_date))]
    .sort((a,b) => (a.due_date || '').localeCompare(b.due_date || '')).slice(0,5)
  return <>
    <div className="page-heading"><div><div className="eyebrow"><span className="eyebrow-line"/> OVERVIEW</div>
      <h1>Financial dashboard</h1><p>Your user-declared financial position and continuity at a glance.</p></div>
      <span className="preview-badge"><span/> Declared data</span></div>
    {error && <div role="alert" className="form-error">{error} <button className="secondary-button" onClick={() => void load()}>Retry</button></div>}
    {!data && !error && <div role="status" className="empty-inline">Loading financial overview…</div>}
    <section className="passport-banner"><div className="banner-copy"><div className="banner-kicker"><ShieldCheck size={15}/> FINANCIAL CONTINUITY</div>
      <h2>Your financial passport</h2><p>Keep your financial records organized and up to date.</p>
      <Link to="/passport" className="banner-link">Manage passport <ArrowRight size={16}/></Link></div><DashboardSeal/></section>
    <div className="currency-line"><span>Amounts in</span><select value={currency} onChange={e => setCurrency(e.target.value)}>
      {[...new Set(['INR', ...Object.keys(data?.currencies || {})])].map(c => <option key={c}>{c}</option>)}</select></div>
    <section className="metrics live-metrics">
      {[
        { title: 'Declared assets', value: formatMoney(group ? group.assets : null, currency), icon: Landmark, color: 'blue' },
        { title: 'Outstanding liabilities', value: formatMoney(group ? group.liabilities : null, currency), icon: ReceiptText, color: 'amber' },
        { title: 'Estimated net position', value: formatMoney(group ? group.net : null, currency), icon: Scale, color: 'green' },
        { title: 'Insurance policies', value: String(data?.insurance_count || 0), icon: Umbrella, color: 'green' },
        { title: 'Active liabilities', value: String(data?.active_liability_count || 0), icon: Wallet, color: 'blue' },
      ].map(({ title, value, icon: Icon, color }) => <div className="metric-card" key={title}>
        <div className="metric-top"><span className={`metric-icon ${color}`}><Icon size={19}/></span><span className="metric-caption">{title}</span></div>
        <div className="metric-value">{data ? value : '—'}</div><div className="metric-sub">{value === '—' ? 'Missing balances' : 'User-declared'}</div>
      </div>)}
    </section>
    <div className="dashboard-grid">
      <section className="panel"><div className="panel-heading"><div><h2>Asset allocation</h2><p>{group?.assets_complete === false ? 'Known balances only · Some balances are missing' : 'Declared assets by category'}</p></div></div>
        <Allocation values={group?.allocation || {}} currency={currency}/></section>
      <section className="panel"><div className="panel-heading"><div><h2>Upcoming obligations</h2><p>Next recorded due dates</p></div>
        <Link className="icon-link" to="/obligations" aria-label="Manage obligations"><ArrowUpRight size={18}/></Link></div>
        <div className="item-list">{upcoming.length ? upcoming.map(r => <div className="list-row" key={r.id}>
          <span className="list-icon"><ReceiptText size={18}/></span><div className="row-text"><strong>{r.name}</strong><small>Due {niceDate(r.due_date!)}</small></div>
          <b className="row-amount">{formatMoney(r.payment_amount, r.currency)}</b></div>) :
          <div className="empty-inline">{data ? 'No upcoming obligations recorded.' : 'Overview unavailable until data loads.'}</div>}</div>
      </section>
    </div>
    <section className="panel activity-panel"><div className="panel-heading"><div><h2>Recently uploaded documents</h2><p>Private files in your vault</p></div>
      <Link className="icon-link" to="/vault" aria-label="Open document vault"><ArrowUpRight size={18}/></Link></div>
      <div className="activity-list">{data?.documents.length ? data.documents.map(d => <div className="activity-row" key={d.id}>
        <span className="list-icon"><FileText size={18}/></span><div className="row-text"><strong>{d.filename}</strong><small>{statusLabel(d.status)}</small></div>
        <span className="activity-time">{niceDate(d.created_at)}</span></div>) : <div className="empty-inline">{data ? 'No documents uploaded yet.' : 'Overview unavailable until data loads.'}</div>}</div>
    </section>
    <p className="data-note"><BookOpenText size={15}/> Figures reflect your declarations, not live bank balances. Currencies are never combined.</p>
  </>
}
