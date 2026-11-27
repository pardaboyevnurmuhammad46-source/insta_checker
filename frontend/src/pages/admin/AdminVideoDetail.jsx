import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../../api'
import { AiResult } from '../../AiResult'
import { HistoryChart } from '../../charts'
import { Async, Stat, StatusBadge, date, num, useApi } from '../../ui'

const OVERRIDES = [['auto', 'Avtomatik (AI qarori)'], ['true', "✓ O'tdi (qo'lda)"], ['false', "✗ O'tmadi (qo'lda)"]]

function Editor({ post, onSaved }) {
  const [values, setValues] = useState({})
  const [override, setOverride] = useState('auto')
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    setValues({})
    setOverride(post.ai_override == null ? 'auto' : String(post.ai_override))
  }, [post.id, post.ai_checked_at, post.ai_override])

  const save = async () => {
    setBusy(true)
    setMsg(null)
    try {
      const topics = Object.entries(values).map(([topic_id, percent]) => ({ topic_id: Number(topic_id), percent: Number(percent) }))
      const body = { topics, override: override === 'auto' ? null : override === 'true' }
      onSaved(await api(`/api/admin/videos/${post.id}/`, { method: 'PUT', body }))
      setMsg(['success', 'Saqlandi'])
    } catch (e) {
      setMsg(['error', e.message])
    } finally {
      setBusy(false)
    }
  }

  const reanalyze = async () => {
    if (!confirm("AI qaytadan tekshirsinmi? Qo'lda o'zgartirilgan foizlar yangi natija bilan almashtiriladi.")) return
    try { onSaved(await api(`/api/admin/videos/${post.id}/reanalyze/`, { method: 'POST' })); setMsg(['success', 'Navbatga qo\'yildi']) } catch (e) { setMsg(['error', e.message]) }
  }

  const changed = Object.keys(values).length > 0 || override !== (post.ai_override == null ? 'auto' : String(post.ai_override))
  return (
    <div className="panel">
      <div className="row between wrap-row">
        <h2>🤖 AI tekshiruv</h2>
        <button className="btn btn-light btn-sm" onClick={reanalyze}>↻ Qayta tekshirish</button>
      </div>
      <AiResult post={post} edit values={values} onChange={(id, v) => setValues({ ...values, [id]: v })} />
      <div className="row wrap-row" style={{ marginTop: 12 }}>
        <label className="inline">Yakuniy qaror
          <select value={override} onChange={(e) => setOverride(e.target.value)}>
            {OVERRIDES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </label>
        <button className="btn" disabled={!changed || busy} onClick={save}>Saqlash</button>
      </div>
      {msg && <div className={`alert ${msg[0]}`} style={{ marginTop: 10 }}>{msg[1]}</div>}
    </div>
  )
}

export default function AdminVideoDetail() {
  const { id } = useParams()
  const state = useApi(`/api/admin/videos/${id}/`, { interval: 15000 })
  return (
    <>
      <Link to="/admin/videos" className="muted">← Videolar</Link>
      <Async state={state}>
        {(p) => (
          <>
            <div className="row between page-head">
              <div>
                <h1>Video #{p.id}</h1>
                <div className="muted small">
                  <Link to={`/admin/users/${p.user_id}`}>{p.username}</Link>
                  {p.instagram_username && ` · @${p.instagram_username}`}
                  {' · '}{p.source === 'instagram' ? "Instagram'dan qo'shilgan" : 'sayt orqali'} · {date(p.published_at || p.created_at)}
                </div>
              </div>
              <StatusBadge status={p.status} />
            </div>
            <div className="grid-2">
              <div>
                <div className="panel">
                  {p.video_url
                    ? <video className="preview" src={p.video_url} controls playsInline preload="metadata" />
                    : <p className="muted">Video fayli bizda yo'q (Instagram'dan qo'shilgan).</p>}
                  {p.permalink && <p><a href={p.permalink} target="_blank" rel="noreferrer">Instagram'da ochish ↗</a></p>}
                  <div className="cards cards-3">
                    <Stat label="Ko'rish" value={num(p.views)} />
                    <Stat label="Like" value={num(p.likes)} />
                    <Stat label="Comment" value={num(p.comments)} />
                    <Stat label="Ko'rgan odamlar" value={num(p.reach)} hint="reach" />
                    <Stat label="Ulashish" value={num(p.shares)} />
                    <Stat label="Saqlash" value={num(p.saved)} />
                  </div>
                </div>
                <div className="panel">
                  <h2>Videodagi nutq (transkripsiya)</h2>
                  <div className="caption-box">{p.transcript || <span className="muted">{p.ai_status ? "nutq topilmadi yoki hali tayyor emas" : 'hali tekshirilmagan'}</span>}</div>
                </div>
              </div>
              <Editor post={p} onSaved={state.setData} />
            </div>
            {p.history.length > 0 && <div className="panel"><h2>Statistika</h2><HistoryChart data={p.history} /></div>}
          </>
        )}
      </Async>
    </>
  )
}
