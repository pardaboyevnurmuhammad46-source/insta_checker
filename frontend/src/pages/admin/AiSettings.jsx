import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { Async, Empty, Stat, num, useApi } from '../../ui'

const EMPTY = { name: '', description: '', min_percent: 60, is_active: true }

function TopicForm({ initial = EMPTY, onSave, onCancel, saveLabel = 'Saqlash' }) {
  const [t, setT] = useState(initial)
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setT({ ...t, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })
  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    try { await onSave({ ...t, min_percent: Number(t.min_percent) }); if (!initial.id) setT(EMPTY) } finally { setBusy(false) }
  }
  return (
    <form className="topic-form" onSubmit={submit}>
      <div className="row wrap-row">
        <input placeholder="Mavzu nomi (masalan: Brend nomi tilga olinadi)" value={t.name} onChange={set('name')} required style={{ flex: 3 }} />
        <label className="inline">min
          <input type="number" min={0} max={100} value={t.min_percent} onChange={set('min_percent')} className="pct-input" />%
        </label>
        <label className="check"><input type="checkbox" checked={t.is_active} onChange={set('is_active')} /> faol</label>
      </div>
      <textarea rows={2} placeholder="AI uchun izoh: nima gapirilsa shu mavzuga mos hisoblanadi (ixtiyoriy)"
                value={t.description} onChange={set('description')} />
      <div className="row">
        <button className="btn btn-sm" disabled={busy}>{saveLabel}</button>
        {onCancel && <button type="button" className="btn btn-sm btn-light" onClick={onCancel}>Bekor qilish</button>}
      </div>
    </form>
  )
}

function Config({ data, onSaved }) {
  const [c, setC] = useState(data.config)
  const [msg, setMsg] = useState(null)
  useEffect(() => { setC(data.config) }, [data.config])
  const save = async (e) => {
    e.preventDefault()
    try { onSaved(await api('/api/admin/ai/', { method: 'PUT', body: c })); setMsg(['success', 'Saqlandi']) } catch (err) { setMsg(['error', err.message]) }
  }
  return (
    <form className="panel" onSubmit={save}>
      <h2>Sozlamalar</h2>
      <label className="check"><input type="checkbox" checked={c.enabled} onChange={(e) => setC({ ...c, enabled: e.target.checked })} /> AI tekshiruv yoqilgan</label>
      <label>Caption'da bo'lishi shart bo'lgan so'zlar (vergul yoki yangi qatordan)
        <textarea rows={2} value={c.required_words} onChange={(e) => setC({ ...c, required_words: e.target.value })} placeholder="#aksiya, @brendnomi" />
      </label>
      <label>AI uchun qo'shimcha ko'rsatma (ixtiyoriy)
        <textarea rows={3} value={c.instructions} onChange={(e) => setC({ ...c, instructions: e.target.value })}
                  placeholder="Masalan: raqobatchi brend nomi tilga olinsa barcha mavzularga 0% bering." />
      </label>
      {msg && <div className={`alert ${msg[0]}`}>{msg[1]}</div>}
      <button className="btn">Saqlash</button>
    </form>
  )
}

export default function AiSettings() {
  const state = useApi('/api/admin/ai/', { interval: 0 })
  const [editing, setEditing] = useState(null)
  const [error, setError] = useState('')

  const run = async (fn) => {
    setError('')
    try { await fn(); setEditing(null); state.reload() } catch (e) { setError(e.message); throw e }
  }
  const create = (t) => run(() => api('/api/admin/ai/topics/', { method: 'POST', body: t }))
  const update = (t) => run(() => api(`/api/admin/ai/topics/${t.id}/`, { method: 'PUT', body: t }))
  const remove = (t) => confirm(`"${t.name}" o'chirilsinmi?`) && run(() => api(`/api/admin/ai/topics/${t.id}/`, { method: 'DELETE' }))

  return (
    <>
      <h1>AI tekshiruv</h1>
      <Async state={state}>
        {(d) => (
          <>
            {!d.api_key_set && (
              <div className="alert error">⚠️ ANTHROPIC_API_KEY sozlanmagan — Claude tekshiruvi ishlamaydi. Uni .env fayliga qo'shing.</div>
            )}
            {d.api_key_set && !d.api_key_valid && (
              <div className="alert error">⚠️ ANTHROPIC_API_KEY noto'g'ri: Anthropic kaliti <b>sk-ant-</b> bilan boshlanadi.
                console.anthropic.com → API Keys dan oling, .env ga qo'yib <code>docker compose up -d</code> qiling.</div>
            )}
            <p className="muted small">
              Qanday ishlaydi: video Instagram'ga joylangach, ovozi matnga aylantiriladi (Whisper: {d.whisper}),
              keyin <b>{d.model}</b> har bir mavzu bo'yicha 0–100% baho beradi. Hamma faol mavzu o'z minimal
              foizidan yuqori va caption'da majburiy so'zlar bo'lsa — <b>o'tdi</b>. O'tmagan videoga sovg'a berilmaydi.
              Natijani har bir videoda qo'lda o'zgartirish mumkin.
            </p>
            <div className="cards">
              <Stat label="Tekshirilgan" value={num(d.stats.checked)} />
              <Stat label="O'tdi" value={num(d.stats.passed)} tone="accent" />
              <Stat label="O'tmadi" value={num(d.stats.failed)} tone={d.stats.failed ? 'danger' : ''} />
              <Stat label="Navbatda" value={num(d.stats.waiting)} />
              <Stat label="Xato" value={num(d.stats.errors)} tone={d.stats.errors ? 'danger' : ''} />
              <Stat label="Qo'lda o'zgartirilgan" value={num(d.stats.edited)} />
            </div>
            <div className="row wrap-row" style={{ marginBottom: 16 }}>
              <Link className="btn btn-light btn-sm" to="/admin/videos?ai=failed">O'tmagan videolar →</Link>
              <Link className="btn btn-light btn-sm" to="/admin/videos?ai=unchecked">Tekshirilmaganlar →</Link>
            </div>

            <div className="grid-2">
              <div className="panel">
                <h2>Mavzular</h2>
                {error && <div className="alert error">{error}</div>}
                {d.topics.length === 0 && <Empty icon="🏷️" text="Mavzu yo'q — AI faqat caption so'zlarini tekshiradi" />}
                {d.topics.map((t) => (editing === t.id
                  ? <TopicForm key={t.id} initial={t} onSave={update} onCancel={() => setEditing(null)} />
                  : (
                    <div key={t.id} className={`topic-item ${t.is_active ? '' : 'off'}`}>
                      <div className="row between">
                        <b>{t.name}</b>
                        <span className="badge">≥ {t.min_percent}%</span>
                      </div>
                      {t.description && <div className="muted small">{t.description}</div>}
                      <div className="row" style={{ marginTop: 6 }}>
                        {!t.is_active && <span className="badge">o'chirilgan</span>}
                        <button className="btn-link small" onClick={() => setEditing(t.id)}>tahrirlash</button>
                        <button className="btn-link small text-red" onClick={() => remove(t)}>o'chirish</button>
                      </div>
                    </div>
                  )))}
                <h2 style={{ marginTop: 16 }}>+ Yangi mavzu</h2>
                <TopicForm onSave={create} saveLabel="Qo'shish" />
              </div>
              <Config data={d} onSaved={state.setData} />
            </div>
          </>
        )}
      </Async>
    </>
  )
}
