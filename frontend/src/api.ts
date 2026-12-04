// The only place that talks to the API. The token lives in sessionStorage; no patient data is ever stored or logged.

export const FIELDS = ['patient_first_name', 'patient_last_name', 'patient_dob', 'provider_name', 'provider_npi'] as const
export type Field = (typeof FIELDS)[number]
export type Issue = { field: Field; code: string; message: string }
export type Reading = { value_as_read: string | null; quote: string | null; page: number; confidence: string; outcome: string }
export type Order = Record<Field, string | null> & {
  id: string
  status: 'ready' | 'needs_review'
  issues: Issue[]
  field_origins: Partial<Record<Field, 'extracted' | 'manual' | null>>
  extraction: { is_order: boolean; fields?: Partial<Record<Field, Reading>> } | null
  source_filename: string | null
  source_pages: number | null
  created_at: string
}

export class ApiError extends Error {
  status: number
  field?: string
  retryable: boolean
  constructor(status: number, detail: unknown) {
    super(errorMessage(detail))
    this.status = status
    const d = detail as { field?: string; retryable?: boolean } | null
    this.field = typeof d === 'object' && d && !Array.isArray(d) ? d.field : undefined
    this.retryable = typeof d === 'object' && d !== null && !Array.isArray(d) && d.retryable === true
  }
}

/** FastAPI's `detail` comes in three shapes: a string, our {code, message} object, or a validation list. */
export function errorMessage(detail: unknown): string {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail.map((d) => (d && typeof d === 'object' && 'msg' in d ? String(d.msg) : String(d))).join('; ') || 'Request failed'
  }
  if (detail && typeof detail === 'object' && 'message' in detail) return String((detail as { message: unknown }).message)
  return 'Request failed'
}

/** created_at is UTC without a zone marker; append Z so the browser doesn't read it as local time. */
export function parseUtc(s: string): Date {
  return new Date(/[zZ]|[+-]\d\d:\d\d$/.test(s) ? s : `${s}Z`)
}

const TOKEN = 'token'
export const auth = {
  get: () => sessionStorage.getItem(TOKEN),
  set: (t: string) => sessionStorage.setItem(TOKEN, t),
  clear: () => sessionStorage.removeItem(TOKEN),
}

let onUnauthorized = () => {}
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const token = auth.get()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const res = await fetch(path, { ...init, headers })
  if (res.status === 204) return undefined as T
  const body = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }))
  if (!res.ok) {
    if (res.status === 401 && token) onUnauthorized()
    throw new ApiError(res.status, body.detail)
  }
  return body as T
}

const json = (method: string, body: unknown): RequestInit => ({
  method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
})

export const api = {
  register: (email: string, password: string) => request('/auth/register', json('POST', { email, password })),
  login: async (email: string, password: string) => {
    // The token endpoint takes an OAuth2 form body, not JSON.
    const r = await request<{ access_token: string }>('/auth/token', {
      method: 'POST', body: new URLSearchParams({ username: email, password }),
    })
    auth.set(r.access_token)
  },
  list: (status?: string) => request<Order[]>(`/orders${status ? `?status=${status}` : ''}`),
  get: (id: string) => request<Order>(`/orders/${id}`),
  create: (fields: Partial<Record<Field, string | null>>) => request<Order>('/orders', json('POST', fields)),
  update: (id: string, fields: Partial<Record<Field, string | null>>) => request<Order>(`/orders/${id}`, json('PATCH', fields)),
  remove: (id: string) => request<void>(`/orders/${id}`, { method: 'DELETE' }),
  upload: (file: File) => {
    const form = new FormData() // the browser sets the multipart boundary and Content-Length
    form.append('file', file)
    return request<Order>('/orders/upload', { method: 'POST', body: form })
  },
}
