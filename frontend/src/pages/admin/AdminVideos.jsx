import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { upload } from '../../api'
import { Async, Empty, Pager, date, useApi } from '../../ui'
import { VideoTable } from '../user/Videos'

function CommonVideo() {
  const state = useApi('/api/admin/common-video/', { interval: 5000 })
  const [file, setFile] = useState(null)
  const [progress, setProgress] = useState(null)
  const [msg, setMsg] = useState(null)

  const submit = async (e) => {
    e.preventDefault()
    if (!file) return
    setMsg(null)
    try {
      const fd = new FormData()
      fd.append('file', file)
      setProgress(0)
      state.setData(await upload('/api/admin/common-video/', fd, setProgress))
      setMsg(['success', "Yuklandi. Video fonda tekshirilmoqda — tayyor bo'lgach umumiy video almashadi."])
      setFile(null)
    } catch (err) {
      setMsg(['error', err.message])
    } finally {
      setProgress(null)
    }
  }

  return (
    <div className="panel">
      <h2>Umumiy video</h2>
      <Async state={state}>
        {({ video, upload }) => (
          <div className="grid-2">
            <div>
              {video ? (
                <>
                  <video className="preview" src={video.url} controls playsInline preload="metadata" />
                  <p className="muted small">#{video.id} · {Math.round(video.duration)} s · {date(video.created_at)} · {video.posts} marta joylangan
                    · nutq matni: {video.has_transcript ? 'tayyor' : 'tayyorlanmoqda'}</p>
                </>
              ) : <p className="muted">Umumiy video yo'q. Yangi userlarga link yaratish uchun video yuklang.</p>}
            </div>
            <form onSubmit={submit}>
              {upload && upload.status === 'processing' && <div className="alert">🎞️ Yangi video #{upload.id} tayyorlanmoqda… tayyor bo'lgach shu yerda almashadi.</div>}
              {upload && upload.status === 'failed' && <div className="alert error">Oxirgi yuklangan video yaroqsiz: {upload.error}</div>}
              <label className="file">
                <input type="file" accept="video/mp4,video/quicktime" onChange={(e) => setFile(e.target.files[0] || null)} />
                <span>{file ? file.name : '📁 Yangi video tanlang (MP4/MOV, 3–90 s)'}</span>
              </label>
              {progress !== null && <div className="bar"><div style={{ width: `${progress}%` }} /></div>}
              {msg && <div className={`alert ${msg[0]}`}>{msg[1]}</div>}
              <button className="btn" disabled={!file || progress !== null}>
                {progress !== null ? `Yuklanmoqda… ${progress}%` : video ? 'Almashtirish' : 'Yuklash'}
              </button>
            </form>
          </div>
        )}
      </Async>
    </div>
  )
}

const AI_FILTERS = [['', 'AI: hammasi'], ['failed', "AI: o'tmadi"], ['passed', "AI: o'tdi"], ['unchecked', 'AI: tekshirilmagan'], ['edited', "AI: qo'lda o'zgartirilgan"]]
const STATUSES = [['', 'Hammasi'], ['published', 'Faol'], ['deleted', "O'chirilgan"], ['pending', 'Navbatda'], ['processing', 'Yuklanmoqda'], ['failed', 'Xato']]

export default function AdminVideos() {
  const [params] = useSearchParams()
  const [f, setF] = useState({ status: '', ai: params.get('ai') || '', source: '', date_from: '', date_to: '', q: '' })
  const [page, setPage] = useState(1)
  const qs = new URLSearchParams({ page, ...f }).toString()
  const state = useApi(`/api/admin/videos/?${qs}`)
  const set = (k, v) => { setPage(1); setF({ ...f, [k]: v }) }

  return (
    <>
      <h1>Videolar</h1>
      <CommonVideo />
      <div className="panel">
        <div className="row wrap-row filters">
          <select value={f.status} onChange={(e) => set('status', e.target.value)}>
            {STATUSES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
          <select value={f.ai} onChange={(e) => set('ai', e.target.value)}>
            {AI_FILTERS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
          <select value={f.source} onChange={(e) => set('source', e.target.value)}>
            <option value="">Hamma manba</option><option value="site">Sayt orqali</option><option value="instagram">Instagram'dan</option>
          </select>
          <label className="inline">dan <input type="date" value={f.date_from} onChange={(e) => set('date_from', e.target.value)} /></label>
          <label className="inline">gacha <input type="date" value={f.date_to} onChange={(e) => set('date_to', e.target.value)} /></label>
          <input type="search" placeholder="user qidirish" value={f.q} onChange={(e) => set('q', e.target.value)} />
        </div>
        <Async state={state} skeleton="table">
          {(data) => (data.count === 0 ? <Empty icon="🎬" text="Video topilmadi" /> : (
            <>
              <div className="muted small">{data.count} ta</div>
              <VideoTable items={data.results} showUser link={(p) => `/admin/videos/${p.id}`} />
              <Pager data={data} page={page} setPage={setPage} />
            </>
          ))}
        </Async>
      </div>
    </>
  )
}
