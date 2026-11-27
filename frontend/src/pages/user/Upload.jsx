import { useEffect, useState } from 'react'
import { api, upload } from '../../api'
import { CaptionInput } from '../../AiResult'
import { PostProgress } from '../../PostProgress'
import { Alert, Async, Empty, date, useApi } from '../../ui'

function Countdown({ seconds, onDone }) {
  const [left, setLeft] = useState(seconds)
  useEffect(() => { setLeft(seconds) }, [seconds])
  useEffect(() => {
    if (left <= 0) { onDone(); return undefined }
    const t = setTimeout(() => setLeft(left - 1), 1000)
    return () => clearTimeout(t)
  }, [left]) // eslint-disable-line react-hooks/exhaustive-deps
  const m = Math.floor(left / 60)
  const s = String(left % 60).padStart(2, '0')
  return <>Keyingi video {m > 0 ? `${m}:${s} daqiqadan` : `${left} soniyadan`} keyin</>
}

// Instagram ilovasida o'zi joylagan Reels'ni saytga qo'shish
function FromInstagram({ onAdded }) {
  const state = useApi('/api/me/instagram/media/', { interval: 0 })
  const [busy, setBusy] = useState(null)
  const [error, setError] = useState('')

  const add = async (r) => {
    setBusy(r.id)
    setError('')
    try {
      onAdded(await api('/api/me/instagram/media/', { method: 'POST', body: { media_id: r.id } }))
      state.reload()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(null)
    }
  }

  return (
    <>
      <p className="muted small">Instagram ilovasida o'zingiz joylagan Reels'ni tanlang — u kuzatuvga qo'shiladi va AI tekshiradi.</p>
      {error && <div className="alert error">{error}</div>}
      <Async state={state} skeleton="table">
        {(reels) => (reels.length === 0
          ? <Empty icon="🎞️" text="Instagram'ingizda video (Reels) topilmadi" />
          : <div className="reels">
              {reels.map((r) => (
                <div key={r.id} className="reel">
                  {r.thumbnail_url ? <img src={r.thumbnail_url} alt="" /> : <div className="reel-ph">🎬</div>}
                  <div className="reel-body">
                    <div className="small">{(r.caption || '').slice(0, 90) || <span className="muted">caption yo'q</span>}</div>
                    <div className="muted small">{date(r.timestamp)} · <a href={r.permalink} target="_blank" rel="noreferrer">ochish ↗</a></div>
                    {r.tracked
                      ? <span className="badge green">✓ Qo'shilgan</span>
                      : <button className="btn btn-sm" disabled={busy === r.id} onClick={() => add(r)}>{busy === r.id ? '…' : "+ Qo'shish"}</button>}
                  </div>
                </div>
              ))}
            </div>)}
      </Async>
    </>
  )
}

export default function Upload() {
  const state = useApi('/api/me/upload/', { interval: 0 })
  const [mode, setMode] = useState('common')
  const [file, setFile] = useState(null)
  const [caption, setCaption] = useState('')
  const [preview, setPreview] = useState(null)
  const [progress, setProgress] = useState(null)
  const [error, setError] = useState('')
  const [post, setPost] = useState(null)

  useEffect(() => {
    if (!file) { setPreview(null); return undefined }
    const url = URL.createObjectURL(file)
    setPreview(url)
    return () => URL.revokeObjectURL(url)
  }, [file])

  // joylangan post holatini kuzatish (video tayyorlanishi, Instagram, AI)
  const active = post && (['preparing', 'pending', 'processing'].includes(post.status) || ['pending', 'running'].includes(post.ai_status))
  useEffect(() => {
    if (!active) return undefined
    const t = setInterval(async () => {
      try { setPost(await api(`/api/me/videos/${post.id}/`)) } catch { /* keyingi safar */ }
    }, 4000)
    return () => clearInterval(t)
  }, [active, post?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const submit = async (info) => {
    setError('')
    try {
      const fd = new FormData()
      fd.append('caption', caption)
      if (mode === 'own') {
        if (!file) { setError('Video faylni tanlang'); return }
        if (file.size > info.max_size_mb * 1024 * 1024) { setError(`Video hajmi ${info.max_size_mb} MB dan oshmasin`); return }
        fd.append('file', file)
      }
      setProgress(0)
      setPost(await upload('/api/me/upload/', fd, setProgress))
      setFile(null)
      setCaption('')
      state.setData({ ...info, cooldown_seconds: 300 })
    } catch (e) {
      setError(e.message)
      if (e.data?.cooldown_seconds) state.setData({ ...info, cooldown_seconds: e.data.cooldown_seconds })
    } finally {
      setProgress(null)
    }
  }

  return (
    <>
      <h1>Video joylash</h1>
      <Async state={state}>
        {(info) => {
          const cv = info.common_video
          const blocked = !info.instagram_connected || info.cooldown_seconds > 0
          return (
            <div className="grid-2">
              <div className="panel">
                {!info.instagram_connected && <Alert>Avval Instagram akkauntingizni ulang (tepadagi "Ulash" tugmasi).</Alert>}

                <div className="segmented">
                  <button className={mode === 'common' ? 'on' : ''} onClick={() => setMode('common')}>Umumiy video</button>
                  <button className={mode === 'own' ? 'on' : ''} onClick={() => setMode('own')}>O'z videom</button>
                  <button className={mode === 'instagram' ? 'on' : ''} onClick={() => setMode('instagram')}>Instagram'dagi videom</button>
                </div>

                {mode === 'instagram' ? (
                  info.instagram_connected ? <FromInstagram onAdded={setPost} /> : null
                ) : (
                  <>
                    {mode === 'common' && (cv
                      ? <video className="preview" src={cv.url} controls playsInline preload="metadata" />
                      : <p className="muted">Umumiy video hali yuklanmagan. O'z videongizni yuklashingiz mumkin.</p>)}

                    {mode === 'own' && (
                      <>
                        <label className="file">
                          <input type="file" accept="video/*" onChange={(e) => setFile(e.target.files[0] || null)} />
                          <span>{file ? file.name : `📁 Video tanlang (MP4/MOV, ${info.max_size_mb} MB gacha, 3–90 soniya)`}</span>
                        </label>
                        {preview && <video className="preview" src={preview} controls playsInline />}
                      </>
                    )}

                    <CaptionInput value={caption} onChange={setCaption} words={info.required_words} />

                    {error && <div className="alert error">{error}</div>}
                    {progress !== null && <div className="bar"><div style={{ width: `${progress}%` }} /></div>}
                    <button className="btn btn-block btn-big"
                            disabled={blocked || progress !== null || (mode === 'common' && !cv)}
                            onClick={() => submit(info)}>
                      {progress !== null
                        ? (progress < 100 ? `Yuklanmoqda… ${progress}%` : 'Yuborilmoqda…')
                        : info.cooldown_seconds > 0
                          ? <Countdown seconds={info.cooldown_seconds} onDone={() => state.setData({ ...info, cooldown_seconds: 0 })} />
                          : "📤 Instagramga joylash"}
                    </button>
                  </>
                )}
              </div>

              <div className="panel">
                <h2>Holat</h2>
                {post ? (
                  <>
                    <PostProgress post={post} />
                    {post.status === 'published' && (
                      <p className="small">🤖 AI tekshiruv: {
                        ['pending', 'running'].includes(post.ai_status) ? <><span className="spinner sm" /> video matni tekshirilmoqda…</>
                          : post.passed == null ? <span className="muted">kutilmoqda</span>
                            : post.passed ? <b className="text-green">mos ✓</b> : <b className="text-red">mos emas ✗</b>}
                      </p>
                    )}
                  </>
                ) : <p className="muted">Video joylanganda holati shu yerda ko'rinadi.</p>}
              </div>
            </div>
          )
        }}
      </Async>
    </>
  )
}
