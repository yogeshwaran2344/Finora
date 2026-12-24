import { useEffect, useState, type FormEvent } from 'react'
import { ShieldCheck } from 'lucide-react'
import { api, json } from '../lib/api'
import { useSession, type User } from '../lib/session'

export function SettingsPage() {
  const { user, setUser } = useSession()
  const [name, setName] = useState(user?.full_name || '')
  const [phone, setPhone] = useState(user?.phone || '')
  const [secret, setSecret] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [googleConfigured, setGoogleConfigured] = useState(false)
  useEffect(() => {
    api<{ configured: boolean }>('/auth/google/status').then(s => setGoogleConfigured(s.configured)).catch(() => {})
    if (new URLSearchParams(window.location.search).get('google') === 'linked') {
      setMessage('Google account linked.')
      window.history.replaceState(null, '', '/settings')
    }
  }, [])
  async function action(fn: () => Promise<void>) {
    setError(''); setMessage('')
    try { await fn() } catch (e) { setError((e as Error).message) }
  }
  function profile(e: FormEvent) {
    e.preventDefault()
    void action(async () => {
      setUser(await api<User>('/auth/me', json('PATCH', { full_name: name, phone }))); setMessage('Profile updated.')
    })
  }
  function setup(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    void action(async () => {
      const result = await api<{ secret: string }>('/auth/mfa/setup', json('POST', { password: data.get('password') }))
      setSecret(result.secret); setMessage('Add the setup key to your authenticator, then enter its code.')
    })
  }
  function enable(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    void action(async () => {
      setUser(await api<User>('/auth/mfa/enable', json('POST', { code: data.get('code') })))
      setSecret(''); setMessage('Multi-factor authentication enabled.')
    })
  }
  function disable(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    void action(async () => {
      setUser(await api<User>('/auth/mfa/disable', json('POST', { password: data.get('password'), code: data.get('code') })))
      setMessage('Multi-factor authentication disabled.')
    })
  }
  function linkGoogle(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    void action(async () => {
      const result = await api<{ authorization_url: string }>('/auth/google/link', json('POST', { password: data.get('password') }))
      window.location.assign(result.authorization_url)
    })
  }
  return <>
    <div className="page-heading"><div><div className="eyebrow"><span className="eyebrow-line"/> ACCOUNT</div><h1>User settings</h1>
      <p>Manage your profile and account security.</p></div></div>
    {error && <div className="form-error" role="alert">{error}</div>}{message && <div className="auth-result" role="status">{message}</div>}
    {user?.password_set === false && <section className="panel settings-panel"><h2>Set up a password</h2>
      <p>Password-protected actions require a password. Request a secure link at your account email to set one.</p>
      <button className="secondary-button" onClick={() => void action(async () => {
        await api('/auth/forgot-password', json('POST', { email: user.email }))
        setMessage('If eligible, a password setup link has been sent to your email.')
      })}>Send password setup link</button></section>}
    <section className="panel settings-panel"><div className="panel-heading"><div><h2>Profile</h2><p>{user?.email}</p></div></div>
      <form className="field-grid" onSubmit={profile}>
        <label>Full name<input value={name} onChange={e => setName(e.target.value)} minLength={2} maxLength={100} required/></label>
        <label>Phone number<input type="tel" value={phone} onChange={e => setPhone(e.target.value)} pattern="[+][1-9][0-9]{7,14}" required/></label>
        <div className="full-field"><button className="primary-button">Save profile</button></div>
      </form></section>
    <section className="panel settings-panel"><div className="panel-heading"><div><h2>Google sign-in</h2>
      <p>{user?.google_linked ? 'Your Google account is linked.' : googleConfigured ? 'Link your Google account using your current password.' : 'Google sign-in is not configured on this server.'}</p></div></div>
      {!user?.google_linked && googleConfigured && <form className="field-grid" onSubmit={linkGoogle}>
        <label>Current password<input name="password" type="password" autoComplete="current-password" required/></label>
        <div className="full-field"><button className="secondary-button">Link Google account</button></div>
      </form>}
    </section>
    <section className="panel settings-panel"><div className="panel-heading"><div><h2>Multi-factor authentication</h2>
      <p>{user?.mfa_enabled ? 'Authenticator enabled' : 'Add an authenticator app for an extra layer of security.'}</p></div><ShieldCheck size={20} className="muted-icon"/></div>
      {user?.mfa_enabled ? <form className="field-grid" onSubmit={disable}>
        <label>Password<input name="password" type="password" autoComplete="current-password" required/></label>
        <label>Authenticator code<input name="code" inputMode="numeric" pattern="[0-9]{6}" required/></label>
        <div className="full-field"><button className="secondary-button">Disable MFA</button></div>
      </form> : secret ? <form className="field-grid" onSubmit={enable}>
        <div className="full-field setup-key">Authenticator setup key <code>{secret}</code></div>
        <label>Authenticator code<input name="code" inputMode="numeric" pattern="[0-9]{6}" required/></label>
        <div className="full-field"><button className="primary-button">Enable MFA</button></div>
      </form> : <form className="field-grid" onSubmit={setup}>
        <label>Current password<input name="password" type="password" autoComplete="current-password" required/></label>
        <div className="full-field"><button className="primary-button">Set up authenticator</button></div>
      </form>}
    </section>
  </>
}
