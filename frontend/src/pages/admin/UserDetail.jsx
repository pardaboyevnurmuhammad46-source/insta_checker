import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../../api'
import { Async, CopyButton, Empty, date, num, useApi } from '../../ui'
import { SummaryView } from '../user/Dashboard'
import { VideoTable } from '../user/Videos'
import { LinkBox } from './Users'

export default function UserDetail() {
  const { id } = useParams()
  const navigate = useNavigate()
  const state = useApi(`/api/admin/users/${id}/`)
  const [msg, setMsg] = useState(null)
  const [reconnect, setReconnect] = useState(null)

  const act = async (fn, ok) => {
    try { await fn(); setMsg(['success', ok]); state.reload() } catch (e) { setMsg(['error', e.message]) }
  }
  const newLink = () => act(() => api(`/api/admin/users/${id}/link/`, { method: 'POST' }), 'Yangi link yaratildi, eskisi yopildi')
  const block = (blocked) => act(() => api(`/api/admin/users/${id}/block/`, { method: 'POST', body: { blocked } }),
    blocked ? 'User bloklandi' : 'User blokdan chiqarildi')
  const remove = async (u) => {
    if (!confirm(`${u.username} va uning barcha videolari o'chirilsinmi? Bu qaytarilmaydi.`)) return
    try { await api(`/api/admin/users/${id}/`, { method: 'DELETE' }); navigate('/admin/users') } catch (e) { setMsg(['error', e.message]) }
  }
  const getReconnect = async () => setReconnect((await api(`/api/admin/users/${id}/reconnect/`)).url)

  return (
    <>
      <Link to="/admin/users" className="muted">← Userlar</Link>
      <Async state={state}>
        {(u) => (
          <>
            <div className="row between page-head">
              <div>
                <h1>{u.username} {!u.is_active && <span className="badge red">Bloklangan</span>}</h1>
                <div className="muted small">
                  {u.instagram ? `@${u.instagram.username} · ${u.instagram.connected ? 'ulangan' : 'uzilgan'}` : 'Instagram ulanmagan'}
                  {' · '}qo'shilgan {date(u.date_joined, false)} · oxirgi kirish {date(u.last_login)}
                </div>
              </div>
              {u.role !== 'admin' && (
                <div className="row wrap-row">
                  <button className="btn btn-light" onClick={newLink}>🔗 Linkni qayta yaratish</button>
                  <button className="btn btn-light" onClick={() => block(u.is_active)}>{u.is_active ? '🚫 Bloklash' : '✅ Blokdan chiqarish'}</button>
                  <button className="btn btn-danger" onClick={() => remove(u)}>O'chirish</button>
                </div>
              )}
            </div>
            {msg && <div className={`alert ${msg[0]}`}>{msg[1]}</div>}

            <div className="panel">
              <h2>Faol linklar</h2>
              {u.links.length
                ? u.links.map((l) => <div key={l.id}><LinkBox link={l} /><div className="muted small">{date(l.expires_at)} gacha</div></div>)
                : <p className="muted">Faol link yo'q. "Linkni qayta yaratish" ni bosing.</p>}
              {u.instagram && !u.instagram.connected && (
                <div style={{ marginTop: 12 }}>
                  <button className="btn btn-sm btn-light" onClick={getReconnect}>Instagram qayta ulash havolasi</button>
                  {reconnect && <div className="linkbox"><input readOnly value={reconnect} /><CopyButton text={reconnect} /></div>}
                </div>
              )}
            </div>

            <SummaryView data={u} instagram={u.instagram} />

            <div className="panel">
              <h2>Videolari</h2>
              {u.videos.length ? <VideoTable items={u.videos} /> : <Empty icon="🎬" text="Hali video joylamagan" />}
            </div>

            {u.prizes.length > 0 && (
              <div className="panel">
                <h2>Sovg'alari</h2>
                {u.prizes.map((p) => (
                  <p key={p.id}>🎁 <b>{num(p.threshold)}</b> — {date(p.created_at)} · video #{p.post_id} · {p.sent ? 'yuborilgan' : 'yuborilmagan'}</p>
                ))}
              </div>
            )}
          </>
        )}
      </Async>
    </>
  )
}
