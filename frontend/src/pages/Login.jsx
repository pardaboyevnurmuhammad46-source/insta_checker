import { useState } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { homeFor, useAuth } from '../auth'

const LOGIN_ERRORS = {
  401: 'Login yoki parol xato',
  400: 'Login yoki parol xato',
  403: 'Akkauntingiz faol emas',
  429: "Biroz kuting, keyin qayta urinib ko'ring",
}

// /login va /register — bitta sahifa, tepasida ikki yorliq
export default function Login({ register: isRegister = false }) {
  const { me, login, register } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [form, setForm] = useState({ username: '', password: '', again: '' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  if (me) return <Navigate to={homeFor(me.role)} replace />

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    if (isRegister && form.password !== form.again) { setError('Parollar mos emas'); return }
    setBusy(true)
    try {
      const username = form.username.trim()
      const role = isRegister ? await register(username, form.password) : await login(username, form.password)
      const next = params.get('next')
      // boshqa rol sahifasiga "next" orqali o'tib ketmaslik uchun
      const ok = next && (role === 'admin' ? next.startsWith('/admin') : !next.startsWith('/admin'))
      navigate(ok ? next : homeFor(role), { replace: true })
    } catch (err) {
      setError(isRegister
        ? (err.status === 429 ? "Juda ko'p urinish, keyinroq qayta urinib ko'ring" : err.message)
        : (LOGIN_ERRORS[err.status] || err.message))
    } finally {
      setBusy(false)
    }
  }

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })
  const keepNext = params.get('next') ? `?next=${encodeURIComponent(params.get('next'))}` : ''
  return (
    <div className="center-page">
      <form className="card auth" onSubmit={submit}>
        <div className="brand big">InstaChecker</div>
        <div className="segmented auth-tabs">
          <Link to={`/login${keepNext}`} className={!isRegister ? 'on' : ''} onClick={() => setError('')}>Kirish</Link>
          <Link to={`/register${keepNext}`} className={isRegister ? 'on' : ''} onClick={() => setError('')}>Ro'yxatdan o'tish</Link>
        </div>
        {error && <div className="alert error">{error}</div>}
        <label>Username
          <input value={form.username} onChange={set('username')} autoComplete="username" autoCapitalize="none" required minLength={isRegister ? 3 : 1} />
        </label>
        <label>Parol
          <input type="password" value={form.password} onChange={set('password')} required minLength={isRegister ? 6 : 1}
                 autoComplete={isRegister ? 'new-password' : 'current-password'} />
        </label>
        {isRegister && (
          <label>Parolni takrorlang
            <input type="password" value={form.again} onChange={set('again')} required minLength={6} autoComplete="new-password" />
          </label>
        )}
        <button className="btn btn-block" disabled={busy}>
          {busy ? 'Kutib turing…' : isRegister ? "Ro'yxatdan o'tish" : 'Kirish'}
        </button>
        <p className="muted small center">
          {isRegister
            ? <>Akkauntingiz bormi? <Link to={`/login${keepNext}`}>Kirish</Link></>
            : <>Akkauntingiz yo'qmi? <Link to={`/register${keepNext}`}>Ro'yxatdan o'ting</Link></>}
        </p>
      </form>
    </div>
  )
}
