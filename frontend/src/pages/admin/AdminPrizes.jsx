import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { Async, Empty, Pager, date, num, useApi } from '../../ui'

export default function AdminPrizes() {
  const [sent, setSent] = useState('0')
  const [page, setPage] = useState(1)
  const state = useApi(`/api/admin/prizes/?page=${page}&sent=${sent}`)

  const mark = async (p) => {
    await api(`/api/admin/prizes/${p.id}/sent/`, { method: 'POST', body: { sent: !p.sent } })
    state.reload()
  }

  return (
    <>
      <h1>Sovg'alar</h1>
      <div className="panel">
        <div className="segmented">
          {[['0', 'Yuborilmagan'], ['1', 'Yuborilgan'], ['', 'Hammasi']].map(([k, l]) => (
            <button key={k} className={sent === k ? 'on' : ''} onClick={() => { setPage(1); setSent(k) }}>{l}</button>
          ))}
        </div>
        <Async state={state} skeleton="table">
          {(data) => (data.count === 0 ? <Empty icon="🎁" text="Sovg'a yo'q" /> : (
            <>
              <div className="table-wrap"><table>
                <thead><tr><th>Kim</th><th>Bosqich</th><th>Qachon</th><th>Video</th><th>Yuborildimi</th><th></th></tr></thead>
                <tbody>
                  {data.results.map((p) => (
                    <tr key={p.id}>
                      <td><Link to={`/admin/users/${p.user_id}`}>{p.username}</Link></td>
                      <td><b>{num(p.threshold)}</b></td>
                      <td>{date(p.created_at)}</td>
                      <td>{p.permalink ? <a href={p.permalink} target="_blank" rel="noreferrer">#{p.post_id} ↗</a> : `#${p.post_id}`}</td>
                      <td>{p.sent ? <span className="badge green">✓ {date(p.sent_at)}</span> : <span className="badge">Yo'q</span>}</td>
                      <td>{p.sent
                        ? <button className="btn btn-sm btn-light" onClick={() => mark(p)}>Bekor qilish</button>
                        : <button className="btn btn-sm" onClick={() => mark(p)}>Yuborildi deb belgilash</button>}</td>
                    </tr>
                  ))}
                </tbody>
              </table></div>
              <Pager data={data} page={page} setPage={setPage} />
            </>
          ))}
        </Async>
      </div>
    </>
  )
}
