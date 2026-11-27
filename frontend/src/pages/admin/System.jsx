import { Link } from 'react-router-dom'
import { Async, Empty, Stat, StatusBadge, ago, date, num, useApi } from '../../ui'

export default function System() {
  const state = useApi('/api/admin/system/', { interval: 15000 })
  return (
    <>
      <h1>Tizim holati</h1>
      <Async state={state}>
        {(s) => (
          <>
            <div className={`alert ${s.mode === 'REAL' ? 'error' : 'success'} mode-banner`}>
              Rejim: <b>{s.mode}</b> — {s.mode === 'REAL'
                ? "videolar HAQIQIY Instagram akkauntlarga joylanadi"
                : "sinov rejimi, Instagram'ga hech narsa joylanmaydi"}
            </div>
            {!s.broker_ok && <div className="alert error">Redis (Celery navbati) bilan aloqa yo'q!</div>}

            <div className="cards">
              <Stat label="Navbat: publish" value={num(s.queues.publish)} />
              <Stat label="Navbat: checks" value={num(s.queues.checks)} />
              <Stat label="Navbat: ai" value={num(s.queues.ai)} />
              <Stat label="Workerlar" value={s.workers.length} tone={s.workers.length ? '' : 'danger'}
                    hint={s.workers.join(', ') || 'hech biri javob bermadi'} />
              <Stat label="Oxirgi statistika tekshiruvi" value={ago(s.last_check_at)} hint={date(s.last_check_at)} />
              <Stat label="Rejalashtiruvchi (beat)" value={ago(s.last_schedule_at)}
                    tone={s.last_schedule_at && Date.now() - new Date(s.last_schedule_at) < 180000 ? '' : 'danger'} hint="har daqiqada ishlashi kerak" />
              <Stat label="Instagram API limiti" value={s.api_usage_percent == null ? '—' : `${s.api_usage_percent}%`}
                    hint={s.api_usage_percent == null ? "hali ma'lumot yo'q" : `qoldi: ${100 - s.api_usage_percent}%`}
                    tone={s.api_usage_percent > 80 ? 'danger' : ''} />
              <Stat label="Joylanishni kutayotgan" value={num(s.posts_waiting)} hint={`${num(s.posts_stuck)} tasi 30 daqiqadan ko'p`}
                    tone={s.posts_stuck ? 'danger' : ''} />
              <Stat label="Token muddati tugayapti" value={num(s.tokens_expiring)} hint="7 kun ichida" />
              <Stat label="Qayta ulash kerak" value={num(s.needs_reauth)} tone={s.needs_reauth ? 'danger' : ''} />
            </div>

            <div className="panel">
              <h2>So'nggi xatolar</h2>
              {s.errors.length === 0 ? <Empty icon="✅" text="Xato yo'q" /> : (
                <div className="table-wrap"><table>
                  <thead><tr><th>Vaqt</th><th>User</th><th>Post</th><th>Holat</th><th>Xato</th></tr></thead>
                  <tbody>
                    {s.errors.map((e) => (
                      <tr key={e.post_id}>
                        <td className="nowrap">{date(e.at)}</td>
                        <td>{e.username}</td>
                        <td>#{e.post_id}</td>
                        <td><StatusBadge status={e.status} /></td>
                        <td className="small">{e.error}</td>
                      </tr>
                    ))}
                  </tbody>
                </table></div>
              )}
            </div>
            <p className="muted small">Batafsil: <a href="http://localhost:5555" target="_blank" rel="noreferrer">Flower</a> · <a href="/django-admin/">Django admin</a> · <Link to="/admin">Bosh sahifa</Link></p>
          </>
        )}
      </Async>
    </>
  )
}
