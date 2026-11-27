import { date } from './ui'

// Jadvaldagi qisqa belgi: AI holati / foiz / o'tdi-o'tmadi
export function AiBadge({ p }) {
  if (p.ai_status === 'pending' || p.ai_status === 'running') return <span className="badge blue">🤖 tekshirilmoqda</span>
  if (p.ai_status === 'failed' && p.passed == null) return <span className="badge" title={p.ai_error}>⚠️ AI xato</span>
  if (p.ai_status === 'off') return <span className="muted">—</span>
  if (p.passed == null) return <span className="muted">—</span>
  return (
    <span className={`badge ${p.passed ? 'green' : 'red'}`} title={p.ai_override != null ? "Admin qo'lda belgilagan" : ''}>
      {p.passed ? '✓' : '✗'} {p.ai_score != null ? `${Math.round(p.ai_score)}%` : ''}{p.ai_override != null ? ' ✎' : ''}
    </span>
  )
}

// Batafsil: har mavzu bo'yicha foiz, chegara, AI izohi. edit=true bo'lsa admin foizni o'zgartiradi.
export function AiResult({ post, edit, values, onChange }) {
  const r = post.ai_result || {}
  const topics = r.topics || []
  const missing = r.caption?.missing_words || []

  return (
    <div className="ai-result">
      <div className="row between wrap-row">
        <div>
          <b>AI xulosasi: </b>
          {post.passed == null
            ? <span className="muted">{post.ai_status === 'failed' ? 'xato' : post.ai_status ? 'tekshirilmoqda…' : 'tekshirilmagan'}</span>
            : <span className={post.passed ? 'text-green' : 'text-red'}><b>{post.passed ? "✓ O'tdi" : "✗ O'tmadi"}</b></span>}
          {post.ai_score != null && <span className="muted"> · o'rtacha {Math.round(post.ai_score)}%</span>}
          {post.ai_override != null && <span className="badge" style={{ marginLeft: 8 }}>✎ admin qarori</span>}
        </div>
        {post.ai_checked_at && <span className="muted small">{date(post.ai_checked_at)}</span>}
      </div>
      {post.ai_error && <div className="alert error small">{post.ai_error}</div>}
      {r.summary && <p className="muted">{r.summary}</p>}

      {topics.map((t) => {
        const pct = edit ? (values?.[t.topic_id] ?? t.percent) : t.percent
        const ok = pct >= t.min_percent
        return (
          <div key={t.topic_id} className="topic-row">
            <div className="row between">
              <b>{t.name}</b>
              <span className={ok ? 'text-green' : 'text-red'}>
                {edit
                  ? <input type="number" min={0} max={100} className="pct-input" value={pct}
                           onChange={(e) => onChange(t.topic_id, e.target.value)} />
                  : <b>{pct}%</b>}
                <span className="muted small"> / kerak ≥{t.min_percent}%</span>
              </span>
            </div>
            <div className="bar thin"><div className={ok ? '' : 'red'} style={{ width: `${pct}%` }} /></div>
            <div className="muted small">
              {t.reason}{t.edited && <> · <i>admin o'zgartirgan{t.ai_percent != null && ` (AI: ${t.ai_percent}%)`}</i></>}
            </div>
          </div>
        )
      })}

      {(r.caption || post.caption) && (
        <div className="topic-row">
          <b>Caption</b>{r.caption?.percent != null && <span className="muted"> · AI bahosi {r.caption.percent}%</span>}
          <div className="caption-box">{post.caption || <span className="muted">yozilmagan</span>}</div>
          {r.caption?.reason && <div className="muted small">{r.caption.reason}</div>}
          {missing.length > 0 && <div className="text-red small">Majburiy so'zlar yo'q: {missing.join(', ')}</div>}
        </div>
      )}
    </div>
  )
}

// Caption maydoni: majburiy so'zlarni bitta bosishda qo'shish
export function CaptionInput({ value, onChange, words = [] }) {
  const missing = words.filter((w) => !value.toLowerCase().includes(w.toLowerCase()))
  return (
    <label>Caption (post matni)
      <textarea rows={3} maxLength={2200} value={value} onChange={(e) => onChange(e.target.value)}
                placeholder="Video haqida yozing…" />
      {words.length > 0 && (
        <span className="small muted">
          Majburiy: {words.map((w) => (
            <button type="button" key={w} className={`chip ${missing.includes(w) ? '' : 'on'}`}
                    onClick={() => missing.includes(w) && onChange(`${value}${value && !value.endsWith(' ') ? ' ' : ''}${w}`)}>
              {missing.includes(w) ? '+ ' : '✓ '}{w}
            </button>
          ))}
        </span>
      )}
    </label>
  )
}
