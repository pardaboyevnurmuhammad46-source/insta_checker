import { useEffect, useState } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { CaptionInput } from '../AiResult'
import { PostProgress } from '../PostProgress'
import { ErrorBox, Spinner } from '../ui'

// Loyihaning asosiy sahifasi: userga berilgan unikal link (login kerak emas)
export default function LinkPage() {
  const { token } = useParams()
  const [params, setParams] = useSearchParams()
  const [info, setInfo] = useState(null)
  const [error, setError] = useState(null)
  const [actionError, setActionError] = useState(params.get('error'))
  const [busy, setBusy] = useState(false)
  const [caption, setCaption] = useState(null)

  const load = async () => {
    try {
      const d = await api(`/api/links/${token}/`, { auth: false })
      setInfo(d)
      setCaption((c) => (c === null ? d.caption || '' : c))
      setError(null)
    } catch (e) {
      setError(e)
    }
  }

  useEffect(() => { load() }, [token]) // eslint-disable-line react-hooks/exhaustive-deps

  // joylash tugaguncha holatni yangilab turamiz
  const waiting = info?.post && ['preparing', 'pending', 'processing'].includes(info.post.status)
  useEffect(() => {
    if (!info?.post) return undefined
    const t = setInterval(load, waiting ? 4000 : 30000)
    return () => clearInterval(t)
  }, [waiting, info?.post?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const connect = async () => {
    setBusy(true)
    try {
      // caption avval saqlanadi: Instagram ulangan zahoti post shu caption bilan joylanadi
      await api(`/api/links/${token}/caption/`, { method: 'POST', auth: false, body: { caption } })
      const { url } = await api(`/api/links/${token}/connect/`, { method: 'POST', auth: false })
      location.href = url
    } catch (e) {
      setActionError(e.message)
      setBusy(false)
    }
  }

  async function publish() {
    setBusy(true)
    try {
      const post = await api(`/api/links/${token}/publish/`, { method: 'POST', auth: false, body: { caption } })
      setInfo((i) => ({ ...i, post }))
    } catch (e) {
      setActionError(e.message)
    } finally {
      setBusy(false)
    }
  }

  if (error) {
    return (
      <div className="center-page">
        <div className="card auth">
          {error.status === 400 || error.status === 404
            ? <div className="state"><div className="state-icon">🔗</div><p>Link noto'g'ri yoki muddati tugagan</p></div>
            : <ErrorBox error={error} onRetry={load} />}
        </div>
      </div>
    )
  }
  if (!info) return <div className="center-page"><Spinner /></div>

  const ig = info.instagram
  return (
    <div className="center-page">
      <div className="card link-card">
        <div className="brand big">InstaChecker</div>
        {actionError && (
          <div className="alert error">
            {actionError}{' '}
            <button className="btn-link" onClick={() => { setActionError(null); setParams({}) }}>yopish</button>
          </div>
        )}

        {info.post ? (
          <>
            <h1>Video holati</h1>
            <PostProgress post={info.post} />
          </>
        ) : (
          <>
            <h1>Salom, {info.username}!</h1>
            {info.video_url && <video className="preview" src={info.video_url} controls playsInline preload="metadata" />}
            <div style={{ textAlign: 'left' }}>
              <CaptionInput value={caption ?? ''} onChange={setCaption} words={info.required_words} />
            </div>
            {!ig?.connected ? (
              <>
                <p>Video avtomatik ravishda Instagram sahifangizga <b>Reels</b> bo'lib joylanadi.</p>
                <p className="muted">Akkauntingiz <b>Business</b> yoki <b>Creator</b> bo'lishi kerak.</p>
                <button className="btn btn-block btn-big" onClick={connect} disabled={busy}>
                  {busy ? 'Instagram ochilmoqda…' : '📷 Instagramni ulash va joylash'}
                </button>
              </>
            ) : (
              <>
                <p>@{ig.username} ulangan.</p>
                <button className="btn btn-block btn-big" onClick={publish} disabled={busy}>
                  {busy ? 'Joylanmoqda…' : "📤 Instagram'ga joylash"}
                </button>
              </>
            )}
          </>
        )}
      </div>
    </div>
  )
}
