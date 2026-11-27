import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api'

// ---------- ma'lumot olish: loading / xato / avtomatik yangilanish ----------

export function useApi(path, { interval = 30000 } = {}) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)
  const alive = useRef(true)

  const load = useCallback(async (silent = false) => {
    if (!path) return
    if (!silent) setLoading(true)
    try {
      const d = await api(path)
      if (alive.current) { setData(d); setError(null) }
    } catch (e) {
      if (alive.current && e.status !== 401) setError(e)
    } finally {
      if (alive.current) setLoading(false)
    }
  }, [path])

  useEffect(() => {
    alive.current = true
    load()
    const t = interval ? setInterval(() => load(true), interval) : null
    return () => { alive.current = false; if (t) clearInterval(t) }
  }, [load, interval])

  return { data, error, loading: loading && !data, reload: () => load(), setData }
}

// Sahifa holatlari: yuklanmoqda (skeleton) / xato / ma'lumot
export function Async({ state, skeleton = 'cards', children }) {
  if (state.loading) return skeleton === 'table' ? <SkeletonTable /> : <SkeletonCards />
  if (state.error && !state.data) return <ErrorBox error={state.error} onRetry={state.reload} />
  return children(state.data)
}

// ---------- komponentlar ----------

export const Spinner = () => <div className="spinner" aria-label="Yuklanmoqda" />

export function SkeletonCards({ n = 4 }) {
  return <div className="cards">{Array.from({ length: n }, (_, i) => <div key={i} className="card skeleton" style={{ height: 88 }} />)}</div>
}

export function SkeletonTable({ rows = 5 }) {
  return <div className="panel">{Array.from({ length: rows }, (_, i) => <div key={i} className="skeleton" style={{ height: 36, marginBottom: 8 }} />)}</div>
}

export function ErrorBox({ error, onRetry }) {
  const offline = !error || error.status === 0 || error.status >= 500
  return (
    <div className="state">
      <div className="state-icon">⚠️</div>
      <p>{offline ? "Server bilan aloqa yo'q" : error.message}</p>
      {onRetry && <button className="btn" onClick={onRetry}>Qayta urinish</button>}
    </div>
  )
}

export function Empty({ icon = '📭', text, action }) {
  return (
    <div className="state">
      <div className="state-icon">{icon}</div>
      <p>{text}</p>
      {action}
    </div>
  )
}

export function Stat({ label, value, hint, tone }) {
  return (
    <div className={`card stat ${tone || ''}`}>
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      {hint && <div className="stat-hint">{hint}</div>}
    </div>
  )
}

const STATUS = {
  preparing: ['🎞️', 'Tayyorlanmoqda', 'blue'],
  pending: ['⏳', 'Navbatda', 'blue'],
  processing: ['⬆️', 'Instagramga yuklanmoqda', 'blue'],
  published: ['🟢', 'Faol', 'green'],
  deleted: ['🔴', "O'chirilgan", 'red'],
  failed: ['❌', 'Xato', 'red'],
}

export function StatusBadge({ status }) {
  const [icon, label, tone] = STATUS[status] || ['', status, '']
  return <span className={`badge ${tone}`}>{icon} {label}</span>
}

export function Alert({ tone = 'warn', children }) {
  return <div className={`alert ${tone}`}>{children}</div>
}

export function CopyButton({ text, label = 'Nusxa olish' }) {
  const [done, setDone] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text)
    } catch {
      // http (localhost emas) da clipboard API ishlamaydi
      const el = document.createElement('textarea')
      el.value = text
      document.body.appendChild(el)
      el.select()
      document.execCommand('copy')
      el.remove()
    }
    setDone(true)
    setTimeout(() => setDone(false), 1500)
  }
  return <button type="button" className="btn btn-sm" onClick={copy}>{done ? '✓ Nusxalandi' : label}</button>
}

export function Pager({ data, page, setPage }) {
  if (!data || (!data.next && !data.previous)) return null
  const pages = Math.ceil(data.count / 25)
  return (
    <div className="pager">
      <button className="btn btn-light btn-sm" disabled={!data.previous} onClick={() => setPage(page - 1)}>← Oldingi</button>
      <span className="muted">{page} / {pages}</span>
      <button className="btn btn-light btn-sm" disabled={!data.next} onClick={() => setPage(page + 1)}>Keyingi →</button>
    </div>
  )
}

export function VideoThumb({ src }) {
  if (!src) return <div className="thumb" />
  return <video className="thumb" src={`${src}#t=0.5`} preload="metadata" muted playsInline />
}

// ---------- formatlash ----------

export const num = (n) => (n ?? 0).toLocaleString('ru-RU')

export function date(v, withTime = true) {
  if (!v) return '—'
  const d = new Date(v)
  const p = (x) => String(x).padStart(2, '0')
  const s = `${p(d.getDate())}.${p(d.getMonth() + 1)}.${d.getFullYear()}`
  return withTime ? `${s} ${p(d.getHours())}:${p(d.getMinutes())}` : s
}

export function ago(v) {
  if (!v) return 'hali yo\'q'
  const sec = Math.max(0, (Date.now() - new Date(v).getTime()) / 1000)
  if (sec < 60) return 'hozirgina'
  if (sec < 3600) return `${Math.floor(sec / 60)} daqiqa oldin`
  if (sec < 86400) return `${Math.floor(sec / 3600)} soat oldin`
  return `${Math.floor(sec / 86400)} kun oldin`
}

export const shortDate = (iso) => iso.slice(8, 10) + '.' + iso.slice(5, 7)
