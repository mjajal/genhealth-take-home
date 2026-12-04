import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { ApiError, FIELDS, api, auth, parseUtc, setUnauthorizedHandler, type Field, type Order } from './api.ts'

const LABELS: Record<Field, string> = {
  patient_first_name: 'First name',
  patient_last_name: 'Last name',
  patient_dob: 'Date of birth',
  provider_name: 'Provider name',
  provider_npi: 'Provider NPI',
}
const MAX_MB = 10
// Warnings a person resolves by confirming the value as read (the server drops them for hand-confirmed values).
// implausible_age is not here: it stays while the date stays, whoever entered it.
const CONFIRMABLE = new Set(['medium_confidence', 'assumed_month_first'])
const STATUS_TEXT = { ready: 'Ready', needs_review: 'Needs review' } as const

function Status({ status }: { status: Order['status'] }) {
  return <span className={`chip ${status}`}>{STATUS_TEXT[status]}</span>
}

function Footer() {
  return (
    <footer>
      Take-home assignment by <a href="https://github.com/mjajal" target="_blank" rel="noopener noreferrer">mjajal</a>
      {' '}· synthetic data only
    </footer>
  )
}

const msg = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong')

export default function App() {
  const [signedIn, setSignedIn] = useState(() => auth.get() !== null)
  const [notice, setNotice] = useState('')
  const [openId, setOpenId] = useState<string | null>(null) // null = list, 'new' = create by hand

  const signOut = useCallback((why = '') => {
    auth.clear()
    setSignedIn(false)
    setOpenId(null)
    setNotice(why)
  }, [])
  useEffect(() => setUnauthorizedHandler(() => signOut('Your session ended. Please sign in again.')), [signOut])

  if (!signedIn) return <Login notice={notice} onDone={() => { setNotice(''); setSignedIn(true) }} />
  return (
    <>
      <header className="top">
        <span className="wordmark">Order Intake</span>
        <button className="secondary" onClick={() => signOut()}>Sign out</button>
      </header>
      <main>
        {openId ? <OrderDetail id={openId} onBack={() => setOpenId(null)} onOpen={setOpenId} />
          : <Orders onOpen={setOpenId} />}
      </main>
      <Footer />
    </>
  )
}

