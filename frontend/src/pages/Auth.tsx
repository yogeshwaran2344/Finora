import { useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate, useLocation } from 'react-router-dom'
import { ArrowRight, Eye, EyeOff, LockKeyhole, Mail, Moon, Sun } from 'lucide-react'
import { BrandMark } from '../components/Brand'
import { SignInScene } from '../components/SignInScene'
import './auth-experience.css'
import { api, baseUrl, json } from '../lib/api'
import { useSession, type User } from '../lib/session'

type Mode = 'login' | 'register' | 'forgot' | 'verify' | 'reset' | 'resend'
const workspacePaths = ['/dashboard','/passport','/vault','/obligations','/dependencies','/contacts','/emergency','/assistant','/settings']
function safeWorkspacePath(path?: string | null) {
  return path && workspacePaths.includes(path.split('?')[0]) ? path : null
}
function destinationAfterSignIn(requested?: string) {
  const saved = sessionStorage.getItem('finpass-google-return')
  sessionStorage.removeItem('finpass-google-return')
  return sessionStorage.getItem('finpass-invite') ? '/invite' :
    sessionStorage.getItem('finpass-qr') ? '/emergency-request' :
      safeWorkspacePath(requested) || safeWorkspacePath(saved) || '/dashboard'
}
export function AuthPage({ mode }: { mode: Mode }) {
  const navigate = useNavigate()
  const location = useLocation()
  const { setUser } = useSession()
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [showPassword, setShowPassword] = useState(false)
  const [challenge, setChallenge] = useState(() => new URLSearchParams(window.location.search).get('google') === 'mfa' ? 'google' : '')
  const [emailOtp, setEmailOtp] = useState(() => new URLSearchParams(window.location.search).get('google') === 'otp' ? 'google' : '')
  const [otpEmail, setOtpEmail] = useState('')
  const [otpNotice, setOtpNotice] = useState('')
  const [remember, setRemember] = useState(false)
  const [googleConfigured, setGoogleConfigured] = useState<boolean | null>(null)
  const [googleStatusError, setGoogleStatusError] = useState(false)
  const [localMailbox, setLocalMailbox] = useState(false)
  const [theme, setTheme] = useState(() => localStorage.getItem('finpass-login-theme') === 'dark' ? 'dark' : 'light')
  const [token] = useState(() => new URLSearchParams(window.location.hash.slice(1)).get('token') || '')
  const titles = { login: 'Welcome back', register: 'Create your account', forgot: 'Reset your password', verify: 'Verify your account', reset: 'Choose a new password', resend: 'Request a verification link' }
  useEffect(() => {
    let cancelled = false
    if (import.meta.env.DEV) api<{ local_capture: boolean }>('/auth/email/status')
      .then(result => { if (!cancelled) setLocalMailbox(result.local_capture) }).catch(() => {})
    return () => { cancelled = true }
  }, [])
  useEffect(() => {
    if (mode !== 'login') return
    let cancelled = false
    api<{ configured: boolean }>('/auth/google/status').then(s => { if (!cancelled) setGoogleConfigured(s.configured) })
      .catch(() => { if (!cancelled) setGoogleStatusError(true) })
    const result = new URLSearchParams(window.location.search).get('google')
    if (result === 'success') {
      api<User>('/auth/me').then(user => {
        if (!cancelled) { setUser(user); navigate(destinationAfterSignIn(), { replace: true }) }
      }).catch(() => { if (!cancelled) setError('Google sign-in could not be completed. Please try again.') })
    } else if (result === 'error' || result === 'link_required') {
      setError(result === 'link_required' ? 'Sign in with your password, then link Google in Settings.' : 'Google sign-in could not be completed. Please try again.')
      window.history.replaceState(null, '', '/login')
    }
    return () => { cancelled = true }
  }, [mode, navigate, setUser])
  function toggleTheme() {
    const next = theme === 'light' ? 'dark' : 'light'
    setTheme(next); localStorage.setItem('finpass-login-theme', next)
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setError(''); setMessage(''); setBusy(true)
    const data = new FormData(event.currentTarget)
    const get = (key: string) => String(data.get(key) || '')
    try {
      if (emailOtp) {
        const result = await api<{ user?: User; mfa_token?: string }>(emailOtp === 'google' ? '/auth/google/otp' : '/auth/email-otp/verify',
          json('POST', emailOtp === 'google' ? { code: get('code') } : { token: emailOtp, code: get('code'), remember }))
        setEmailOtp('')
        if (result.mfa_token) { setChallenge(result.mfa_token); return }
        if (!result.user) throw new Error('Unexpected response')
        setUser(result.user)
        navigate(mode === 'register' || mode === 'resend' ? '/dashboard' :
          destinationAfterSignIn((location.state as { from?: string } | null)?.from), { replace: true })
        return
      }
      if (mode === 'login') {
        const result = await api<{ user?: User; mfa_token?: string; email_otp_token?: string }>(challenge === 'google' ? '/auth/google/mfa' : challenge ? '/auth/mfa/verify' : '/auth/login',
          json('POST', challenge === 'google' ? { code: get('code') } : challenge ? { token: challenge, code: get('code'), remember } : { email: get('email'), password: get('password'), remember }))
        if (result.email_otp_token) { setOtpEmail(get('email')); setEmailOtp(result.email_otp_token); return }
        if (result.mfa_token) { setChallenge(result.mfa_token); return }
        if (!result.user) throw new Error('Unexpected response')
        const requested = (location.state as { from?: string } | null)?.from
        setUser(result.user); navigate(destinationAfterSignIn(requested), { replace: true }); return
      }
      const endpoint = { register: '/auth/register', forgot: '/auth/forgot-password', verify: '/auth/verify', reset: '/auth/reset-password', resend: '/auth/resend-verification' }[mode]
      const payload = mode === 'register' ? { full_name: get('name'), email: get('email'), phone: get('phone'), password: get('password'), confirm_password: get('confirm') } :
        (mode === 'forgot' || mode === 'resend') ? { email: get('email') } :
          mode === 'reset' ? { token, password: get('password'), confirm_password: get('confirm') } : { token }
      if ((mode === 'register' || mode === 'reset') && get('password') !== get('confirm')) throw new Error('Passwords do not match')
      if (mode === 'register') {
        const phone = get('phone').trim().replace(/[\s()-]/g, '')
        if (!/^(?:[6-9][0-9]{9}|\+[1-9][0-9]{7,14})$/.test(phone)) {
          throw new Error('Enter a 10-digit Indian mobile number or an international number starting with + and the country code.')
        }
      }
      const result = await api<{ message: string; email_otp_token?: string }>(endpoint, json('POST', payload))
      if (result.email_otp_token) { setOtpEmail(get('email')); setEmailOtp(result.email_otp_token); return }
      setMessage(result.message)
      if (mode === 'verify' || mode === 'reset') window.history.replaceState(null, '', window.location.pathname)
    } catch (err) { setError(err instanceof TypeError ? 'Cannot reach the API. Check that the backend is running.' : err instanceof Error ? err.message : 'Request failed') }
    finally { setBusy(false) }
  }
  async function resendCode() {
    setBusy(true); setError(''); setOtpNotice('')
    try {
      if (emailOtp === 'google') await api('/auth/google/otp/resend', json('POST', {}))
      else {
        const result = await api<{ email_otp_token: string }>('/auth/email-otp/resend', json('POST', { token: emailOtp }))
        setEmailOtp(result.email_otp_token)
      }
      setOtpNotice('A new code was sent. Use the latest email.')
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not resend the code') }
    finally { setBusy(false) }
  }
  const signature = mode === 'login' || mode === 'register'
  return <div className={signature ? `signature-auth theme-${theme}` : 'auth-shell'}>
    {signature && <SignInScene/>}
    <Link to="/welcome" className="welcome-brand"><BrandMark/> FINORA</Link>
    {signature && <button className="theme-switch" type="button" onClick={toggleTheme} aria-label={theme === 'light' ? 'Use dark theme' : 'Use light theme'}>
      <Sun size={17} className={theme === 'light' ? 'chosen' : ''}/><span/><Moon size={16} className={theme === 'dark' ? 'chosen' : ''}/>
    </button>}
    <div className={signature ? 'signature-content' : undefined}>
    <div className="auth-card" key={mode}>
      {!signature && <span className="feature-icon"><LockKeyhole size={23}/></span>}
      <h1>{emailOtp ? 'Verify your email' : challenge ? 'Verify your identity' : mode === 'login' ? <>Welcome <span className="welcome-accent">back</span></> : titles[mode]}</h1>
      <p>{emailOtp ? localMailbox ? 'Enter the 6-digit code from the local development inbox. It expires in 10 minutes.' : `Enter the 6-digit code sent to ${otpEmail || 'your registered email'}. It expires in 10 minutes.` : challenge ? 'Enter the code from your authenticator app.' : mode === 'register' ? 'Verify your email to activate your account and open your dashboard.' : mode === 'verify' ? 'Confirm your email address to activate your account.' : mode === 'forgot' ? 'Enter your email to request a time-limited reset link.' : 'Sign in to continue your journey.'}</p>
      {localMailbox && ['login', 'register', 'resend', 'forgot'].includes(mode) &&
        <div className="auth-result" role="status">
          Email delivery is in local development mode. External inboxes will not receive codes until SMTP is configured.
          <a href="/__local_email_setup/">Set up Gmail email delivery</a>
          <a href="http://127.0.0.1:8025/" target="_blank" rel="noreferrer">Open local development inbox</a>
        </div>}
      {signature && <div className="auth-accent"/>}
      {message ? <div className="auth-result" role="status">{message}
        {localMailbox && ['localhost', '127.0.0.1'].includes(window.location.hostname) &&
          ['register', 'forgot', 'resend'].includes(mode) &&
          <a href="http://127.0.0.1:8025/" target="_blank" rel="noreferrer">Open local development inbox</a>}
        {mode === 'register' && <Link to="/resend">Request another verification link</Link>}
        <Link to="/login">Go to sign in</Link></div> :
      <form onSubmit={submit}>
        {emailOtp || challenge ? <label>{emailOtp ? 'Email verification code' : 'Authenticator code'}<input name="code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" minLength={6} maxLength={6} required autoFocus/></label> : <>
          {mode === 'register' && <><label>Full name<input name="name" autoComplete="name" minLength={2} maxLength={100} required/></label>
            <label>Phone number<input name="phone" type="tel" autoComplete="tel" placeholder="98765 43210" aria-describedby="phone-help" required/>
              <small id="phone-help">Enter a 10-digit Indian mobile number, or include + and your country code.</small></label></>}
          {(mode === 'login' || mode === 'register' || mode === 'forgot' || mode === 'resend') && <label className={signature ? 'visually-labelled' : ''}>Email address<span className="auth-input-wrap">{signature && <Mail size={17}/>}<input name="email" type="email" placeholder="Email address" autoComplete="email" required/></span></label>}
          {(mode === 'login' || mode === 'register' || mode === 'reset') && <label className={signature ? 'visually-labelled' : ''}>Password<span className="password-field">{signature && <LockKeyhole size={17} className="input-prefix"/>}<input name="password" type={showPassword ? 'text' : 'password'} placeholder="Password" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} minLength={mode === 'login' ? 1 : 12} maxLength={128} required/>
            <button type="button" aria-label={showPassword ? 'Hide password' : 'Show password'} aria-pressed={showPassword} onClick={() => setShowPassword(!showPassword)}>{showPassword ? <EyeOff size={17}/> : <Eye size={17}/>}</button></span></label>}
          {(mode === 'register' || mode === 'reset') && <label>Confirm password<input name="confirm" type="password" autoComplete="new-password" minLength={12} maxLength={128} required/>
            <small>Use at least 12 characters for your password.</small></label>}
        </>}
        {mode === 'login' && !challenge && <div className="remember-row"><label><input type="checkbox" checked={remember} onChange={e => setRemember(e.target.checked)}/> Remember me</label><Link to="/forgot">Forgot password?</Link></div>}
        {error && <div role="alert" className="form-error">{error}</div>}
        {otpNotice && emailOtp && <div role="status" className="auth-result">{otpNotice}</div>}
        <button className="primary-button" disabled={busy || ((mode === 'verify' || mode === 'reset') && !token)}>
          {busy ? <><span className="finpass-loader"><BrandMark size={19}/></span> Please wait…</> : <>{emailOtp || challenge ? 'Verify code' : ({ login: 'Sign in', register: 'Create account', forgot: 'Send reset link', verify: 'Verify email', reset: 'Update password', resend: 'Send verification code' }[mode])} <ArrowRight size={16}/></>}
        </button>
        {emailOtp && <><button type="button" className="secondary-button" disabled={busy} onClick={() => void resendCode()}>Resend code</button>
          {localMailbox && ['localhost', '127.0.0.1'].includes(window.location.hostname) &&
            <a className="text-link" href="http://127.0.0.1:8025/" target="_blank" rel="noreferrer">Open local development inbox</a>}
          <button type="button" className="secondary-button" onClick={() => { setEmailOtp(''); setOtpNotice(''); setError(''); if (emailOtp === 'google') navigate('/login', { replace: true }) }}>Start over</button></>}
      </form>}
      {mode === 'login' && !challenge && !emailOtp && <><div className="auth-divider"><span/> or <span/></div>
        <button type="button" className="google-button" disabled={!googleConfigured}
          onClick={() => {
            const requested = safeWorkspacePath((location.state as { from?: string } | null)?.from)
            if (requested) sessionStorage.setItem('finpass-google-return', requested)
            else sessionStorage.removeItem('finpass-google-return')
            window.location.assign(`${baseUrl}/auth/google/start?remember=${remember}`)
          }}>
          <GoogleMark/> Continue with Google
        </button>
        {googleConfigured === false && <small className="google-note">Google sign-in is not configured.</small>}
        {googleStatusError && <small className="google-note" role="status">Google sign-in is currently unavailable.</small>}
      </>}
      {!message && !challenge && !emailOtp && <p className="auth-switch">
        {mode === 'login' ? <>Don’t have an account? <Link to="/register">Register</Link><br/><Link to="/resend">Verify account</Link></> :
          <Link to="/login">Back to sign in</Link>}
      </p>}
    </div>
    </div>
    {signature && <div className="signature-footer"><Link to="/demo">Explore demo</Link></div>}
    {!signature && <Link className="text-link" to="/demo">Explore demo dashboard</Link>}
  </div>
}

function GoogleMark() {
  return <svg width="19" height="19" viewBox="0 0 48 48" aria-hidden="true">
    <path fill="#4285F4" d="M43.6 24.5c0-1.5-.1-3-.4-4.5H24v8.5h11a9.4 9.4 0 0 1-4.1 6.2v5.2h6.6c3.9-3.6 6.1-8.8 6.1-15.4Z"/>
    <path fill="#34A853" d="M24 44c5.5 0 10.1-1.8 13.5-5l-6.6-5.2c-1.8 1.2-4.1 1.9-6.9 1.9-5.3 0-9.8-3.6-11.4-8.4H5.8v5.3A20.4 20.4 0 0 0 24 44Z"/>
    <path fill="#FBBC05" d="M12.6 27.3a12 12 0 0 1 0-7.6v-5.3H5.8a20 20 0 0 0 0 18.2l6.8-5.3Z"/>
    <path fill="#EA4335" d="M24 11.3c3 0 5.6 1 7.7 3l5.8-5.8A19.5 19.5 0 0 0 24 3 20.4 20.4 0 0 0 5.8 14.4l6.8 5.3c1.6-4.8 6.1-8.4 11.4-8.4Z"/>
  </svg>
}
