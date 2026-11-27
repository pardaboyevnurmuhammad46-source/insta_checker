import { Link, useParams } from 'react-router-dom'
import { AiResult } from '../../AiResult'
import { HistoryChart } from '../../charts'
import { PostProgress } from '../../PostProgress'
import { Async, Empty, Stat, StatusBadge, ago, date, num, useApi } from '../../ui'

export default function VideoDetail() {
  const { id } = useParams()
  const state = useApi(`/api/me/videos/${id}/`)
  return (
    <>
      <Link to="/videos" className="muted">← Videolarim</Link>
      <Async state={state}>
        {(p) => (
          <>
            <div className="row between page-head">
              <h1>Video #{p.id}</h1>
              <StatusBadge status={p.status} />
            </div>
            <div className="grid-2">
              <div className="panel">
                {p.video_url && <video className="preview" src={p.video_url} controls playsInline preload="metadata" />}
                <p>Joylangan: <b>{date(p.published_at)}</b></p>
                {p.permalink && <p><a href={p.permalink} target="_blank" rel="noreferrer">Instagram'da ochish ↗</a></p>}
                {p.deleted_at && <p className="text-red">O'chirilgan: {date(p.deleted_at)}</p>}
                <p className="muted small">Oxirgi tekshiruv: {ago(p.last_checked_at)}</p>
              </div>
              <div>
                <div className="cards cards-3">
                  <Stat label="Ko'rishlar" value={num(p.views)} tone="accent" />
                  <Stat label="Like" value={num(p.likes)} />
                  <Stat label="Comment" value={num(p.comments)} />
                  <Stat label="Ko'rgan odamlar" value={num(p.reach)} hint="reach" />
                  <Stat label="Ulashish" value={num(p.shares)} />
                  <Stat label="Saqlash" value={num(p.saved)} />
                </div>
                {['preparing', 'pending', 'processing', 'failed'].includes(p.status) && <div className="panel"><PostProgress post={p} /></div>}
                {['published', 'deleted'].includes(p.status) && <div className="panel"><h2>🤖 AI tekshiruv</h2><AiResult post={p} /></div>}
              </div>
            </div>
            <div className="panel">
              <h2>Vaqt bo'yicha statistika</h2>
              {p.history.length
                ? <HistoryChart data={p.history} />
                : <Empty icon="📈" text="Hali statistika yig'ilmagan. Birinchi tekshiruv joylangandan ~1 soat keyin." />}
            </div>
          </>
        )}
      </Async>
    </>
  )
}
