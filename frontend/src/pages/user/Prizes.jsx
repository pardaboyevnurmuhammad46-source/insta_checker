import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../../auth'
import { Async, date, num, useApi } from '../../ui'

export default function Prizes() {
  const { me } = useAuth()
  const state = useApi('/api/me/prizes/')

  // sahifa ko'rildi -> "yangi sovg'a" signali o'chadi
  useEffect(() => {
    if (me) localStorage.setItem('seenPrizes', String(me.prizes_count || 0))
  }, [me?.prizes_count]) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <>
      <h1>Sovg'alarim</h1>
      <Async state={state}>
        {(data) => (
          <>
            <div className="steps">
              {data.steps.map((s) => (
                <div key={s.threshold} className={`card step-card ${s.achieved ? 'won' : ''}`}>
                  <div className="step-icon">{s.achieved ? '🎁' : '🔒'}</div>
                  <div className="stat-value">{num(s.threshold)}</div>
                  <div className="muted small">ko'rish</div>
                  {s.achieved
                    ? <div className="small">Olingan: {date(s.prize.created_at, false)}<br />
                        <Link to={`/videos/${s.prize.post_id}`}>Video #{s.prize.post_id}</Link></div>
                    : <div className="small muted">Hali olinmagan</div>}
                </div>
              ))}
            </div>

            {data.next && (
              <div className="panel">
                <b>Keyingi: {num(data.next.target)} ko'rish</b>
                <span className="muted"> — {num(data.next.views)} / {num(data.next.target)}, yana {num(data.next.left)} qoldi</span>
                <div className="bar"><div style={{ width: `${(data.next.views / data.next.target) * 100}%` }} /></div>
              </div>
            )}

            {data.items.length > 0 && (
              <div className="panel">
                <h2>Barcha sovg'alar</h2>
                <div className="table-wrap"><table>
                  <thead><tr><th>Bosqich</th><th>Qachon</th><th>Video</th><th>Holat</th></tr></thead>
                  <tbody>
                    {data.items.map((p) => (
                      <tr key={p.id}>
                        <td><b>{num(p.threshold)}</b></td>
                        <td>{date(p.created_at)}</td>
                        <td><Link to={`/videos/${p.post_id}`}>#{p.post_id}</Link>
                          {p.permalink && <> · <a href={p.permalink} target="_blank" rel="noreferrer">Instagram ↗</a></>}</td>
                        <td>{p.sent ? <span className="badge green">Yuborilgan</span> : <span className="badge">Tayyorlanmoqda</span>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table></div>
              </div>
            )}
          </>
        )}
      </Async>
    </>
  )
}
