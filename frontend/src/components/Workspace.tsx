import { useState } from 'react'
import { NavLink, Outlet, Link, useLocation, useNavigate } from 'react-router-dom'
import {
  LayoutDashboard, BookOpenText, FolderLock, ReceiptText, UsersRound, ShieldCheck,
  Sparkles, Settings, Menu, X, ChevronDown, ChevronRight, LogIn, LogOut, Network,
} from 'lucide-react'
import { BrandMark } from './Brand'
import { useSession } from '../lib/session'

const groups = [
  { label: 'Workspace', items: [
    { path: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { path: '/passport', label: 'Financial passport', icon: BookOpenText },
    { path: '/vault', label: 'Document vault', icon: FolderLock },
    { path: '/obligations', label: 'Obligations', icon: ReceiptText },
    { path: '/dependencies', label: 'Dependency map', icon: Network },
  ] },
  { label: 'Continuity', items: [
    { path: '/contacts', label: 'Trusted contacts', icon: UsersRound },
    { path: '/emergency', label: 'Emergency access', icon: ShieldCheck },
    { path: '/assistant', label: 'Legacy assistant', icon: Sparkles },
  ] },
]

export function Workspace() {
  const { user, signOut } = useSession()
  const [menuOpen, setMenuOpen] = useState(false)
  const [profileOpen, setProfileOpen] = useState(false)
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const page = [...groups.flatMap(g => g.items), { path: '/demo', label: 'Dashboard' }, { path: '/settings', label: 'Settings' }].find(i => i.path === pathname)
  const name = user?.full_name || 'Demo workspace'
  const initials = name.split(' ').map(s => s[0]).slice(0, 2).join('').toUpperCase()
  async function handleSignOut() {
    try { await signOut(); setProfileOpen(false); navigate('/login') }
    catch { setProfileOpen(false); window.alert('Could not sign out. Please try again.') }
  }
  return <div className={`workspace ${pathname === '/dashboard' || pathname === '/preview' ? 'dashboard-theme' : ''}`}>
    {menuOpen && <button className="mobile-backdrop" aria-label="Close navigation" onClick={() => setMenuOpen(false)}/>}
    <aside className={`sidebar ${menuOpen ? 'sidebar-open' : ''}`}>
      <Link to="/welcome" className="brand" onClick={() => setMenuOpen(false)}><BrandMark size={39}/><span>FINORA</span></Link>
      <button className="sidebar-close" onClick={() => setMenuOpen(false)} aria-label="Close navigation"><X size={20}/></button>
      <div className="side-divider"/>
      <nav aria-label="Main navigation">
        {groups.map(group => <div className="nav-group" key={group.label}>
          <div className="nav-label">{group.label}</div>
          {group.items.map(({ path, label, icon: Icon }) => <NavLink key={path} to={pathname === '/demo' && path === '/dashboard' ? '/demo' : path}
            className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}
            onClick={() => setMenuOpen(false)}><Icon size={19} strokeWidth={1.8}/><span>{label}</span></NavLink>)}
        </div>)}
      </nav>
      <div className="side-bottom">
        <NavLink to="/settings" className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`} onClick={() => setMenuOpen(false)}>
          <Settings size={19} strokeWidth={1.8}/> <span>Settings</span>
        </NavLink>
        <div className="side-foot"><ShieldCheck size={15}/> Financial continuity</div>
      </div>
    </aside>
    <div className="workspace-main">
      <header className="topbar">
        <div className="breadcrumbs">
          <button className="menu-toggle" aria-label="Open navigation" onClick={() => setMenuOpen(true)}><Menu size={22}/></button>
          <span className="crumb-root">Workspace</span><ChevronRight size={15} className="crumb-arrow"/><strong>{page?.label || 'Dashboard'}</strong>
        </div>
        <div className="top-actions">
        {!user && <Link className="secondary-button sign-in-link" to="/login">Sign in</Link>}
        <div className="profile-wrap">
          <button className="profile-button" aria-expanded={profileOpen} onClick={() => setProfileOpen(!profileOpen)}>
            <span className="avatar">{initials}</span><span className="profile-text"><b>{name}</b><small>{user ? 'Account' : 'Demo account'}</small></span><ChevronDown size={16}/>
          </button>
          {profileOpen && <div className="profile-menu">
            <Link to="/settings" onClick={() => setProfileOpen(false)}><Settings size={16}/> Settings</Link>
            {user ? <button onClick={handleSignOut}><LogOut size={16}/> Sign out</button> :
              <><Link to="/login" onClick={() => setProfileOpen(false)}><LogIn size={16}/> Sign in</Link>
                <Link to="/register" onClick={() => setProfileOpen(false)}>Create account</Link></>}
          </div>}
        </div></div>
      </header>
      <main className="content"><Outlet/></main>
    </div>
  </div>
}
