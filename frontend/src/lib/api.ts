export const baseUrl = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1'

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  const response = await fetch(`${baseUrl}${path}`, { ...options, headers, credentials: 'include' })
  if (!response.ok) {
    if (response.status === 401 && !['/auth/login', '/auth/mfa/verify'].includes(path)) {
      window.dispatchEvent(new Event('finpass-session-expired'))
    }
    const body = await response.json().catch(() => null)
    throw new Error(typeof body?.detail === 'string' ? body.detail : `Request failed (${response.status})`)
  }
  return response.json() as Promise<T>
}

export const json = (method: string, body: unknown): RequestInit => ({ method, body: JSON.stringify(body) })
