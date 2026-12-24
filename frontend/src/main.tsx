import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom'
import { Workspace } from './components/Workspace'
import { Dashboard } from './pages/Dashboard'
import { Welcome } from './pages/Pages'
import { AuthPage } from './pages/Auth'
import { LiveDashboard } from './pages/LiveDashboard'
import { Passport } from './pages/Passport'
import { Vault } from './pages/Vault'
import { SettingsPage } from './pages/Settings'
import { Obligations } from './pages/Obligations'
import { Contacts, Emergency, RequestPage } from './pages/Continuity'
import { Legacy } from './pages/Legacy'
import { Dependencies } from './pages/Dependencies'
import { DemoExperience } from './pages/DemoExperience'
import { SessionProvider, useSession } from './lib/session'
import './styles.css'
import './demo.css'
import './dashboard-theme.css'

function Protected() {
  const { user, loading } = useSession()
  const location = useLocation()
  if (loading) return <div className="empty-inline">Loading workspace…</div>
  if (user?.is_demo) return <Navigate to="/demo" replace/>
  return user ? <Workspace/> : <Navigate to="/login" state={{ from: location.pathname + location.search }} replace/>
}
function App() {
  return <BrowserRouter><SessionProvider><Routes>
    <Route path="/" element={<Navigate to="/welcome" replace/>}/>
    <Route path="/welcome" element={<Welcome/>}/>
    <Route path="/invite" element={<RequestPage invite/>}/>
    <Route path="/emergency-request" element={<RequestPage/>}/>
    {(['login', 'register', 'forgot', 'verify', 'reset', 'resend'] as const).map(mode =>
      <Route key={mode} path={`/${mode}`} element={<AuthPage key={mode} mode={mode}/>}/>)}
    <Route path="/demo" element={<DemoExperience/>}/>
    <Route element={<Workspace/>}><Route path="/preview" element={<Dashboard/>}/></Route>
    <Route element={<Protected/>}>
      <Route path="/dashboard" element={<LiveDashboard/>}/>
      <Route path="/passport" element={<Passport/>}/>
      <Route path="/vault" element={<Vault/>}/>
      <Route path="/obligations" element={<Obligations/>}/>
      <Route path="/dependencies" element={<Dependencies/>}/>
      <Route path="/contacts" element={<Contacts/>}/>
      <Route path="/emergency" element={<Emergency/>}/>
      <Route path="/assistant" element={<Legacy/>}/>
      <Route path="/settings" element={<SettingsPage/>}/>
    </Route>
    <Route path="*" element={<Navigate to="/welcome" replace/>}/>
  </Routes></SessionProvider></BrowserRouter>
}

ReactDOM.createRoot(document.getElementById('root')!).render(<React.StrictMode><App/></React.StrictMode>)
