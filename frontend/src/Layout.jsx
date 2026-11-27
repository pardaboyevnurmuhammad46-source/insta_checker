import { useEffect, useState } from 'react'
import { NavLink, Outlet, useNavigate, useSearchParams } from 'react-router-dom'
import { api } from './api'
import { useAuth } from './auth'
import { Alert } from './ui'

function Shell({ links, top, children }) {
  const { me, logout } = useAuth()
  const navigate = useNavigate()
  return (
    <div className="shell">
      <header className="topbar">
        <div className="wrap topbar-in">
          <NavLink to="/" className="brand">InstaChecker</NavLink>
          {me?.mode && (
            <span className={`mode ${me.mode === 'REAL' ? 'real' : 'dry'}`}
                  title={me.mode === 'REAL' ? "Haqiqiy Instagram'ga joylanadi" : "Sinov rejimi: Instagram'ga hech narsa joylanmaydi"}>
              {me.mode === 'REAL' ? '● REAL' : '● DRY_RUN'}
            </span>
          )}
          <div className="topbar-user">
            <span className="muted hide-sm">{me?.username}</span>
            <button className="btn btn-light btn-sm" onClick={() => { logout(); navigate('/login') }}>Chiqish</button>
          </div>
        </div>
        <nav className="wrap tabs">
          {links.map(([to, label, end]) => (
            <NavLink key={to} to={to} end={end} className={({ isActive }) => `tab ${isActive ? 'active' : ''}`}>{label}</NavLink>
          ))}
        </nav>
      </header>
      <main className="wrap page">
        {top}
        {children}
      </main>
    </div>
  )
}

// Instagram OAuth'dan qaytganda: /dashboard?error=... yoki ?instagram=connected
function useOAuthResult() {
  const [params, setParams] = useSearchParams()
  const [result, setResult] = useState(null)
  const { reload } = useAuth()
  useEffect(() => {
    const error = params.get('error')
    const ok = params.get('instagram') === 'connected'
    if (!error && !ok) return
    setResult(error ? ['error', `Instagram ulanmadi: ${error}`] : ['success', '✅ Instagram muvaffaqiyatli ulandi!'])
    if (ok) reload()
    setParams({}, { replace: true })
  }, [params]) // eslint-disable-line react-hooks/exhaustive-deps
  return [result, () => setResult(null)]
}

export function UserLayout() {
  const { me } = useAuth()
  const [oauth, closeOAuth] = useOAuthResult()
  const ig = me?.instagram
  const seen = Number(localStorage.getItem('seenPrizes') || 0)
  const newPrizes = (me?.prizes_count || 0) > seen

  const connect = async () => {
    const { url } = await api('/api/me/instagram/connect/', { method: 'POST' })
    location.href = url
  }

  const top = (
    <>
      {oauth && (
        <div className={`alert ${oauth[0]}`}>
          {oauth[1]} <button className="btn-link" onClick={closeOAuth}>yopish</button>
        </div>
      )}
      {!ig && (
        <Alert>⚠️ Instagram akkauntingiz ulanmagan. <button className="btn btn-sm" onClick={connect}>Ulash</button></Alert>
      )}
      {ig && !ig.connected && (
        <Alert tone="error">Instagram ulanishi uzilgan (@{ig.username}). <button className="btn btn-sm" onClick={connect}>Qayta ulash</button></Alert>
      )}
      {ig?.connected && ig.expires_soon && (
        <Alert>⏳ Instagram ruxsati tez orada tugaydi. <button className="btn btn-sm" onClick={connect}>Yangilash</button></Alert>
      )}
      {newPrizes && (
        <Alert tone="prize">🎁 Sizga yangi sovg'a berildi! <NavLink to="/prizes">Ko'rish →</NavLink></Alert>
      )}
    </>
  )
  return (
    <Shell top={top} links={[
      ['/dashboard', 'Bosh sahifa'], ['/upload', 'Video joylash'], ['/videos', 'Videolarim'],
      ['/prizes', newPrizes ? "Sovg'alar 🔴" : "Sovg'alar"], ['/profile', 'Profil'],
    ]}>
      <Outlet />
    </Shell>
  )
}

export function AdminLayout() {
  return (
    <Shell links={[
      ['/admin', 'Bosh sahifa', true], ['/admin/users', 'Userlar'], ['/admin/videos', 'Videolar'], ['/admin/ai', 'AI tekshiruv'],
      ['/admin/prizes', "Sovg'alar"], ['/admin/system', 'Tizim holati'],
    ]}>
      <Outlet />
    </Shell>
  )
}