function Login({ notice, onDone }: { notice: string; onDone: () => void }) {
  const [mode, setMode] = useState<'in' | 'register'>('in')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      if (mode === 'register') await api.register(email, password)
      await api.login(email, password)
      onDone()
    } catch (err) {
      setError(msg(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <div className="band">
        <h1>DME order intake</h1>
        <h2>Faxed orders, read and checked.</h2>
        <p>Upload a faxed order. Every value comes with the quote and page it was read from, and nothing is guessed.</p>
      </div>
      <main>
        <form className="card" onSubmit={submit} style={{ maxWidth: 420 }}>
          <h2>{mode === 'in' ? 'Sign in' : 'Create an account'}</h2>
          {notice && <p className="issue" role="status">{notice}</p>}
          <label htmlFor="email">Email</label>
          <input id="email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          <label htmlFor="password">Password {mode === 'register' && <span className="muted">(8+ characters)</span>}</label>
          <input id="password" type="password" required minLength={mode === 'register' ? 8 : undefined}
            autoComplete={mode === 'in' ? 'current-password' : 'new-password'} value={password}
            onChange={(e) => setPassword(e.target.value)} />
          {error && <p className="error" role="alert">{error}</p>}
          <div className="row spread" style={{ marginTop: '1rem' }}>
            <button type="submit" disabled={busy}>{mode === 'in' ? 'Sign in →' : 'Register →'}</button>
            <button type="button" className="link" onClick={() => { setMode(mode === 'in' ? 'register' : 'in'); setError('') }}>
              {mode === 'in' ? 'New here? Register' : 'Have an account? Sign in'}
            </button>
          </div>
        </form>
      </main>
      <Footer />
    </>
  )
}

function Orders({ onOpen }: { onOpen: (id: string) => void }) {
  const [orders, setOrders] = useState<Order[] | null>(null)
  const [filter, setFilter] = useState('')
  const [error, setError] = useState('')
  const [uploadError, setUploadError] = useState<ApiError | Error | null>(null)
  const [busy, setBusy] = useState(false)
  const [lastFile, setLastFile] = useState<File | null>(null)

  useEffect(() => {
    // Only the latest filter's response may update the screen; a slower, older one is ignored.
    let current = true
    setError('')
    api.list(filter || undefined).then(
      (o) => { if (current) setOrders(o) },
      (e) => { if (current) setError(msg(e)) },
    )
    return () => { current = false }
  }, [filter])

  async function upload(file: File) {
    setUploadError(null)
    setLastFile(file)
    if (!file.name.toLowerCase().endsWith('.pdf') && file.type !== 'application/pdf') {
      setUploadError(new Error('Choose a PDF file.'))
      return
    }
    if (file.size > MAX_MB * 1024 * 1024) {
      setUploadError(new Error(`The file is larger than ${MAX_MB} MB.`))
      return
    }
    setBusy(true)
    try {
      const order = await api.upload(file)
      onOpen(order.id)
    } catch (e) {
      setUploadError(e instanceof Error ? e : new Error(msg(e)))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <section className="card">
        <p className="eyebrow">New order</p>
        <div className="row">
          <label className="button" htmlFor="pdf" style={{ margin: 0 }} aria-disabled={busy}>Upload order PDF →</label>
          <input id="pdf" type="file" accept="application/pdf,.pdf" disabled={busy} style={{ position: 'absolute', left: -9999 }}
            onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) void upload(f) }} />
          <button className="secondary" onClick={() => onOpen('new')} disabled={busy}>Enter by hand</button>
        </div>
        {busy && <p role="status" className="muted">Reading the fax… this can take up to a minute.</p>}
        {uploadError && (
          <div role="alert">
            <p className="error">{uploadError.message}</p>
            {uploadError instanceof ApiError && uploadError.retryable && lastFile && (
              <button className="secondary" onClick={() => void upload(lastFile)}>Try again</button>
            )}
          </div>
        )}
      </section>

      <section className="card">
        <div className="row spread">
          <div><p className="eyebrow">Orders</p><h2>Your orders</h2></div>
          <div className="row filters" role="group" aria-label="Filter by status">
            {[['', 'All'], ['needs_review', 'Needs review'], ['ready', 'Ready']].map(([v, t]) => (
              <button key={v} className={filter === v ? '' : 'secondary'} aria-pressed={filter === v} onClick={() => setFilter(v)}>{t}</button>
            ))}
          </div>
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        {orders === null ? <p className="muted">Loading…</p> : orders.length === 0 ? (
          <p className="muted">No orders yet. Upload a faxed order PDF to start.</p>
        ) : (
          <div className="table-wrap" role="region" aria-label="Orders table" tabIndex={0}><table>
            <thead><tr><th>Patient</th><th>DOB</th><th>Provider</th><th>NPI</th><th>Status</th><th>Created</th></tr></thead>
            <tbody>
              {orders.map((o) => (
                <tr key={o.id} className="clickable" tabIndex={0} onClick={() => onOpen(o.id)}
                  onKeyDown={(e) => { if (e.key === 'Enter') onOpen(o.id) }}>
                  <td>{[o.patient_last_name, o.patient_first_name].filter(Boolean).join(', ') || <span className="muted">—</span>}</td>
                  <td>{o.patient_dob ?? <span className="muted">—</span>}</td>
                  <td>{o.provider_name ?? <span className="muted">—</span>}</td>
                  <td className="mono">{o.provider_npi ?? <span className="muted">—</span>}</td>
                  <td><Status status={o.status} /></td>
                  <td className="muted">{parseUtc(o.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        )}
      </section>
    </>
  )
}

const empty = () => Object.fromEntries(FIELDS.map((f) => [f, ''])) as Record<Field, string>
const toForm = (o: Order) => Object.fromEntries(FIELDS.map((f) => [f, o[f] ?? ''])) as Record<Field, string>

function OrderDetail({ id, onBack, onOpen }: { id: string; onBack: () => void; onOpen: (id: string) => void }) {
  const isNew = id === 'new'
  const [order, setOrder] = useState<Order | null>(null)
  const [form, setForm] = useState<Record<Field, string>>(empty)
  const [error, setError] = useState<{ text: string; field?: string } | null>(null)
  const [saved, setSaved] = useState(false)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (isNew) return
    api.get(id).then((o) => { setOrder(o); setForm(toForm(o)) }, (e) => setError({ text: msg(e) }))
  }, [id, isNew])

  async function save(e: FormEvent) {
    e.preventDefault()
    setError(null)
    setSaved(false)
    // Only send what changed; an emptied input means "clear this field" (null).
    const before = order ? toForm(order) : empty()
    const changes: Partial<Record<Field, string | null>> = {}
    for (const f of FIELDS) if (form[f].trim() !== before[f]) changes[f] = form[f].trim() || null
    if (!Object.keys(changes).length) return
    setBusy(true)
    try {
      const o = isNew ? await api.create(changes) : await api.update(id, changes)
      if (isNew) { onOpen(o.id); return }
      setOrder(o)
      setForm(toForm(o))
      setSaved(true)
    } catch (err) {
      setError({ text: msg(err), field: err instanceof ApiError ? err.field : undefined })
    } finally {
      setBusy(false)
    }
  }

  // A correct value with a warning (medium confidence, unconfirmed month-first date): a person confirms it as
  // read. Sends just that field; the server marks it entered by hand and re-checks. An age warning still stays.
  async function confirmField(f: Field) {
    if (!order || order[f] === null) return
    setError(null)
    setSaved(false)
    setBusy(true)
    try {
      const o = await api.update(id, { [f]: order[f] })
      setOrder(o)
      setForm(toForm(o))
      setSaved(true)
    } catch (err) {
      setError({ text: msg(err), field: err instanceof ApiError ? err.field : undefined })
    } finally {
      setBusy(false)
    }
  }

  async function remove() {
    if (!window.confirm('Delete this order? This cannot be undone.')) return
    try {
      await api.remove(id)
      onBack()
    } catch (err) {
      setError({ text: msg(err) })
    }
  }

  if (!isNew && !order) {
    return <section className="card"><button className="link" onClick={onBack}>← Orders</button>
      {error ? <p className="error" role="alert">{error.text}</p> : <p className="muted">Loading…</p>}</section>
  }

  const reads = order?.extraction?.fields ?? {}
  // Unsaved edits anywhere in the form. "Confirm as read" confirms the saved value, so it is off while the
  // form differs from the saved order: otherwise it would approve the old value and throw the edits away.
  const dirty = order !== null && FIELDS.some((f) => form[f].trim() !== toForm(order)[f])
  return (
    <form className="card" onSubmit={save}>
      <div className="row spread">
        <button type="button" className="link" onClick={onBack}>← Orders</button>
        {order && <Status status={order.status} />}
      </div>
      <h2 style={{ marginTop: '0.75rem' }}>{isNew ? 'New order' : 'Review order'}</h2>
      {order?.source_filename && (
        <p className="muted">Source: {order.source_filename}, {order.source_pages} page{order.source_pages === 1 ? '' : 's'}</p>
      )}
      {order?.extraction?.is_order === false && (
        <p className="issue">The document does not look like an order, so nothing was taken from it.</p>
      )}
      {FIELDS.map((f, i) => {
        const issues = order?.issues.filter((x) => x.field === f) ?? []
        const read = reads[f]
        const origin = order?.field_origins[f]
        return (
          <div className="field" key={f}>
            {i === 0 && <p className="eyebrow">Patient</p>}
            {i === 3 && <p className="eyebrow">Ordering provider</p>}
            <div className="row spread">
              <label htmlFor={f} style={{ margin: 0 }}>{LABELS[f]}</label>
              {!isNew && <span className="tag">{origin === 'extracted' ? 'read from fax' : origin === 'manual' ? 'entered by hand' : 'empty'}</span>}
            </div>
            <input id={f} type={f === 'patient_dob' ? 'date' : 'text'} value={form[f]} inputMode={f === 'provider_npi' ? 'numeric' : undefined}
              aria-invalid={error?.field === f} aria-describedby={`${f}-notes`}
              onChange={(e) => setForm({ ...form, [f]: e.target.value })} />
            <div id={`${f}-notes`}>
              {error?.field === f && <p className="error" role="alert">{error.text}</p>}
              {issues.map((x) => <p className="issue" key={x.code}>! {x.message}</p>)}
              {order?.[f] != null && issues.some((x) => CONFIRMABLE.has(x.code)) && (
                <div className="row" style={{ marginTop: '0.4rem' }}>
                  <button type="button" className="secondary" disabled={busy || dirty} aria-describedby={dirty ? `${f}-dirty` : undefined}
                    onClick={() => void confirmField(f)}>Confirm as read</button>
                  {dirty && <span id={`${f}-dirty`} className="muted">Save or discard your changes first.</span>}
                </div>
              )}
              {read && (read.quote || read.value_as_read) && (
                <p className="evidence">
                  {read.quote ? <q>{read.quote}</q> : <span>no quote</span>}
                  {read.page > 0 && <> · page {read.page}</>}
                  {read.value_as_read && <> · read as <span className="mono">{read.value_as_read}</span></>}
                  {' · '}{read.confidence} confidence
                </p>
              )}
            </div>
          </div>
        )
      })}
      {error && !error.field && <p className="error" role="alert">{error.text}</p>}
      {saved && <p role="status" className="muted">Saved. Status and issues are re-checked by the server.</p>}
      <div className="row spread" style={{ marginTop: '1rem' }}>
        <div className="row">
          <button type="submit" disabled={busy}>{isNew ? 'Create order →' : 'Save changes →'}</button>
          {dirty && order && (
            <button type="button" className="secondary" onClick={() => { setForm(toForm(order)); setError(null) }}>Discard changes</button>
          )}
        </div>
        {!isNew && <button type="button" className="danger" onClick={() => void remove()}>Delete</button>}
      </div>
    </form>
  )
}
