import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { AiBadge } from '../../AiResult'
import { Async, Empty, Pager, StatusBadge, VideoThumb, ago, date, num, useApi } from '../../ui'

export function VideoTable({ items, link, showUser = false }) {
  const navigate = useNavigate()
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Preview</th>
            {showUser && <th>User</th>}
            <th>Joylangan</th><th>Instagram</th><th>Views / Odam / Like / Comment</th>
            <th>Holati</th><th>AI tekshiruv</th><th>Oxirgi tekshiruv</th>
          </tr>
        </thead>
        <tbody>
          {items.map((p) => (
            <tr key={p.id} className={link ? 'clickable' : ''} onClick={() => link && navigate(link(p))}>
              <td><VideoThumb src={p.video_url} />{p.source === 'instagram' && <div className="muted small">IG</div>}</td>
              {showUser && <td><Link to={`/admin/users/${p.user_id}`} onClick={(e) => e.stopPropagation()}>{p.username}</Link>
                {p.instagram_username && <div className="muted small">@{p.instagram_username}</div>}</td>}
              <td>{date(p.published_at || p.created_at)}</td>
              <td>{p.permalink
                ? <a href={p.permalink} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}>Ochish ↗</a>
                : '—'}</td>
              <td className="nowrap">{num(p.views)} / {num(p.reach)} / {num(p.likes)} / {num(p.comments)}</td>
              <td>
                <StatusBadge status={p.status} />
                {p.status === 'deleted' && <div className="muted small">{date(p.deleted_at)}</div>}
                {p.status === 'failed' && <div className="muted small">{p.last_error?.slice(0, 80)}</div>}
              </td>
              <td><AiBadge p={p} /></td>
              <td className="muted small">{ago(p.last_checked_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default function Videos() {
  const [page, setPage] = useState(1)
  const state = useApi(`/api/me/videos/?page=${page}`)
  return (
    <>
      <h1>Mening videolarim</h1>
      <Async state={state} skeleton="table">
        {(data) => (data.count === 0
          ? <Empty icon="🎬" text="Hali video joylamagansiz" action={<Link className="btn" to="/upload">Video joylash</Link>} />
          : <div className="panel">
              <VideoTable items={data.results} link={(p) => `/videos/${p.id}`} />
              <Pager data={data} page={page} setPage={setPage} />
            </div>)}
      </Async>
    </>
  )
}
