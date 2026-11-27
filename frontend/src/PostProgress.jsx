// Joylash holati: Navbatda -> Instagramga yuklanmoqda -> Joylandi ✅ / Xato ❌
const STEPS = [
  ['preparing', 'Video tayyorlanmoqda'],
  ['pending', 'Navbatda'],
  ['processing', 'Instagramga yuklanmoqda'],
  ['published', 'Joylandi'],
]

export function PostProgress({ post }) {
  const failed = post.status === 'failed'
  const deleted = post.status === 'deleted'
  const idx = deleted ? 3 : STEPS.findIndex(([s]) => s === post.status)

  return (
    <div className="progress-steps">
      {STEPS.map(([key, label], i) => {
        const done = !failed && i < idx || (i === idx && (key === 'published' || deleted))
        const active = !failed && i === idx && !done
        return (
          <div key={key} className={`step ${done ? 'done' : ''} ${active ? 'active' : ''}`}>
            <span className="dot">{done ? '✓' : active ? <span className="spinner sm" /> : i + 1}</span>
            {label}
          </div>
        )
      })}

      {post.status === 'published' && (
        <div className="alert success">
          ✅ Video joylandi!{' '}
          {post.permalink && <a href={post.permalink} target="_blank" rel="noreferrer">Postni ochish →</a>}
        </div>
      )}
      {deleted && <div className="alert error">🔴 Bu post Instagram'dan o'chirilgan.</div>}
      {failed && <div className="alert error">❌ Xato: {post.last_error || "noma'lum sabab"}</div>}
      {!failed && post.status !== 'published' && post.last_error && (
        <div className="alert">ℹ️ {post.last_error}</div>
      )}
      {['preparing', 'pending', 'processing'].includes(post.status) && (
        <p className="muted small">Instagram videoni qayta ishlashi bir necha daqiqa olishi mumkin. Sahifani yopsangiz ham joylanadi.</p>
      )}
    </div>
  )
}
