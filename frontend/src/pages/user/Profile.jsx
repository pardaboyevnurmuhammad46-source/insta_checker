import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../../api'
import { useAuth } from '../../auth'
import { date, num } from '../../ui'

export default function Profile() {
  const { me, logout, reload } = useAuth()
  const navigate = useNavigate()
  const [pw, setPw] = useState({ old_password: '', new_password: '', again: '' })
  const [msg, setMsg] = useState(null)
  const ig = me?.instagram

  const changePassword = async (e) => {
    e.preventDefault()
    if (pw.new_password !== pw.again) { setMsg(['error', 'Yangi parollar mos emas']); return }
    try {
      await api('/api/me/password/', { method: 'POST', body: { old_password: pw.old_password, new_password: pw.new_password } })
      setMsg(['success', "Parol o'zgartirildi"])
      setPw({ old_password: '', new_password: '', again: '' })
    } catch (err) {
      setMsg(['error', err.message])
    }
  }

  const connect = async () => {
    const { url } = await api('/api/me/instagram/connect/', { method: 'POST' })
    location.href = url
  }

  const disconnect = async () => {
    if (!confirm("Instagram uzilsinmi? Videolaringiz statistikasi kuzatilmay qoladi.")) return
    await api('/api/me/instagram/disconnect/', { method: 'POST' })
    reload()
  }

  const set = (k) => (e) => setPw({ ...pw, [k]: e.target.value })
  return (
    <>
      <h1>Profil</h1>
      <div className="grid-2">
        <div className="panel">
          <h2>Instagram</h2>
          {ig ? (
            <>
              <p><b>@{ig.username}</b> · {num(ig.followers_count)} obunachi</p>
              <p className="muted small">Ruxsat muddati: {date(ig.token_expires_at, false)}</p>
              <div className="row">
                <button className="btn btn-light" onClick={connect}>Qayta ulash</button>
                <button className="btn btn-danger" onClick={disconnect}>Instagram'ni uzish</button>
              </div>
            </>
          ) : (
            <button className="btn" onClick={connect}>📷 Instagramni ulash</button>
          )}
        </div>

        <form className="panel" onSubmit={changePassword}>
          <h2>Parolni o'zgartirish</h2>
          {msg && <div className={`alert ${msg[0]}`}>{msg[1]}</div>}
          <label>Eski parol<input type="password" value={pw.old_password} onChange={set('old_password')} required autoComplete="current-password" /></label>
          <label>Yangi parol<input type="password" value={pw.new_password} onChange={set('new_password')} required minLength={6} autoComplete="new-password" /></label>
          <label>Yangi parol (qayta)<input type="password" value={pw.again} onChange={set('again')} required minLength={6} autoComplete="new-password" /></label>
          <button className="btn">Saqlash</button>
        </form>
      </div>
      <button className="btn btn-light" onClick={() => { logout(); navigate('/login') }}>Chiqish</button>
    </>
  )
}
