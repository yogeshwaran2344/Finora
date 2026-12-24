import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, json } from './api'

export type User = { id: string; full_name: string; email: string; phone: string; mfa_enabled: boolean; is_demo?: boolean; google_linked?: boolean; password_set?: boolean }
type SessionContext = {
  user: User | null; loading: boolean; setUser: (user: User | null) => void; signOut: () => Promise<void>
}
const Context = createContext<SessionContext | null>(null)
export function SessionProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    const expire = () => setUser(null)
    window.addEventListener('finpass-session-expired', expire)
    api<User>('/auth/me').then(setUser).catch(() => setUser(null)).finally(() => setLoading(false))
    return () => window.removeEventListener('finpass-session-expired', expire)
  }, [])
  async function signOut() {
    await api('/auth/logout', json('POST', {}))
    setUser(null)
  }
  return <Context.Provider value={{ user, loading, setUser, signOut }}>{children}</Context.Provider>
}
export function useSession() {
  const value = useContext(Context)
  if (!value) throw new Error('Session provider required')
  return value
}
