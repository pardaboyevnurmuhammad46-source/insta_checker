import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { Async, CopyButton, Empty, Pager, num, useApi } from '../../ui'

export function LinkBox({ link }) {
  return (
    <div className="linkbox">
      <input readOnly value={link.url} onFocus={(e) => e.target.select()} />
      <CopyButton text={link.url} />
    </div>
  )
}

function AddUser({ onDone }) {
  const [form, setForm] = useState({ username: '', password: '' })
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      setResult(await api('/api/admin/users/', { method: 'POST', body: form }))
      setForm({ username: '', password: '' })
      onDone()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="panel">
      <h2>User qo'shish</h2>
      <form className="row wrap-row" onSubmit={submit}>
        <input placeholder="username" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} required autoCapitalize="none" />
        <input placeholder="parol (kamida 6)" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required minLength={6} />
        <button className="btn" disabled={busy}>Qo'shish</button>
      </form>
      {error && <div className="alert error">{error}</div>}
      {result && (
        <div className="alert success">
          <b>{result.username}</b> yaratildi.
          {result.link ? <><div className="small">Unikal link — userga yuboring:</div><LinkBox link={result.link} /></> : <div>{result.warning}</div>}
        </div>
      )}
    </div>
  )
}

const FILTERS = [['', 'Hammasi'], ['active', 'Faol'], ['blocked', 'Bloklangan'], ['no_instagram', 'Instagram ulanmagan']]

export default function Users() {
  const [q, setQ] = useState('')
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState('')
  const [page, setPage] = useState(1)
  const state = useApi(`/api/admin/users/?page=${page}&q=${encodeURIComponent(search)}&filter=${filter}`)

  return (
    <>
      <h1>Userlar</h1>
      <AddUser onDone={state.reload} />
      <div className="panel">
        <form className="row wrap-row" onSubmit={(e) => { e.preventDefault(); setPage(1); setSearch(q) }}>
          <input type="search" placeholder="username yoki @instagram" value={q} onChange={(e) => setQ(e.target.value)} />
          <button className="btn btn-light">Qidirish</button>
          <div className="segmented">
            {FILTERS.map(([k, label]) => (
              <button type="button" key={k} className={filter === k ? 'on' : ''} onClick={() => { setPage(1); setFilter(k) }}>{label}</button>
            ))}
          </div>
        </form>
        <Async state={state} skeleton="table">
          {(data) => (data.count === 0 ? <Empty icon="👤" text="User topilmadi" /> : (
            <>
              <div className="table-wrap"><table>
                <thead><tr><th>Username</th><th>Instagram</th><th>Videolar</th><th>Views</th><th>Obunachilar</th><th>Holati</th></tr></thead>
                <tbody>
                  {data.results.map((u) => (
                    <tr key={u.id}>
                      <td><Link to={`/admin/users/${u.id}`}><b>{u.username}</b></Link></td>
                      <td>{u.instagram
                        ? <span className={u.instagram.status === 'connected' ? '' : 'text-red'}>@{u.instagram.username}{u.instagram.status !== 'connected' && ' (uzilgan)'}</span>
                        : <span className="muted">ulanmagan</span>}</td>
                      <td>{num(u.videos)}</td>
                      <td>{num(u.views)}</td>
                      <td>{num(u.followers)}</td>
                      <td>{u.is_active ? <span className="badge green">Faol</span> : <span className="badge red">Bloklangan</span>}</td>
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
