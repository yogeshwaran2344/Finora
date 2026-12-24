import { Link } from 'react-router-dom'
import { ArrowRight, ArrowUpRight, Landmark, ReceiptText, ShieldCheck, BookOpenText, House, CreditCard, Car, FileText, UsersRound, ChartNoAxesCombined, CircleCheck } from 'lucide-react'
import { DashboardSeal } from '../components/DashboardSeal'
import { allocation, obligations, activity, money, dueDate } from '../data/preview'

const obligationIcons = { home: House, card: CreditCard, car: Car }
const activityIcons = { file: FileText, contact: UsersRound, chart: ChartNoAxesCombined }
const total = allocation.reduce((sum, item) => sum + item.value, 0)

function AllocationChart() {
  const radius = 69
  const circumference = 2 * Math.PI * radius
  let offset = 0
  return <div className="allocation-body">
    <div className="donut">
      <svg viewBox="0 0 180 180" role="img" aria-label="Asset allocation chart">
        {allocation.map(item => {
          const length = item.value / total * circumference
          const current = offset
          offset += length
          return <circle key={item.name} cx="90" cy="90" r={radius} fill="none" stroke={item.color}
            strokeWidth="25" strokeDasharray={`${Math.max(0, length - 3)} ${circumference - Math.max(0, length - 3)}`}
            strokeDashoffset={-current} transform="rotate(-90 90 90)"/>
        })}
      </svg>
      <div className="donut-center"><small>Total assets</small><strong>{money(total)}</strong></div>
    </div>
    <div className="legend">{allocation.map(item => <div className="legend-row" key={item.name}>
      <span className="legend-dot" style={{ background: item.color }}/><span>{item.name}</span>
      <b>{Math.round(item.value / total * 100)}%</b>
    </div>)}</div>
  </div>
}

export function Dashboard() {
  return <>
    <div className="page-heading">
      <div><div className="eyebrow"><span className="eyebrow-line"/> OVERVIEW</div><h1>Financial dashboard</h1>
        <p>Your financial position and continuity at a glance.</p></div>
      <span className="preview-badge"><span/> Demo preview</span>
    </div>
    <section className="passport-banner">
      <div className="banner-copy">
        <div className="banner-kicker"><ShieldCheck size={15}/> FINANCIAL CONTINUITY</div>
        <h2>Your financial passport</h2>
        <p>Keep your financial picture organized and ready for the people you trust.</p>
        <Link to="/passport" className="banner-link">Explore passport <ArrowRight size={16}/></Link>
      </div>
      <DashboardSeal/>
    </section>
    <section className="metrics" aria-label="Financial summary">
      <div className="metric-card">
        <div className="metric-top"><span className="metric-icon blue"><Landmark size={20}/></span><span className="metric-caption">Assets</span></div>
        <div className="metric-value">{money(total)}</div><div className="metric-sub">Across 4 asset categories</div>
      </div>
      <div className="metric-card">
        <div className="metric-top"><span className="metric-icon amber"><ReceiptText size={20}/></span><span className="metric-caption">Obligations</span></div>
        <div className="metric-value">{money(4218000)}</div><div className="metric-sub">Outstanding balance</div>
      </div>
      <div className="metric-card">
        <div className="metric-top"><span className="metric-icon green"><BookOpenText size={20}/></span><span className="metric-caption">Passport readiness</span></div>
        <div className="metric-value">75<span className="percent">%</span></div>
        <div className="progress-track"><span/></div><div className="metric-sub">6 of 8 sections complete</div>
      </div>
    </section>
    <div className="dashboard-grid">
      <section className="panel allocation-panel">
        <div className="panel-heading"><div><h2>Asset allocation</h2><p>Distribution of your assets</p></div></div>
        <AllocationChart/>
      </section>
      <section className="panel obligations-panel">
        <div className="panel-heading"><div><h2>Upcoming obligations</h2><p>Next payments due</p></div>
          <Link className="icon-link" to="/obligations" aria-label="View obligations"><ArrowUpRight size={18}/></Link></div>
        <div className="item-list">{obligations.map(item => {
          const Icon = obligationIcons[item.icon]
          return <div className="list-row" key={item.name}>
            <span className="list-icon"><Icon size={18}/></span>
            <div className="row-text"><strong>{item.name}</strong><small>Due {dueDate(item.days)}</small></div>
            <b className="row-amount">{money(item.amount)}</b>
          </div>
        })}</div>
      </section>
    </div>
    <section className="panel activity-panel">
      <div className="panel-heading"><div><h2>Recent activity</h2><p>Latest updates to your workspace</p></div><CircleCheck size={19} className="muted-icon"/></div>
      <div className="activity-list">{activity.map(item => {
        const Icon = activityIcons[item.icon as keyof typeof activityIcons]
        return <div className="activity-row" key={item.title}><span className="list-icon"><Icon size={18}/></span>
          <div className="row-text"><strong>{item.title}</strong><small>{item.detail}</small></div><span className="activity-time">{item.time}</span></div>
      })}</div>
    </section>
  </>
}
